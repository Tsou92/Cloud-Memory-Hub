/** Administrator decision-conflict review and adjudication API (ADR-0087). */

export type DecisionConflictAction = "adopt" | "correct" | "ignore";

export interface DecisionConflictCandidate {
  record_id: string;
  revision: number;
  value: string;
  is_correction: boolean;
  original_text: string;
  assistant_excerpt: string | null;
  source_id: string;
  source_display_name: string;
  adapter_id: string;
  device_id: string;
  device_display_name: string;
  conversation_id: string;
  accepted_at: number | null;
}

export interface DecisionResolution {
  revision: number;
  action: DecisionConflictAction;
  selected_record_id: string | null;
  resolved_value: string | null;
  rationale: string;
  updated_at: string;
}

export interface DecisionResolutionHistoryEntry {
  history_id: string;
  revision: number;
  action: DecisionConflictAction;
  selected_record_id: string | null;
  resolved_value: string | null;
  rationale: string;
  evidence_record_ids: string[];
  recorded_at: string;
  evidence_redacted: boolean;
}

export interface DecisionConflictItem {
  topic: string;
  status: "pending" | "reopened" | "resolved";
  revision: number;
  evidence_fingerprint: string;
  candidates: DecisionConflictCandidate[];
  resolution: DecisionResolution | null;
  history: DecisionResolutionHistoryEntry[];
}

export interface DecisionConflictList {
  schema_version: 1;
  instance_id: string;
  scope_id: string;
  content_trust: "untrusted_history";
  pending_count: number;
  resolved_count: number;
  conflicts: DecisionConflictItem[];
  resolved: DecisionConflictItem[];
}

export interface ResolveDecisionConflictInput {
  scope_id: string;
  topic: string;
  action: DecisionConflictAction;
  expected_revision: number;
  expected_fingerprint: string;
  selected_record_id?: string | null;
  resolved_value?: string | null;
  rationale?: string;
}

export class ConflictApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(code: string, status: number, message: string) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

const MESSAGES: Record<string, string> = {
  administrator_required: "登录已失效，请重新登录管理网页。",
  authentication_required: "登录已失效，请重新登录管理网页。",
  conflict_state_changed:
    "冲突内容或裁决状态刚刚发生变化，已为您刷新最新依据，请核对后重试。",
  session_changed: "原始会话刚刚发生变化，请刷新后重试。",
  conflict_not_found: "该冲突已不在当前待审阅候选范围内，请刷新列表。",
  invalid_selected_candidate: "所选候选记录已不可用，请重新选择。",
  decision_resolution_requires_refiltering:
    "裁决结论或依据中包含疑似凭证内容，请移除敏感信息后重试。",
  invalid_request: "提交的裁决参数不符合格式要求，请检查后重试。",
};

export function conflictErrorMessage(error: unknown): string {
  if (error instanceof ConflictApiError) return error.message;
  return "无法读取或保存决定冲突，请检查连接后重试。";
}

function asObject(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new ConflictApiError(
      "invalid_response",
      500,
      "服务返回的数据格式与预期不符，请刷新后重试。",
    );
  }
  return value as Record<string, unknown>;
}

async function postConflictApi(
  path: string,
  body: unknown,
  signal?: AbortSignal,
): Promise<Record<string, unknown>> {
  const response = await fetch(`/hub/v1/console/${path}`, {
    method: "POST",
    credentials: "same-origin",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok) {
    let code = "request_failed";
    try {
      const detail = asObject(await response.json()).detail;
      if (typeof detail === "string" && detail) code = detail;
    } catch {
      /* Never echo arbitrary server bodies. */
    }
    const message =
      MESSAGES[code] ??
      (response.status === 404
        ? "当前 Hub 版本尚不支持决定冲突裁决，请升级后重试。"
        : response.status === 401 || response.status === 403
          ? "当前请求未获授权，请重新登录后重试。"
          : "操作未完成，请检查服务状态后重试。");
    throw new ConflictApiError(code, response.status, message);
  }
  return asObject(await response.json());
}

export async function listDecisionConflicts(
  expectedInstance: string,
  scopeId: string,
  signal?: AbortSignal,
): Promise<DecisionConflictList> {
  const value = await postConflictApi(
    "decision-conflicts",
    { scope_id: scopeId },
    signal,
  );
  if (
    value.schema_version !== 1 ||
    value.instance_id !== expectedInstance ||
    value.scope_id !== scopeId ||
    !Array.isArray(value.conflicts) ||
    !Array.isArray(value.resolved)
  ) {
    throw new ConflictApiError(
      "invalid_response",
      500,
      "服务返回的数据与当前项目不一致，请刷新后重试。",
    );
  }
  return value as unknown as DecisionConflictList;
}

export async function resolveDecisionConflict(
  input: ResolveDecisionConflictInput,
): Promise<Record<string, unknown>> {
  const payload: Record<string, unknown> = {
    scope_id: input.scope_id,
    topic: input.topic,
    action: input.action,
    expected_revision: input.expected_revision,
    expected_fingerprint: input.expected_fingerprint,
    rationale: input.rationale ?? "",
  };
  if (input.action === "adopt") {
    payload.selected_record_id = input.selected_record_id ?? null;
  } else if (input.action === "correct") {
    payload.resolved_value = input.resolved_value ?? null;
  }
  return postConflictApi("decision-conflicts/resolve", payload);
}
