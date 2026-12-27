"""Public installation instructions; invitations are consumed only by claim."""

import base64
import hashlib
import html
import json
import re
import shlex
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files

from starlette.responses import HTMLResponse, Response

from cloud_memory_hub.web_i18n import (
    DEFAULT_LOCALE,
    connect_client_messages,
    normalize_locale,
    translate,
)

PUBLIC_CONNECT_PATHS = frozenset(
    {
        "/hub/connect",
        "/hub/connect.py",
        "/hub/install.sh",
        "/hub/install.ps1",
        "/hub/assets/hub-orb-v1.png",
    }
)


def _client_release_tag():
    try:
        release = version("cloud-memory-hub")
    except PackageNotFoundError:
        return None
    return f"v{release}" if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", release) else None


PAGE = """<!doctype html><html lang="__LANG__"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title><style>__STYLE__</style>
<main><div class="topbar"><div class="orb" aria-hidden="true"></div>
<div class="lang-switch" role="group" aria-label="__LANG_SWITCH_LABEL__">
<button type="button" id="lang-zh" aria-pressed="__ZH_PRESSED__">中文</button>
<button type="button" id="lang-en" aria-pressed="__EN_PRESSED__">EN</button>
</div></div>
<h1 id="heading">__HEADING__</h1>
<p id="intro1">__INTRO1__</p>
<p id="intro2">__INTRO2__</p>
<p id="notice" role="status">__NOTICE__</p>
<label for="agent" id="agent-label">__AGENT_LABEL__</label>
<select id="agent"><option value="claude">Claude Code</option><option value="codex">Codex</option>
<option id="agent-antigravity" value="antigravity">T3 Code (Antigravity)</option>
<option value="opencode">OpenCode</option><option value="hermes">Hermes</option>
<option value="workbuddy">WorkBuddy</option><option value="cursor">Cursor</option>
<option value="windsurf">Windsurf</option>
<option id="agent-generic" value="generic">__AGENT_GENERIC__</option></select>
<h2 id="method1-heading">__METHOD1_HEADING__</h2>
<p id="method1-desc">__METHOD1_DESC__</p>
<textarea id="prompt" rows="5" readonly></textarea>
<button id="copy-prompt">__COPY_PROMPT__</button>
<h2 id="method2-heading">__METHOD2_HEADING__</h2>
<label for="platform" id="platform-label">__PLATFORM_LABEL__</label>
<select id="platform"><option id="platform-unix" value="unix">__PLATFORM_UNIX__</option>
<option id="platform-windows" value="windows">__PLATFORM_WINDOWS__</option></select>
<p id="automation-capability"></p>
<textarea id="command" rows="5" readonly></textarea>
<button id="copy-command">__COPY_COMMAND__</button>
<p id="reload-hint">__RELOAD_HINT__</p>
<h2 id="handoff-heading">__HANDOFF_HEADING__</h2><p id="handoff-desc">__HANDOFF_DESC__</p>
<details><summary id="details-summary">__DETAILS_SUMMARY__</summary>
<p id="details-p1">__DETAILS_P1__</p>
<p id="details-p2">__DETAILS_P2__</p>
</details><p><a id="back-admin" href="/">__BACK_ADMIN__</a></p></main>
<script>__SCRIPT__</script></html>"""

