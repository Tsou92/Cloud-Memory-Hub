import type { PairDevice, PairSource } from "./hub-pairing";

export type CaptureCheck = "verified" | "missing" | "error";
export type AgentCheckTarget = { sourceId: string; side: "send" | "receive" };
export type AgentCheckResult = { upload: CaptureCheck } | { readback: true };
export type AgentCheckEvidence = { upload?: CaptureCheck; readback?: true };

export function agentCheckAccess(source: PairSource, device: PairDevice | undefined, scope: string) {
  const grant = device?.status === "active" && source.status === "active" && source.scope_id === scope
    ? device.grants.find((item) => item.scope_id === scope)
    : undefined;
  const upload = grant?.permissions.includes("events:write") ?? false;
  const receive = Boolean(grant?.permissions.includes("history:read") && grant.permissions.includes("memory:read"));
  return { upload, receive };
}

export function agentCheckKey(instance: string, scope: string, device: PairDevice, source: PairSource) {
  return `cmh-agent-diagnostics:v1:${instance}:${scope}:${device.device_id}:${device.revision}:${source.source_id}:${source.revision}`;
}

export function readAgentCheck(key: string): AgentCheckEvidence {
  try {
    const upload = localStorage.getItem(key + ":upload");
    const evidence: AgentCheckEvidence = {};
    if (upload === "verified" || upload === "missing" || upload === "error") {
      evidence.upload = upload;
    }
    if (localStorage.getItem(key + ":readback") === "confirmed") evidence.readback = true;
    return evidence;
  } catch {
    return {};
  }
}

export function saveAgentCheck(key: string, result: AgentCheckResult) {
  try {
    if ("upload" in result) localStorage.setItem(key + ":upload", result.upload);
    else localStorage.setItem(key + ":readback", "confirmed");
  } catch {
    // Unavailable browser storage still permits diagnostic feedback on this page.
  }
}
