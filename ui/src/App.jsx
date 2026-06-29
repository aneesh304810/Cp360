import React, { useState, useEffect } from "react";
import AppShell from "./AppShell.jsx";
import { tLight } from "./bbhTheme.js";
import { probeApi, isLive } from "./api.js";
import LandingPage from "./LandingPage.jsx";
import SystemDesign from "./SystemDesign.jsx";
import Interface360 from "./Interface360.jsx";
import Api360 from "./Api360.jsx";
import Data360 from "./Data360.jsx";
import Datapoint360 from "./Datapoint360.jsx";
import PiiExplorer from "./PiiExplorer.jsx";

function currentRoute() {
  const h = (window.location.hash || "#home").replace(/^#/, "");
  return h.split("?")[0] || "home";
}

export default function App() {
  const t = tLight;
  const [route, setRoute] = useState(currentRoute());
  const [live, setLive] = useState(false);

  useEffect(() => {
    probeApi().then(() => setLive(isLive()));
    const onHash = () => setRoute(currentRoute());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const nav = (r) => {
    // preserve any project param already in the hash query
    const q = (window.location.hash.split("?")[1] || "");
    window.location.hash = q ? `${r}?${q}` : r;
    setRoute(r);
  };

  const screens = {
    home: <LandingPage t={t} onNav={nav} />,
    system: <SystemDesign t={t} onNav={nav} />,
    interface: <Interface360 t={t} />,
    api: <Api360 t={t} />,
    data: <Data360 t={t} />,
    datapoint: <Datapoint360 t={t} />,
    pii: <PiiExplorer t={t} />,
  };

  return (
    <AppShell t={t} route={route} onNav={nav} live={live}>
      {screens[route] || screens.home}
    </AppShell>
  );
}
