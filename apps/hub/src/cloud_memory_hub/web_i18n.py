"""Lightweight zh-CN / en localization catalog for server-rendered Hub pages."""

from __future__ import annotations

import string

SUPPORTED_LOCALES = ("zh-CN", "en")
DEFAULT_LOCALE = "zh-CN"
LANG_COOKIE = "cmh_lang"

CATALOG: dict[str, dict[str, str]] = {
    "zh-CN": {
        "brand.subtitle": "共享记忆管理中枢",
        "lang.switch_label": "切换界面语言",
        "login.title": "登录",
        "login.heading": "登录管理后台",
        "login.intro": "输入管理员密码，管理共享项目、设备接入、长期记忆与受控备份。",
        "login.password_label": "管理员密码",
        "login.password_placeholder": "输入当前管理员密码",
        "login.submit": "进入控制台",
        "login.footer": (
            "首次部署由安装器生成的初始化链接设密。遗忘密码时可在宿主运行环境离线重置，"
            "不影响已连接的 Agent 与已有记忆；步骤见文档「重置管理员密码」。"
        ),
        "login.err.invalid_credential": "凭证不正确，请重新输入。",
        "login.err.login_rate_limited": "尝试次数较多，请稍后再试。建议等待一分钟。",
        "login.err.request_too_large": "输入内容过长，请重新输入管理员密码。",
        "setup_required.title": "初始化",
        "setup_required.heading": "完成首次密码初始化",
        "setup_required.intro": (
            "此实例尚未设置正式管理员密码，需通过安装器生成的一次性初始化链接完成。"
        ),
        "setup_required.step1": (
            '在运行 Hub 的主机安装目录执行：<code class="cmd">'
            "docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub setup-link</code>"
        ),
        "setup_required.step2": "复制命令输出的本机初始化链接并在浏览器中打开。",
        "setup_required.step3": "该链接仅对当前实例有效，命令不会回显或覆盖已有密码。",
        "setup_required.paths_html": (
            "<b>本机 Docker：</b>默认目录为 "
            "<code>~/.cloud-memory-hub/local-server/&lt;项目名&gt;</code>，"
            "也可重新运行安装命令附带 <code>--local --open-admin</code>（Windows 为 "
            "<code>-Local -OpenAdmin</code>）。<b>NAS：</b>默认目录为 "
            "<code>~/cloud-memory-hub-install</code>（以安装结束时打印路径为准）。"
        ),
        "setup_finished.title": "初始化链接已失效",
        "setup_finished.heading": "此初始化链接已失效",
        "setup_finished.body": "当前实例已完成初始化，请使用管理员密码登录。",
        "setup_finished.back_to_login": "返回登录",
        "setup.title": "设置管理员密码",
        "setup.heading": "设置管理员密码",
        "setup.intro_html": (
            "默认初始密码为 <code>admin</code>。请先设置新的管理员密码，随后自动进入控制台。"
        ),
        "setup.initial_label": "初始密码",
        "setup.initial_placeholder": "输入 admin",
        "setup.new_label": "新管理员密码",
        "setup.new_placeholder": "设置你的新密码",
        "setup.confirm_label": "再次输入新密码",
        "setup.confirm_placeholder": "确认新密码",
        "setup.generate_btn": "生成并显示高强度密码",
        "setup.submit_btn": "保存新密码并进入后台",
        "setup.back_to_login": "已有密码？返回登录页",
        "setup.noscript": "启用 JavaScript 后，请重新打开安装器提供的初始化链接。",
        "setup.js.missing_proof": "请从安装器提供的初始化链接打开此页。",
        "setup.js.generated_notice": "请先妥善保存生成的新密码，再点击下方保存按钮。",
        "setup.js.mismatch": "两次输入的新密码不同，请重新确认。",
        "setup.js.err.invalid_initial_credential": "初始密码或初始化链接无效，请核对。",
        "setup.js.err.initial_setup_not_pending": "此初始化链接已经失效，请返回登录页。",
        "setup.js.err.invalid_new_credential": "请设置不同于初始密码的新密码，并确认两次输入一致。",
        "setup.js.err.login_rate_limited": "尝试次数较多，请等待一分钟再试。",
        "setup.js.err.fallback": "暂时无法保存，请稍后再试。",
        "setup.js.err.network": "暂时无法连接后台。若新密码已经保存，请返回登录页。",
        "connect.title": "连接 Agent · Cloud Memory Hub",
        "connect.heading": "把你的 Agent 连接到 Cloud Memory Hub",
        "connect.intro1": (
            "记忆保存在 NAS。连接组件会为所选 Agent 配置 MCP 和 Skill，并按需准备本机运行环境。"
        ),
        "connect.intro2": "请确保这台设备能访问你的 NAS，例如已加入同一个 Tailscale 网络。",
        "connect.notice_checking": "正在检查连接链接……",
        "connect.agent_label": "你要使用的 Agent",
        "connect.agent_generic": "其他支持 HTTP MCP 的 Agent",
        "connect.agent_auto": "自动检测本机 Agent",
        "connect.method1_heading": "方法一：交给 Agent 安装",
        "connect.method1_desc": "把下方的安装话术交给你要连接的 Agent。",
        "connect.copy_prompt": "复制安装话术",
        "connect.method2_heading": "方法二：运行一条命令",
        "connect.platform_label": "运行命令的位置",
        "connect.platform_unix": "Mac / Linux 终端",
        "connect.platform_windows": "Windows PowerShell",
        "connect.copy_command": "复制命令",
        "connect.reload_hint": "按安装提示重载配置。Codex 首次使用需要审查并信任钩子。",
        "connect.handoff_heading": "开始接续",
        "connect.handoff_desc": "启用自动记忆后，可在同一记忆空间开启新会话或继续已有会话。",
        "connect.details_summary": "Agent 安装说明与高级入口",
        "connect.details_p1": (
            "只使用当前 Hub 提供的同源安装脚本。Mac/Linux 调用 /hub/install.sh，"
            "Windows 调用 /hub/install.ps1。脚本接受 --link 与 --agent"
            "（PowerShell 为 -Link 与 -Agent）。在 Apple Silicon Mac 上使用 "
            "--managed-workspace 可为 Hub 项目准备专用目录。若要绑定已有项目，"
            "请改用 --workspace 并指定项目目录。不要输出长期设备凭证。"
            "有 Python 3.11 以上时，可下载同源 /hub/connect.py，以隔离模式 python -I "
            "执行同样参数。保留其他 MCP 连接；安装失败时重试原链接以恢复进度。"
            "没有合适适配器时选择 generic 生成私有配置。"
        ),
        "connect.details_p2": (
            "设备级自动记忆采集接入后的可见提问与最终回复。"
            "项目模式采集绑定目录中的会话。断网时由本机队列保留待传记录。"
        ),
        "connect.back_admin": "返回 NAS 管理页面",
        "connect.js.notice_device": (
            "请在同一台电脑使用设备配对链接。支持的 Agent 安装后可直接打开新会话。"
        ),
        "connect.js.notice_project": (
            "这是一条限时、一次性配对链接。请只在要连接的设备使用；配对结果以脚本检查为准。"
        ),
        "connect.js.notice_invalid": "链接不完整。请在 NAS 管理页的连接入口生成新的链接。",
        "connect.js.cap_device_suffix": " 可配置用户级自动记忆。",
        "connect.js.cap_windsurf_suffix": " 可配置用户级自动写入，并通过 MCP 按需读取。",
        "connect.js.cap_dsh_extra": "桌面版请先打开一次并完全退出，再在系统终端执行下方命令。",
        "connect.js.cap_project": (
            "Apple Silicon Mac 可配置项目钩子。安装后请在提示的目录打开会话。"
        ),
        "connect.js.cap_mcp": "当前接入方式通过 MCP 按需读写。",
        "connect.js.prompt_head": "请按此 Cloud Memory Hub 连接页的说明，使用官方连接器为 ",
        "connect.js.prompt_mid": " 安装 MCP 和 Skill 并验证连接。请打开下面的连接页。\n",
        "connect.js.prompt_device": (
            "请按设备级自动记忆方式启用，完成宿主设置后我会直接开启新会话。"
        ),
        "connect.js.prompt_project": (
            "在 Apple Silicon Mac 上，如果我已明确打开要共享的本地项目目录，"
            "请用 --workspace 指定该目录。其他情况下请用 --managed-workspace "
            "为这个 Hub 项目准备专用目录。完成后告诉我在 Agent 中打开哪个目录。"
        ),
        "connect.js.prompt_codex": "Codex 首次由我按界面提示审查并信任钩子。",
        "connect.js.prompt_tail": (
            "保留其他配置，不要输出长期凭证。网络或代理问题请按 "
            "https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/proxy-and-network.md "
            "排查，按诊断选择此 Hub 直连或代理，不改其他服务设置。"
        ),
        "connect.js.copied": "已复制。",
        "connect.js.select_copy": "请复制已选中的文字。",
    },
    "en": {
        "brand.subtitle": "Shared Memory Control Hub",
        "lang.switch_label": "Switch interface language",
        "login.title": "Sign in",
        "login.heading": "Sign in to Console",
        "login.intro": (
            "Enter the administrator password to manage shared projects, device pairing, "
            "long-term memories, and controlled backups."
        ),
        "login.password_label": "Administrator password",  # pragma: allowlist secret
        "login.password_placeholder": "Enter current admin password",  # pragma: allowlist secret
        "login.submit": "Open console",
        "login.footer": (
            "Initial passwords are set through the one-time setup link printed by the installer. "
            "If forgotten, reset the password offline on the host without affecting connected "
            "agents or stored memories; see “Reset Admin Password” in the docs."
        ),
        "login.err.invalid_credential": "Incorrect password. Please try again.",
        "login.err.login_rate_limited": (
            "Too many attempts. Please wait about a minute before trying again."
        ),
        "login.err.request_too_large": (
            "Input is too long. Please re-enter the administrator password."
        ),
        "setup_required.title": "Initial Setup",
        "setup_required.heading": "Complete Initial Password Setup",
        "setup_required.intro": (
            "This instance does not have a permanent administrator password yet. "
            "Open the one-time setup link generated by the installer to continue."
        ),
        "setup_required.step1": (
            'In the Hub install directory on the host, run:<code class="cmd">'
            "docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub setup-link</code>"
        ),
        "setup_required.step2": "Copy the printed setup URL and open it in your browser.",
        "setup_required.step3": (
            "The link only applies to this instance and will not print or overwrite an "
            "existing password."
        ),
        "setup_required.paths_html": (
            "<b>Local Docker:</b> default directory is "
            "<code>~/.cloud-memory-hub/local-server/&lt;project&gt;</code>, or rerun the "
            "installer with <code>--local --open-admin</code> (<code>-Local -OpenAdmin</code> "
            "on Windows). <b>NAS:</b> default directory is "
            "<code>~/cloud-memory-hub-install</code> (check the path printed at install end)."
        ),
        "setup_finished.title": "Setup Link Expired",
        "setup_finished.heading": "This setup link is no longer valid",
        "setup_finished.body": (
            "Initial setup has already been completed for this instance. "
            "Sign in with your administrator password."
        ),
        "setup_finished.back_to_login": "Back to sign in",
        "setup.title": "Set Administrator Password",
        "setup.heading": "Set Administrator Password",
        "setup.intro_html": (
            "The default initial password is <code>admin</code>. "
            "Set a new administrator password to continue into the console."
        ),
        "setup.initial_label": "Initial password",
        "setup.initial_placeholder": "Enter admin",
        "setup.new_label": "New administrator password",
        "setup.new_placeholder": "Choose a new password",
        "setup.confirm_label": "Confirm new password",
        "setup.confirm_placeholder": "Re-enter the new password",
        "setup.generate_btn": "Generate and reveal strong password",
        "setup.submit_btn": "Save password and open console",
        "setup.back_to_login": "Already have a password? Sign in",
        "setup.noscript": (
            "Enable JavaScript, then reopen the initial setup link provided by the installer."
        ),
        "setup.js.missing_proof": "Open this page from the setup link provided by the installer.",
        "setup.js.generated_notice": (
            "Save the generated password securely before clicking the save button below."
        ),
        "setup.js.mismatch": "The two new passwords do not match. Please confirm again.",
        "setup.js.err.invalid_initial_credential": (
            "The initial password or setup link is invalid. Please double-check."
        ),
        "setup.js.err.initial_setup_not_pending": (
            "This setup link has already been used. Return to the sign-in page."
        ),
        "setup.js.err.invalid_new_credential": (
            "Choose a new password different from the initial one and make sure both entries match."
        ),
        "setup.js.err.login_rate_limited": "Too many attempts. Please wait a minute and retry.",
        "setup.js.err.fallback": "Unable to save right now. Please try again later.",
        "setup.js.err.network": (
            "Unable to reach the Hub. If your password was saved, return to the sign-in page."
        ),
        "connect.title": "Connect Agent · Cloud Memory Hub",
        "connect.heading": "Connect your Agent to Cloud Memory Hub",
        "connect.intro1": (
            "Memories live on your NAS. The connector sets up MCP and Skill for the chosen "
            "agent and prepares a local runtime when needed."
        ),
        "connect.intro2": (
            "Make sure this computer can reach your NAS, "
            "for example via the same Tailscale network."
        ),
        "connect.notice_checking": "Checking pairing link…",
        "connect.agent_label": "Agent to connect",
        "connect.agent_generic": "Other HTTP MCP-compatible Agent",
        "connect.agent_auto": "Auto-detect local Agents",
        "connect.method1_heading": "Option 1: Ask your Agent to install",
        "connect.method1_desc": "Paste the prompt below into the agent you want to connect.",
        "connect.copy_prompt": "Copy prompt",
        "connect.method2_heading": "Option 2: Run one command",
        "connect.platform_label": "Where to run the command",
        "connect.platform_unix": "Mac / Linux Terminal",
        "connect.platform_windows": "Windows PowerShell",
        "connect.copy_command": "Copy command",
        "connect.reload_hint": (
            "Reload MCP as prompted. On first use, Codex requires reviewing and trusting hooks."
        ),
        "connect.handoff_heading": "Start continuing sessions",
        "connect.handoff_desc": (
            "Once automatic memory is enabled, start a new session or continue an existing "
            "one in the same memory space."
        ),
        "connect.details_summary": "Agent install notes & advanced options",
        "connect.details_p1": (
            "Use only the same-origin install scripts served by this Hub: /hub/install.sh on "
            "Mac/Linux and /hub/install.ps1 on Windows. Scripts accept --link and --agent "
            "(-Link and -Agent in PowerShell). On Apple Silicon Mac, use --managed-workspace "
            "to prepare a dedicated folder for the Hub project, or --workspace to bind an "
            "existing directory. Never print long-lived device credentials. With Python 3.11+, "
            "you can download same-origin /hub/connect.py and run it with python -I using the "
            "same arguments. Preserve other MCP entries; retry the same link if setup fails. "
            "Pick generic to generate a private config when no dedicated adapter matches."
        ),
        "connect.details_p2": (
            "Device-level automatic memory captures visible prompts and final replies after "
            "pairing. Project mode captures sessions in the bound directory. Offline events "
            "stay queued locally until reconnect."
        ),
        "connect.back_admin": "Back to Hub console",
        "connect.js.notice_device": (
            "Use this device pairing link on the same computer. Supported agents work in new "
            "sessions right after setup."
        ),
        "connect.js.notice_project": (
            "This is a short-lived, one-time pairing link. Use it only on the target computer; "
            "rely on the script output for verification."
        ),
        "connect.js.notice_invalid": (
            "This link is incomplete. Generate a new link from the Hub console."
        ),
        "connect.js.cap_device_suffix": " supports user-level automatic memory.",
        "connect.js.cap_windsurf_suffix": (
            " supports user-level automatic writes and on-demand MCP reads."
        ),
        "connect.js.cap_dsh_extra": (
            "Open the desktop app once and quit it fully before running the command in a terminal."
        ),
        "connect.js.cap_project": (
            "Apple Silicon Mac supports project hooks. Open the reported directory after setup."
        ),
        "connect.js.cap_mcp": "This mode uses MCP for on-demand reads and writes.",
        "connect.js.prompt_head": (
            "Follow this Cloud Memory Hub connect page and use the official connector to set up "
            "MCP and Skill for "
        ),
        "connect.js.prompt_mid": " and verify the connection. Open this connect page:\n",
        "connect.js.prompt_device": (
            "Enable device-level automatic memory; after host setup completes, I will start a "
            "new session directly. "
        ),
        "connect.js.prompt_project": (
            "On Apple Silicon Mac, if I already have the target local project open, pass it via "
            "--workspace; otherwise use --managed-workspace to prepare a dedicated directory for "
            "this Hub project and tell me which folder to open. "
        ),
        "connect.js.prompt_codex": ("I will review and trust the Codex hooks when prompted. "),
        "connect.js.prompt_tail": (
            "Preserve other configs and never print long-lived credentials. For network or proxy "
            "issues, follow "
            "https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/en/proxy-and-network.md "
            "and configure direct or proxy routing only for this Hub without changing other "
            "services."
        ),
        "connect.js.copied": "Copied.",
        "connect.js.select_copy": "Copy the selected text.",
    },
}

