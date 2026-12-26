/** Administrator console transport. Never falls back to Core's local namespace. */
import { isHandoffDocument, type HandoffDocument } from "./history-display";
import { t, translate } from "../i18n";

export interface HubProject {
  scope_id: string;
  display_name: string;
}

export interface HubBootstrap {
  schema_version: 1;
  mode: "hub";
  product: "Cloud Memory Hub";
  instance_id: string;
  version: string | null;
  build_revision: string | null;
  features: string[];
  projects: HubProject[];
  next_offset: number | null;
  global_scope: HubProject;
  preview?: "ui-copy-synthetic";
}

export interface HubSource {
  source_id: string;
  device_id: string;
  scope_id: string;
  display_name: string;
  adapter_id: string;
  status: string;
  device_display_name: string;
  device_status: string;
  /** Unix seconds of the last accepted upload; absent when it cannot be proven. */
  last_accepted_at?: number | null;
  /** True when Hub has a visible conversation receipt for this source. */
  conversation_received?: boolean;
}

export interface HubSummary {
  scope: HubProject;
  sources: HubSource[];
  sources_total: number;
  next_offset: number | null;
  visible_memory_total: number | null;
  visible_history_total: number | null;
}

export interface LatestHandoff {
  record_id: string;
  accepted_at: number | null;
  document: HandoffDocument;
}

export interface HubDashboardMemories {
  state: "ready" | "unavailable";
  visible_total: number | null;
}

export interface HubDashboardDistillation {
  state: "ready" | "unavailable";
  pending: number;
  running: number;
  completed: number;
  failed: number;
  unknown: number;
}

export interface HubDashboardData {
  schema_version: 1;
  instance_id: string;
  scope_id: string;
  generated_at: string;
  statistics: {
    device_connections: number;
    agent_connections: number;
    shared_records: number;
    handoffs: number;
  };
  computers?: {
    authorized: number;
    unassigned_connections: number;
  };
  record_types: {
    kind: "conversation" | "remember" | "handoff" | "other";
    label: string;
    count: number;
  }[];
  daily_activity: { date: string; count: number }[];
  activity_timezone: "UTC";
  activity_state: "ready" | "unavailable";
  missing_timestamps: number;
  memories?: HubDashboardMemories;
  distillation?: HubDashboardDistillation;
}

export interface HubItem {
  record_id: string;
  kind: "memory" | "history";
  content: string;
  content_offset: number;
  next_content_offset: number | null;
  layer: string | null;
  agent_id: string;
  session_id: string | null;
  source: string | null;
  source_raw_ids: string[];
  references_truncated?: boolean;
  memory_at: number | null;
}

export type HubReadOperation =
  | "memory-list"
  | "memory-get"
  | "memory-search"
  | "history-list"
  | "history-search"
  | "history-get";

export interface HubPage {
  items: HubItem[];
  next_offset: number | null;
  candidate_limit_reached: boolean;
}

export class HubError extends Error {}

const errorKeys: Record<string, string> = {
  administrator_required: "errors.hub.administrator_required",
  authentication_required: "errors.hub.authentication_required",
  console_scope_not_found: "errors.hub.console_scope_not_found",
  console_handoff_busy: "errors.hub.console_handoff_busy",
  record_not_found: "errors.hub.record_not_found",
  read_busy: "errors.hub.read_busy",
  read_unavailable: "errors.hub.read_unavailable",
  query_requires_refiltering: "errors.hub.query_requires_refiltering",
  memory_answer_provider_unsupported: "errors.hub.memory_answer_provider_unsupported",
  memory_answer_model_unavailable: "errors.hub.memory_answer_model_unavailable",
  memory_answer_model_failed: "errors.hub.memory_answer_model_failed",
  memory_answer_model_secret_unavailable: "errors.hub.memory_answer_model_secret_unavailable", // pragma: allowlist secret
  memory_answer_invalid_model_output: "errors.hub.memory_answer_invalid_model_output",
  memory_answer_invalid_citation: "errors.hub.memory_answer_invalid_citation",
  memory_answer_context_changed: "errors.hub.memory_answer_context_changed",
  memory_answer_generation_not_authorized: "errors.hub.memory_answer_generation_not_authorized",
  memory_answer_failed: "errors.hub.memory_answer_failed",
  memory_not_editable: "errors.hub.memory_not_editable",
  invalid_request: "errors.hub.invalid_request",
};

