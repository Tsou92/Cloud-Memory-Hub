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

import { t } from "../i18n";

const CONFLICT_MESSAGE_KEYS: Record<string, string> = {
  administrator_required: "errors.conflict.administrator_required",
  authentication_required: "errors.conflict.authentication_required",
  conflict_state_changed: "errors.conflict.conflict_state_changed",
  session_changed: "errors.conflict.session_changed",
  conflict_not_found: "errors.conflict.conflict_not_found",
  invalid_selected_candidate: "errors.conflict.invalid_selected_candidate",
  decision_resolution_requires_refiltering:
    "errors.conflict.decision_resolution_requires_refiltering",
  invalid_request: "errors.conflict.invalid_request",
};

const MESSAGES = new Proxy({} as Record<string, string>, {
  get(_target, prop) {
    if (typeof prop === "string" && Object.hasOwn(CONFLICT_MESSAGE_KEYS, prop)) {
      return t(CONFLICT_MESSAGE_KEYS[prop]);
    }
    return undefined;
  },
});

export function conflictErrorMessage(error: unknown): string {
  if (error instanceof ConflictApiError) {
    if (Object.hasOwn(CONFLICT_MESSAGE_KEYS, error.code)) {
      return t(CONFLICT_MESSAGE_KEYS[error.code]);
    }
    if (error.code === "invalid_response") {
      return t("errors.conflict.invalid_response");
    }
    return error.message;
  }
  return t("errors.conflict.fallback");
}

function asObject(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new ConflictApiError(
      "invalid_response",
      500,
      t("errors.conflict.invalid_response"),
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
        ? t("errors.conflict.endpoint_unsupported")
        : response.status === 401 || response.status === 403
          ? t("errors.conflict.unauthorized")
          : t("errors.conflict.request_failed"));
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
      t("errors.conflict.data_mismatch"),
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
