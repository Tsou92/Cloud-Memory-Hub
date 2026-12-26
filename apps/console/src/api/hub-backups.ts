/** Administrator-only metadata controls; no credentials, paths or archive contents. */
export interface BackupSchedule {
  schema_version: 1;
  enabled: boolean;
  interval_minutes?: number;
  keep?: number;
  configured_at?: string;
}

export interface BackupPlan {
  enabled: boolean;
  interval_minutes: number;
  keep: number;
}

export type BackupState =
  | "not_run"
  | "running"
  | "completed"
  | "failed"
  | "interrupted";

export interface StorageProtection {
  schema_version: 1;
  internal_backup_encryption: "host_volume_only";
  export_encryption_supported: boolean;
  export_encryption_format: "scrypt-aes-256-gcm-v1";
  export_recommended: boolean;
}

export interface BackupExportRecord {
  recorded_at: string;
  backup_id: string;
  encrypted: boolean;
  encryption_format: "scrypt-aes-256-gcm-v1" | null;
  outcome: "succeeded" | "failed";
  error: string | null;
  bytes: number | null;
}

export interface BackupVerificationRecord {
  recorded_at: string;
  operation: "inspect" | "drill";
  source_kind: "version" | "archive";
  encrypted: boolean | null;
  backup_id: string | null;
  outcome: "succeeded" | "failed";
  state: "verified" | "isolated_import_verified" | null;
  error: string | null;
  file_count: number | null;
  total_bytes: number | null;
}

export interface BackupStatus {
  schedule: BackupSchedule;
  execution: {
    schema_version: 1;
    state: BackupState;
    last_attempt_at?: string;
    finished_at?: string;
    last_success_at?: string;
    last_backup_id?: string;
    last_request_id?: string;
    last_file_count?: number;
    last_total_bytes?: number;
    error?: string | null;
    retention_error?: string | null;
  };
  next_due_at: string | null;
  pending_request: string | null;
  supervisor_running: "not_checked";
  storage_protection?: StorageProtection;
  last_export?: BackupExportRecord | null;
  last_verification?: BackupVerificationRecord | null;
}

export interface BackupVersion {
  backup_id: string;
  state: "unverified";
  created_at: string;
  revision: string;
  file_count: number;
  total_bytes: number;
}

export class BackupControlError extends Error {
  constructor(
    readonly code: string,
    readonly outcomeUnknown = false,
  ) {
    super(code);
  }
}

export function backupErrorMessage(error: unknown): string {
  if (error instanceof BackupControlError) {
    if (error.code === "unauthorized") return "管理员登录已失效，请重新登录。";
    if (error.code === "backup_request_pending")
      return "已有备份请求在等待处理，请刷新状态核对。";
    if (error.code === "invalid_request")
      return "请核对周期和保留版本数量后重试。";
    if (error.code === "unsupported")
      return "当前 Hub 尚不支持备份管理，请升级服务后重试。";
    if (error.code === "backup_storage_in_use")
      return "备份目录正在使用，请稍后刷新版本列表。";
    if (error.code === "backup_catalog_limit")
      return "备份清单超出网页读取上限，请通过 NAS 维护工具检查。";
    if (error.code === "backup_catalog_timeout")
      return "读取备份清单超时，请稍后刷新；本次未更新版本列表。";
    if (error.code === "backup_catalog_invalid")
      return "备份清单格式无法确认，列表未更新；请在 NAS 检查。";
  }
  return "暂时无法确认服务状态。备份期间服务可能短暂停止，请稍后刷新；仍保留上次确认的信息。";
}

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const versionId = /^cmh-backup-\d{8}T\d{12}Z-[0-9a-f]{32}$/;
const safeCode = /^[a-z0-9_]{1,64}$/;