_CONNECT_SHARED_KEYS = (
    "title",
    "heading",
    "intro1",
    "intro2",
    "agent_label",
    "agent_generic",
    "agent_auto",
    "method1_heading",
    "method1_desc",
    "copy_prompt",
    "method2_heading",
    "platform_label",
    "platform_unix",
    "platform_windows",
    "copy_command",
    "reload_hint",
    "handoff_heading",
    "handoff_desc",
    "details_summary",
    "details_p1",
    "details_p2",
    "back_admin",
    "lang.switch_label",
)

_CONNECT_JS_KEYS = (
    "notice_device",
    "notice_project",
    "notice_invalid",
    "cap_device_suffix",
    "cap_windsurf_suffix",
    "cap_dsh_extra",
    "cap_project",
    "cap_mcp",
    "prompt_head",
    "prompt_mid",
    "prompt_device",
    "prompt_project",
    "prompt_codex",
    "prompt_tail",
    "copied",
    "select_copy",
)


def normalize_locale(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower().replace("_", "-")
    if not normalized:
        return None
    if normalized == "en" or normalized.startswith("en-"):
        return "en"
    if normalized == "zh" or normalized.startswith("zh-"):
        return "zh-CN"
    return None


def parse_accept_language(header: str | None) -> str | None:
    if not isinstance(header, str) or not header.strip():
        return None
    candidates: list[tuple[float, int, str]] = []
    for index, raw in enumerate(header.split(",")):
        tag, _, params = raw.partition(";")
        lang = normalize_locale(tag)
        if lang is None:
            continue
        weight = 1.0
        if params:
            for item in params.split(";"):
                key, sep, val = item.partition("=")
                if sep and key.strip().lower() == "q":
                    try:
                        weight = float(val.strip())
                    except ValueError:
                        weight = 0.0
                    break
        if weight <= 0:
            continue
        candidates.append((weight, -index, lang))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][2]


