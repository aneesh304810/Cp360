"""CP Catalog API — read-only FastAPI. Mounts module routers."""
from __future__ import annotations
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .db import query

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("cp.api")

app = FastAPI(title="CP Catalog API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["GET"], allow_headers=["*"])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        query("SELECT 1 AS one FROM dual")
        return {"status": "ready"}
    except Exception as e:
        return {"status": "degraded", "detail": str(e)[:200]}


# ---- core Data 360 endpoints (accept project_id filter) ----------------
@app.get("/datasets")
def datasets(project_id: str | None = None, object_type: str | None = None,
             limit: int = 200):
    where, params = ["1=1"], {"lim": limit}
    if project_id:
        where.append("project_id = :pid"); params["pid"] = project_id
    if object_type:
        where.append("object_type = :ot"); params["ot"] = object_type.upper()
    return {"datasets": query(f"""
        SELECT platform_id, schema_name, object_name,
               platform_id||'.'||schema_name||'.'||object_name AS dataset_key,
               object_type, project_id, layer, feed_class, geography,
               NVL(business_desc, tech_desc) AS description, owner
        FROM datasets WHERE {' AND '.join(where)}
        FETCH FIRST :lim ROWS ONLY""", params)}


@app.get("/dataset/{key}")
def dataset(key: str):
    parts = key.split(".")
    if len(parts) < 3:
        return {}
    plat, sch, obj = parts[0], parts[1], ".".join(parts[2:])
    p = {"p": plat, "s": sch, "o": obj}
    rows = query("""SELECT platform_id, schema_name, object_name, object_type,
                           project_id, layer, feed_class, geography, regulatory_scope,
                           NVL(business_desc,tech_desc) AS description, owner
                    FROM datasets WHERE platform_id=:p AND schema_name=:s
                      AND object_name=:o""", p)
    if not rows:
        return {}
    ds = rows[0]
    ds["columns"] = query("""SELECT column_name, position_order, data_type,
                                    base_data_type, max_length, precision, scale,
                                    nullable, is_pk, is_pii, pii_category, pii_attribute
                             FROM columns WHERE platform_id=:p AND schema_name=:s
                               AND object_name=:o ORDER BY position_order""", p)
    ds["enumerations"] = query("""SELECT column_name, enum_value, enum_label
                                  FROM column_enumerations WHERE platform_id=:p
                                    AND schema_name=:s AND object_name=:o""", p)
    return ds


@app.get("/search")
def search(q: str = "", project_id: str | None = None, limit: int = 50):
    """Unified catalog search across datasets (tables/feeds/models/interfaces),
    columns/fields, and the inbound/outbound feed catalog. Returns a 'kind' on
    each result so the UI can group dataset vs field vs feed matches."""
    if not q:
        return {"results": []}
    ql = f"%{q.lower()}%"
    pid_clause = " AND project_id = :pid" if project_id else ""
    results = []

    def run(sql, extra=None):
        params = {"q": ql, "lim": limit}
        if project_id:
            params["pid"] = project_id
        if extra:
            params.update(extra)
        try:
            return query(sql, params)
        except Exception:
            return []

    # 1. datasets — tables, feeds, models, interfaces (name or description)
    for r in run(f"""
        SELECT 'dataset' AS kind, platform_id, schema_name, object_name AS name,
               object_type, project_id, layer,
               NVL(business_desc, tech_desc) AS description
        FROM datasets
        WHERE (LOWER(object_name) LIKE :q
               OR LOWER(NVL(business_desc, tech_desc)) LIKE :q){pid_clause}
        FETCH FIRST :lim ROWS ONLY"""):
        results.append(r)

    # 2. columns / fields — the data points (name or business meaning)
    for r in run(f"""
        SELECT 'field' AS kind, dataset_key, name,
               data_type, is_pii, project_id,
               business_desc AS description
        FROM columns
        WHERE (LOWER(name) LIKE :q
               OR LOWER(NVL(business_desc, '')) LIKE :q){pid_clause}
        FETCH FIRST :lim ROWS ONLY"""):
        results.append(r)

    # 3. feed catalog — inbound/outbound master feeds (name, function, domain)
    for r in run("""
        SELECT 'feed' AS kind, feed_id, feed_name AS name, direction,
               business_domain, frequency, record_type AS description
        FROM feed_catalog
        WHERE LOWER(feed_name) LIKE :q
           OR LOWER(NVL(business_domain, '')) LIKE :q
           OR LOWER(NVL(record_type, '')) LIKE :q
        FETCH FIRST :lim ROWS ONLY"""):
        results.append(r)

    # 4. datapoint registry — normalized data points (cross-module roll-up)
    for r in run("""
        SELECT 'datapoint' AS kind, dp_name_normalized AS name,
               dp_display_name, occurrence_count, module_count, is_pii
        FROM dp_registry
        WHERE dp_name_normalized LIKE :q OR LOWER(dp_display_name) LIKE :q
        FETCH FIRST :lim ROWS ONLY"""):
        results.append(r)

    return {"results": results, "query": q,
            "counts": {k: sum(1 for x in results if x.get("kind") == k)
                       for k in ("dataset", "field", "feed", "datapoint")}}


# ---- mount module routers ----------------------------------------------
for _mod in ("routers_projects", "routers_interface360", "routers_data360",
             "routers_data360_pipelines", "routers_api360", "routers_pii"):
    try:
        _m = __import__(f"app.{_mod}", fromlist=["router"])
        app.include_router(_m.router)
        log.info("mounted %s", _mod)
    except Exception as e:
        log.warning("router %s not mounted: %s", _mod, e)