STYLE = (
    ":root{color-scheme:dark}*{box-sizing:border-box}"
    "body{font:15px/1.7 system-ui,-apple-system,'PingFang SC',sans-serif;"
    "color:#f3f4fc;background:radial-gradient(ellipse at 72% 0,#262640 0,transparent 55%),"
    "#0c1020;margin:0;padding:40px 20px}"
    "main{max-width:800px;margin:auto;overflow-wrap:anywhere;background:"
    "linear-gradient(145deg,#222840e8,#151a2de8);border:1px solid #a0a6dc26;"
    "border-radius:22px;padding:40px;box-shadow:0 28px 90px #03061066}"
    ".topbar{display:flex;align-items:center;justify-content:space-between;"
    "gap:16px;margin-bottom:20px;flex-wrap:wrap}"
    ".orb{width:54px;height:54px;background:url('/brand-icon.svg') center/contain no-repeat}"
    ".lang-switch{display:inline-flex;gap:4px;padding:3px;border-radius:999px;"
    "background:#101528;border:1px solid #a0a6dc3b}"
    ".lang-switch button{margin-top:0;padding:4px 12px;border-radius:999px;"
    "font-size:12px;font-weight:600;border:1px solid transparent;background:transparent;"
    "color:#b4b8d0;width:auto}"
    ".lang-switch button[aria-pressed='true']"
    "{background:#7775dc55;color:#fff;border-color:#c8bcff55}"
    "h1{font-size:28px;line-height:1.35;letter-spacing:-.02em;margin:0 0 20px}"
    "h2{font-size:20px;margin-top:32px}p,li{color:#b4b8d0}"
    "label{display:block;color:#e4e5f4;margin:16px 0 8px;font-weight:600}"
    "textarea,select{font:inherit;color:#f3f4fc;background:#101528;"
    "border:1px solid #a0a6dc3b;border-radius:10px;padding:12px;max-width:100%}"
    "textarea{width:100%;resize:vertical;font-size:13px}"
    "button{font:inherit;cursor:pointer;color:white;border:1px solid #c8bcff55;"
    "background:linear-gradient(120deg,#7775dc,#9b80e5);border-radius:10px;"
    "padding:10px 20px;max-width:100%;margin-top:12px;font-weight:600}"
    "button:hover{filter:brightness(1.12)}button:disabled{opacity:.45;cursor:not-allowed}"
    "button:focus-visible,select:focus-visible,textarea:focus-visible,summary:focus-visible"
    "{outline:2px solid #c5afff;outline-offset:3px}"
    "#notice{padding:12px 16px;border:1px solid #a78bfa33;background:#a78bfa12;"
    "border-radius:10px;color:#ddd3ff}details{border-top:1px solid #a0a6dc26;"
    "margin-top:32px;padding-top:20px}summary{cursor:pointer;color:#c9b8ff}"
    "@media(max-width:600px){body{padding:16px 12px}main{padding:24px 20px}"
    "h1{font-size:23px}button,select{width:100%}.lang-switch button{width:auto}}"
)


# Hub requests may retry directly, without altering proxy handling for public downloads.
HUB_SHELL_FETCH = r"""cmh_hub_request() {
  cmh_hub_url=$1; cmh_hub_output=$2; shift 2
  cmh_hub_code=$(curl -q --fail --silent --proto '=http,https' \
    --connect-timeout 15 --max-time 180 --write-out '%{http_code}' \
    "$@" "$cmh_hub_url" -o "$cmh_hub_output") || return 1
  case "$cmh_hub_code" in 2??) [ -s "$cmh_hub_output" ] ;; *) return 1 ;; esac
}
cmh_fetch_hub() {
  case "$1" in http://*) cmh_hub_request "$1" "$2" --noproxy '*' && return 0 ;; esac
  case "$1" in https://*)
  cmh_hub_request "$1" "$2" && return 0
  if cmh_hub_request "$1" "$2" --noproxy '*'; then
    printf '%s\n' '已为本次 Hub 下载绕过代理；其他下载仍沿用原代理设置。' >&2
    return 0
  fi
  esac
  printf '%s\n' \
    '无法下载连接组件。请先确认 NAS 服务可访问；使用 Tailscale 时也要确认已连接。' \
    '如用局域网或 Tailscale，在 Clash/Shadowrocket 为服务的精确域名添加 DIRECT 规则。' \
    '如 Hub 必须通过代理访问，请检查代理节点和规则。然后重新打开 Agent，重试并验证 MCP 连接。' \
    '排查指南：https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/proxy-and-network.md' >&2
  return 1
}
"""

