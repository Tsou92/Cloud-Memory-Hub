import {
  ArrowRight,
  Bot,
  Cpu,
  Database,
  HardDrive,
  Laptop,
  MessageSquareText,
  Monitor,
  Plus,
  Smartphone,
  Sparkles,
} from "lucide-react";
import { useEffect, useState } from "react";
import { summarizeHistoryItem } from "../api/history-display";
import {
  getAllHubSources,
  getHubDashboard,
  getLatestHandoff,
  type HubDashboardData,
  type HubItem,
  type HubPage,
  type HubProject,
  type HubSource,
  type LatestHandoff,
  hubErrorMessage,
  readHub,
} from "../api/hub-api";
import {
  type BackupStatus,
  backupErrorMessage,
  getBackupStatus,
} from "../api/hub-backups";
import { listDecisionConflicts } from "../api/hub-conflicts";
import {
  type DeviceInventory,
  effectiveHubSources,
  getDeviceInventory,
  hasProjectAccess,
} from "../api/hub-pairing";
import { getModelProfiles, type ModelProfile } from "../api/model-profiles";
import { LatestHandoffCard } from "../components/LatestHandoffCard";
import { OriginalDrawer } from "../components/OriginalDrawer";
import {
  Badge,
  Button,
  EmptyState,
  formatTimestamp,
} from "../components/ui";
import { useHub } from "../context/HubContext";
import { useI18n } from "../i18n/I18nContext";
import type { ConsoleView, MemoriesSection, SettingsTab } from "../router";

type Resource<T> = { data: T | null; error: string; loading: boolean };
type ProjectConnections = { rows: HubSource[]; inventory: DeviceInventory };
type DeviceGroup = {
  name: string;
  sourceCount: number;
  lastAccepted: number | null | undefined;
  unassigned: boolean;
};
const initialResource = <T,>(): Resource<T> => ({
  data: null,
  error: "",
  loading: true,
});

function deviceIcon(name: string) {
  const lower = name.toLowerCase();
  if (lower.includes("book") || lower.includes("laptop")) return Laptop;
  if (lower.includes("phone") || lower.includes("ios")) return Smartphone;
  return Monitor;
}

