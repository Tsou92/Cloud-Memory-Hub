export const activeUpdatePhases = new Set([
  "queued", "preparing", "switching", "checking", "restoring",
]);

export interface UpdateJob {
  id: string;
  target: string;
  phase: string;
  error?: string | null;
}

export interface UpdateStatus {
  current: string;
  latest: string | null;
  checked_at: number | null;
  check_state: "checked" | "unavailable";
  update_available: boolean;
  managed: boolean;
  job: UpdateJob | null;
}

export class UpdateRequestError extends Error {
  constructor(readonly status: number) {
    super("update_request_failed");
  }
}

async function request(path: string, options: RequestInit = {}): Promise<unknown> {
  const response = await fetch(`/hub/v1/updates/${path}`, {
    credentials: "same-origin",
    cache: "no-store",
    ...options,
  });
  if (!response.ok) throw new UpdateRequestError(response.status);
  return response.json();
}

function isJob(value: unknown): value is UpdateJob {
  if (!value || typeof value !== "object") return false;
  const job = value as Partial<UpdateJob>;
  return typeof job.id === "string" && typeof job.target === "string" && typeof job.phase === "string";
}

export async function getUpdateStatus(signal: AbortSignal, refresh: boolean): Promise<UpdateStatus> {
  const value = await request(refresh ? "status?refresh=1" : "status", { signal });
  if (!value || typeof value !== "object") throw new UpdateRequestError(502);
  const status = value as Partial<UpdateStatus>;
  if (
    typeof status.current !== "string" ||
    (status.latest !== null && typeof status.latest !== "string") ||
    (status.checked_at !== null && typeof status.checked_at !== "number") ||
    typeof status.update_available !== "boolean" ||
    typeof status.managed !== "boolean" ||
    (status.check_state !== "checked" && status.check_state !== "unavailable") ||
    (status.job !== null && !isJob(status.job))
  ) {
    throw new UpdateRequestError(502);
  }
  return status as UpdateStatus;
}

export async function requestUpdate(target: string): Promise<UpdateJob> {
  const job = await request("request", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target }),
    signal: AbortSignal.timeout(20000),
  });
  if (!isJob(job)) throw new UpdateRequestError(502);
  return job;
}
