import {
  Bot,
  CheckCircle2,
  Clock,
  Download,
  FolderPlus,
  KeyRound,
  Link2,
  Monitor,
  Plus,
  RefreshCw,
  ShieldOff,
  Terminal,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  getAllHubSources,
  type HubProject,
} from "../api/hub-api";
import {
  type Agent,
  agentLabel,
  createInvitation,
  getAgentCapabilities,
  getAgents,
  type Invitation,
  InvitationError,
  type InvitationProgress,
  type InvitationStatus,
  invitationInstructions,
  invitationKey,
  invitationMessage,
  readInvitation,
  readInvitationProgress,
} from "../api/hub-invitation";
import {
  agentAdapter,
  type AutomaticDevice,
  checkPairing,
  createDevice,
  createSource,
  type DeviceInventory,
  downloadPairing,
  enableDeviceAutomaticMemory,
  getAutomaticDevices,
  getDeviceInventory,
  getSources,
  grantProject,
  hasPermissions,
  type IssuedDevice,
  type PairDevice,
  type PairingFile,
  type PairProgress,
  type PairSource,
  pairingMessage,
  pairingOrigin,
  progressKey,
  readProgress,
  revokeDevice,
  revokeSource,
  rotateDevice,
  saveProgress,
  validLabel,
} from "../api/hub-pairing";
import {
  getOfflineGovernanceStatus,
  type OfflineGovernanceStatus,
} from "../api/hub-governance";
import {
  agentCheckAccess,
  agentCheckKey,
  type AgentCheckEvidence,
  type AgentCheckResult,
  type AgentCheckTarget,
  readAgentCheck,
  saveAgentCheck,
} from "../api/agent-diagnostics";
import { AgentDiagnosticStatus } from "../components/AgentDiagnosticStatus";
import { AutomaticMemoryPanel } from "../components/AutomaticMemoryPanel";
import { ComputerAssignmentModal } from "../components/ComputerAssignmentModal";
import { FirstConversationCheck } from "../components/FirstConversationCheck";
import {
  Badge,
  Button,
  CopyBlock,
  EmptyState,
  formatFullTimestamp,
  Modal,
  Select,
} from "../components/ui";
import { t as translateGlobal } from "../i18n";
import { useI18n } from "../i18n/I18nContext";

function formatUploadStatus(seconds: number | null | undefined): string {
  if (seconds === undefined) return translateGlobal("devices.uploadUnknown");
  if (seconds === null) return translateGlobal("devices.uploadNone");
  return translateGlobal("devices.uploadAt", {
    time: formatFullTimestamp(seconds),
  });
}