export function OverviewView({
  project,
  onNavigate,
}: {
  project: HubProject;
  onNavigate(
    view: ConsoleView,
    tab?: SettingsTab,
    section?: MemoriesSection,
  ): void;
}) {
  const { bootstrap } = useHub();
  const { locale, t } = useI18n();
  const numLocale = locale === "en" ? "en-US" : "zh-CN";
  const instance = bootstrap.instance_id;
  const scope = project.scope_id;
  const isGlobal = scope === "global";
  const showHandoff = !isGlobal && bootstrap.features.includes("latest_project_handoff");
  const showConflicts = bootstrap.features.includes("decision_conflicts");

  const [dashboard, setDashboard] =
    useState<Resource<HubDashboardData>>(initialResource);
  const [handoff, setHandoff] = useState<Resource<LatestHandoff | null>>(initialResource);
  const [pendingConflicts, setPendingConflicts] = useState(0);
  const [sources, setSources] = useState<Resource<ProjectConnections>>(initialResource);
  const [activity, setActivity] = useState<Resource<HubPage>>(initialResource);
  const [backups, setBackups] = useState<Resource<BackupStatus>>(initialResource);
  const [models, setModels] = useState<Resource<ModelProfile[]>>(initialResource);
  const [drawer, setDrawer] = useState<{ id: string; item?: HubItem } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;

    function run<T>(
      promise: Promise<T>,
      setter: React.Dispatch<React.SetStateAction<Resource<T>>>,
      formatErr: (err: unknown) => string = hubErrorMessage,
    ) {
      setter({ data: null, error: "", loading: true });
      void promise.then(
        (data) => {
          if (!signal.aborted) setter({ data, error: "", loading: false });
        },
        (err) => {
          if (!signal.aborted)
            setter({ data: null, error: formatErr(err), loading: false });
        },
      );
    }

    const dashboardRequest = getHubDashboard(instance, scope, signal);
    run(dashboardRequest, setDashboard);
    if (showHandoff) {
      const handoffRequest = dashboardRequest.catch(() => undefined).then(() => {
        signal.throwIfAborted();
        return getLatestHandoff(instance, scope, signal);
      });
      run(handoffRequest, setHandoff);
    }
    run(
      Promise.all([
        getAllHubSources(instance, scope, signal),
        getDeviceInventory(signal),
      ]).then(([rows, inventory]) => ({
        rows: effectiveHubSources(rows, inventory.devices, scope),
        inventory,
      })),
      setSources,
    );
    run(
      readHub(instance, scope, "history-list", { limit: 6, offset: 0 }, signal),
      setActivity,
    );
    run(getBackupStatus(signal), setBackups, backupErrorMessage);
    run(getModelProfiles(signal), setModels, () => t("overview.modelLoadErr"));

    if (showConflicts) {
      setPendingConflicts(0);
      void listDecisionConflicts(instance, scope, signal)
        .then((res) => {
          if (!signal.aborted) setPendingConflicts(res.pending_count);
        })
        .catch(() => {
          /* Non-blocking overview hint. */
        });
    }

    return () => controller.abort();
  }, [instance, scope, showHandoff, showConflicts, t]);

  const stats = dashboard.data?.statistics;
  const latestDays = dashboard.data?.daily_activity.slice(-2) ?? [];
  const showCaptureCheck = !isGlobal && (stats?.agent_connections ?? 0) > 0
    && latestDays.length === 2 && latestDays.every((day) => day.count === 0);
  const computerStats = dashboard.data?.computers;
  const unassignedCount = computerStats?.unassigned_connections ?? 0;
  const authorizedCount = computerStats
    ? computerStats.authorized === 0 && unassignedCount > 0
      ? undefined
      : computerStats.authorized
    : stats?.device_connections;
  const activeModel = models.data?.find((m) => m.is_active) ?? null;
  const memoriesStat = dashboard.data?.memories;
  const distillation = dashboard.data?.distillation;
  const distillationPending = distillation?.pending ?? 0;
  const distillationRunning = distillation?.running ?? 0;
  const distillationFailed = distillation?.failed ?? 0;
  const distillationQueued = distillationPending + distillationRunning;
  const memorySubtext =
    distillation?.state === "ready" && distillationQueued > 0
      ? distillationRunning > 0
        ? t("overview.memDistilling", {
            running: distillationRunning.toLocaleString(numLocale),
            pending: distillationPending.toLocaleString(numLocale),
          })
        : t("overview.memPending", {
            count: distillationQueued.toLocaleString(numLocale),
          })
      : distillation?.state === "ready" && distillationFailed > 0
        ? t("overview.memFailed", {
            count: distillationFailed.toLocaleString(numLocale),
          })
        : !models.loading && !models.error && !activeModel
          ? t("overview.memNoModel")
          : t("overview.memDefault");
  const distillationBadge =
    distillation?.state !== "ready"
      ? null
      : distillationQueued > 0
        ? {
            tone: "blue" as const,
            text:
              distillationRunning > 0
                ? t("overview.distillRunning")
                : t("overview.distillPending", {
                    count: distillationQueued.toLocaleString(numLocale),
                  }),
          }
        : distillationFailed > 0
          ? { tone: "amber" as const, text: t("overview.distillFailed") }
          : { tone: "emerald" as const, text: t("overview.distillSynced") };
  const sourceRows = sources.data?.rows ?? [];
  const inventory = sources.data?.inventory;
  const computersById = new Map(inventory?.computers?.map((item) => [item.computer_id, item]));
  const computerIdsByDevice = new Map(
    inventory?.devices.map((item) => [item.device_id, item.computer_id]),
  );

  const groupedDevices = new Map<string, DeviceGroup>();
  function groupFor(deviceId: string, displayName: string): DeviceGroup {
    const computerId = computerIdsByDevice.get(deviceId);
    const computer = computerId ? computersById.get(computerId) : undefined;
    const key = computer ? `computer:${computer.computer_id}` : `authorization:${deviceId}`;
    const existing = groupedDevices.get(key);
    if (existing) return existing;
    const group = {
      name: computer?.display_name ?? displayName,
      sourceCount: 0,
      lastAccepted: undefined,
      unassigned: Boolean(inventory?.computers && !computer),
    };
    groupedDevices.set(key, group);
    return group;
  }
  for (const source of sourceRows) {
    const group = groupFor(source.device_id, source.device_display_name);
    group.sourceCount += 1;
    const accepted = source.last_accepted_at;
    if (
      accepted !== undefined &&
      (group.lastAccepted == null || (accepted !== null && accepted > group.lastAccepted))
    ) {
      group.lastAccepted = accepted;
    }
  }
  if (inventory?.computers) {
    for (const device of inventory.devices) {
      if (hasProjectAccess(device, scope)) groupFor(device.device_id, device.display_name);
    }
  }
  const deviceCards = [...groupedDevices.entries()].map(([id, info]) => ({
    id,
    ...info,
  }));

  const backupBadge = (() => {
    if (backups.loading) return { text: t("overview.backupLoading"), tone: "neutral" as const };
    if (backups.error || !backups.data)
      return { text: t("overview.backupCheck"), tone: "amber" as const };
    const map = {
      completed: { text: t("overview.backupCompleted"), tone: "emerald" as const },
      running: { text: t("overview.backupRunning"), tone: "blue" as const },
      not_run: { text: t("overview.backupNotRun"), tone: "neutral" as const },
      failed: { text: t("overview.backupFailed"), tone: "danger" as const },
      interrupted: { text: t("overview.backupInterrupted"), tone: "amber" as const },
    };
    return map[backups.data.execution.state];
  })();

  const showSetupBanner =
    !isGlobal &&
    !sources.loading &&
    !sources.error &&
    deviceCards.length === 0;

  return (
    <div className="cmh-page">
      <header className="cmh-page-header">
        <div>
          <div className="cmh-page-header__title-row">
            <h1>{project.display_name}</h1>
            <Badge tone={isGlobal ? "blue" : "indigo"}>
              {isGlobal ? t("overview.globalBadge") : t("overview.projectBadge")}
            </Badge>
          </div>
          <p>
            {isGlobal ? t("overview.globalDesc") : t("overview.projectDesc")}
          </p>
        </div>
        <div className="cmh-page-header__actions">
          <Button variant="secondary" onClick={() => onNavigate("ask")}>
            <Sparkles size={15} />
            {t("overview.askBtn")}
          </Button>
          {!isGlobal ? (
            <Button variant="primary" onClick={() => onNavigate("devices")}>
              <Plus size={15} />
              {t("overview.connectBtn")}
            </Button>
          ) : null}
        </div>
      </header>

      {showSetupBanner ? (
        <section className="cmh-callout" aria-label={t("overview.setupBannerAria")}>
          <div className="cmh-callout__body">
            <strong>{t("overview.setupBannerTitle")}</strong>
            <p>{t("overview.setupBannerDesc")}</p>
          </div>
          <Button variant="primary" onClick={() => onNavigate("devices")}>
            {t("overview.setupBannerBtn")} <ArrowRight size={15} />
          </Button>
        </section>
      ) : null}

      {dashboard.error ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {dashboard.error}
        </p>
      ) : null}

      {pendingConflicts > 0 ? (
        <section className="cmh-callout cmh-callout--amber" aria-label={t("overview.conflictBannerAria")}>
          <div className="cmh-callout__body">
            <strong>
              {t("overview.conflictBannerTitle", { count: pendingConflicts })}
            </strong>
            <p>{t("overview.conflictBannerDesc")}</p>
          </div>
          <Button
            variant="primary"
            onClick={() => onNavigate("memories", undefined, "conflicts")}
          >
            {t("overview.conflictBannerBtn")} <ArrowRight size={15} />
          </Button>
        </section>
      ) : null}

      {showHandoff && (handoff.data || handoff.error) ? (
        <LatestHandoffCard {...handoff} onOpen={(id) => setDrawer({ id })} />
      ) : null}

      {/* Metric Strip */}
      <section className="cmh-kpi-grid" aria-label={t("overview.kpiAria")}>
        <button
          type="button"
          className="cmh-kpi-card"
          onClick={() => onNavigate("devices")}
        >
          <div className="cmh-kpi-card__top">
            <span>
              {stats && !computerStats
                ? t("overview.kpiConnections")
                : t("overview.kpiDevices")}
            </span>
            <Monitor size={17} />
          </div>
          <strong className="cmh-kpi-card__value">
            {authorizedCount?.toLocaleString(numLocale) ?? "—"}
          </strong>
          <small>
            {unassignedCount > 0
              ? t("overview.kpiUnassigned", {
                  count: unassignedCount.toLocaleString(numLocale),
                })
              : stats && !computerStats
                ? t("overview.kpiActiveConnSub")
                : t("overview.kpiGroupedSub")}
          </small>
        </button>

        <button
          type="button"
          className="cmh-kpi-card"
          onClick={() => onNavigate("devices")}
        >
          <div className="cmh-kpi-card__top">
            <span>{t("overview.kpiSources")}</span>
            <Bot size={17} />
          </div>
          <strong className="cmh-kpi-card__value">
            {stats ? stats.agent_connections.toLocaleString(numLocale) : "—"}
          </strong>
          <small>{t("overview.kpiSourcesSub")}</small>
        </button>

        <button
          type="button"
          className="cmh-kpi-card"
          onClick={() => onNavigate("history")}
        >
          <div className="cmh-kpi-card__top">
            <span>{t("overview.kpiRecords")}</span>
            <MessageSquareText size={17} />
          </div>
          <strong className="cmh-kpi-card__value">
            {stats ? stats.shared_records.toLocaleString(numLocale) : "—"}
          </strong>
          <small>{t("overview.kpiRecordsSub")}</small>
        </button>

        <button
          type="button"
          className="cmh-kpi-card"
          onClick={() => onNavigate("memories")}
        >
          <div className="cmh-kpi-card__top">
            <span>{t("overview.kpiMemories")}</span>
            <Database size={17} />
          </div>
          <strong className="cmh-kpi-card__value">
            {memoriesStat?.state === "ready" && memoriesStat.visible_total !== null
              ? memoriesStat.visible_total.toLocaleString(numLocale)
              : "—"}
          </strong>
          <small>{memorySubtext}</small>
        </button>
      </section>

      {/* Main Two-Column Workbench */}
      <div className="cmh-overview-grid">
        <div className="cmh-stack">
          {/* Recent Activity Feed */}
          <section className="cmh-panel" aria-label={t("overview.activityTitle")}>
            <div className="cmh-panel__header">
              <div>
                <h2>{t("overview.activityTitle")}</h2>
                <p>{t("overview.activityDesc")}</p>
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onNavigate("history")}
              >
                {t("overview.allOriginals")} <ArrowRight size={14} />
              </Button>
            </div>

            {activity.loading ? (
              <p className="cmh-muted">{t("overview.activityLoading")}</p>
            ) : activity.error ? (
              <p role="alert" className="cmh-alert cmh-alert--danger">
                {activity.error}
              </p>
            ) : !activity.data?.items.length ? (
              <EmptyState
                title={t("overview.activityEmptyTitle")}
                description={t("overview.activityEmptyDesc")}
                actions={
                  !isGlobal ? (
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => onNavigate("devices")}
                    >
                      {t("overview.checkDevices")}
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              <ul className="cmh-activity-list">
                {activity.data.items.map((item) => {
                  const preview = summarizeHistoryItem({
                    raw_id: item.record_id,
                    content: item.content,
                    truncated: item.next_content_offset !== null,
                  });
                  return (
                    <li key={item.record_id}>
                      <button
                        type="button"
                        className="cmh-activity-row"
                        onClick={() => setDrawer({ id: item.record_id, item })}
                      >
                        <div className="cmh-activity-row__head">
                          <Badge tone={preview.badgeTone}>
                            {preview.kindLabel}
                          </Badge>
                          <span className="cmh-mono cmh-activity-row__meta">
                            {item.source ? `${item.source} · ` : ""}
                            {formatTimestamp(item.memory_at)}
                          </span>
                        </div>
                        <p className="cmh-activity-row__title">
                          {preview.headline}
                        </p>
                        <span className="cmh-activity-row__sub">
                          {preview.subline}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          {/* 7-Day UTC Activity Chart */}
          <section className="cmh-panel" aria-label={t("overview.trendPanelAria")}>
            <div className="cmh-panel__header">
              <div>
                <h2>{t("overview.trendTitle")}</h2>
                <p>{t("overview.trendDesc")}</p>
              </div>
            </div>
            {dashboard.loading ? (
              <p className="cmh-muted">{t("overview.trendLoading")}</p>
            ) : !dashboard.data ? (
              <p className="cmh-muted">{t("overview.trendError")}</p>
            ) : dashboard.data.activity_state === "unavailable" ? (
              <div className="cmh-alert cmh-alert--amber">
                {t("overview.trendMissing", {
                  count: dashboard.data.missing_timestamps,
                })}
              </div>
            ) : (
              <>
                <ActivityBarChart days={dashboard.data.daily_activity} />
                {showCaptureCheck ? (
                  <div className="cmh-inline-actions cmh-capture-diagnostic">
                    <p>{t("overview.trendZeroHint")}</p>
                    <Button variant="ghost" size="sm" onClick={() => onNavigate("devices")}>
                      {t("overview.trendDiag")} <ArrowRight size={14} aria-hidden="true" />
                    </Button>
                  </div>
                ) : null}
              </>
            )}
          </section>
        </div>

        <div className="cmh-stack">
          {/* Connected Devices Summary */}
            <section className="cmh-panel" aria-label={t("overview.devicesPanelAria")}>
            <div className="cmh-panel__header">
              <div>
                <h2>{t("overview.devicesTitle")}</h2>
                <p>
                  {computerStats
                    ? t("overview.devicesGroupedDesc")
                    : t("overview.devicesFlatDesc")}
                </p>
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onNavigate("devices")}
              >
                {t("overview.manage")} <ArrowRight size={14} />
              </Button>
            </div>

            {sources.loading ? (
              <p className="cmh-muted">{t("overview.devicesLoading")}</p>
            ) : sources.error ? (
              <p role="alert" className="cmh-alert cmh-alert--danger">
                {sources.error}
              </p>
            ) : deviceCards.length === 0 ? (
              <EmptyState
                title={
                  isGlobal
                    ? t("overview.devicesEmptyGlobal")
                    : t("overview.devicesEmpty")
                }
                description={
                  isGlobal
                    ? t("overview.devicesEmptyGlobalDesc")
                    : t("overview.devicesEmptyDesc")
                }
                actions={
                  !isGlobal ? (
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => onNavigate("devices")}
                    >
                      <Plus size={14} /> {t("overview.connectFirst")}
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              <ul className="cmh-compact-devices">
                {deviceCards.map((dev) => {
                  const DevIcon = deviceIcon(dev.name);
                  return (
                    <li key={dev.id} className="cmh-compact-device">
                      <span className="cmh-compact-device__icon">
                        <DevIcon size={17} />
                      </span>
                      <div className="cmh-compact-device__info">
                        <strong>{dev.name}</strong>
                        <span>
                          {dev.sourceCount > 0 ? (
                            <>
                              {t("overview.sourceCount", { count: dev.sourceCount })} ·{" "}
                              {dev.lastAccepted
                                ? t("overview.lastUpload", {
                                    time: formatTimestamp(dev.lastAccepted),
                                  })
                                : dev.lastAccepted === null
                                  ? t("overview.noUploads")
                                  : t("overview.uploadUnknown")}
                            </>
                          ) : (
                            t("overview.noActiveSources")
                          )}
                        </span>
                      </div>
                      <Badge tone={dev.unassigned ? "neutral" : "emerald"} dot>
                        {dev.unassigned
                          ? t("overview.unassigned")
                          : t("overview.authorized")}
                      </Badge>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          {/* Service & Model Health Snapshot */}
          <section className="cmh-panel" aria-label={t("overview.healthPanelAria")}>
            <div className="cmh-panel__header">
              <div>
                <h2>{t("overview.healthTitle")}</h2>
                <p>{t("overview.healthDesc")}</p>
              </div>
            </div>
            <div className="cmh-health-rows">
              <button
                type="button"
                className="cmh-health-row"
                onClick={() => onNavigate("settings", "model")}
              >
                <Cpu size={16} />
                <div>
                  <strong>{t("overview.healthModel")}</strong>
                  <span>
                    {models.loading
                      ? t("overview.healthModelLoading")
                      : activeModel
                        ? `${activeModel.name} (${activeModel.model})`
                        : t("overview.healthModelNone")}
                  </span>
                </div>
                <Badge tone={activeModel ? "emerald" : "amber"}>
                  {activeModel
                    ? t("overview.healthModelOn")
                    : t("overview.healthModelOff")}
                </Badge>
              </button>

              <button
                type="button"
                className="cmh-health-row"
                onClick={() => onNavigate("memories")}
              >
                <Database size={16} />
                <div>
                  <strong>{t("overview.healthMem")}</strong>
                  <span>{t("overview.healthMemDesc")}</span>
                </div>
                {distillationBadge ? (
                  <Badge tone={distillationBadge.tone}>{distillationBadge.text}</Badge>
                ) : null}
                <ArrowRight size={14} className="cmh-muted" />
              </button>

              <button
                type="button"
                className="cmh-health-row"
                onClick={() => onNavigate("settings", "backups")}
              >
                <HardDrive size={16} />
                <div>
                  <strong>{t("overview.healthBackup")}</strong>
                  <span>
                    {backups.data?.schedule.enabled
                      ? t("overview.healthBackupOn", {
                          keep: backups.data.schedule.keep ?? 7,
                        })
                      : t("overview.healthBackupOff")}
                  </span>
                </div>
                <Badge tone={backupBadge.tone}>{backupBadge.text}</Badge>
              </button>
            </div>
          </section>
        </div>
      </div>

      <OriginalDrawer
        instance={instance}
        scope={scope}
        recordId={drawer?.id ?? null}
        initialItem={drawer?.item}
        onClose={() => setDrawer(null)}
      />
    </div>
  );
}

function ActivityBarChart({
  days,
}: {
  days: { date: string; count: number }[];
}) {
  const { t } = useI18n();
  const max = Math.max(1, ...days.map((d) => d.count));
  return (
    <div className="cmh-bar-chart" role="img" aria-label={t("overview.chartAria")}>
      {days.map((day) => {
        const pct = Math.max(day.count > 0 ? 8 : 2, Math.round((day.count / max) * 100));
        return (
          <div key={day.date} className="cmh-bar-chart__col">
            <span className="cmh-bar-chart__count cmh-mono">{day.count}</span>
            <div className="cmh-bar-chart__track">
              <div
                className={`cmh-bar-chart__fill${day.count === 0 ? " is-zero" : ""}`}
                style={{ height: `${pct}%` }}
              />
            </div>
            <span className="cmh-bar-chart__label cmh-mono">
              {day.date.slice(5)}
            </span>
          </div>
        );
      })}
    </div>
  );
}