export function backupMaintenanceErrorMessage(
  code: string | null | undefined,
): string {
  switch (code) {
    case "backup_passphrase_required":
      return "缺少加密口令文件或环境变量，请准备好 0600 口令文件后重试。";
    case "backup_passphrase_file_invalid":
    case "backup_passphrase_invalid":
      return "口令文件权限、格式或长度不符合要求（须为 0600 私有普通文件）。";
    case "backup_archive_passphrase_invalid":
      return "解密失败：口令不匹配或归档文件已损坏，请核对口令后重试。";
    case "backup_archive_encrypted_invalid":
    case "backup_archive_invalid":
      return "归档文件格式或校验失败，请保留现场并重新从完整版本导出。";
    case "backup_archive_encryption_unsupported":
      return "当前维护工具不支持该加密归档版本，请升级后再试。";
    case "backup_archive_too_large":
      return "归档解压体积超过上限，请检查 --max-bytes 设置和剩余磁盘空间。";
    case "backup_restore_write_uncertain":
      return "检测到未决写入状态，暂不允许恢复；请先排查队列与准入日志。";
    case "restore_incomplete":
    case "backup_restore_incomplete":
      return "检测到未完成的恢复现场，请保留恢复标记并按指南用保护版本恢复。";
    case "backup_drill_cleanup_failed":
      return "演练临时副本清理失败，请手动检查并保护备份目录中的 .restore-drill-* 目录。";
    case "backup_drill_failed":
      return "隔离恢复演练未通过，请勿继续正式回滚，先在维护终端核对报错。";
    case "backup_storage_in_use":
      return "备份目录正在被其他备份或演练任务占用，请稍后重试。";
    case "backup_id_invalid":
      return "所选备份版本编号格式无效，请刷新列表重新选择。";
    default:
      return "操作未通过校验，请在 NAS 维护终端核对错误原因（勿将口令写入日志）。";
  }
}

function parseProtection(value: unknown): StorageProtection | undefined {
  if (value === undefined) return undefined;
  const row = object(value);
  if (
    row.schema_version !== 1 ||
    row.internal_backup_encryption !== "host_volume_only" ||
    typeof row.export_encryption_supported !== "boolean" ||
    row.export_encryption_format !== "scrypt-aes-256-gcm-v1" ||
    typeof row.export_recommended !== "boolean"
  )
    invalid();
  return {
    schema_version: 1,
    internal_backup_encryption: "host_volume_only",
    export_encryption_supported: row.export_encryption_supported,
    export_encryption_format: "scrypt-aes-256-gcm-v1",
    export_recommended: row.export_recommended,
  };
}

function parseExportRecord(
  value: unknown,
): BackupExportRecord | null | undefined {
  if (value === undefined) return undefined;
  if (value === null) return null;
  const row = object(value);
  if (
    !time(row.recorded_at) ||
    typeof row.backup_id !== "string" ||
    !versionId.test(row.backup_id) ||
    typeof row.encrypted !== "boolean" ||
    !(
      row.encryption_format === null ||
      row.encryption_format === "scrypt-aes-256-gcm-v1"
    ) ||
    (row.encrypted && row.encryption_format !== "scrypt-aes-256-gcm-v1") ||
    (!row.encrypted && row.encryption_format !== null) ||
    !(row.outcome === "succeeded" || row.outcome === "failed") ||
    !(
      row.error === null ||
      (typeof row.error === "string" && safeCode.test(row.error))
    ) ||
    !(row.bytes === null || integer(row.bytes))
  )
    invalid();
  return {
    recorded_at: row.recorded_at,
    backup_id: row.backup_id,
    encrypted: row.encrypted,
    encryption_format: row.encryption_format as "scrypt-aes-256-gcm-v1" | null,
    outcome: row.outcome,
    error: row.error as string | null,
    bytes: row.bytes as number | null,
  };
}

function parseVerificationRecord(
  value: unknown,
): BackupVerificationRecord | null | undefined {
  if (value === undefined) return undefined;
  if (value === null) return null;
  const row = object(value);
  if (
    !time(row.recorded_at) ||
    !(row.operation === "inspect" || row.operation === "drill") ||
    !(row.source_kind === "version" || row.source_kind === "archive") ||
    !(row.encrypted === null || typeof row.encrypted === "boolean") ||
    !(
      row.backup_id === null ||
      (typeof row.backup_id === "string" && versionId.test(row.backup_id))
    ) ||
    !(row.outcome === "succeeded" || row.outcome === "failed") ||
    !(
      row.state === null ||
      row.state === "verified" ||
      row.state === "isolated_import_verified"
    ) ||
    !(
      row.error === null ||
      (typeof row.error === "string" && safeCode.test(row.error))
    ) ||
    !(row.file_count === null || integer(row.file_count)) ||
    !(row.total_bytes === null || integer(row.total_bytes))
  )
    invalid();
  return {
    recorded_at: row.recorded_at,
    operation: row.operation,
    source_kind: row.source_kind,
    encrypted: row.encrypted as boolean | null,
    backup_id: row.backup_id as string | null,
    outcome: row.outcome,
    state: row.state as "verified" | "isolated_import_verified" | null,
    error: row.error as string | null,
    file_count: row.file_count as number | null,
    total_bytes: row.total_bytes as number | null,
  };
}

