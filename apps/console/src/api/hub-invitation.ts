/** ADR-0065: invitation secrets stay in memory, never browser storage or query strings. */
import { type Locale, t, translate } from "../i18n";
import { validLabel } from "./hub-pairing";

export function getAgents(locale?: Locale): Record<Agent, string> {
  return {
    installed: translate(locale, "agent.installed"),
    claude: translate(locale, "agent.claude"),
    codex: translate(locale, "agent.codex"),
    antigravity: translate(locale, "agent.antigravity"),
    opencode: translate(locale, "agent.opencode"),
    hermes: translate(locale, "agent.hermes"),
    workbuddy: translate(locale, "agent.workbuddy"),
    cursor: translate(locale, "agent.cursor"),
    windsurf: translate(locale, "agent.windsurf"),
    generic: translate(locale, "agent.generic"),
  };
}

export const agents = {
  installed: "自动检测本机 Agent",
  claude: "Claude Code",
  codex: "Codex",
  antigravity: "T3 Code (Antigravity)",
  opencode: "OpenCode",
  hermes: "Hermes",
  workbuddy: "WorkBuddy",
  cursor: "Cursor",
  windsurf: "Windsurf",
  generic: "其他支持 MCP 的 Agent",
};

export type Agent = keyof typeof agents;

export interface AgentCapability {
  devicePlatforms: string | null;
  projectHooks: boolean;
  history: string;
  hint: string;
}

export function getAgentCapabilities(
  locale?: Locale,
): Record<Agent, AgentCapability> {
  const desktop = translate(locale, "agentCap.desktopPlatforms");
  const macOnly = translate(locale, "agentCap.macOnly");
  const noHistory = translate(locale, "agentCap.noHistory");
  const mcpOnly: AgentCapability = {
    devicePlatforms: null,
    projectHooks: false,
    history: noHistory,
    hint: "",
  };
  return {
    installed: {
      ...mcpOnly,
      devicePlatforms: desktop,
      history: translate(locale, "agentCap.installed.history"),
    },
    claude: {
      devicePlatforms: desktop,
      projectHooks: true,
      history: translate(locale, "agentCap.claude.history"),
      hint: translate(locale, "agentCap.claude.hint"),
    },
    codex: {
      devicePlatforms: desktop,
      projectHooks: true,
      history: translate(locale, "agentCap.codex.history"),
      hint: translate(locale, "agentCap.codex.hint"),
    },
    antigravity: {
      devicePlatforms: macOnly,
      projectHooks: true,
      history: translate(locale, "agentCap.antigravity.history"),
      hint: translate(locale, "agentCap.antigravity.hint"),
    },
    opencode: {
      ...mcpOnly,
      devicePlatforms: desktop,
      projectHooks: true,
      history: translate(locale, "agentCap.opencode.history"),
      hint: translate(locale, "agentCap.opencode.hint"),
    },
    hermes: {
      ...mcpOnly,
      devicePlatforms: desktop,
      history: translate(locale, "agentCap.hermes.history"),
      hint: translate(locale, "agentCap.hermes.hint"),
    },
    workbuddy: {
      ...mcpOnly,
      devicePlatforms: macOnly,
      history: translate(locale, "agentCap.workbuddy.history"),
      hint: translate(locale, "agentCap.workbuddy.hint"),
    },
    cursor: {
      devicePlatforms: desktop,
      projectHooks: true,
      history: translate(locale, "agentCap.cursor.history"),
      hint: translate(locale, "agentCap.cursor.hint"),
    },
    windsurf: {
      ...mcpOnly,
      devicePlatforms: desktop,
      projectHooks: true,
      history: translate(locale, "agentCap.windsurf.history"),
      hint: translate(locale, "agentCap.windsurf.hint"),
    },
    generic: {
      ...mcpOnly,
      hint: translate(locale, "agentCap.generic.hint"),
    },
  };
}

export const agentCapabilities = getAgentCapabilities("zh-CN");

export function agentLabel(agent: Agent, deviceMode: boolean, locale?: Locale) {
  if (deviceMode && agent === "antigravity") {
    return translate(locale, "agent.antigravityDevice");
  }
  return getAgents(locale)[agent];
}

