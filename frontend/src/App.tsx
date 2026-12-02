import { useCallback, useEffect, useState } from "react";
import { fetchHealth, fetchSources } from "./api/client";
import { AppShell } from "./components/shell/AppShell";
import type { NavRoute } from "./components/shell/Sidebar";
import { EventsSearchPage } from "./pages/EventsSearchPage";
import { LiveMonitorPage } from "./pages/LiveMonitorPage";
import { ModulesPage } from "./pages/ModulesPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SourcesPage } from "./pages/SourcesPage";
import type { HealthInfo, SourceItem } from "./types/api";

type AppRoute = NavRoute | "/modules";

const VALID_ROUTES = new Set<AppRoute>([
  "/",
  "/sources",
  "/events",
  "/settings",
  "/modules",
]);

function readRouteFromWindow(): AppRoute {
  const path = window.location.pathname as AppRoute;
  return VALID_ROUTES.has(path) ? path : "/";
}

function readSourceQueryFromWindow(): string | null {
  try {
    const val = new URLSearchParams(window.location.search).get("source");
    return val && val.trim() ? val.trim() : null;
  } catch {
    return null;
  }
}

export function App() {
  const [route, setRoute] = useState<AppRoute>(() => readRouteFromWindow());
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [selectedSourceId, setSelectedSourceId] = useState<string | null>(() =>
    readSourceQueryFromWindow(),
  );
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try {
      const saved = window.localStorage.getItem("godseye.sidebar.collapsed");
      return saved === null ? true : saved === "true";
    } catch {
      return true;
    }
  });
  const [sidebarWidth, setSidebarWidth] = useState(256);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const toggleSidebarCollapsed = useCallback(() => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem("godseye.sidebar.collapsed", String(next));
      } catch {
        // ignore storage restrictions
      }
      return next;
    });
  }, []);

  const navigate = useCallback((nextTarget: string) => {
    const url = new URL(nextTarget, window.location.origin);
    const nextPath = (VALID_ROUTES.has(url.pathname as AppRoute) ? url.pathname : "/") as AppRoute;
    const nextHref = `${nextPath}${url.search}`;
    const qSource = url.searchParams.get("source");
    if (qSource && qSource.trim()) {
      setSelectedSourceId(qSource.trim());
    }
    setRoute(nextPath);
    if (`${window.location.pathname}${window.location.search}` !== nextHref) {
      window.history.pushState({}, "", nextHref);
    }
  }, []);

  useEffect(() => {
    const onPopState = () => {
      setRoute(readRouteFromWindow());
      const qSource = readSourceQueryFromWindow();
      if (qSource) {
        setSelectedSourceId(qSource);
      }
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const refreshData = useCallback(async () => {
    try {
      const [h, srcList] = await Promise.all([fetchHealth(), fetchSources()]);
      setHealth(h);
      setSources(srcList);
      setSelectedSourceId((prev) => {
        if (prev && srcList.some((s) => s.id === prev)) return prev;
        return srcList[0]?.id ?? null;
      });
    } catch {
      // Keep UI responsive while backend boots or reconnects
    }
  }, []);

  useEffect(() => {
    void refreshData();
    const timer = window.setInterval(() => {
      void refreshData();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [refreshData]);

  return (
    <AppShell
      currentRoute={route === "/modules" ? "/sources" : route}
      onNavigate={navigate}
      sources={sources}
      selectedSourceId={selectedSourceId}
      onSelectSource={setSelectedSourceId}
      health={health}
      sidebarCollapsed={sidebarCollapsed}
      onToggleSidebarCollapsed={toggleSidebarCollapsed}
      sidebarWidth={sidebarWidth}
      onResizeSidebarWidth={setSidebarWidth}
      mobileMenuOpen={mobileMenuOpen}
      onSetMobileMenuOpen={setMobileMenuOpen}
    >
      {route === "/" && (
        <LiveMonitorPage
          sources={sources}
          selectedSourceId={selectedSourceId}
          onSelectSource={setSelectedSourceId}
          onSourcesUpdated={refreshData}
          onNavigate={navigate}
          health={health}
        />
      )}
      {route === "/sources" && (
        <SourcesPage
          sources={sources}
          onSourcesUpdated={refreshData}
          onSelectSource={setSelectedSourceId}
          onNavigate={navigate}
          health={health}
        />
      )}
      {route === "/events" && (
        <EventsSearchPage sources={sources} health={health} onNavigate={navigate} />
      )}
      {route === "/settings" && <SettingsPage onNavigate={navigate} />}
      {route === "/modules" && (
        <ModulesPage
          sources={sources}
          selectedSourceId={selectedSourceId}
          onSelectSource={setSelectedSourceId}
          onNavigate={navigate}
        />
      )}
    </AppShell>
  );
}

export default App;