export function DevicesView({
  instance,
  project,
  onOpenCreateProject,
}: {
  instance: string;
  project: HubProject | null;
  onOpenCreateProject(): void;
}) {
  const { t } = useI18n();
  const scope = project?.scope_id ?? "";
  const isGlobal = scope === "global";
  const hasValidProject = Boolean(project && !isGlobal);

  const [inventory, setInventory] = useState<DeviceInventory>({ devices: [], computers: null });
  const { devices, computers } = inventory;
  const computersById = new Map(computers?.map((item) => [item.computer_id, item]));
  const [sources, setSources] = useState<PairSource[]>([]);
  const uploadKey = `${instance}:${scope}`;
  const [uploads, setUploads] = useState<{
    key: string;
    times: Record<string, number | null>;
    conversations: Set<string>;
  } | null>(null);
  const currentUploads = uploads?.key === uploadKey ? uploads : null;
  const [evidence, setEvidence] = useState<Record<string, AgentCheckEvidence>>({});
  const [checkTarget, setCheckTarget] = useState<(AgentCheckTarget & { scopeKey: string; attempt: number }) | null>(null);
  const currentCheck = checkTarget?.scopeKey === uploadKey ? checkTarget : null;
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [connectModalOpen, setConnectModalOpen] = useState(false);
  const [deviceConnectOpen, setDeviceConnectOpen] = useState(false);
  const [automaticDevices, setAutomaticDevices] = useState<AutomaticDevice[] | null>(null);
  const [offlineStatus, setOfflineStatus] = useState<OfflineGovernanceStatus | null>(null);
  const [enableTarget, setEnableTarget] = useState<PairDevice | null>(null);
  const [enabling, setEnabling] = useState(false);
  const [computerTarget, setComputerTarget] = useState<PairDevice | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<
    | { kind: "device"; value: PairDevice }
    | { kind: "source"; value: PairSource }
    | null
  >(null);
  const [revoking, setRevoking] = useState(false);

  const listCtrl = useRef<AbortController | null>(null);

  const refreshLists = useCallback(async () => {
    listCtrl.current?.abort();
    const ctrl = new AbortController();
    listCtrl.current = ctrl;
    setLoading(true);
    setError("");
    try {
      const [nextInventory, nextSrcs, automatic, offline] = await Promise.all([
        getDeviceInventory(ctrl.signal),
        getSources(ctrl.signal),
        getAutomaticDevices(ctrl.signal).catch(() => null),
        getOfflineGovernanceStatus(ctrl.signal).catch(() => null),
      ]);
      if (ctrl.signal.aborted) return;
      setInventory(nextInventory);
      setSources(nextSrcs);
      setAutomaticDevices(automatic);
      setOfflineStatus(offline);

      if (scope && !isGlobal) {
        void getAllHubSources(instance, scope, ctrl.signal).then(
          (rows) => {
            if (ctrl.signal.aborted) return;
            const times: Record<string, number | null> = {};
            const conversations = new Set<string>();
            for (const row of rows) {
              if (row.conversation_received) conversations.add(row.source_id);
              const stamp = row.last_accepted_at ?? null;
              if (stamp === null) {
                if (times[row.device_id] === undefined)
                  times[row.device_id] = null;
                continue;
              }
              const prev = times[row.device_id];
              if (prev === undefined || prev === null || stamp > prev) {
                times[row.device_id] = stamp;
              }
            }
            setUploads({ key: uploadKey, times, conversations });
          },
          () => {
            if (!ctrl.signal.aborted) setUploads(null);
          },
        );
      }
    } catch (reason) {
      if (!ctrl.signal.aborted) setError(pairingMessage(reason));
    } finally {
      if (!ctrl.signal.aborted) setLoading(false);
    }
  }, [instance, scope, isGlobal, uploadKey]);

  useEffect(() => {
    void refreshLists();
    return () => listCtrl.current?.abort();
  }, [refreshLists]);

  const pollAutomatic = Boolean(automaticDevices?.length);
  useEffect(() => {
    if (!pollAutomatic) return;
    const ctrl = new AbortController();
    const timer = setInterval(() => {
      void getAutomaticDevices(ctrl.signal).then(
        (value) => { if (!ctrl.signal.aborted) setAutomaticDevices(value); },
        () => undefined,
      );
    }, 15_000);
    return () => {
      ctrl.abort();
      clearInterval(timer);
    };
  }, [pollAutomatic]);

  // Open wizard automatically if an uncompleted invitation exists in sessionStorage
  useEffect(() => {
    if (!hasValidProject || !project) return;
    try {
      if (readInvitationProgress(invitationKey(instance, project.scope_id))) {
        setConnectModalOpen(true);
      }
    } catch {
      // Handled inside ConnectAgentModal when opened
    }
  }, [hasValidProject, instance, project]);

  async function confirmRevoke() {
    if (!revokeTarget || revoking) return;
    setRevoking(true);
    setError("");
    try {
      if (revokeTarget.kind === "device") {
        await revokeDevice(revokeTarget.value);
        setNotice(t("devices.noticeRevokedDevice", { name: revokeTarget.value.display_name }));
      } else {
        await revokeSource(revokeTarget.value);
        setNotice(t("devices.noticeRevokedSource", { name: revokeTarget.value.display_name }));
      }
      setRevokeTarget(null);
      await refreshLists();
    } catch (reason) {
      setError(pairingMessage(reason));
    } finally {
      setRevoking(false);
    }
  }

  async function confirmAutomatic() {
    if (!enableTarget || enabling) return;
    setEnabling(true);
    setError("");
    try {
      await enableDeviceAutomaticMemory(enableTarget);
      setEnableTarget(null);
      setNotice(t("devices.noticeAutoEnabled"));
      await refreshLists();
    } catch (reason) {
      setEnableTarget(null);
      setError(pairingMessage(reason));
    } finally {
      setEnabling(false);
    }
  }

  const activeDevices = devices.filter((d) => d.status === "active");
  const projectDevices = hasValidProject
    ? activeDevices.filter(
        (d) =>
          d.grants.some((g) => g.scope_id === scope) ||
          sources.some((s) => s.device_id === d.device_id && s.scope_id === scope),
      )
    : activeDevices;

  function openAgentCheck(target: AgentCheckTarget) {
    setCheckTarget((previous) => ({
      ...target,
      scopeKey: uploadKey,
      attempt: (previous?.attempt ?? 0) + 1,
    }));
  }

  function recordAgentCheck(source: PairSource, result: AgentCheckResult) {
    const device = projectDevices.find((item) => item.device_id === source.device_id);
    if (!device) return;
    const access = agentCheckAccess(source, device, scope);
    if ("upload" in result ? !access.upload : !access.receive) return;
    const key = agentCheckKey(instance, scope, device, source);
    const stored = readAgentCheck(key);
    saveAgentCheck(key, result);
    setEvidence((previous) => ({
      ...previous,
      [key]: { ...previous[key], ...stored, ...result },
    }));
  }

  const revokedDevices = devices.filter((d) => d.status === "revoked");
  return (
    <div className="cmh-page">
      <header className="cmh-page-header">
        <div>
          <div className="cmh-page-header__title-row">
            <h1>{t("devices.title")}</h1>
            {project ? (
              <Badge tone={isGlobal ? "amber" : "indigo"}>
                {isGlobal
                  ? t("devices.globalBadge")
                  : t("devices.projectBadge", { name: project.display_name })}
              </Badge>
            ) : null}
          </div>
          <p>{t("devices.subtitle")}</p>
        </div>
        <div className="cmh-page-header__actions">
          <Button variant="secondary" size="sm" onClick={onOpenCreateProject}>
            <FolderPlus size={14} /> {t("devices.newProject")}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={loading}
            onClick={() => void refreshLists()}
          >
            <RefreshCw size={14} className={loading ? "cmh-spin" : ""} />{" "}
            {t("devices.refresh")}
          </Button>
          {hasValidProject ? (
            <Button
              variant="secondary"
              onClick={() => setConnectModalOpen(true)}
            >
              {t("devices.connectNewAgent")}
            </Button>
          ) : null}
          <Button variant="primary" onClick={() => setDeviceConnectOpen(true)}>
            <Plus size={15} /> {t("devices.connectComputer")}
          </Button>
        </div>
      </header>

      {!hasValidProject ? (
        <section className="cmh-callout" aria-label={t("devices.bannerAria")}>
          <div className="cmh-callout__body">
            <strong>{t("devices.bannerTitle")}</strong>
            <p>{t("devices.bannerDesc")}</p>
          </div>
          <Button variant="primary" onClick={onOpenCreateProject}>
            <FolderPlus size={15} /> {t("devices.bannerBtn")}
          </Button>
        </section>
      ) : null}

      {notice ? (
        <p role="status" className="cmh-alert cmh-alert--emerald">
          {notice}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {error}
        </p>
      ) : null}

      {offlineStatus &&
      (offlineStatus.rules_pending_devices > 0 || offlineStatus.stale_devices > 0) ? (
        <section
          className="cmh-callout"
          role="status"
          aria-label={t("devices.offlineAlertTitle")}
        >
          <div className="cmh-callout__body">
            <strong>{t("devices.offlineAlertTitle")}</strong>
            <p>
              {t("devices.offlineAlertSummary", {
                pending: offlineStatus.rules_pending_devices,
                stale: offlineStatus.stale_devices,
                days: offlineStatus.stale_days,
                highRisk: offlineStatus.high_risk_devices,
              })}
            </p>
            <p className="cmh-muted">{t("devices.offlineAlertHint")}</p>
          </div>
        </section>
      ) : null}

      <AutomaticMemoryPanel
        key={instance}
        devices={automaticDevices ?? []}
        inventory={devices}
        project={hasValidProject ? project : null}
        onChanged={refreshLists}
      />

      {hasValidProject && (projectDevices.length > 0 || (!loading && !error)) ? (
        <FirstConversationCheck
          key={`${uploadKey}:${currentCheck?.attempt ?? 0}`}
          instance={instance}
          scope={scope}
          devices={projectDevices}
          sources={sources}
          initial={currentCheck ?? undefined}
          onResult={recordAgentCheck}
          onConnect={() => setConnectModalOpen(true)}
        />
      ) : null}

      {/* Primary Section: Connected Devices & Sources */}
      <section className="cmh-panel" aria-label={t("devices.panelAria")}>
        <div className="cmh-panel__header">
          <div>
            <h2>
              {hasValidProject
                ? t("devices.panelTitleProject", {
                    name: project?.display_name ?? "",
                    count: projectDevices.length,
                  })
                : t("devices.panelTitleAll", { count: activeDevices.length })}
            </h2>
            <p>
              {computers
                ? t("devices.panelDescGrouped")
                : t("devices.panelDescFlat")}
            </p>
          </div>
        </div>

        {loading && devices.length === 0 ? (
          <p className="cmh-muted">{t("devices.loadingList")}</p>
        ) : projectDevices.length === 0 ? (
          <EmptyState
            icon={<Monitor size={24} />}
            title={t("devices.emptyTitle")}
            description={
              hasValidProject
                ? t("devices.emptyDescProject")
                : t("devices.emptyDescAll")
            }
            actions={
              <Button variant="primary" onClick={() => setDeviceConnectOpen(true)}>
                <Link2 size={15} /> {t("devices.emptyBtn")}
              </Button>
            }
          />
        ) : (
          <div className="cmh-device-grid">
            {projectDevices.map((dev) => {
              const devSources = sources.filter(
                (s) =>
                  s.device_id === dev.device_id &&
                  (!hasValidProject || s.scope_id === scope),
              );
              const activeDevSources = devSources.filter(
                (s) => s.status === "active",
              );
              const authorized = hasValidProject
                ? hasPermissions(dev, scope)
                : true;
              const projectGrant = dev.grants.some((grant) => grant.scope_id === scope);
              const accessBadge = authorized
                ? ({
                    tone: "emerald",
                    text: hasValidProject
                      ? t("devices.badgeProjectAuthorized")
                      : t("devices.badgeGrantActive"),
                  } as const)
                : projectGrant
                  ? ({ tone: "amber", text: t("devices.badgePartial") } as const)
                  : ({ tone: "neutral", text: t("devices.badgeUnauthorized") } as const);
              const offlineDevice = offlineStatus?.devices.find(
                (item) => item.device_id === dev.device_id,
              );
              return (
                <article key={dev.device_id} className="cmh-device-card">
                  <header className="cmh-device-card__head">
                    <div className="cmh-device-card__title">
                      <span className="cmh-device-card__icon">
                        <Monitor size={18} />
                      </span>
                      <div>
                        <h3>{dev.display_name}</h3>
                        <span className="cmh-mono">
                          {hasValidProject
                            ? formatUploadStatus(currentUploads?.times[dev.device_id])
                            : t("devices.createdAt", {
                                time: formatFullTimestamp(dev.created_at),
                              })}
                        </span>
                        {computers ? (
                          <span className="cmh-device-card__computer">
                            {t("devices.computerLabel", {
                              name:
                                computersById.get(dev.computer_id ?? "")?.display_name ??
                                t("devices.unassigned"),
                            })}
                          </span>
                        ) : null}
                      </div>
                    </div>
                    <div className="cmh-inline-actions">
                      <Badge tone={accessBadge.tone} dot>
                        {accessBadge.text}
                      </Badge>
                      {offlineDevice?.status === "long_offline_rules_pending" ? (
                        <Badge tone="danger">
                          {t("devices.offlineBadgeHighRisk", {
                            days: offlineDevice.offline_days,
                          })}
                        </Badge>
                      ) : offlineDevice?.status === "rules_pending" ? (
                        <Badge tone="amber">
                          {t("devices.offlineBadgePending")}
                        </Badge>
                      ) : offlineDevice?.status === "long_offline" ? (
                        <Badge tone="amber">
                          {t("devices.offlineBadgeStale", {
                            days: offlineDevice.offline_days,
                          })}
                        </Badge>
                      ) : null}
                      {computers ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          aria-label={t("devices.setComputerAria", {
                            name: dev.display_name,
                          })}
                          onClick={() => setComputerTarget(dev)}
                        >
                          {t("devices.setComputerBtn")}
                        </Button>
                      ) : null}
                      {automaticDevices && !automaticDevices.some((item) => item.device_id === dev.device_id) ? (
                        <Button variant="ghost" size="sm" onClick={() => setEnableTarget(dev)}>
                          {t("devices.enableAutoBtn")}
                        </Button>
                      ) : null}
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() =>
                          setRevokeTarget({ kind: "device", value: dev })
                        }
                      >
                        <ShieldOff size={14} />{" "}
                        {computers ? t("devices.revokeGrant") : t("devices.revokeDevice")}
                      </Button>
                    </div>
                  </header>

                  <div className="cmh-device-card__sources">
                    {activeDevSources.length > 0 ? (
                      <ul className="cmh-source-rows">
                        {activeDevSources.map((src) => {
                          const key = agentCheckKey(instance, scope, dev, src);
                          const check = hasValidProject ? evidence[key] ?? readAgentCheck(key) : {};
                          return (
                            <li key={src.source_id} className="cmh-source-row">
                              <div className="cmh-source-row__details">
                                <div className="cmh-source-row__main">
                                  <Bot size={15} />
                                  <strong>{src.display_name}</strong>
                                  {!hasValidProject ? <code className="cmh-mono">{src.adapter_id}</code> : null}
                                  {currentUploads?.conversations.has(src.source_id) && check.upload !== "verified" ? (
                                    <Badge tone="emerald">{t("devices.convReceived")}</Badge>
                                  ) : null}
                                </div>
                                {hasValidProject ? (
                                  <AgentDiagnosticStatus
                                    sourceId={src.source_id}
                                    access={agentCheckAccess(src, dev, scope)}
                                    evidence={check}
                                    onCheck={openAgentCheck}
                                  />
                                ) : null}
                              </div>
                              <Button
                                variant="ghost"
                                size="sm"
                                onClick={() => setRevokeTarget({ kind: "source", value: src })}
                              >
                                {t("devices.disconnectSource")}
                              </Button>
                            </li>
                          );
                        })}
                      </ul>
                    ) : (
                      <p className="cmh-muted">{t("devices.noSources")}</p>
                    )}
                  </div>

                  <footer className="cmh-device-card__foot cmh-mono">
                    <span>{t("devices.grantUuid", { id: dev.device_id })}</span>
                    <span>r{dev.revision}</span>
                  </footer>
                </article>
              );
            })}
          </div>
        )}

        {revokedDevices.length > 0 ? (
          <details className="cmh-CleanDetails cmh-mt-4">
            <summary>{t("devices.revokedSummary", { count: revokedDevices.length })}</summary>
            <ul className="cmh-revoked-list">
              {revokedDevices.map((d) => (
                <li key={d.device_id}>
                  <span>{d.display_name}</span>
                  <code className="cmh-mono">{d.device_id}</code>
                  <Badge tone="neutral">{t("devices.revokedBadge")}</Badge>
                </li>
              ))}
            </ul>
          </details>
        ) : null}
      </section>

      {/* Collapsible Advanced Manual JSON Pairing */}
      {hasValidProject && project ? (
        <details className="cmh-advanced-box">
          <summary>
            <KeyRound size={15} />
            <span>{t("devices.advSummary")}</span>
          </summary>
          <div className="cmh-advanced-box__body">
            <AdvancedManualPairing
              instance={instance}
              project={project}
              devices={devices}
              sources={sources}
              onChanged={refreshLists}
            />
          </div>
        </details>
      ) : null}

      {/* One-Link Agent Connect Wizard Modal */}
      <ConnectAgentModal
        open={deviceConnectOpen}
        instance={instance}
        project={null}
        onClose={() => setDeviceConnectOpen(false)}
        onPaired={refreshLists}
      />
      {hasValidProject && project ? (
        <ConnectAgentModal
          open={connectModalOpen}
          instance={instance}
          project={project}
          onClose={() => setConnectModalOpen(false)}
          onPaired={refreshLists}
        />
      ) : null}

      {computerTarget && computers ? (
        <ComputerAssignmentModal
          key={computerTarget.device_id}
          device={computerTarget}
          computers={computers}
          onClose={() => setComputerTarget(null)}
          onSaved={() => {
            setComputerTarget(null);
            setNotice(t("devices.computerUpdated"));
            void refreshLists();
          }}
        />
      ) : null}

      <Modal
        open={Boolean(enableTarget)}
        title={t("devices.enableModalTitle")}
        busy={enabling}
        onClose={() => setEnableTarget(null)}
        footer={<Button variant="primary" loading={enabling} onClick={() => void confirmAutomatic()}>
          {t("devices.enableModalBtn")}
        </Button>}
      >
        <p className="cmh-prose-sm">{t("devices.enableModalBody")}</p>
        <code>cloud-memory-setup automation --device --agent codex --config-file /path/to/agent.json</code>
      </Modal>

      {/* Revoke Confirmation Modal */}
      <Modal
        open={Boolean(revokeTarget)}
        title={
          revokeTarget?.kind === "device"
            ? computers
              ? t("devices.revokeModalGrantTitle")
              : t("devices.revokeModalDeviceTitle")
            : t("devices.revokeModalSourceTitle")
        }
        subtitle={t("devices.revokeModalSub")}
        busy={revoking}
        onClose={() => setRevokeTarget(null)}
        footer={
          <div className="cmh-inline-actions">
            <Button
              variant="ghost"
              disabled={revoking}
              onClick={() => setRevokeTarget(null)}
            >
              {t("devices.cancel")}
            </Button>
            <Button
              variant="danger"
              loading={revoking}
              onClick={() => void confirmRevoke()}
            >
              {revokeTarget?.kind === "device"
                ? computers
                  ? t("devices.revokeModalGrantConfirm")
                  : t("devices.revokeModalDeviceConfirm")
                : t("devices.revokeModalSourceConfirm")}
            </Button>
          </div>
        }
      >
        {revokeTarget ? (
          <p className="cmh-prose-sm">
            {revokeTarget.kind === "device"
              ? t("devices.revokeModalDeviceBody", {
                  name: revokeTarget.value.display_name,
                })
              : t("devices.revokeModalSourceBody", {
                  name: revokeTarget.value.display_name,
                  adapter: revokeTarget.value.adapter_id,
                })}
          </p>
        ) : null}
      </Modal>
    </div>
  );
}

