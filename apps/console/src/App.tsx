import { useCallback, useEffect, useState } from "react";
import { Shell } from "./components/Shell";
import { HubProvider, useHub } from "./context/HubContext";
import { I18nProvider } from "./i18n/I18nContext";
import {
  type ConsoleView,
  type MemoriesSection,
  parseRoute,
  pushRoute,
  type RouteState,
  type SettingsTab,
} from "./router";
import { AskView } from "./views/AskView";
import { DevicesView } from "./views/DevicesView";
import { HistoryView } from "./views/HistoryView";
import { MemoriesView } from "./views/MemoriesView";
import { OverviewView } from "./views/OverviewView";
import { SettingsView } from "./views/SettingsView";
import { useUpdateStatus } from "./views/settings/UpdatesSettingsTab";

export function App() {
  return (
    <I18nProvider>
      <HubProvider>
        <ConsoleRouter />
      </HubProvider>
    </I18nProvider>
  );
}

function ConsoleRouter() {
  const { bootstrap, project } = useHub();
  const [route, setRoute] = useState<RouteState>(() =>
    parseRoute(window.location.search),
  );
  const updates = useUpdateStatus(route.view === "settings" && route.tab === "updates");
  const newVersion = updates.status?.update_available ? updates.status.latest : null;

  useEffect(() => {
    const sync = () => setRoute(parseRoute(window.location.search));
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);

  const navigate = useCallback(
    (view: ConsoleView, tab?: SettingsTab, section?: MemoriesSection) => {
      setRoute(pushRoute({ view, tab, section }));
      const viewport = document.getElementById("main-content");
      if (viewport) viewport.scrollTo?.({ top: 0 });
    },
    [],
  );

  return (
    <Shell view={route.view} onNavigate={navigate} newVersion={newVersion}>
      {({ openCreateProject }) => {
        if (route.view === "devices") {
          return (
            <DevicesView
              key={`${bootstrap.instance_id}:${project?.scope_id ?? "none"}`}
              instance={bootstrap.instance_id}
              project={project}
              onOpenCreateProject={openCreateProject}
            />
          );
        }
        if (route.view === "settings") {
          return (
            <SettingsView
              tab={route.tab}
              updates={updates}
              onSelectTab={(nextTab) => navigate("settings", nextTab)}
            />
          );
        }
        if (!project) return null;
        const scopeKey = `${bootstrap.instance_id}:${project.scope_id}`;
        if (route.view === "memories") {
          return (
            <MemoriesView
              key={scopeKey}
              project={project}
              section={route.section ?? "memories"}
              onNavigate={navigate}
            />
          );
        }
        if (route.view === "history") {
          return <HistoryView key={scopeKey} project={project} />;
        }
        if (route.view === "ask") {
          return <AskView key={scopeKey} project={project} />;
        }
        return (
          <OverviewView
            key={scopeKey}
            project={project}
            onNavigate={navigate}
          />
        );
      }}
    </Shell>
  );
}