HUB_POWERSHELL_FETCH = r"""function Get-CmhHubFile {
    param([string]$Uri, [string]$OutFile)
    $cmhParameters = @{
        UseBasicParsing = $true; Uri = $Uri; OutFile = $OutFile
        TimeoutSec = 180; MaximumRedirection = 0; ErrorAction = 'Stop'; PassThru = $true
    }
    if (([Uri]$Uri).Scheme -eq 'https') {
        try {
            if ($PSVersionTable.PSVersion.Major -lt 6) {
                # PS 5.1 needs explicit environment proxy support; no system settings change.
                $cmhHost = ([Uri]$Uri).DnsSafeHost.Trim([char[]]'[]').ToLowerInvariant()
                $cmhBypass = $false
                $cmhNoProxy = [Environment]::GetEnvironmentVariable('no_proxy')
                foreach ($cmhEntry in ($cmhNoProxy -split ',')) {
                    $cmhEntry = $cmhEntry.Trim().ToLowerInvariant()
                    if ($cmhEntry -eq '*') { $cmhBypass = $true; break }
                    if ($cmhEntry -match '^(?:\[([^]]+)\]|([^:]+))(?::([0-9]+))?$') {
                        $cmhEntryHost = if ($Matches[1]) { $Matches[1] } else { $Matches[2] }
                        $cmhEntryPort = $Matches[3]
                        $cmhEntryHost = $cmhEntryHost.TrimStart('.')
                        if ($cmhEntryHost -and
                            (!$cmhEntryPort -or [int]$cmhEntryPort -eq ([Uri]$Uri).Port) -and
                            ($cmhHost -eq $cmhEntryHost -or
                             $cmhHost.EndsWith('.' + $cmhEntryHost))) { $cmhBypass = $true }
                    }
                }
                if ($cmhBypass) { throw 'environment_proxy_bypassed' }
                $cmhProxyValue = $null
                foreach ($cmhName in @('https_proxy','HTTPS_PROXY','all_proxy','ALL_PROXY')) {
                    $cmhProxyValue = [Environment]::GetEnvironmentVariable($cmhName)
                    if ($cmhProxyValue) { break }
                }
                if ($cmhProxyValue) {
                    $cmhProxy = [Uri]$cmhProxyValue
                    $cmhParameters.Proxy = $cmhProxy.Scheme + '://' + $cmhProxy.Authority
                    if ($cmhProxy.UserInfo) {
                        $cmhParts = $cmhProxy.UserInfo.Split(':', 2)
                        $cmhUsername = [Uri]::UnescapeDataString($cmhParts[0])
                        $cmhPassword = [Security.SecureString]::new()
                        if ($cmhParts.Count -gt 1 -and $cmhParts[1]) {
                            $cmhPassword = ConvertTo-SecureString -AsPlainText -Force -String (
                                [Uri]::UnescapeDataString($cmhParts[1]))
                        }
                        $cmhParameters.ProxyCredential =
                            [Management.Automation.PSCredential]::new($cmhUsername, $cmhPassword)
                    }
                }
            }
            $cmhResponse = Invoke-WebRequest @cmhParameters
            if ([int]$cmhResponse.StatusCode -ge 200 -and
                [int]$cmhResponse.StatusCode -lt 300 -and
                (Get-Item -LiteralPath $OutFile).Length -gt 0) { return }
        } catch { }
    }
    try {
        if ((Get-Command Invoke-WebRequest).Parameters.ContainsKey('NoProxy')) {
            $cmhParameters.NoProxy = $true
            $cmhResponse = Invoke-WebRequest @cmhParameters
            if ([int]$cmhResponse.StatusCode -lt 200 -or
                [int]$cmhResponse.StatusCode -ge 300 -or
                (Get-Item -LiteralPath $OutFile).Length -eq 0) { throw 'hub_status_invalid' }
        } else {
            # Windows PowerShell 5.1: disable the proxy on this request only.
            $cmhRequest = [Net.HttpWebRequest]::Create([Uri]$Uri)
            $cmhRequest.Proxy = $null
            $cmhRequest.AllowAutoRedirect = $false
            $cmhRequest.Timeout = 180000
            $cmhRequest.ReadWriteTimeout = 180000
            $cmhResponse = $null; $cmhInput = $null; $cmhOutput = $null
            try {
                $cmhResponse = $cmhRequest.GetResponse()
                if ([int]$cmhResponse.StatusCode -lt 200 -or
                [int]$cmhResponse.StatusCode -ge 300) { throw 'hub_status_invalid' }
                $cmhInput = $cmhResponse.GetResponseStream()
                $cmhOutput = [IO.File]::Open($OutFile, [IO.FileMode]::Create,
                    [IO.FileAccess]::Write, [IO.FileShare]::None)
                $cmhInput.CopyTo($cmhOutput)
                if ($cmhOutput.Length -eq 0 -or
                    ($cmhResponse.ContentLength -ge 0 -and
                     $cmhOutput.Length -ne $cmhResponse.ContentLength)) {
                    throw 'hub_download_incomplete'
                }
                $cmhOutput.Flush($true)
            } finally {
                if ($cmhOutput) { $cmhOutput.Dispose() }
                if ($cmhInput) { $cmhInput.Dispose() }
                if ($cmhResponse) { $cmhResponse.Dispose() }
            }
        }
        return
    } catch {
        [Console]::Error.WriteLine(
            ('无法下载连接组件。请先确认 NAS 服务可访问；使用 Tailscale 时也要确认已连接。' +
            '如用局域网或 Tailscale，在 Clash/Shadowrocket 为服务的精确域名添加 DIRECT 规则。' +
            '如 Hub 必须通过代理访问，请检查代理节点和规则。' +
            '然后重新打开 Agent，重试并验证 MCP 连接。排查指南：' +
            'https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/proxy-and-network.md'))
        throw 'cmh_hub_download_failed'
    }
}
"""