function invalid(): never {
  throw new BackupControlError("invalid_response");
}

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) invalid();
  return value as Record<string, unknown>;
}

function integer(
  value: unknown,
  min = 0,
  max = Number.MAX_SAFE_INTEGER,
): value is number {
  return (
    Number.isSafeInteger(value) && Number(value) >= min && Number(value) <= max
  );
}

function time(value: unknown): value is string {
  return (
    typeof value === "string" &&
    /T.*(?:Z|[+-]\d{2}:\d{2})$/.test(value) &&
    Number.isFinite(Date.parse(value))
  );
}

function identifier(value: unknown): value is string {
  return typeof value === "string" && uuid.test(value);
}

function schedule(value: unknown): BackupSchedule {
  const row = object(value);
  if (row.schema_version !== 1 || typeof row.enabled !== "boolean") invalid();
  if (
    !row.enabled &&
    row.interval_minutes === undefined &&
    row.keep === undefined &&
    row.configured_at === undefined
  )
    return { schema_version: 1, enabled: false };
  if (
    !integer(row.interval_minutes, 1, 525600) ||
    !integer(row.keep, 1, 365) ||
    !time(row.configured_at)
  )
    invalid();
  return {
    schema_version: 1,
    enabled: row.enabled,
    interval_minutes: row.interval_minutes,
    keep: row.keep,
    configured_at: row.configured_at,
  };
}

async function request(
  path: string,
  method: "GET" | "PUT" | "POST",
  body?: unknown,
  signal?: AbortSignal,
): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(`/hub/v1/backups/${path}`, {
      method,
      credentials: "same-origin",
      cache: "no-store",
      signal: signal
        ? AbortSignal.any([signal, AbortSignal.timeout(30000)])
        : AbortSignal.timeout(30000),
      headers:
        body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new BackupControlError("unavailable", method !== "GET");
  }
  if (!response.ok) {
    let detail: unknown;
    try {
      detail = object(await response.json()).detail;
    } catch {
      /* Never display a raw server body. */
    }
    if (response.status === 401 || response.status === 403)
      throw new BackupControlError("unauthorized");
    if (response.status === 404) throw new BackupControlError("unsupported");
    if (response.status === 409 && detail === "backup_request_pending")
      throw new BackupControlError("backup_request_pending");
    if (
      (response.status === 422 || response.status === 413) &&
      ["invalid_request", "request_too_large", "json_required"].includes(
        String(detail),
      )
    )
      throw new BackupControlError("invalid_request");
    if (response.status === 503 && detail === "backup_storage_in_use")
      throw new BackupControlError("backup_storage_in_use", method !== "GET");
    if (
      response.status === 503 &&
      typeof detail === "string" &&
      [
        "backup_catalog_limit",
        "backup_catalog_timeout",
        "backup_catalog_invalid",
      ].includes(detail)
    )
      throw new BackupControlError(detail, method !== "GET");
    throw new BackupControlError("unavailable", method !== "GET");
  }
  try {
    if (response.status !== (method === "POST" ? 202 : 200)) invalid();
    return await response.json();
  } catch {
    throw new BackupControlError("invalid_response", method !== "GET");
  }
}

export async function getBackupStatus(
  signal?: AbortSignal,
): Promise<BackupStatus> {
  const row = object(await request("status", "GET", undefined, signal));
  const execution = object(row.execution);
  const states: BackupState[] = [
    "not_run",
    "running",
    "completed",
    "failed",
    "interrupted",
  ];
  if (
    execution.schema_version !== 1 ||
    !states.includes(execution.state as BackupState) ||
    row.supervisor_running !== "not_checked" ||
    !(row.next_due_at === null || time(row.next_due_at)) ||
    !(row.pending_request === null || identifier(row.pending_request))
  )
    invalid();
  const safe: BackupStatus["execution"] = {
    schema_version: 1,
    state: execution.state as BackupState,
  };
  for (const key of [
    "last_attempt_at",
    "finished_at",
    "last_success_at",
  ] as const) {
    if (execution[key] !== undefined) {
      if (!time(execution[key])) invalid();
      safe[key] = execution[key];
    }
  }
  for (const key of ["last_file_count", "last_total_bytes"] as const) {
    if (execution[key] !== undefined) {
      if (!integer(execution[key])) invalid();
      safe[key] = execution[key];
    }
  }
  if (execution.last_backup_id !== undefined) {
    if (
      typeof execution.last_backup_id !== "string" ||
      !versionId.test(execution.last_backup_id)
    )
      invalid();
    safe.last_backup_id = execution.last_backup_id;
  }
  if (execution.last_request_id !== undefined) {
    if (!identifier(execution.last_request_id)) invalid();
    safe.last_request_id = execution.last_request_id;
  }
  const codes = [
    null,
    "backup_create_failed",
    "backup_service_stop_failed",
    "backup_interrupted",
    "backup_retention_failed",
  ];
  for (const key of ["error", "retention_error"] as const) {
    if (execution[key] !== undefined) {
      if (!codes.includes(execution[key] as string | null)) invalid();
      safe[key] = execution[key] as string | null;
    }
  }
  const result: BackupStatus = {
    schedule: schedule(row.schedule),
    execution: safe,
    next_due_at: row.next_due_at,
    pending_request: row.pending_request,
    supervisor_running: "not_checked",
  };
  const protection = parseProtection(row.storage_protection);
  if (protection !== undefined) result.storage_protection = protection;
  const lastExport = parseExportRecord(row.last_export);
  if (lastExport !== undefined) result.last_export = lastExport;
  const lastVerification = parseVerificationRecord(row.last_verification);
  if (lastVerification !== undefined)
    result.last_verification = lastVerification;
  return result;
}