function ConnectAgentModal({
  open,
  instance,
  project,
  onClose,
  onPaired,
}: {
  open: boolean;
  instance: string;
  project: HubProject | null;
  onClose(): void;
  onPaired(): void;
}) {
  const { locale, t } = useI18n();
  const scope = project?.scope_id ?? null;
  const deviceMode = scope === null;
  const key = invitationKey(instance, scope ?? "device");
  const [name, setName] = useState("");
  const [agent, setAgent] = useState<Agent>(deviceMode ? "installed" : "claude");
  const [methodTab, setMethodTab] = useState<"prompt" | "unix" | "powershell">(
    "prompt",
  );
  const [progress, setProgress] = useState<InvitationProgress | null>(null);
  const [invitation, setInvitation] = useState<Invitation | null>(null);
  const [status, setStatus] = useState<InvitationStatus | null>(null);
  const [storageError, setStorageError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revokeConfirmed, setRevokeConfirmed] = useState(false);

  const writer = useRef<AbortController | null>(null);

  function save(next: InvitationProgress | null) {
    setProgress(next);
    try {
      if (next) sessionStorage.setItem(key, JSON.stringify(next));
      else sessionStorage.removeItem(key);
    } catch {
      setStorageError(true);
      throw new InvitationError("storage_unavailable");
    }
  }

  useEffect(() => {
    if (!open) return;
    try {
      setProgress(readInvitationProgress(key));
      setStorageError(false);
    } catch {
      setStorageError(true);
    }
    return () => writer.current?.abort();
  }, [open, key]);

  useEffect(() => {
    const id = progress?.pairing_id;
    if (!open || !id || busy) return;
    let ctrl: AbortController | null = null;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      ctrl?.abort();
      clearTimeout(timer);
      const current = new AbortController();
      ctrl = current;
      let keepPolling = true;
      try {
        const next = await readInvitation(
          id!,
          scope,
          current.signal,
        );
        if (current.signal.aborted) return;
        setStatus(next);
        setError("");
        keepPolling = next.state === "pending";
        if (next.state === "claimed") {
          if (!deviceMode) setInvitation(null);
          onPaired();
        } else if (!keepPolling) {
          setInvitation(null);
        }
      } catch (reason) {
        if (current.signal.aborted) return;
        setError(invitationMessage(reason));
        keepPolling = !(
          reason instanceof InvitationError &&
          [
            "administrator_required",
            "authentication_required",
            "pairing_not_found",
          ].includes(reason.code)
        );
        if (!keepPolling) setInvitation(null);
      }
      if (keepPolling && !current.signal.aborted) {
        timer = setTimeout(() => void poll(), 5000);
      }
    }
    void poll();
    return () => {
      ctrl?.abort();
      clearTimeout(timer);
    };
  }, [open, progress?.pairing_id, scope, busy, onPaired, deviceMode]);

  async function mutate(revoke: boolean) {
    if (busy || storageError) return;
    let label = "";
    if (!revoke) {
      try {
        label = validLabel(name);
      } catch (reason) {
        setError(pairingMessage(reason));
        return;
      }
    }
    const ctrl = new AbortController();
    writer.current = ctrl;
    setBusy(true);
    setError("");
    setRevokeConfirmed(false);
    try {
      if (revoke) {
        const pairingId = progress?.pairing_id;
        if (!pairingId) throw new InvitationError("invalid_response");
        const next = await readInvitation(
          pairingId,
          scope,
          ctrl.signal,
          true,
        );
        if (!ctrl.signal.aborted) {
          setStatus(next);
          setInvitation(null);
        }
      } else {
        save({ version: 1, pairing_id: null });
        const created = await createInvitation(
          scope,
          label,
          ctrl.signal,
          (id) => save({ version: 1, pairing_id: id }),
        );
        if (!ctrl.signal.aborted) {
          setInvitation(created);
          setStatus(null);
        }
      }
    } catch (reason) {
      if (!ctrl.signal.aborted) {
        if (!revoke && reason instanceof InvitationError && reason.rejected) {
          try {
            save(null);
          } catch {
            /* preserve storage error */
          }
        }
        setError(invitationMessage(reason));
      }
    } finally {
      setBusy(false);
    }
  }

  function resetWizard() {
    try {
      save(null);
      setInvitation(null);
      setStatus(null);
      setName("");
      setError("");
      setRevokeConfirmed(false);
    } catch (reason) {
      setError(invitationMessage(reason));
    }
  }

  const localizedAgents = getAgents(locale);
  const localizedCapabilities = getAgentCapabilities(locale);
  const instructions =
    invitation && invitationInstructions(invitation, agent, deviceMode, locale);
  const capability = localizedCapabilities[agent];
  const deviceLabel =
    agent === "installed" ? t("devices.autoDetected") : t("devices.autoUserLevel");
  const automatic = deviceMode && capability.devicePlatforms
    ? `${deviceLabel} · ${capability.devicePlatforms}`
    : !deviceMode && capability.projectHooks
      ? t("devices.autoProjectHooks")
      : t("devices.autoMcpOnly");
  const hint = deviceMode
    ? agent === "installed"
      ? t("devices.hintDeviceAuto")
      : capability.devicePlatforms
        ? t("devices.hintDeviceSingle")
        : t("devices.hintDeviceMcp")
    : capability.hint;
  const terminal = status && status.state !== "pending";
  const showInstructions = instructions && (!terminal || (deviceMode && status?.state === "claimed"));
  const expiry = status?.expires_at ?? invitation?.expires_at;

  return (
    <Modal
      open={open}
      width="lg"
      busy={busy}
      title={
        project
          ? t("devices.modalTitleProject", { name: project.display_name })
          : t("devices.modalTitleDevice")
      }
      subtitle={deviceMode ? t("devices.modalSubDevice") : t("devices.modalSubProject")}
      onClose={onClose}
    >
      <div className="cmh-stack">
        {/* Agent Picker */}
        <div className="cmh-field">
          <span className="cmh-field__label">{t("devices.step1")}</span>
          <div className="cmh-agent-pills" role="radiogroup" aria-label={t("devices.agentRadioAria")}>
            {(Object.keys(localizedAgents) as Agent[])
              .filter((id) => deviceMode || id !== "installed")
              .map((id) => (
              <button
                key={id}
                type="button"
                role="radio"
                aria-checked={agent === id}
                className={`cmh-agent-pill${agent === id ? " is-active" : ""}`}
                onClick={() => setAgent(id)}
              >
                {agentLabel(id, deviceMode, locale)}
              </button>
            ))}
          </div>
          <dl className="cmh-agent-capabilities" aria-label={t("devices.capAria")}>
            <div>
              <dt>{t("devices.capManual")}</dt>
              <dd>{t("devices.capManualVal")}</dd>
            </div>
            <div>
              <dt>{t("devices.capAutoCapture")}</dt>
              <dd>{automatic}</dd>
            </div>
            <div>
              <dt>{t("devices.capAutoRecall")}</dt>
              <dd>{automatic}</dd>
            </div>
            <div>
              <dt>{t("devices.capHistory")}</dt>
              <dd>{capability.history}</dd>
            </div>
          </dl>
          {hint ? <p className="cmh-muted">{hint}</p> : null}
        </div>

        {!progress ? (
          <form
            className="cmh-stack"
            onSubmit={(event) => {
              event.preventDefault();
              void mutate(false);
            }}
          >
            <div className="cmh-field">
              <label htmlFor="cmh-device-name">{t("devices.step2")}</label>
              <input
                id="cmh-device-name"
                className="cmh-input"
                placeholder={t("devices.deviceNamePlaceholder")}
                value={name}
                disabled={busy}
                onChange={(event) => setName(event.target.value)}
              />
            </div>

            {error ? (
              <p role="alert" className="cmh-alert cmh-alert--danger">
                {error}
              </p>
            ) : null}

            <div className="cmh-modal__inline-footer">
              <Button variant="ghost" onClick={onClose} disabled={busy}>
                {t("devices.cancel")}
              </Button>
              <Button
                type="submit"
                variant="primary"
                loading={busy}
                disabled={!name.trim() || storageError}
              >
                <Link2 size={15} /> {t("devices.generateLink")}
              </Button>
            </div>
          </form>
        ) : (
          <div className="cmh-stack">
            <div
              role="status"
              className={`cmh-alert ${
                status?.state === "claimed"
                  ? "cmh-alert--emerald"
                  : terminal
                    ? "cmh-alert--amber"
                    : "cmh-alert--indigo"
              }`}
            >
              {status?.state === "claimed" ? (
                <CheckCircle2 size={17} />
              ) : (
                <Clock size={17} />
              )}
              <div>
                <strong>
                  {status?.state === "claimed"
                    ? t("devices.stateClaimed")
                    : status?.state === "expired"
                      ? t("devices.stateExpired")
                      : status?.state === "cancelled"
                        ? t("devices.stateCancelled")
                        : progress.pairing_id
                          ? t("devices.stateWaiting")
                          : t("devices.stateUnknown")}
                </strong>
                {expiry && !terminal ? (
                  <p>
                    {t("devices.expiryNote", {
                      time: new Date(expiry).toLocaleString(locale === "en" ? "en-US" : "zh-CN"),
                    })}
                  </p>
                ) : null}
                {status?.state === "claimed" ? (
                  <p>{t("devices.claimedNote")}</p>
                ) : null}
              </div>
            </div>

            {showInstructions ? (
              <div className="cmh-stack">
                <div className="cmh-tabs" role="tablist" aria-label={t("devices.methodAria")}>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={methodTab === "prompt"}
                    className={methodTab === "prompt" ? "is-active" : ""}
                    onClick={() => setMethodTab("prompt")}
                  >
                    {t("devices.methodPrompt")}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={methodTab === "unix"}
                    className={methodTab === "unix" ? "is-active" : ""}
                    onClick={() => setMethodTab("unix")}
                  >
                    <Terminal size={13} /> {t("devices.methodUnix")}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={methodTab === "powershell"}
                    className={methodTab === "powershell" ? "is-active" : ""}
                    onClick={() => setMethodTab("powershell")}
                  >
                    {t("devices.methodPs")}
                  </button>
                </div>

                {methodTab === "prompt" ? (
                  <CopyBlock
                    label={t("devices.copyPromptLabel", {
                      agent: agentLabel(agent, deviceMode, locale),
                    })}
                    code={instructions.prompt}
                    copyLabel={t("devices.copyPromptBtn")}
                  />
                ) : methodTab === "unix" ? (
                  <CopyBlock
                    label={t("devices.copyUnixLabel")}
                    code={instructions.unix}
                    copyLabel={t("devices.copyUnixBtn")}
                  />
                ) : (
                  <CopyBlock
                    label={t("devices.copyPsLabel")}
                    code={instructions.powershell}
                    copyLabel={t("devices.copyPsBtn")}
                  />
                )}

                <details className="cmh-CleanDetails">
                  <summary>{t("devices.proxySummary")}</summary>
                  <p className="cmh-prose-sm">
                    {t("devices.proxyBodyBefore")}{" "}
                    <code className="cmh-mono">{invitation.origin}</code>{" "}
                    {t("devices.proxyBodyMid")}{" "}
                    <code className="cmh-mono">DIRECT</code>{" "}
                    {t("devices.proxyBodyAfter")}
                  </p>
                </details>
              </div>
            ) : null}

            {!instructions && !terminal && progress.pairing_id ? (
              <p className="cmh-muted">{t("devices.reloadedKeyHidden")}</p>
            ) : null}

            {error ? (
              <p role="alert" className="cmh-alert cmh-alert--danger">
                {error}
              </p>
            ) : null}

            {!terminal && progress.pairing_id ? (
              <div className="cmh-revoke-box">
                <label className="cmh-checkbox">
                  <input
                    type="checkbox"
                    checked={revokeConfirmed}
                    disabled={busy}
                    onChange={(e) => setRevokeConfirmed(e.target.checked)}
                  />
                  <span>{t("devices.revokeLinkCheck")}</span>
                </label>
                <Button
                  variant="danger"
                  size="sm"
                  loading={busy}
                  disabled={!revokeConfirmed}
                  onClick={() => void mutate(true)}
                >
                  {t("devices.revokeLinkBtn")}
                </Button>
              </div>
            ) : null}

            <div className="cmh-modal__inline-footer">
              {terminal || !progress.pairing_id ? (
                <Button variant="secondary" onClick={resetWizard}>
                  {t("devices.pairAnother")}
                </Button>
              ) : null}
              <Button variant="primary" onClick={onClose}>
                {status?.state === "claimed" ? t("devices.done") : t("devices.keepBackground")}
              </Button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}

function AdvancedManualPairing({
  instance,
  project,
  devices,
  sources,
  onChanged,
}: {
  instance: string;
  project: HubProject;
  devices: PairDevice[];
  sources: PairSource[];
  onChanged(): Promise<void>;
}) {
  const { t } = useI18n();
  const scope = project.scope_id;
  const [name, setName] = useState("");
  const [chosenDevice, setChosenDevice] = useState("");
  const [rotateConfirmed, setRotateConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [progress, setProgress] = useState<PairProgress | null>(null);
  const [ready, setReady] = useState(false);
  const credentialRef = useRef<IssuedDevice | null>(null);
  const pairingRef = useRef<PairingFile | null>(null);

  useEffect(() => {
    try {
      setProgress(readProgress(instance, scope));
    } catch {
      setError(t("devices.advReadPhaseErr"));
    }
  }, [instance, scope, t]);

  async function buildJsonForNewDevice() {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      pairingOrigin();
      const issued = await createDevice(name);
      credentialRef.current = issued;
      const authorized = hasPermissions(issued.device, scope)
        ? issued.device
        : await grantProject(issued.device, scope);
      const authedIssued = { ...issued, device: authorized };
      credentialRef.current = authedIssued;
      const src = await createSource(authorized, scope);
      const file = await checkPairing(instance, scope, authedIssued, src);
      pairingRef.current = file;
      const next: PairProgress = {
        version: 1,
        instance,
        scope,
        phase: "ready",
        device_id: authorized.device_id,
        source_id: src.source_id,
        source_creation_unknown: false,
      };
      saveProgress(next);
      setProgress(next);
      setReady(true);
      setName("");
      setNotice(t("devices.advCreatedNotice"));
      await onChanged();
    } catch (reason) {
      setError(pairingMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  async function handleRotateExisting() {
    const target = devices.find(
      (d) => d.device_id === chosenDevice && d.status === "active",
    );
    if (!target || !rotateConfirmed || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      pairingOrigin();
      const rotated = await rotateDevice(target);
      const authorized = hasPermissions(rotated.device, scope)
        ? rotated.device
        : await grantProject(rotated.device, scope);
      const authedIssued = { ...rotated, device: authorized };
      const existingSrc =
        sources.find(
          (s) =>
            s.device_id === authorized.device_id &&
            s.scope_id === scope &&
            s.adapter_id === agentAdapter &&
            s.status === "active",
        ) ?? (await createSource(authorized, scope));
      const file = await checkPairing(
        instance,
        scope,
        authedIssued,
        existingSrc,
      );
      pairingRef.current = file;
      setReady(true);
      setRotateConfirmed(false);
      setNotice(t("devices.advRotatedNotice"));
      await onChanged();
    } catch (reason) {
      setError(pairingMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  const activeDevs = devices.filter((d) => d.status === "active");

  return (
    <div className="cmh-stack">
      <p className="cmh-prose-sm">
        {t("devices.advDesc", { cmd: "cloud-memory-setup import" })}
      </p>

      <div className="cmh-two-col">
        <form
          className="cmh-panel cmh-panel--inset cmh-stack"
          onSubmit={(e) => {
            e.preventDefault();
            void buildJsonForNewDevice();
          }}
        >
          <h4>{t("devices.advNewTitle")}</h4>
          <div className="cmh-field">
            <label htmlFor="cmh-adv-dev-name">{t("devices.advNewLabel")}</label>
            <input
              id="cmh-adv-dev-name"
              className="cmh-input"
              placeholder={t("devices.advNewPlaceholder")}
              value={name}
              disabled={busy}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <Button
            type="submit"
            variant="secondary"
            loading={busy}
            disabled={!name.trim()}
          >
            {t("devices.advNewSubmit")}
          </Button>
        </form>

        <div className="cmh-panel cmh-panel--inset cmh-stack">
          <h4>{t("devices.advRotateTitle")}</h4>
          <div className="cmh-field">
            <label htmlFor="cmh-rotate-select">{t("devices.advRotateLabel")}</label>
            <Select
              id="cmh-rotate-select"
              listboxLabel={t("devices.advRotateLabel")}
              placeholder={t("devices.advRotatePlaceholder")}
              emptyMessage={t("devices.advRotateEmpty")}
              value={chosenDevice}
              disabled={busy}
              options={activeDevs.map((d) => ({
                value: d.device_id,
                label: d.display_name,
              }))}
              onChange={setChosenDevice}
            />
          </div>
          <label className="cmh-checkbox">
            <input
              type="checkbox"
              checked={rotateConfirmed}
              disabled={busy || !chosenDevice}
              onChange={(e) => setRotateConfirmed(e.target.checked)}
            />
            <span>{t("devices.advRotateConfirm")}</span>
          </label>
          <Button
            variant="secondary"
            loading={busy}
            disabled={!chosenDevice || !rotateConfirmed}
            onClick={() => void handleRotateExisting()}
          >
            {t("devices.advRotateSubmit")}
          </Button>
        </div>
      </div>

      {progress ? (
        <div className="cmh-inline-actions">
          <span className="cmh-muted cmh-mono">
            {t("devices.advPhase", { phase: progress.phase })}
          </span>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              sessionStorage.removeItem(progressKey(instance, scope));
              setProgress(null);
              setReady(false);
              pairingRef.current = null;
            }}
          >
            {t("devices.advClearPhase")}
          </Button>
        </div>
      ) : null}

      {notice ? (
        <p role="status" className="cmh-alert cmh-alert--emerald">
          {notice}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {error}
        </p>
      ) : null}

      {ready && pairingRef.current ? (
        <div className="cmh-inline-actions">
          <Button
            variant="primary"
            onClick={() => {
              if (pairingRef.current) downloadPairing(pairingRef.current);
            }}
          >
            <Download size={15} /> {t("devices.advDownload")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