def resolve_request_locale(
    *,
    query_lang: str | None = None,
    cookie_lang: str | None = None,
    accept_language: str | None = None,
) -> tuple[str, str | None]:
    explicit = normalize_locale(query_lang)
    if explicit is not None:
        return explicit, explicit
    persisted = normalize_locale(cookie_lang)
    if persisted is not None:
        return persisted, None
    negotiated = parse_accept_language(accept_language)
    if negotiated is not None:
        return negotiated, None
    return DEFAULT_LOCALE, None


class _SafeFormatDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def translate(locale: str | None, key: str, **params: object) -> str:
    resolved = normalize_locale(locale) or DEFAULT_LOCALE
    template = CATALOG.get(resolved, {}).get(key)
    if template is None:
        template = CATALOG[DEFAULT_LOCALE].get(key, key)
    if not params:
        return template
    return string.Formatter().vformat(template, (), _SafeFormatDict(params))


def connect_client_messages() -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for locale in SUPPORTED_LOCALES:
        entry: dict[str, str] = {}
        for key in _CONNECT_SHARED_KEYS:
            full_key = key if "." in key else f"connect.{key}"
            entry[key] = translate(locale, full_key)
        for key in _CONNECT_JS_KEYS:
            entry[key] = translate(locale, f"connect.js.{key}")
        result[locale] = entry
    return result
