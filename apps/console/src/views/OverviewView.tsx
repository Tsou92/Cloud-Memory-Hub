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
    run(getModelProfiles(signal), setModels, () => "无法读取模型状态");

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
  }, [instance, scope, showHandoff, showConflicts]);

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
        ? `进行中 ${distillationRunning.toLocaleString("zh-CN")} · 待提炼 ${distillationPending.toLocaleString("zh-CN")}`
        : `${distillationQueued.toLocaleString("zh-CN")} 条待提炼`
      : distillation?.state === "ready" && distillationFailed > 0
        ? `${distillationFailed.toLocaleString("zh-CN")} 条提炼失败`
        : !models.loading && !models.error && !activeModel
          ? "尚未启用整理模型"
          : "当前范围已提炼的长期记忆";
  const distillationBadge =
    distillation?.state !== "ready"
      ? null
      : distillationQueued > 0
        ? {
            tone: "blue" as const,
            text:
              distillationRunning > 0
                ? "提炼中"
                : `待提炼 ${distillationQueued.toLocaleString("zh-CN")}`,
          }
        : distillationFailed > 0
          ? { tone: "amber" as const, text: "有失败" }
          : { tone: "emerald" as const, text: "已同步" };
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
    if (backups.loading) return { text: "读取中…", tone: "neutral" as const };
    if (backups.error || !backups.data)
      return { text: "待核对", tone: "amber" as const };
    const map = {
      completed: { text: "最近已完成", tone: "emerald" as const },
      running: { text: "正在备份", tone: "blue" as const },
      not_run: { text: "尚未执行", tone: "neutral" as const },
      failed: { text: "最近失败", tone: "danger" as const },
      interrupted: { text: "已中断", tone: "amber" as const },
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
              {isGlobal ? "全局独立偏好" : "共享项目空间"}
            </Badge>
          </div>
          <p>
            {isGlobal
              ? "保存跨项目通用的个人偏好与习惯，不会自动混合单个项目的业务上下文。"
              : "查看当前项目的设备连接、共享会话动态、接纳趋势与系统健康度。"}
          </p>
        </div>
        <div className="cmh-page-header__actions">
          <Button variant="secondary" onClick={() => onNavigate("ask")}>
            <Sparkles size={15} />
            问记忆
          </Button>
          {!isGlobal ? (
            <Button variant="primary" onClick={() => onNavigate("devices")}>
              <Plus size={15} />
              连接新 Agent
            </Button>
          ) : null}
        </div>
      </header>

      {showSetupBanner ? (
        <section className="cmh-callout" aria-label="项目接入引导">
          <div className="cmh-callout__body">
            <strong>这个项目还没有连接任何设备。</strong>
            <p>
              前往「设备与接入」生成 10 分钟一次性配对链接，复制一句话发给电脑上的 Claude Code 或 Codex 即可开始共享记忆与接续会话。
            </p>
          </div>
          <Button variant="primary" onClick={() => onNavigate("devices")}>
            生成连接链接 <ArrowRight size={15} />
          </Button>
        </section>
      ) : null}

      {dashboard.error ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {dashboard.error}
        </p>
      ) : null}

      {pendingConflicts > 0 ? (
        <section className="cmh-callout cmh-callout--amber" aria-label="待确认项目决定冲突">
          <div className="cmh-callout__body">
            <strong>
              当前范围存在 {pendingConflicts} 项待确认的项目决定冲突。
            </strong>
            <p>
              请并排核对原文与来源后选择采纳、更正或忽略；未裁决的分歧不会静默变成已确认结论。
            </p>
          </div>
          <Button
            variant="primary"
            onClick={() => onNavigate("memories", undefined, "conflicts")}
          >
            审阅并裁决 <ArrowRight size={15} />
          </Button>
        </section>
      ) : null}

      {showHandoff && (handoff.data || handoff.error) ? (
        <LatestHandoffCard {...handoff} onOpen={(id) => setDrawer({ id })} />
      ) : null}

      {/* Metric Strip */}
      <section className="cmh-kpi-grid" aria-label="项目统计指标">
        <button
          type="button"
          className="cmh-kpi-card"
          onClick={() => onNavigate("devices")}
        >
          <div className="cmh-kpi-card__top">
            <span>{stats && !computerStats ? "授权连接" : "已授权设备"}</span>
            <Monitor size={17} />
          </div>
          <strong className="cmh-kpi-card__value">
            {authorizedCount?.toLocaleString("zh-CN") ?? "—"}
          </strong>
          <small>
            {unassignedCount > 0
              ? `${unassignedCount.toLocaleString("zh-CN")} 条授权待归类`
              : stats && !computerStats
                ? "当前项目有效的授权连接"
                : "当前项目已归类的电脑"}
          </small>
        </button>

        <button
          type="button"
          className="cmh-kpi-card"
          onClick={() => onNavigate("devices")}
        >
          <div className="cmh-kpi-card__top">
            <span>Agent 来源</span>
            <Bot size={17} />
          </div>
          <strong className="cmh-kpi-card__value">
            {stats ? stats.agent_connections.toLocaleString("zh-CN") : "—"}
          </strong>
          <small>当前项目的有效 Agent 来源</small>
        </button>

        <button
          type="button"
          className="cmh-kpi-card"
          onClick={() => onNavigate("history")}
        >
          <div className="cmh-kpi-card__top">
            <span>共享记录</span>
            <MessageSquareText size={17} />
          </div>
          <strong className="cmh-kpi-card__value">
            {stats ? stats.shared_records.toLocaleString("zh-CN") : "—"}
          </strong>
          <small>当前范围已接纳且可见的原文</small>
        </button>

        <button
          type="button"
          className="cmh-kpi-card"
          onClick={() => onNavigate("memories")}
        >
          <div className="cmh-kpi-card__top">
            <span>长期记忆</span>
            <Database size={17} />
          </div>
          <strong className="cmh-kpi-card__value">
            {memoriesStat?.state === "ready" && memoriesStat.visible_total !== null
              ? memoriesStat.visible_total.toLocaleString("zh-CN")
              : "—"}
          </strong>
          <small>{memorySubtext}</small>
        </button>
      </section>

      {/* Main Two-Column Workbench */}
      <div className="cmh-overview-grid">
        <div className="cmh-stack">
          {/* Recent Activity Feed */}
          <section className="cmh-panel" aria-label="近期共享动态">
            <div className="cmh-panel__header">
              <div>
                <h2>近期共享动态</h2>
                <p>按 Hub 接纳顺序展示最新记录，点击任意条目查看完整原文</p>
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onNavigate("history")}
              >
                全部原文 <ArrowRight size={14} />
              </Button>
            </div>

            {activity.loading ? (
              <p className="cmh-muted">正在读取近期活动…</p>
            ) : activity.error ? (
              <p role="alert" className="cmh-alert cmh-alert--danger">
                {activity.error}
              </p>
            ) : !activity.data?.items.length ? (
              <EmptyState
                title="暂无共享记录"
                description="已连接的 Agent 完成对话或调用记忆保存工具后，接纳的记录会实时显示在这里。"
                actions={
                  !isGlobal ? (
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => onNavigate("devices")}
                    >
                      检查设备连接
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
          <section className="cmh-panel" aria-label="七日共享记录趋势">
            <div className="cmh-panel__header">
              <div>
                <h2>近 7 日接纳趋势（UTC）</h2>
                <p>统计当前空间按日接纳的共享记录，历史补传按接纳日期计入。</p>
              </div>
            </div>
            {dashboard.loading ? (
              <p className="cmh-muted">正在加载趋势统计…</p>
            ) : !dashboard.data ? (
              <p className="cmh-muted">暂时无法读取趋势数据。</p>
            ) : dashboard.data.activity_state === "unavailable" ? (
              <div className="cmh-alert cmh-alert--amber">
                有 {dashboard.data.missing_timestamps} 条可见回执缺少队列时间记录，为保持统计诚实，暂不绘制折算趋势。
              </div>
            ) : (
              <>
                <ActivityBarChart days={dashboard.data.daily_activity} />
                {showCaptureCheck ? (
                  <div className="cmh-inline-actions cmh-capture-diagnostic">
                    <p>最近两日暂无接纳，请检查当前项目的 Agent 接入状态。</p>
                    <Button variant="ghost" size="sm" onClick={() => onNavigate("devices")}>
                      接入诊断 <ArrowRight size={14} aria-hidden="true" />
                    </Button>
                  </div>
                ) : null}
              </>
            )}
          </section>
        </div>

        <div className="cmh-stack">
          {/* Connected Devices Summary */}
            <section className="cmh-panel" aria-label="已连接设备概览">
            <div className="cmh-panel__header">
              <div>
                <h2>已授权设备</h2>
                <p>
                  {computerStats
                    ? "按电脑汇总当前项目的授权与来源。"
                    : "当前项目的有效授权与来源。"}
                </p>
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onNavigate("devices")}
              >
                管理 <ArrowRight size={14} />
              </Button>
            </div>

            {sources.loading ? (
              <p className="cmh-muted">正在核对设备授权…</p>
            ) : sources.error ? (
              <p role="alert" className="cmh-alert cmh-alert--danger">
                {sources.error}
              </p>
            ) : deviceCards.length === 0 ? (
              <EmptyState
                title={isGlobal ? "全局范围不直接绑定设备" : "尚未接入设备"}
                description={
                  isGlobal
                    ? "设备按具体项目配对授权；全局偏好由已获授权的客户端按需调用。"
                    : "为你的 Mac 或 PC 生成连接链接，安装轻量 MCP 与项目钩子。"
                }
                actions={
                  !isGlobal ? (
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={() => onNavigate("devices")}
                    >
                      <Plus size={14} /> 连接第一台设备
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
                              {dev.sourceCount} 个来源 ·{" "}
                              {dev.lastAccepted
                                ? `最近上传 ${formatTimestamp(dev.lastAccepted)}`
                                : dev.lastAccepted === null
                                  ? "尚无上传记录"
                                  : "上传时间待确认"}
                            </>
                          ) : "暂无有效来源"}
                        </span>
                      </div>
                      <Badge tone={dev.unassigned ? "neutral" : "emerald"} dot>
                        {dev.unassigned ? "待归类" : "已授权"}
                      </Badge>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          {/* Service & Model Health Snapshot */}
          <section className="cmh-panel" aria-label="运行配置状态">
            <div className="cmh-panel__header">
              <div>
                <h2>核心能力状态</h2>
                <p>模型提炼与定期备份的当前配置</p>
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
                  <strong>记忆整理模型</strong>
                  <span>
                    {models.loading
                      ? "正在读取配置…"
                      : activeModel
                        ? `${activeModel.name} (${activeModel.model})`
                        : "尚未启用模型（仅保留共享原文）"}
                  </span>
                </div>
                <Badge tone={activeModel ? "emerald" : "amber"}>
                  {activeModel ? "已启用" : "未配置"}
                </Badge>
              </button>

              <button
                type="button"
                className="cmh-health-row"
                onClick={() => onNavigate("memories")}
              >
                <Database size={16} />
                <div>
                  <strong>长期记忆库</strong>
                  <span>查看已提炼的事实、摘要与画像并支持纠正</span>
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
                  <strong>NAS 受控备份</strong>
                  <span>
                    {backups.data?.schedule.enabled
                      ? `定期备份已开启（保留 ${backups.data.schedule.keep ?? 7} 份）`
                      : "定期自动备份尚未开启"}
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
  const max = Math.max(1, ...days.map((d) => d.count));
  return (
    <div className="cmh-bar-chart" role="img" aria-label="近七日记录接纳柱状图">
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
