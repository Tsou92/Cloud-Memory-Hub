import {
  ArrowUpRight,
  Check,
  HardDrive,
  Lock,
  Play,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  BackupControlError,
  type BackupSchedule,
  type BackupStatus,
  type BackupVersion,
  backupErrorMessage,
  backupMaintenanceErrorMessage,
  buildDrillCommand,
  buildExportCommand,
  buildRestoreCommand,
  getBackupStatus,
  getBackupVersions,
  requestBackup,
  saveBackupSchedule,
} from "../../api/hub-backups";
import {
  Badge,
  Button,
  CopyBlock,
  formatFullTimestamp,
  Switch,
} from "../../components/ui";
import { useI18n } from "../../i18n/I18nContext";

const STATE_META = {
  not_run: { labelKey: "backups.state.not_run", tone: "neutral" as const },
  running: { labelKey: "backups.state.running", tone: "blue" as const },
  completed: { labelKey: "backups.state.completed", tone: "emerald" as const },
  failed: { labelKey: "backups.state.failed", tone: "danger" as const },
  interrupted: { labelKey: "backups.state.interrupted", tone: "amber" as const },
};

const INTERVAL_PRESETS = [
  { labelKey: "backups.preset.360", minutes: "360" },
  { labelKey: "backups.preset.720", minutes: "720" },
  { labelKey: "backups.preset.1440", minutes: "1440" },
  { labelKey: "backups.preset.10080", minutes: "10080" },
];

function formFor(plan: BackupSchedule) {
  return {
    enabled: plan.enabled,
    interval: String(plan.interval_minutes ?? 1440),
    keep: String(plan.keep ?? 7),
  };
}