export function hubErrorCodeMessage(code: unknown, fallback: string): string {
  return typeof code === "string" && Object.hasOwn(errorKeys, code)
    ? t(errorKeys[code])
    : fallback;
}

export function hubErrorMessage(error: unknown): string {
  return error instanceof HubError ? error.message : t("errors.hub.read_failed");
}

export function isAuthExpiredError(message: string): boolean {
  const keys = [
    "errors.hub.administrator_required",
    "errors.hub.unauthorized",
    "errors.credential.authentication_required",
  ];
  return keys.some(
    (key) =>
      message === translate("zh-CN", key) || message === translate("en", key),
  );
}

function invalid(): never {
  throw new HubError(t("errors.hub.invalid_response"));
}

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) invalid();
  return value as Record<string, unknown>;
}

function cursor(value: unknown): value is number | null {
  return value === null || (Number.isSafeInteger(value) && Number(value) >= 0);
}

function project(value: unknown): HubProject {
  const row = object(value);
  if (
    typeof row.scope_id !== "string" ||
    !row.scope_id ||
    typeof row.display_name !== "string"
  )
    invalid();
  return row as unknown as HubProject;
}

async function request(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<unknown> {
  const response = await fetch(`/hub/v1/console/${path}`, {
    method: body === undefined ? "GET" : "POST",
    credentials: "same-origin",
    cache: "no-store",
    headers:
      body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
  if (!response.ok) {
    let code: unknown;
    try {
      code = object(await response.json()).detail;
    } catch {
      /* Never echo a server body. */
    }
    throw new HubError(
      hubErrorCodeMessage(
        code,
        response.status === 404
          ? t("errors.hub.endpoint_unsupported")
          : response.status === 401 || response.status === 403
            ? t("errors.hub.unauthorized")
            : t("errors.hub.request_failed"),
      ),
    );
  }
  try {
    return await response.json();
  } catch {
    return invalid();
  }
}

export async function getHubBootstrap(
  offset = 0,
  signal?: AbortSignal,
): Promise<HubBootstrap> {
  const value = object(
    await request(`bootstrap?limit=50&offset=${offset}`, undefined, signal),
  );
  if (
    value.schema_version !== 1 ||
    value.mode !== "hub" ||
    value.product !== "Cloud Memory Hub" ||
    typeof value.instance_id !== "string" ||
    !Array.isArray(value.projects) ||
    !Array.isArray(value.features) ||
    !value.features.every((v) => typeof v === "string") ||
    !cursor(value.next_offset) ||
    !(value.version === null || typeof value.version === "string") ||
    !(value.build_revision === null || typeof value.build_revision === "string")
  )
    invalid();
  value.projects.forEach(project);
  if (project(value.global_scope).scope_id !== "global") invalid();
  return value as unknown as HubBootstrap;
}

export async function getHubSummary(
  instance: string,
  scope: string,
  offset = 0,
  signal?: AbortSignal,
): Promise<HubSummary> {
  const value = object(
    await request("summary", { scope_id: scope, limit: 10, offset }, signal),
  );
  if (
    value.schema_version !== 1 ||
    value.instance_id !== instance ||
    project(value.scope).scope_id !== scope ||
    !Array.isArray(value.sources) ||
    !cursor(value.next_offset) ||
    !Number.isSafeInteger(value.sources_total) ||
    !cursor(value.visible_memory_total) ||
    !cursor(value.visible_history_total)
  )
    invalid();
  for (const raw of value.sources) {
    const row = object(raw);
    if (
      row.scope_id !== scope ||
      ![
        "source_id",
        "device_id",
        "display_name",
        "adapter_id",
        "status",
        "device_display_name",
        "device_status",
      ].every((key) => typeof row[key] === "string")
    )
      invalid();
    if (
      row.last_accepted_at !== undefined &&
      row.last_accepted_at !== null &&
      !Number.isSafeInteger(row.last_accepted_at)
    )
      invalid();
    if (
      row.conversation_received !== undefined &&
      typeof row.conversation_received !== "boolean"
    )
      invalid();
  }
  return value as unknown as HubSummary;
}

export async function getLatestHandoff(
  instance: string,
  scope: string,
  signal?: AbortSignal,
): Promise<LatestHandoff | null> {
  const value = object(
    await request("latest-handoff", { scope_id: scope }, signal),
  );
  if (
    value.schema_version !== 1 ||
    value.instance_id !== instance ||
    value.scope_id !== scope ||
    value.content_trust !== "untrusted_history"
  ) invalid();
  if (value.handoff === null) return null;
  const { record_id, accepted_at, document } = object(value.handoff);
  if (
    typeof record_id !== "string" ||
    !/^cmhe:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(record_id) ||
    !cursor(accepted_at) ||
    !isHandoffDocument(document)
  ) invalid();
  return { record_id, accepted_at, document };
}

export async function getHubDashboard(
  instance: string,
  scope: string,
  signal?: AbortSignal,
): Promise<HubDashboardData> {
  const value = object(await request("dashboard", { scope_id: scope }, signal));
  const statistics = object(value.statistics);
  const count = (number: unknown) =>
    Number.isSafeInteger(number) && Number(number) >= 0;
  const recordKinds = new Set(["conversation", "remember", "handoff", "other"]);
  if (
    value.schema_version !== 1 ||
    value.instance_id !== instance ||
    value.scope_id !== scope ||
    typeof value.generated_at !== "string" ||
    !/(?:Z|\+00:00)$/.test(value.generated_at) ||
    !Number.isFinite(Date.parse(value.generated_at)) ||
    ![
      "device_connections",
      "agent_connections",
      "shared_records",
      "handoffs",
    ].every((key) => count(statistics[key])) ||
    !Array.isArray(value.record_types) ||
    value.record_types.length !== 4 ||
    !Array.isArray(value.daily_activity) ||
    value.activity_timezone !== "UTC" ||
    !["ready", "unavailable"].includes(String(value.activity_state)) ||
    !count(value.missing_timestamps)
  )
    invalid();
  if (value.computers !== undefined) {
    const computers = object(value.computers);
    if (!count(computers.authorized) || !count(computers.unassigned_connections))
      invalid();
  }
  if (value.memories !== undefined) {
    const memories = object(value.memories);
    if (
      memories.state === "ready"
        ? !count(memories.visible_total)
        : memories.state === "unavailable"
          ? memories.visible_total !== null
          : true
    )
      invalid();
  }
  if (value.distillation !== undefined) {
    const distillation = object(value.distillation);
    const states = ["pending", "running", "completed", "failed", "unknown"];
    if (
      (distillation.state !== "ready" && distillation.state !== "unavailable") ||
      !states.every((key) => count(distillation[key])) ||
      (distillation.state === "unavailable" &&
        states.some((key) => distillation[key] !== 0))
    )
      invalid();
  }
  for (const entry of value.record_types) {
    const row = object(entry);
    if (
      typeof row.kind !== "string" ||
      !recordKinds.delete(row.kind) ||
      typeof row.label !== "string" ||
      !count(row.count)
    )
      invalid();
  }
  if (
    value.activity_state === "ready"
      ? value.daily_activity.length !== 7 || value.missing_timestamps !== 0
      : value.daily_activity.length !== 0 || value.missing_timestamps === 0
  )
    invalid();
  let previous = "";
  for (const entry of value.daily_activity) {
    const row = object(entry);
    if (
      typeof row.date !== "string" ||
      !/^\d{4}-\d{2}-\d{2}$/.test(row.date) ||
      !Number.isFinite(Date.parse(row.date)) ||
      (previous !== "" &&
        Date.parse(row.date) - Date.parse(previous) !== 86400000) ||
      new Date(row.date).toISOString().slice(0, 10) !== row.date ||
      !count(row.count)
    )
      invalid();
    previous = row.date;
  }
  if (
    value.activity_state === "ready" &&
    previous !== value.generated_at.slice(0, 10)
  )
    invalid();
  return value as unknown as HubDashboardData;
}

export async function readHub(
  instance: string,
  scope: string,
  operation: HubReadOperation,
  parameters: Record<string, unknown> = {},
  signal?: AbortSignal,
): Promise<HubPage> {
  const value = object(
    await request(
      `read/${operation}`,
      { ...parameters, scope_id: scope },
      signal,
    ),
  );
  if (
    value.schema_version !== 1 ||
    value.authority !== "administrator" ||
    value.instance_id !== instance ||
    value.scope_id !== scope ||
    value.operation !== operation ||
    value.content_trust !== "untrusted_history" ||
    !Array.isArray(value.items) ||
    value.items.length > 10 ||
    value.returned_count !== value.items.length ||
    !cursor(value.next_offset) ||
    typeof value.candidate_limit_reached !== "boolean"
  )
    invalid();
  const kind = operation.startsWith("history-") ? "history" : "memory";
  for (const raw of value.items) {
    const item = object(raw);
    if (
      item.kind !== kind ||
      typeof item.record_id !== "string" ||
      typeof item.content !== "string" ||
      !cursor(item.content_offset) ||
      item.content_offset === null ||
      !cursor(item.next_content_offset) ||
      typeof item.agent_id !== "string" ||
      !(item.layer === null || typeof item.layer === "string") ||
      !(item.source === null || typeof item.source === "string") ||
      !(item.session_id === null || typeof item.session_id === "string") ||
      !Array.isArray(item.source_raw_ids) ||
      !item.source_raw_ids.every((v) => typeof v === "string") ||
      ("references_truncated" in item &&
        typeof item.references_truncated !== "boolean") ||
      !cursor(item.memory_at)
    )
      invalid();
    if (
      operation.endsWith("-get") &&
      (item.record_id !== parameters.record_id ||
        item.content_offset !== (parameters.content_offset ?? 0))
    )
      invalid();
  }
  if (operation.endsWith("-get") && value.items.length !== 1) invalid();
  return value as unknown as HubPage;
}

export async function correctHubMemory(
  scope: string,
  recordId: string,
  content: string,
): Promise<{ record_id: string; content: string }> {
  const value = object(
    await request("correct", { scope_id: scope, record_id: recordId, content }),
  );
  if (
    value.schema_version !== 1 ||
    value.scope_id !== scope ||
    value.record_id !== recordId ||
    typeof value.content !== "string" ||
    value.state !== "corrected"
  )
    invalid();
  return { record_id: recordId, content: value.content };
}

export async function getAllHubSources(
  instance: string,
  scope: string,
  signal?: AbortSignal,
): Promise<HubSource[]> {
  const seen = new Map<string, HubSource>();
  let offset = 0;
  for (let pageIndex = 0; pageIndex < 100; pageIndex += 1) {
    const page = await getHubSummary(instance, scope, offset, signal);
    for (const source of page.sources) {
      if (!seen.has(source.source_id)) seen.set(source.source_id, source);
    }
    if (page.next_offset === null) return [...seen.values()];
    if (page.next_offset <= offset) invalid();
    offset = page.next_offset;
  }
  throw new HubError(t("errors.hub.sources_limit"));
}