export async function getBackupVersions(
  signal?: AbortSignal,
): Promise<BackupVersion[]> {
  const row = object(await request("versions", "GET", undefined, signal));
  if (!Array.isArray(row.versions) || row.versions.length > 365) invalid();
  const ids = new Set<string>();
  return row.versions.map((raw) => {
    const item = object(raw);
    if (
      typeof item.backup_id !== "string" ||
      !versionId.test(item.backup_id) ||
      ids.has(item.backup_id)
    )
      invalid();
    ids.add(item.backup_id);
    if (
      item.state !== "unverified" ||
      !time(item.created_at) ||
      typeof item.revision !== "string" ||
      !/^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$/.test(item.revision) ||
      !integer(item.file_count) ||
      !integer(item.total_bytes)
    )
      invalid();
    return {
      backup_id: item.backup_id,
      state: "unverified",
      created_at: item.created_at,
      revision: item.revision,
      file_count: item.file_count,
      total_bytes: item.total_bytes,
    };
  });
}

export async function saveBackupSchedule(
  plan: BackupPlan,
): Promise<BackupSchedule> {
  try {
    const saved = schedule(await request("schedule", "PUT", plan));
    if (
      saved.enabled !== plan.enabled ||
      saved.interval_minutes !== plan.interval_minutes ||
      saved.keep !== plan.keep
    )
      invalid();
    return saved;
  } catch (error) {
    if (
      error instanceof BackupControlError &&
      error.code === "invalid_response"
    )
      throw new BackupControlError("invalid_response", true);
    throw error;
  }
}

export async function requestBackup(): Promise<{
  request_id: string;
  requested_at: string;
}> {
  let row: Record<string, unknown>;
  try {
    row = object(await request("request", "POST", {}));
  } catch (error) {
    if (
      error instanceof BackupControlError &&
      error.code === "invalid_response"
    )
      throw new BackupControlError("invalid_response", true);
    throw error;
  }
  if (
    row.status !== "queued" ||
    row.schema_version !== 1 ||
    !identifier(row.request_id) ||
    !time(row.requested_at)
  )
    throw new BackupControlError("invalid_response", true);
  return { request_id: row.request_id, requested_at: row.requested_at };
}

const python = "/opt/cmh/venv/bin/python";
const maintenance = "-m cloud_memory_hub.backup_maintenance";
const online = `docker compose exec -T hub ${python} ${maintenance}`;
const passphrase = "--passphrase-file /backups/private-passphrase";

function requireVersion(id: string) {
  if (!versionId.test(id)) throw new Error("无效的备份版本编号");
}

function archivePath(id: string, encrypted: boolean) {
  requireVersion(id);
  return `/backups/${id}.cmh.tar${encrypted ? ".enc" : ""}`;
}

export function buildExportCommand(id: string, encrypted = true): string {
  const output = archivePath(id, encrypted);
  return `${online} export --version ${id} --output ${output}${encrypted ? ` --encrypt ${passphrase}` : ""}`;
}

export function buildDrillCommand(id: string, encrypted = true): string {
  const archive = archivePath(id, encrypted);
  return `${online} drill --archive ${archive}${encrypted ? ` ${passphrase}` : ""}`;
}

export function buildRestoreCommand(id: string): string {
  requireVersion(id);
  return `docker compose stop hub && docker compose run --rm --no-deps --entrypoint ${python} hub ${maintenance} restore --writers-stopped --version ${id}`;
}