export interface Invitation {
  pairing_id: string;
  invitation_secret: string;
  expires_at: string;
  origin: string;
}

export interface InvitationStatus {
  pairing_id: string;
  scope_id: string;
  state: "pending" | "claimed" | "cancelled" | "expired";
  expires_at: string;
  device_id: string | null;
  source_id: string | null;
}

export interface InvitationProgress {
  version: 1;
  pairing_id: string | null;
}

const uuid =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

const messages: Record<string, string> = {
  administrator_required: "errors.invitation.administrator_required",
  authentication_required: "errors.invitation.authentication_required",
  invalid_request: "errors.invitation.invalid_request",
  unknown_scope: "errors.invitation.unknown_scope",
  pairing_not_found: "errors.invitation.pairing_not_found",
  pairing_unavailable: "errors.invitation.pairing_unavailable",
  pairing_origin_invalid: "errors.invitation.pairing_origin_invalid",
  storage_unavailable: "errors.invitation.storage_unavailable",
  invalid_response: "errors.invitation.invalid_response",
  request_failed: "errors.invitation.request_failed",
};

export class InvitationError extends Error {
  constructor(
    readonly code: string,
    readonly rejected = false,
  ) {
    super(
      Object.hasOwn(messages, code)
        ? t(messages[code])
        : t("errors.invitation.request_failed"),
    );
  }
}

export function invitationMessage(reason: unknown) {
  return reason instanceof InvitationError
    ? t(
        Object.hasOwn(messages, reason.code)
          ? messages[reason.code]
          : "errors.invitation.request_failed",
      )
    : t("errors.invitation.request_failed");
}

function invalid(): never {
  throw new InvitationError("invalid_response");
}

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) invalid();
  return value as Record<string, unknown>;
}

function identity(value: unknown): value is string {
  return typeof value === "string" && uuid.test(value);
}

function date(value: unknown): value is string {
  return typeof value === "string" && Number.isFinite(Date.parse(value));
}