SCRIPT = r"""'use strict';
const origin = __ORIGIN__;
const MESSAGES = __MESSAGES__;
let lang = __INITIAL_LANG__;
const fragment = new URLSearchParams(location.hash.slice(1));
const id = fragment.get('pairing_id');
const secret = fragment.get('secret');
const deviceMode = fragment.get('mode') === 'device';
const valid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(id || '')
  && /^[A-Za-z0-9_-]{43}$/.test(secret || '')
  && [...fragment.keys()].length === (deviceMode ? 3 : 2);
const link = valid ? origin + '/hub/connect#pairing_id=' + id + '&secret=' + secret
  + (deviceMode ? '&mode=device' : '') : '';
// Keep the invitation in this page's memory only, never in browser storage.
history.replaceState(null, '', location.pathname);
const byId = (id) => document.getElementById(id);
const shellQuote = (s) => "'" + s.replaceAll("'", "'\\''") + "'";
const psQuote = (s) => "'" + s.replaceAll("'", "''") + "'";
const msg = () => MESSAGES[lang] || MESSAGES['zh-CN'];
if (navigator.userAgent.includes('Windows')) byId('platform').value = 'windows';
let autoOption = null;
if (deviceMode) {
  autoOption = new Option(msg().agent_auto, 'installed', true, true);
  byId('agent').prepend(autoOption);
  byId('agent').append(new Option('DeepSeek Harness', 'dsh'));
  byId('agent-antigravity').textContent = 'Antigravity';
}
function setAria(el, attr, value) {
  if (el && typeof el.setAttribute === 'function') el.setAttribute(attr, value);
}
function applyLocale() {
  const m = msg();
  if (document.documentElement) document.documentElement.lang = lang;
  document.title = m.title;
  setAria(byId('lang-zh'), 'aria-pressed', String(lang === 'zh-CN'));
  setAria(byId('lang-en'), 'aria-pressed', String(lang === 'en'));
  const group = typeof document.querySelector === 'function'
    ? document.querySelector('.lang-switch')
    : null;
  setAria(group, 'aria-label', m['lang.switch_label']);
  const textMap = {
    heading: m.heading,
    intro1: m.intro1,
    intro2: m.intro2,
    'agent-label': m.agent_label,
    'agent-generic': m.agent_generic,
    'method1-heading': m.method1_heading,
    'method1-desc': m.method1_desc,
    'copy-prompt': m.copy_prompt,
    'method2-heading': m.method2_heading,
    'platform-label': m.platform_label,
    'platform-unix': m.platform_unix,
    'platform-windows': m.platform_windows,
    'copy-command': m.copy_command,
    'reload-hint': m.reload_hint,
    'handoff-heading': m.handoff_heading,
    'handoff-desc': m.handoff_desc,
    'details-summary': m.details_summary,
    'details-p1': m.details_p1,
    'details-p2': m.details_p2,
    'back-admin': m.back_admin,
  };
  for (const [elId, value] of Object.entries(textMap)) {
    const el = byId(elId);
    if (el) el.textContent = value;
  }
  if (autoOption) autoOption.text = m.agent_auto;
  byId('notice').textContent = valid
    ? (deviceMode ? m.notice_device : m.notice_project)
    : m.notice_invalid;
}
function render() {
  const m = msg();
  const agent = byId('agent').value;
  const windows = byId('platform').value === 'windows';
  const projectAutomation = !deviceMode
    && ['claude', 'codex', 'antigravity', 'opencode', 'cursor', 'windsurf'].includes(agent);
  const deviceAgents = [
    'installed', 'claude', 'codex', 'opencode', 'hermes', 'workbuddy',
    'antigravity', 'dsh', 'cursor', 'windsurf',
  ];
  const deviceAutomation = deviceMode && deviceAgents.includes(agent)
    && (!windows || agent !== 'workbuddy');
  const capability = deviceAutomation
    ? (windows ? 'Windows x64' : 'Apple Silicon Mac')
      + (agent === 'windsurf' ? m.cap_windsurf_suffix : m.cap_device_suffix)
      + (agent === 'dsh' ? m.cap_dsh_extra : '')
    : projectAutomation && !windows
      ? m.cap_project
      : m.cap_mcp;
  byId('automation-capability').textContent = valid ? capability : '';
  const unixProgram = 'umask 077; cmh_file=$(mktemp) || exit 1; '
    + 'trap \'rm -f -- "$cmh_file"\' EXIT; '
    + __CMH_HUB_SHELL_FETCH__
    + 'cmh_fetch_hub "$1/hub/install.sh" "$cmh_file" || exit $?; '
    + 'set -- --link "$2" --agent "$3"; '
    + (projectAutomation
      ? 'if [ "$(uname -s)-$(uname -m)" = Darwin-arm64 ]; '
        + 'then set -- "$@" --managed-workspace; fi; '
      : '')
    + 'sh "$cmh_file" "$@"';
  const windowsProgram = "& { $ErrorActionPreference = 'Stop'; "
    + __CMH_HUB_POWERSHELL_FETCH__
    + '$cmhFile = [IO.Path]::GetTempFileName(); try { Get-CmhHubFile -Uri '
    + psQuote(origin + '/hub/install.ps1')
    + ' -OutFile $cmhFile; & ([scriptblock]::Create([IO.File]::ReadAllText($cmhFile))) -Link '
    + psQuote(link) + ' -Agent ' + agent
    + ' } finally { Remove-Item -LiteralPath $cmhFile -Force } }';
  const command = windows
    ? windowsProgram
    : 'sh -c ' + shellQuote(unixProgram) + ' cmh-connect ' + shellQuote(origin)
      + ' ' + shellQuote(link) + ' ' + agent;
  byId('command').value = valid ? command : '';
  byId('prompt').value = valid && agent !== 'dsh'
    ? m.prompt_head
    + byId('agent').selectedOptions[0].text
    + m.prompt_mid + link + '\n'
    + (deviceAutomation
      ? m.prompt_device
      : projectAutomation && !windows
      ? m.prompt_project + (agent === 'codex' ? m.prompt_codex : '')
      : '')
    + m.prompt_tail : '';
  byId('copy-prompt').disabled = !valid || agent === 'dsh';
  byId('copy-command').disabled = !valid;
}
byId('lang-zh').addEventListener('click', () => { lang = 'zh-CN'; applyLocale(); render(); });
byId('lang-en').addEventListener('click', () => { lang = 'en'; applyLocale(); render(); });
for (const id of ['agent', 'platform']) byId(id).addEventListener('change', render);
for (const id of ['prompt', 'command']) byId('copy-' + id).addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(byId(id).value);
    byId('notice').textContent = msg().copied;
  } catch {
    byId(id).focus(); byId(id).select();
    byId('notice').textContent = msg().select_copy;
  }
});
applyLocale();
render();"""


