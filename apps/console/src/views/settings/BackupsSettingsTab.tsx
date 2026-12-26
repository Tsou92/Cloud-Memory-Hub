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

const STATE_META = {
  not_run: { label: "尚未执行备份", tone: "neutral" as const },
  running: { label: "正在生成备份…", tone: "blue" as const },
  completed: { label: "最近一次备份已完成", tone: "emerald" as const },
  failed: { label: "最近一次备份失败", tone: "danger" as const },
  interrupted: { label: "最近一次备份中断", tone: "amber" as const },
};

const INTERVAL_PRESETS = [
  { label: "每 6 小时", minutes: "360" },
  { label: "每 12 小时", minutes: "720" },
  { label: "每天一次", minutes: "1440" },
  { label: "每周一次", minutes: "10080" },
];

function formFor(plan: BackupSchedule) {
  return {
    enabled: plan.enabled,
    interval: String(plan.interval_minutes ?? 1440),
    keep: String(plan.keep ?? 7),
  };
}

export function BackupsSettingsTab() {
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
      setActionError("周期须为 1–525600 分钟整数，保留数量须为 1–365 个整数。");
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
      setMessage("自动备份计划已保存。");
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
      setMessage("手动备份请求已入队，后台调度器将短暂暂停写入以生成一致快照。");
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
        text: "下一步建议：先点击「立即请求一次备份」生成首份完整快照，并启用自动定期备份。",
      };
    }
    if (lastVerification && lastVerification.outcome === "failed") {
      return {
        tone: "danger" as const,
        text: `下一步建议：最近一次${lastVerification.operation === "drill" ? "隔离演练" : "完整性检查"}失败。${backupMaintenanceErrorMessage(lastVerification.error)}`,
      };
    }
    if (lastExport && lastExport.outcome === "failed") {
      return {
        tone: "danger" as const,
        text: `下一步建议：最近一次导出失败。${backupMaintenanceErrorMessage(lastExport.error)}`,
      };
    }
    if (!hasLatestEncryptedExport) {
      const reason =
        lastExport && !lastExport.encrypted
          ? "最近一次导出为明文归档（含凭证与密钥）。"
          : lastExport && lastExport.backup_id !== latestBackupId
            ? "最近一次加密导出早于最新内部备份。"
            : "最新内部备份尚未完成加密导出。";
      return {
        tone: "amber" as const,
        text: `下一步建议：${reason}请在下方选中最新版本并使用「加密导出」生成 .cmh.tar.enc，口令文件与归档须分开保管。`,
      };
    }
    if (!hasLatestDrill) {
      const reason =
        lastVerification &&
        lastVerification.operation === "inspect" &&
        lastVerification.backup_id === latestBackupId
          ? "当前仅完成完整性检查（inspect），尚未完成隔离空卷演练（drill）。"
          : verificationIsStale
            ? "最近一次校验或演练早于最新内部备份。"
            : "最新加密归档尚未完成隔离恢复演练。";
      return {
        tone: "amber" as const,
        text: `下一步建议：${reason}请在下方复制并执行第 2 步「隔离演练」，确认返回 isolated_import_verified。`,
      };
    }
    return {
      tone: "emerald" as const,
      text: "下一步建议：最新内部备份已完成加密导出与隔离空卷演练。正式回滚前仍须停服并确认设备撤销、忘记规则与 /healthz。",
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
          上一次{unknown === "request" ? "备份请求" : "计划保存"}结果尚未确认。请先点击「刷新状态」核对服务器实际状态后再继续，系统不会盲目重复提交。
        </p>
      ) : null}

      <div className="cmh-two-col">
        {/* Current Status & Manual Trigger */}
        <section className="cmh-panel cmh-stack" aria-label="备份运行状态">
          <div className="cmh-panel__header">
            <div>
              <h2>当前备份状态</h2>
              <p>备份执行期间服务会短暂暂停，客户端待传队列会自动重试</p>
            </div>
            <Button
              variant="secondary"
              size="sm"
              loading={statusLoading}
              disabled={writing !== null}
              onClick={() => void refreshStatus(true)}
            >
              <RefreshCw size={14} /> 刷新状态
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
                  {stateBadge.label}
                </Badge>
              </div>
              <div className="cmh-meta-grid">
                <div>
                  <span>最近成功时间</span>
                  <strong className="cmh-mono">
                    {formatFullTimestamp(status.execution.last_success_at)}
                  </strong>
                </div>
                <div>
                  <span>下次计划时间</span>
                  <strong className="cmh-mono">
                    {status.schedule.enabled
                      ? status.next_due_at
                        ? formatFullTimestamp(status.next_due_at)
                        : "等待调度确认"
                      : "未启用定期备份"}
                  </strong>
                </div>
              </div>
              {status.pending_request ? (
                <p className="cmh-alert cmh-alert--indigo">
                  存在排队中的备份请求，正在等待调度器执行。
                </p>
              ) : null}
              {status.execution.error ? (
                <p className="cmh-alert cmh-alert--danger">
                  最近一次执行遇到错误（{status.execution.error}），请检查 NAS 存储空间后重试。
                </p>
              ) : null}
            </div>
          ) : (
            <p className="cmh-muted">正在读取备份状态…</p>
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
              <Play size={14} /> 立即请求一次备份
            </Button>
          </div>
        </section>

        {/* Automatic Backup Schedule */}
        <form
          className="cmh-panel cmh-stack"
          aria-label="自动定期备份计划"
          onSubmit={(e) => void handleSaveSchedule(e)}
        >
          <div className="cmh-panel__header">
            <div>
              <h2>自动定期备份</h2>
              <p>按周期自动生成完整三卷快照，并自动轮转经过校验的旧版本</p>
            </div>
            <Switch
              label="启用定期备份"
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
                {p.label}
              </button>
            ))}
          </div>

          <div className="cmh-two-col">
            <div className="cmh-field">
              <label htmlFor="cmh-bk-interval">备份周期（分钟）</label>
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
              <label htmlFor="cmh-bk-keep">保留版本份数</label>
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
              保存备份计划
            </Button>
            {dirty ? (
              <span className="cmh-muted">有未保存的修改</span>
            ) : null}
          </div>
        </form>
      </div>

      {/* Protection Scope & Verification Status */}
      {status ? (
        <section
          className="cmh-panel cmh-stack"
          aria-label="保护范围与校验演练状态"
        >
          <div className="cmh-panel__header">
            <div>
              <h2>保护范围与校验／演练状态</h2>
              <p>
                内部备份卷、离机加密导出与最近一次校验／演练分开展示；仅记录脱敏元数据，不含口令、路径或业务正文。
              </p>
            </div>
          </div>

          <div className="cmh-backup-protection-grid">
            <div className="cmh-backup-protection-card">
              <div className="cmh-usage-kpi__head">
                <span>内部备份（/backups 卷）</span>
                <HardDrive size={16} />
              </div>
              <div>
                <Badge tone="amber">未静态加密（仅宿主卷权限）</Badge>
              </div>
              <p className="cmh-prose-sm cmh-muted">
                依赖 0700 私有权限与宿主 NAS 磁盘／共享文件夹加密；如需离机保存请使用加密导出。
              </p>
              <span className="cmh-muted cmh-mono">
                {latestBackupId
                  ? `最新快照：${latestBackupId}`
                  : "尚无内部快照版本"}
              </span>
            </div>

            <div className="cmh-backup-protection-card">
              <div className="cmh-usage-kpi__head">
                <span>加密导出（离机副本）</span>
                <Lock size={16} />
              </div>
              <div>
                {!lastExport ? (
                  <Badge tone="neutral">尚无导出记录</Badge>
                ) : lastExport.outcome === "failed" ? (
                  <Badge tone="danger">最近导出失败</Badge>
                ) : lastExport.encrypted ? (
                  <Badge tone="emerald">已加密导出（AES-256-GCM）</Badge>
                ) : (
                  <Badge tone="amber">明文导出（含凭证）</Badge>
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
                  <div className="cmh-mono">版本：{lastExport.backup_id}</div>
                  {lastExport.outcome === "failed" ? (
                    <div>
                      {backupMaintenanceErrorMessage(lastExport.error)}
                    </div>
                  ) : null}
                </div>
              ) : (
                <p className="cmh-prose-sm cmh-muted">
                  支持 scrypt + AES-256-GCM 分块认证加密（--encrypt），口令文件与归档须分开保管。
                </p>
              )}
            </div>

            <div className="cmh-backup-protection-card">
              <div className="cmh-usage-kpi__head">
                <span>最近一次校验或演练</span>
                <ShieldCheck size={16} />
              </div>
              <div>
                {!lastVerification ? (
                  <Badge tone="neutral">尚未执行校验或演练</Badge>
                ) : lastVerification.outcome === "failed" ? (
                  <Badge tone="danger">
                    {lastVerification.operation === "drill"
                      ? "隔离演练失败"
                      : "完整性检查失败"}
                  </Badge>
                ) : lastVerification.operation === "drill" ? (
                  <Badge tone="emerald">隔离演练通过</Badge>
                ) : (
                  <Badge tone="blue">完整性检查通过</Badge>
                )}
                {verificationIsStale ? (
                  <>
                    {" "}
                    <Badge tone="amber">早于最新内部备份</Badge>
                  </>
                ) : null}
              </div>
              {lastVerification ? (
                <div className="cmh-prose-sm cmh-muted">
                  <div className="cmh-mono">
                    {formatFullTimestamp(lastVerification.recorded_at)} ·{" "}
                    {lastVerification.source_kind === "archive"
                      ? lastVerification.encrypted === true
                        ? "加密归档"
                        : lastVerification.encrypted === false
                          ? "明文归档"
                          : "归档"
                      : "内部版本"}
                    {lastVerification.file_count !== null
                      ? ` · ${lastVerification.file_count} 个文件`
                      : ""}
                  </div>
                  {lastVerification.backup_id ? (
                    <div className="cmh-mono">
                      版本：{lastVerification.backup_id}
                    </div>
                  ) : null}
                  {lastVerification.outcome === "failed" ? (
                    <div>
                      {backupMaintenanceErrorMessage(lastVerification.error)}
                    </div>
                  ) : null}
                </div>
              ) : (
                <p className="cmh-prose-sm cmh-muted">
                  推荐在正式回滚前先对加密归档执行隔离空卷演练（drill），确认返回 isolated_import_verified。
                </p>
              )}
            </div>
          </div>

          {nextStep ? (
            <p
              className={`cmh-alert cmh-alert--${nextStep.tone}`}
              aria-label="备份下一步操作建议"
            >
              {nextStep.text}
            </p>
          ) : null}
        </section>
      ) : null}

      {/* Backup Versions Table */}
      <section className="cmh-panel" aria-label="备份历史版本清单">
        <div className="cmh-panel__header">
          <div>
            <h2>
              历史备份版本 {versions ? `(${versions.length})` : ""}
            </h2>
            <p>
              选择版本后，下方会生成对应的导出、演练和回滚命令。
            </p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            loading={versionsLoading}
            onClick={() => void refreshVersions()}
          >
            <RefreshCw size={14} /> 刷新版本列表
          </Button>
        </div>

        {versionsError ? (
          <p role="alert" className="cmh-alert cmh-alert--danger">
            {versionsError}
          </p>
        ) : null}

        {!versions ? (
          <p className="cmh-muted">正在加载历史版本清单…</p>
        ) : versions.length === 0 ? (
          <div className="cmh-empty cmh-empty--compact">
            <HardDrive size={20} />
            <p>当前尚未生成任何备份版本。可点击上方「立即请求一次备份」生成首份快照。</p>
          </div>
        ) : (
          <div className="cmh-table-wrap">
            <table className="cmh-table">
              <thead>
                <tr>
                  <th>生成时间</th>
                  <th>版本编号 (Backup ID)</th>
                  <th>文件数 / 体积</th>
                  <th>构建标识</th>
                  <th>命令绑定</th>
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
                        {ver.file_count} 个 ·{" "}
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
                              <Check size={13} /> 已填入命令
                            </>
                          ) : (
                            "填入命令"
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

      <section className="cmh-panel cmh-stack" aria-label="导出、演练与回滚">
        <h2>导出、演练与回滚</h2>
        {canGenerate ? (
          <>
            <p className="cmh-prose-sm">
              在原 Compose 安装目录执行。当前版本 <code>{selectedBackupId}</code>。
              导出和演练期间保持 Hub 运行，避开计划备份时段。已有同名归档不会被覆盖。
            </p>
            <Switch label="加密导出" checked={encrypted} onChange={setEncrypted} />
            <p className="cmh-prose-sm cmh-muted">
              {encrypted
                ? "先在容器私有目录准备 0600 口令文件 /backups/private-passphrase。口令与归档分开保管，勿将口令写入命令或日志。"
                : "未加密归档包含管理员凭证和密钥，请保留在私有目录内。"}
            </p>
            <CopyBlock
              key={`export-${selectedBackupId}-${encrypted}`}
              label="1. 导出所选版本"
              code={buildExportCommand(selectedBackupId, encrypted)}
              copyLabel="复制导出命令"
            />
            <CopyBlock
              key={`drill-${selectedBackupId}-${encrypted}`}
              label="2. 隔离演练刚导出的归档"
              code={buildDrillCommand(selectedBackupId, encrypted)}
              copyLabel="复制演练命令"
            />
            <p className="cmh-prose-sm">
              仅在返回 isolated_import_verified 后继续。回滚使用原版本目录，请先停止其他写入和自动更新。
              下条命令将停止 Hub，并用挂载相同卷的一次性容器恢复。
            </p>
            <CopyBlock
              key={`restore-${selectedBackupId}`}
              label="3. 仅在需要时停服回滚到所选版本"
              code={buildRestoreCommand(selectedBackupId)}
              copyLabel="复制恢复命令"
            />
            <p className="cmh-prose-sm">
              返回 files_restored_pending_startup 后，记录 protective_backup_id，再执行
              <code>docker compose up -d hub</code>。检查 /healthz、设备撤销和忘记规则。
              回滚失败时保持停服，保留现场，按指南排查并用保护版本恢复，切勿删除恢复标记。
            </p>
          </>
        ) : (
          <p className="cmh-muted" role="status">
            {selectedBackupId && !versionsError
              ? "所选版本已不在列表中，请重新选择版本并完成演练。"
              : "请先加载并选择有效的备份版本。"}
          </p>
        )}

        <div>
          <a
            className="cmh-link-inline"
            href="https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/backup-and-recovery.md"
            target="_blank"
            rel="noreferrer"
          >
            查看完整《备份、校验与恢复演练指南》 <ArrowUpRight size={14} />
          </a>
        </div>
      </section>
    </div>
  );
}