function safeOrigin(value: unknown): string {
  if (
    typeof value !== "string" ||
    !/^[\x21-\x7e]+$/.test(value) ||
    /['"\\]/.test(value)
  )
    invalid();
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    return invalid();
  }
  const loopback =
    url.hostname === "localhost" ||
    url.hostname === "[::1]" ||
    /^127(?:\.\d{1,3}){3}$/.test(url.hostname);
  if (
    !/^https?:\/\/[^/?#]+$/i.test(value) ||
    url.username ||
    url.password ||
    (url.protocol !== "https:" && !(url.protocol === "http:" && loopback))
  )
    invalid();
  return value;
}

async function request(
  path: string,
  signal: AbortSignal,
  body?: unknown,
  endpoint = "/hub/v1/pairings",
): Promise<unknown> {
  const response = await fetch(endpoint + path, {
    method: body === undefined ? "GET" : "POST",
    credentials: "same-origin",
    cache: "no-store",
    signal,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let code: unknown;
    try {
      code = object(await response.json()).detail;
    } catch {
      /* Never expose response text. */
    }
    const known =
      typeof code === "string" && Object.hasOwn(messages, code)
        ? code
        : "request_failed";
    const rejected =
      (response.status === 403 && code === "administrator_required") ||
      (response.status === 422 &&
        ["invalid_request", "unknown_scope"].includes(String(code))) ||
      (response.status === 503 &&
        ["pairing_unavailable", "pairing_origin_invalid"].includes(
          String(code),
        ));
    throw new InvitationError(known, rejected);
  }
  try {
    return await response.json();
  } catch {
    return invalid();
  }
}

export async function createInvitation(
  scope: string | null,
  name: string,
  signal: AbortSignal,
  onIdentity: (id: string) => void,
): Promise<Invitation> {
  if (scope !== null && !identity(scope)) throw new InvitationError("unknown_scope", true);
  const display_name = validLabel(name);
  const row = object(
    scope === null
      ? await request("", signal, { display_name }, "/hub/v1/automatic/pairings")
      : await request("", signal, { display_name, scope_id: scope }),
  );
  if (!identity(row.pairing_id)) invalid();
  if (signal.aborted) throw new DOMException("aborted", "AbortError");
  onIdentity(row.pairing_id);
  const invitationValue = row.invitation_secret;
  if (
    typeof invitationValue !== "string" ||
    !/^[A-Za-z0-9_-]{43}$/.test(invitationValue) ||
    !date(row.expires_at)
  )
    invalid();
  return {
    pairing_id: row.pairing_id,
    invitation_secret: invitationValue,
    expires_at: row.expires_at,
    origin: safeOrigin(row.origin),
  };
}

export async function readInvitation(
  id: string,
  scope: string | null,
  signal: AbortSignal,
  revoke = false,
): Promise<InvitationStatus> {
  if (!identity(id)) invalid();
  const row = object(
    await request(
      `/${id}${revoke ? "/revoke" : ""}`,
      signal,
      revoke ? {} : undefined,
    ),
  );
  if (
    row.pairing_id !== id ||
    !identity(row.scope_id) ||
    (scope === null ? row.automation_mode !== "device" : row.scope_id !== scope) ||
    !["pending", "claimed", "cancelled", "expired"].includes(
      String(row.state),
    ) ||
    !date(row.expires_at) ||
    !(row.device_id === null || identity(row.device_id)) ||
    !(row.source_id === null || identity(row.source_id)) ||
    (row.state === "claimed" &&
      (!identity(row.device_id) || !identity(row.source_id))) ||
    (revoke && row.state !== "cancelled")
  )
    invalid();
  return row as unknown as InvitationStatus;
}

export const invitationKey = (instance: string, scope: string) =>
  `cmh-invitation:${instance}:${scope}`;

export function readInvitationProgress(key: string): InvitationProgress | null {
  const raw = sessionStorage.getItem(key);
  if (raw === null) return null;
  const row = object(JSON.parse(raw));
  if (
    row.version !== 1 ||
    !(row.pairing_id === null || identity(row.pairing_id))
  )
    invalid();
  return { version: 1, pairing_id: row.pairing_id };
}

function shellQuote(value: string): string {
  return `'${value.replaceAll("'", "'\\''")}'`;
}

const unixInstallProgram =
  'umask 077; cmh_file=$(mktemp) || exit 1; trap \'rm -f -- "$cmh_file"\' EXIT; curl -fsSL --proto-redir \'=https\' "$1/hub/install.sh" -o "$cmh_file" || exit $?; set -- --link "$2" --agent "$3"; ';

export function invitationInstructions(
  invitation: Invitation,
  agent: Agent,
  deviceMode = false,
  locale?: Locale,
) {
  const origin = safeOrigin(invitation.origin);
  const mode = deviceMode ? "&mode=device" : "";
  const link = `${origin}/hub/connect#pairing_id=${invitation.pairing_id}&secret=${invitation.invitation_secret}${mode}`;
  const caps = getAgentCapabilities(locale);
  const projectAutomation = !deviceMode && caps[agent].projectHooks;
  const workspaceOption = projectAutomation
    ? 'if [ "$(uname -s)-$(uname -m)" = Darwin-arm64 ]; then set -- "$@" --managed-workspace; fi; '
    : "";
  const program = unixInstallProgram + workspaceOption + 'sh "$cmh_file" "$@"';
  const codexNotice =
    agent === "codex" ? translate(locale, "invite.promptCodex") : "";
  const workspace =
    deviceMode && caps[agent].devicePlatforms
      ? translate(locale, "invite.promptDevice") + codexNotice
      : projectAutomation
        ? translate(locale, "invite.promptProject") + codexNotice
        : "";
  return {
    link,
    prompt:
      translate(locale, "invite.promptHead", {
        agent: agentLabel(agent, deviceMode, locale),
        link,
      }) +
      workspace +
      translate(locale, "invite.promptTail"),
    unix: `sh -c ${shellQuote(program)} cmh-connect ${shellQuote(origin)} ${shellQuote(link)} ${agent}`,
    powershell: `& { $ErrorActionPreference = 'Stop'; $cmhScript = irm -ErrorAction Stop '${origin}/hub/install.ps1'; & ([scriptblock]::Create($cmhScript)) -Link '${link}' -Agent ${agent} }`,
  };
}