def _render_connect_page(origin: str, locale: str) -> tuple[str, dict[str, str]]:
    resolved = normalize_locale(locale) or DEFAULT_LOCALE
    esc = html.escape
    t = lambda key: translate(resolved, key)  # noqa: E731
    messages_json = json.dumps(connect_client_messages(), ensure_ascii=False).replace(
        "<", "\\u003c"
    )
    script = SCRIPT.replace("__ORIGIN__", json.dumps(origin).replace("<", "\\u003c"))
    script = script.replace("__MESSAGES__", messages_json)
    script = script.replace("__INITIAL_LANG__", json.dumps(resolved))
    script = script.replace("__CMH_HUB_SHELL_FETCH__", json.dumps(HUB_SHELL_FETCH))
    script = script.replace("__CMH_HUB_POWERSHELL_FETCH__", json.dumps(HUB_POWERSHELL_FETCH))
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    style_digest = base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
    csp_headers = {
        "Content-Security-Policy": (
            f"default-src 'none'; img-src 'self'; script-src 'sha256-{digest}'; "
            f"style-src 'sha256-{style_digest}'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        )
    }
    replacements = {
        "__LANG__": esc(resolved),
        "__TITLE__": esc(t("connect.title")),
        "__LANG_SWITCH_LABEL__": esc(t("lang.switch_label")),
        "__ZH_PRESSED__": "true" if resolved == "zh-CN" else "false",
        "__EN_PRESSED__": "true" if resolved == "en" else "false",
        "__HEADING__": esc(t("connect.heading")),
        "__INTRO1__": esc(t("connect.intro1")),
        "__INTRO2__": esc(t("connect.intro2")),
        "__NOTICE__": esc(t("connect.notice_checking")),
        "__AGENT_LABEL__": esc(t("connect.agent_label")),
        "__AGENT_GENERIC__": esc(t("connect.agent_generic")),
        "__METHOD1_HEADING__": esc(t("connect.method1_heading")),
        "__METHOD1_DESC__": esc(t("connect.method1_desc")),
        "__COPY_PROMPT__": esc(t("connect.copy_prompt")),
        "__METHOD2_HEADING__": esc(t("connect.method2_heading")),
        "__PLATFORM_LABEL__": esc(t("connect.platform_label")),
        "__PLATFORM_UNIX__": esc(t("connect.platform_unix")),
        "__PLATFORM_WINDOWS__": esc(t("connect.platform_windows")),
        "__COPY_COMMAND__": esc(t("connect.copy_command")),
        "__RELOAD_HINT__": esc(t("connect.reload_hint")),
        "__HANDOFF_HEADING__": esc(t("connect.handoff_heading")),
        "__HANDOFF_DESC__": esc(t("connect.handoff_desc")),
        "__DETAILS_SUMMARY__": esc(t("connect.details_summary")),
        "__DETAILS_P1__": esc(t("connect.details_p1")),
        "__DETAILS_P2__": esc(t("connect.details_p2")),
        "__BACK_ADMIN__": esc(t("connect.back_admin")),
        "__STYLE__": STYLE,
        "__SCRIPT__": script,
    }
    page = PAGE
    for token, value in replacements.items():
        page = page.replace(token, value)
    return page, csp_headers


def public_connection_response(
    path: str, method: str, origin: str, *, locale: str = DEFAULT_LOCALE
) -> Response:
    """The boundary has already checked Host/Origin; no credential is consulted."""
    headers = {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }
    if method not in {"GET", "HEAD"}:
        return Response(status_code=405, headers={**headers, "Allow": "GET, HEAD"})
    if path == "/hub/assets/hub-orb-v1.png":
        try:
            image = files("cloud_memory_hub").joinpath("web_assets", "hub-orb.png").read_bytes()
        except OSError:
            return Response(status_code=503, headers=headers)
        return Response(
            image,
            media_type="image/png",
            headers={**headers, "Cache-Control": "public, max-age=86400"},
        )
    if path == "/hub/connect":
        page, csp_headers = _render_connect_page(origin, locale)
        return HTMLResponse(page, headers={**headers, **csp_headers})
    resource = files("cloud_memory_hub.onboarding")
    try:
        connector = resource.joinpath("connect.py").read_bytes()
        release_tag = _client_release_tag()
        connector = connector.replace(
            b"CLIENT_RELEASE_TAG = None  # CMH_RELEASE_TAG_PLACEHOLDER",
            f"CLIENT_RELEASE_TAG = {release_tag!r}".encode("ascii"),
        )
        if path == "/hub/connect.py":
            return Response(connector, media_type="text/plain", headers=headers)
        if path not in {"/hub/install.sh", "/hub/install.ps1"}:
            return Response(status_code=404, headers=headers)
        content = resource.joinpath(path.rsplit("/", 1)[1]).read_text(encoding="utf-8")
        content = content.replace("__CMH_CONNECT_SHA256__", hashlib.sha256(connector).hexdigest())
        content = content.replace(
            "__CMH_CLIENT_RELEASE_TAG_SHELL__", shlex.quote(release_tag or "")
        )
        content = content.replace("__CMH_HUB_SHELL_FETCH__", HUB_SHELL_FETCH)
        content = content.replace("__CMH_HUB_POWERSHELL_FETCH__", HUB_POWERSHELL_FETCH)
        content = content.replace("__CMH_ORIGIN_SHELL__", shlex.quote(origin))
        content = content.replace(
            "__CMH_ORIGIN_POWERSHELL__", "'" + origin.replace("'", "''") + "'"
        )
        return Response(content, media_type="text/plain", headers=headers)
    except (OSError, UnicodeError):
        return Response(
            html.escape("连接组件暂时不可用，请稍后重试。"), status_code=503, headers=headers
        )