export function BackupsSettingsTab() {
  const { t } = useI18n();
  const [status, setStatus] = useState<BackupStatus | null>(null);
  const [versions, setVersions] = useState<BackupVersion[] | null>(null);
  const [selectedBackupId, setSelectedBackupId] = useState<string>("");
  const [encrypted, setEncrypted] = useState(true);
  const [statusError, setStatusError] = useState("");
  const [versionsError, setVersionsError] = useState("");
  const [statusLoading, setStatusLoading] = useState(false);
  const [versionsLoading, setVersionsLoading] = useState(false);

  const [form, setForm] = useState(() =>
    formFor({ schema_version: 1, enabled: false }),
  );
  const [dirty, setDirty] = useState(false);
  const [writing, setWriting] = useState<"schedule" | "request" | null>(null);
  const [unknown, setUnknown] = useState<"schedule" | "request" | null>(null);
  const [message, setMessage] = useState("");
  const [actionError, setActionError] = useState("");

  const dirtyRef = useRef(false);
  const writeBusy = useRef(false);
  const statusBusy = useRef(false);
  const versionsBusy = useRef(false);
  const completedSeen = useRef<string | null>(null);

  const refreshVersions = useCallback(async () => {
    if (versionsBusy.current) return;
    versionsBusy.current = true;
    setVersionsLoading(true);
    try {
      const rows = await getBackupVersions();
      setVersions(rows);
      setVersionsError("");
      if (rows.length > 0) {
        // Only the first selection is automatic. Retention must never silently
        // switch the restore target while an administrator rehearses it.
        setSelectedBackupId((prev) => prev || rows[0].backup_id);
      }
    } catch (error) {
      setVersionsError(backupErrorMessage(error));
    } finally {
      versionsBusy.current = false;
      setVersionsLoading(false);
    }
  }, []);

  const refreshStatus = useCallback(
    async (manual = false) => {
      if (statusBusy.current || writeBusy.current) return;
      statusBusy.current = true;
      setStatusLoading(true);
      try {
        const next = await getBackupStatus();
        setStatus(next);
        setStatusError("");
        if (!dirtyRef.current) setForm(formFor(next.schedule));
        if (manual) {
          setUnknown(null);
          setActionError("");
        }
        if (
          next.execution.state === "completed" &&
          next.execution.last_backup_id &&
          completedSeen.current !== next.execution.last_backup_id
        ) {
          completedSeen.current = next.execution.last_backup_id;
          void refreshVersions();
        }
      } catch (error) {
        setStatusError(backupErrorMessage(error));
      } finally {
        statusBusy.current = false;
        setStatusLoading(false);
      }
    },
    [refreshVersions],
  );

  useEffect(() => {
    void refreshStatus();
    void refreshVersions();
    const timer = window.setInterval(() => {
      void refreshStatus();
    }, 10000);
    return () => window.clearInterval(timer);
  }, [refreshStatus, refreshVersions]);

  function editForm(patch: Partial<typeof form>) {
    dirtyRef.current = true;
    setDirty(true);
    setForm((cur) => ({ ...cur, ...patch }));
  }

  const controlsDisabled =
    !status || Boolean(statusError) || writing !== null || unknown !== null;

  async function handleSaveSchedule(event: FormEvent) {
    event.preventDefault();
    const interval = Number(form.interval);
    const keep = Number(form.keep);
    if (
      !Number.isInteger(interval) ||
      interval < 1 ||
      interval > 525600 ||
      !Number.isInteger(keep) ||
      keep < 1 ||
      keep > 365
    ) {
      setActionError(t("backups.validationErr"));
      return;
    }
    if (controlsDisabled) return;
    writeBusy.current = true;
    setWriting("schedule");
    setMessage("");
    setActionError("");
    try {
      const saved = await saveBackupSchedule({
        enabled: form.enabled,
        interval_minutes: interval,
        keep,
      });
      dirtyRef.current = false;
      setDirty(false);
      setForm(formFor(saved));
      setStatus((cur) =>
        cur ? { ...cur, schedule: saved, next_due_at: null } : cur,
      );
      setMessage(t("backups.savedNotice"));
    } catch (error) {
      setActionError(backupErrorMessage(error));
      if (!(error instanceof BackupControlError) || error.outcomeUnknown) {
        setUnknown("schedule");
      }
    } finally {
      writeBusy.current = false;
      setWriting(null);
    }
  }

  async function handleRequestBackup() {
    if (controlsDisabled) return;
    writeBusy.current = true;
    setWriting("request");
    setMessage("");
    setActionError("");
    try {
      const queued = await requestBackup();
      setStatus((cur) =>
        cur ? { ...cur, pending_request: queued.request_id } : cur,
      );
      setMessage(t("backups.queuedNotice"));
    } catch (error) {
      setActionError(backupErrorMessage(error));
      if (!(error instanceof BackupControlError) || error.outcomeUnknown) {
        setUnknown("request");
      }
    } finally {
      writeBusy.current = false;
      setWriting(null);
    }
  }

  const stateBadge = status ? STATE_META[status.execution.state] : null;
  const canGenerate =
    !versionsError && versions?.some((v) => v.backup_id === selectedBackupId);

  const latestBackupId =
    versions && versions.length > 0
      ? versions[0].backup_id
      : status?.execution.last_backup_id ?? null;
  const lastExport = status?.last_export ?? null;
  const lastVerification = status?.last_verification ?? null;
  const hasLatestEncryptedExport = Boolean(
    latestBackupId &&
      lastExport &&
      lastExport.outcome === "succeeded" &&
      lastExport.encrypted &&
      lastExport.backup_id === latestBackupId,
  );
  const hasLatestDrill = Boolean(
    latestBackupId &&
      lastVerification &&
      lastVerification.outcome === "succeeded" &&
      lastVerification.operation === "drill" &&
      lastVerification.state === "isolated_import_verified" &&
      lastVerification.backup_id === latestBackupId,
  );
  const verificationIsStale = Boolean(
    latestBackupId &&
      lastVerification &&
      lastVerification.outcome === "succeeded" &&
      lastVerification.backup_id &&
      lastVerification.backup_id !== latestBackupId,
  );

  const nextStep = (() => {
    if (!status) return null;
    if (!latestBackupId) {
      return {
        tone: "indigo" as const,
        text: t("backups.nextEmpty"),
      };
    }
    if (lastVerification && lastVerification.outcome === "failed") {
      return {
        tone: "danger" as const,
        text: t("backups.nextVerifyFail", {
          op:
            lastVerification.operation === "drill"
              ? t("backups.opDrill")
              : t("backups.opInspect"),
          err: backupMaintenanceErrorMessage(lastVerification.error),
        }),
      };
    }
    if (lastExport && lastExport.outcome === "failed") {
      return {
        tone: "danger" as const,
        text: t("backups.nextExportFail", {
          err: backupMaintenanceErrorMessage(lastExport.error),
        }),
      };
    }
    if (!hasLatestEncryptedExport) {
      const reason =
        lastExport && !lastExport.encrypted
          ? t("backups.reasonPlain")
          : lastExport && lastExport.backup_id !== latestBackupId
            ? t("backups.reasonExportStale")
            : t("backups.reasonExportNone");
      return {
        tone: "amber" as const,
        text: t("backups.nextNeedExport", { reason }),
      };
    }
    if (!hasLatestDrill) {
      const reason =
        lastVerification &&
        lastVerification.operation === "inspect" &&
        lastVerification.backup_id === latestBackupId
          ? t("backups.reasonInspectOnly")
          : verificationIsStale
            ? t("backups.reasonVerifyStale")
            : t("backups.reasonVerifyNone");
      return {
        tone: "amber" as const,
        text: t("backups.nextNeedDrill", { reason }),
      };
    }
    return {
      tone: "emerald" as const,
      text: t("backups.nextAllGood"),
    };
  })();

  return (
    <div className="cmh-stack">
      {message ? (
        <p role="status" className="cmh-alert cmh-alert--emerald">
          {message}
        </p>
      ) : null}
      {actionError ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {actionError}
        </p>
      ) : null}
      {unknown ? (
        <p role="alert" className="cmh-alert cmh-alert--amber">
          {t("backups.unknownAlert", {
            op: unknown === "request" ? t("backups.unknownReq") : t("backups.unknownSched"),
          })}
        </p>
      ) : null}

      <div className="cmh-two-col">
        {/* Current Status & Manual Trigger */}
        <section className="cmh-panel cmh-stack" aria-label={t("backups.statusAria")}>
          <div className="cmh-panel__header">
            <div>
              <h2>{t("backups.statusTitle")}</h2>
              <p>{t("backups.statusSubtitle")}</p>
            </div>
            <Button
              variant="secondary"
              size="sm"
              loading={statusLoading}
              disabled={writing !== null}
              onClick={() => void refreshStatus(true)}
            >
              <RefreshCw size={14} /> {t("backups.refreshStatus")}
            </Button>
          </div>

          {statusError ? (
            <p role="alert" className="cmh-alert cmh-alert--danger">
              {statusError}
            </p>
          ) : null}

          {status && stateBadge ? (
            <div className="cmh-stack">
              <div>
                <Badge tone={stateBadge.tone} dot>
                  {t(stateBadge.labelKey)}
                </Badge>
              </div>
              <div className="cmh-meta-grid">
                <div>
                  <span>{t("backups.lastSuccess")}</span>
                  <strong className="cmh-mono">
                    {formatFullTimestamp(status.execution.last_success_at)}
                  </strong>
                </div>
                <div>
                  <span>{t("backups.nextDue")}</span>
                  <strong className="cmh-mono">
                    {status.schedule.enabled
                      ? status.next_due_at
                        ? formatFullTimestamp(status.next_due_at)
                        : t("backups.waitingSched")
                      : t("backups.schedDisabled")}
                  </strong>
                </div>
              </div>
              {status.pending_request ? (
                <p className="cmh-alert cmh-alert--indigo">
                  {t("backups.pendingQueued")}
                </p>
              ) : null}
              {status.execution.error ? (
                <p className="cmh-alert cmh-alert--danger">
                  {t("backups.execErr", { err: status.execution.error })}
                </p>
              ) : null}
            </div>
          ) : (
            <p className="cmh-muted">{t("backups.loadingStatus")}</p>
          )}

          <div className="cmh-inline-actions">
            <Button
              variant="primary"
              loading={writing === "request"}
              disabled={
                controlsDisabled ||
                Boolean(status?.pending_request) ||
                status?.execution.state === "running"
              }
              onClick={() => void handleRequestBackup()}
            >
              <Play size={14} /> {t("backups.requestNow")}
            </Button>
          </div>
        </section>

        {/* Automatic Backup Schedule */}
        <form
          className="cmh-panel cmh-stack"
          aria-label={t("backups.scheduleAria")}
          onSubmit={(e) => void handleSaveSchedule(e)}
        >
          <div className="cmh-panel__header">
            <div>
              <h2>{t("backups.scheduleTitle")}</h2>
              <p>{t("backups.scheduleSub")}</p>
            </div>
            <Switch
              label={t("backups.scheduleToggle")}
              checked={form.enabled}
              disabled={controlsDisabled}
              onChange={(enabled) => editForm({ enabled })}
            />
          </div>

          <div className="cmh-agent-pills">
            {INTERVAL_PRESETS.map((p) => (
              <button
                key={p.minutes}
                type="button"
                disabled={controlsDisabled}
                className={`cmh-agent-pill${form.interval === p.minutes ? " is-active" : ""}`}
                onClick={() => editForm({ enabled: true, interval: p.minutes })}
              >
                {t(p.labelKey)}
              </button>
            ))}
          </div>

          <div className="cmh-two-col">
            <div className="cmh-field">
              <label htmlFor="cmh-bk-interval">{t("backups.intervalLabel")}</label>
              <input
                id="cmh-bk-interval"
                type="number"
                min={1}
                max={525600}
                required
                className="cmh-input cmh-mono"
                value={form.interval}
                disabled={controlsDisabled}
                onChange={(e) => editForm({ interval: e.target.value })}
              />
            </div>
            <div className="cmh-field">
              <label htmlFor="cmh-bk-keep">{t("backups.keepLabel")}</label>
              <input
                id="cmh-bk-keep"
                type="number"
                min={1}
                max={365}
                required
                className="cmh-input cmh-mono"
                value={form.keep}
                disabled={controlsDisabled}
                onChange={(e) => editForm({ keep: e.target.value })}
              />
            </div>
          </div>

          <div className="cmh-inline-actions">
            <Button
              type="submit"
              variant="primary"
              loading={writing === "schedule"}
              disabled={controlsDisabled || !dirty}
            >
              {t("backups.saveSchedule")}
            </Button>
            {dirty ? (
              <span className="cmh-muted">{t("backups.dirtyHint")}</span>
            ) : null}
          </div>
        </form>
      </div>

      {/* Protection Scope & Verification Status */}
      {status ? (
        <section
          className="cmh-panel cmh-stack"
          aria-label={t("backups.protectionAria")}
        >
          <div className="cmh-panel__header">
            <div>
              <h2>{t("backups.protectionTitle")}</h2>
              <p>{t("backups.protectionSub")}</p>
            </div>
          </div>

          <div className="cmh-backup-protection-grid">
            <div className="cmh-backup-protection-card">
              <div className="cmh-usage-kpi__head">
                <span>{t("backups.internalTitle")}</span>
                <HardDrive size={16} />
              </div>
              <div>
                <Badge tone="amber">{t("backups.internalBadge")}</Badge>
              </div>
              <p className="cmh-prose-sm cmh-muted">{t("backups.internalDesc")}</p>
              <span className="cmh-muted cmh-mono">
                {latestBackupId
                  ? t("backups.latestSnapshot", { id: latestBackupId })
                  : t("backups.noSnapshot")}
              </span>
            </div>

            <div className="cmh-backup-protection-card">
              <div className="cmh-usage-kpi__head">
                <span>{t("backups.exportTitle")}</span>
                <Lock size={16} />
              </div>
              <div>
                {!lastExport ? (
                  <Badge tone="neutral">{t("backups.exportNone")}</Badge>
                ) : lastExport.outcome === "failed" ? (
                  <Badge tone="danger">{t("backups.exportFail")}</Badge>
                ) : lastExport.encrypted ? (
                  <Badge tone="emerald">{t("backups.exportEnc")}</Badge>
                ) : (
                  <Badge tone="amber">{t("backups.exportPlain")}</Badge>
                )}
              </div>
              {lastExport ? (
                <div className="cmh-prose-sm cmh-muted">
                  <div className="cmh-mono">
                    {formatFullTimestamp(lastExport.recorded_at)}
                    {lastExport.bytes !== null
                      ? ` · ${(lastExport.bytes / 1024 / 1024).toFixed(1)} MiB`
                      : ""}
                  </div>
                  <div className="cmh-mono">
                    {t("backups.exportVersion", { id: lastExport.backup_id })}
                  </div>
                  {lastExport.outcome === "failed" ? (
                    <div>
                      {backupMaintenanceErrorMessage(lastExport.error)}
                    </div>
                  ) : null}
                </div>
              ) : (
                <p className="cmh-prose-sm cmh-muted">{t("backups.exportHint")}</p>
              )}
            </div>

            <div className="cmh-backup-protection-card">
              <div className="cmh-usage-kpi__head">
                <span>{t("backups.verifyTitle")}</span>
                <ShieldCheck size={16} />
              </div>
              <div>
                {!lastVerification ? (
                  <Badge tone="neutral">{t("backups.verifyNone")}</Badge>
                ) : lastVerification.outcome === "failed" ? (
                  <Badge tone="danger">
                    {lastVerification.operation === "drill"
                      ? t("backups.verifyDrillFail")
                      : t("backups.verifyInspectFail")}
                  </Badge>
                ) : lastVerification.operation === "drill" ? (
                  <Badge tone="emerald">{t("backups.verifyDrillOk")}</Badge>
                ) : (
                  <Badge tone="blue">{t("backups.verifyInspectOk")}</Badge>
                )}
                {verificationIsStale ? (
                  <>
                    {" "}
                    <Badge tone="amber">{t("backups.verifyStale")}</Badge>
                  </>
                ) : null}
              </div>
              {lastVerification ? (
                <div className="cmh-prose-sm cmh-muted">
                  <div className="cmh-mono">
                    {formatFullTimestamp(lastVerification.recorded_at)} ·{" "}
                    {lastVerification.source_kind === "archive"
                      ? lastVerification.encrypted === true
                        ? t("backups.verifyArchiveEnc")
                        : lastVerification.encrypted === false
                          ? t("backups.verifyArchivePlain")
                          : t("backups.verifyArchive")
                      : t("backups.verifyInternal")}
                    {lastVerification.file_count !== null
                      ? t("backups.verifyFiles", {
                          count: lastVerification.file_count,
                        })
                      : ""}
                  </div>
                  {lastVerification.backup_id ? (
                    <div className="cmh-mono">
                      {t("backups.exportVersion", {
                        id: lastVerification.backup_id,
                      })}
                    </div>
                  ) : null}
                  {lastVerification.outcome === "failed" ? (
                    <div>
                      {backupMaintenanceErrorMessage(lastVerification.error)}
                    </div>
                  ) : null}
                </div>
              ) : (
                <p className="cmh-prose-sm cmh-muted">{t("backups.verifyHint")}</p>
              )}
            </div>
          </div>

          {nextStep ? (
            <p
              className={`cmh-alert cmh-alert--${nextStep.tone}`}
              aria-label={t("backups.nextStepAria")}
            >
              {nextStep.text}
            </p>
          ) : null}
        </section>
      ) : null}

      {/* Backup Versions Table */}
      <section className="cmh-panel" aria-label={t("backups.versionsAria")}>
        <div className="cmh-panel__header">
          <div>
            <h2>
              {t("backups.versionsTitle")} {versions ? `(${versions.length})` : ""}
            </h2>
            <p>{t("backups.versionsSub")}</p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            loading={versionsLoading}
            onClick={() => void refreshVersions()}
          >
            <RefreshCw size={14} /> {t("backups.refreshVersions")}
          </Button>
        </div>

        {versionsError ? (
          <p role="alert" className="cmh-alert cmh-alert--danger">
            {versionsError}
          </p>
        ) : null}

        {!versions ? (
          <p className="cmh-muted">{t("backups.loadingVersions")}</p>
        ) : versions.length === 0 ? (
          <div className="cmh-empty cmh-empty--compact">
            <HardDrive size={20} />
            <p>{t("backups.emptyVersions")}</p>
          </div>
        ) : (
          <div className="cmh-table-wrap">
            <table className="cmh-table">
              <thead>
                <tr>
                  <th>{t("backups.colCreated")}</th>
                  <th>{t("backups.colId")}</th>
                  <th>{t("backups.colSize")}</th>
                  <th>{t("backups.colRev")}</th>
                  <th>{t("backups.colBind")}</th>
                </tr>
              </thead>
              <tbody>
                {versions.map((ver) => {
                  const selected = ver.backup_id === selectedBackupId;
                  return (
                    <tr
                      key={ver.backup_id}
                      className={selected ? "is-selected" : ""}
                    >
                      <td className="cmh-mono">
                        {formatFullTimestamp(ver.created_at)}
                      </td>
                      <td>
                        <code className="cmh-mono">{ver.backup_id}</code>
                      </td>
                      <td className="cmh-mono">
                        {t("backups.filesCount", { count: ver.file_count })} ·{" "}
                        {(ver.total_bytes / 1024 / 1024).toFixed(1)} MiB
                      </td>
                      <td className="cmh-mono">{ver.revision}</td>
                      <td>
                        <Button
                          variant={selected ? "primary" : "secondary"}
                          size="sm"
                          onClick={() => setSelectedBackupId(ver.backup_id)}
                        >
                          {selected ? (
                            <>
                              <Check size={13} /> {t("backups.bound")}
                            </>
                          ) : (
                            t("backups.bind")
                          )}
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="cmh-panel cmh-stack" aria-label={t("backups.commandsTitle")}>
        <h2>{t("backups.commandsTitle")}</h2>
        {canGenerate ? (
          <>
            <p className="cmh-prose-sm">
              {t("backups.cmdLead", { id: selectedBackupId })}
            </p>
            <Switch
              label={t("backups.encryptSwitch")}
              checked={encrypted}
              onChange={setEncrypted}
            />
            <p className="cmh-prose-sm cmh-muted">
              {encrypted ? t("backups.encryptOnHint") : t("backups.encryptOffHint")}
            </p>
            <CopyBlock
              key={`export-${selectedBackupId}-${encrypted}`}
              label={t("backups.cmd1Label")}
              code={buildExportCommand(selectedBackupId, encrypted)}
              copyLabel={t("backups.cmd1Copy")}
            />
            <CopyBlock
              key={`drill-${selectedBackupId}-${encrypted}`}
              label={t("backups.cmd2Label")}
              code={buildDrillCommand(selectedBackupId, encrypted)}
              copyLabel={t("backups.cmd2Copy")}
            />
            <p className="cmh-prose-sm">{t("backups.cmdRestoreHint")}</p>
            <CopyBlock
              key={`restore-${selectedBackupId}`}
              label={t("backups.cmd3Label")}
              code={buildRestoreCommand(selectedBackupId)}
              copyLabel={t("backups.cmd3Copy")}
            />
            <p className="cmh-prose-sm">{t("backups.cmdPostHint")}</p>
          </>
        ) : (
          <p className="cmh-muted" role="status">
            {selectedBackupId && !versionsError
              ? t("backups.staleSelection")
              : t("backups.needSelection")}
          </p>
        )}

        <div>
          <a
            className="cmh-link-inline"
            href="https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/backup-and-recovery.md"
            target="_blank"
            rel="noreferrer"
          >
            {t("backups.guideLink")} <ArrowUpRight size={14} />
          </a>
        </div>
      </section>
    </div>
  );
}
