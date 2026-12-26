"""Check prerequisites and deploy a new Hub."""

import os
import platform
import shutil
import string
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKER_GUIDE = "https://docs.docker.com/get-docker/"
AGENTS = {
    "codex": ("Codex", "codex", "Codex.app"),
    "claude": ("Claude Code CLI", "claude", None),
    "antigravity": ("Antigravity", "antigravity", "Antigravity.app"),
    "opencode": ("OpenCode", "opencode", None),
    "hermes": ("Hermes", "hermes", None),
}

DEFAULT_LANG = "zh-CN"
WIZARD_MESSAGES: dict[str, dict[str, str]] = {
    "zh-CN": {
        "resume_last": "Enter 继续上次选择的部署位置",
        "menu_local": "1 本机 Docker 部署",
        "menu_nas": "2 NAS 部署",
        "menu_quit": "q 退出",
        "choose_prompt": "请选择：",
        "prompt_nas_target": "NAS 的 SSH 地址（用户名@地址，或 SSH 别名）：",
        "prompt_ssh_port": "SSH 端口（回车使用默认值）：",
        "prompt_origin": "已有的 HTTPS Origin（回车使用 NAS 上已登录的 Tailscale）：",
        "err_ssh_target": "请输入实际的 SSH 地址或别名。",
        "err_ssh_port": "SSH 端口须是 1 到 65535 的整数。",
        "err_origin": "请输入有效的 HTTPS Origin，例如 https://hub.example.com。",
        "err_https_required": "NAS 入口需要使用 HTTPS。",
        "err_menu_choice": "请输入 1、2 或 q。",
        "no_agents": "暂未检测到可接入的 Agent。部署完成后，可在 Hub 后台的「设备与接入」添加。",
        "cap_auto": "可配置自动接续",
        "cap_mcp": "按需 MCP 读写",
        "cap_opencode": "OpenCode 2.2 或更新的 2.x 版本可配置自动接续",
        "choose_agent_prompt": "选择要接入的 Agent（回车跳过，q 退出）：",
        "err_agent_choice": "请从上面的选项中选择。",
        "workspace_prompt": "已有项目的完整目录（回车使用专用项目目录）：",
        "err_workspace": "请选择一个可访问的项目目录。",
        "preparing_python": "正在准备可供 Agent 持续使用的私有运行时…",
        "wait_docker": "等待 Docker 就绪，最长 3 分钟。可按 Ctrl+C 稍后继续。",
        "docker_ready": "本机 Docker 引擎和 Compose 已就绪。",
        "preflight_retry": "处理上面的提示后按回车复测，输入 q 稍后继续",
        "preflight_docker_opt": "，输入 o 打开 Docker 安装说明",
        "usage_error": "直接打开安装向导，或使用 --local / --nas 配合 --preflight 检查。",
        "invalid_lang": "不支持的语言参数：{value}（支持 zh-CN、en）",
        "tty_required": "请在终端中打开安装向导。",
        "header": "Cloud Memory Hub 首次部署 · {system} {machine}",
        "confirm_start": "按回车开始安装，输入 q 退出：",
        "paused": "\n安装已暂停。可以重新打开向导继续。",
        "fatal": "安装向导无法继续。请检查本机的安装状态目录及其权限后重试。",
    },
    "en": {
        "resume_last": "Press Enter to reuse the previous deployment target",
        "menu_local": "1 Local Docker deployment",
        "menu_nas": "2 NAS deployment",
        "menu_quit": "q Quit",
        "choose_prompt": "Select an option: ",
        "prompt_nas_target": "NAS SSH target (user@host or SSH alias): ",
        "prompt_ssh_port": "SSH port (press Enter for default): ",
        "prompt_origin": "Existing HTTPS Origin (press Enter to use signed-in Tailscale on NAS): ",
        "err_ssh_target": "Enter a real SSH target or alias.",
        "err_ssh_port": "SSH port must be an integer between 1 and 65535.",
        "err_origin": "Enter a valid HTTPS Origin, e.g. https://hub.example.com.",
        "err_https_required": "NAS access requires HTTPS.",
        "err_menu_choice": "Enter 1, 2, or q.",
        "no_agents": (
            "No supported agent detected yet. After deployment, connect agents from "
            "Devices & Connections in the Hub console."
        ),
        "cap_auto": "supports automatic session continuity",
        "cap_mcp": "on-demand MCP read/write",
        "cap_opencode": "OpenCode 2.2+ supports automatic session continuity",
        "choose_agent_prompt": "Choose an agent to connect (Enter to skip, q to quit): ",
        "err_agent_choice": "Choose one of the listed options.",
        "workspace_prompt": "Full path to an existing project (Enter for a dedicated folder): ",
        "err_workspace": "Choose an accessible project directory.",
        "preparing_python": "Preparing a private runtime for persistent agent use…",
        "wait_docker": "Waiting for Docker (up to 3 minutes). Press Ctrl+C to resume later.",
        "docker_ready": "Local Docker Engine and Compose are ready.",
        "preflight_retry": "Fix the items above and press Enter to re-check, or q to stop",
        "preflight_docker_opt": ", or o to open the Docker install guide",
        "usage_error": "Launch the wizard directly, or use --local / --nas with --preflight.",
        "invalid_lang": "Unsupported language: {value} (supported: zh-CN, en)",
        "tty_required": "Please run the setup wizard in an interactive terminal.",
        "header": "Cloud Memory Hub First-Time Setup · {system} {machine}",
        "confirm_start": "Press Enter to start installation, or q to quit: ",
        "paused": "\nSetup paused. Reopen the wizard to continue.",
        "fatal": "Setup cannot continue. Check the local state directory permissions and retry.",
    },
}


def normalize_lang(value: str | None) -> str | None:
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


def resolve_lang(cli_lang: str | None = None, env: Mapping[str, str] | None = None) -> str:
    explicit = normalize_lang(cli_lang)
    if explicit is not None:
        return explicit
    source = os.environ if env is None else env
    configured = normalize_lang(source.get("CMH_LANG"))
    if configured is not None:
        return configured
    return DEFAULT_LANG


class _SafeFormat(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def wizard_text(lang: str | None, key: str, **params: object) -> str:
    resolved = normalize_lang(lang) or DEFAULT_LANG
    template = WIZARD_MESSAGES.get(resolved, {}).get(key)
    if template is None:
        template = WIZARD_MESSAGES[DEFAULT_LANG].get(key, key)
    if not params:
        return template
    return string.Formatter().vformat(template, (), _SafeFormat(params))


def choose_location(install, connector, saved, *, lang: str = DEFAULT_LANG):
    if isinstance(saved, dict) and saved.get("mode") in {"local", "nas"}:
        print(wizard_text(lang, "resume_last"))
    else:
        saved = None
    print(
        "\n".join(
            (
                wizard_text(lang, "menu_local"),
                wizard_text(lang, "menu_nas"),
                wizard_text(lang, "menu_quit"),
            )
        )
    )
    while True:
        answer = input(wizard_text(lang, "choose_prompt")).strip().lower()
        if answer == "q":
            return None
        if not answer and saved:
            return saved
        if answer == "1":
            return {"mode": "local"}
        if answer == "2":
            target = input(wizard_text(lang, "prompt_nas_target")).strip()
            port = input(wizard_text(lang, "prompt_ssh_port")).strip()
            origin = input(wizard_text(lang, "prompt_origin")).strip()
            if target == "USER@NAS" or not install.SSH_TARGET.fullmatch(target):
                print(wizard_text(lang, "err_ssh_target"))
                continue
            if port and not (
                port.isascii() and port.isdecimal() and len(port) <= 5 and 1 <= int(port) <= 65535
            ):
                print(wizard_text(lang, "err_ssh_port"))
                continue
            if origin:
                try:
                    connector.valid_origin(origin)
                except connector.ConnectError:
                    print(wizard_text(lang, "err_origin"))
                    continue
                if not origin.startswith("https://"):
                    print(wizard_text(lang, "err_https_required"))
                    continue
            return {"mode": "nas", "target": target, "port": port, "origin": origin}
        print(wizard_text(lang, "err_menu_choice"))


def deploy_options(location):
    if location["mode"] == "local":
        return ["--local"]
    options = ["--nas", location["target"]]
    if location["port"]:
        options += ["--ssh-port", location["port"]]
    if location["origin"]:
        options += ["--origin", location["origin"]]
    return options


def available_agents(home):
    for key, (_, executable, app) in AGENTS.items():
        installed_app = (
            app is not None
            and sys.platform == "darwin"
            and any(
                (directory / app).is_dir()
                for directory in (Path("/Applications"), home / "Applications")
            )
        )
        if installed_app or shutil.which(executable):
            yield key


def choose_agent(home, *, lang: str = DEFAULT_LANG):
    agents = list(available_agents(home))
    if not agents:
        print(wizard_text(lang, "no_agents"))
        return None
    automatic = sys.platform == "darwin" and platform.machine() == "arm64"
    for index, key in enumerate(agents, start=1):
        capability = (
            wizard_text(lang, "cap_auto")
            if automatic and key in {"codex", "claude", "antigravity", "opencode"}
            else wizard_text(lang, "cap_mcp")
        )
        if automatic and key == "opencode":
            capability = wizard_text(lang, "cap_opencode")
        print(f"{index} {AGENTS[key][0]} · {capability}")
    while True:
        selected = input(wizard_text(lang, "choose_agent_prompt")).strip().lower()
        if selected == "q":
            return "quit"
        if not selected:
            return None
        if selected in {str(index) for index in range(1, len(agents) + 1)}:
            return agents[int(selected) - 1]
        print(wizard_text(lang, "err_agent_choice"))


def workspace_options(connector, home, agent, *, lang: str = DEFAULT_LANG):
    if agent not in {"claude", "codex", "antigravity", "opencode"}:
        return []
    while True:
        value = input(wizard_text(lang, "workspace_prompt")).strip().strip('"')
        if not value:
            # install_hub uses its private default project when launched from HOME.
            return []
        try:
            workspace = connector.automation_workspace(Path(value).expanduser(), home)
        except connector.ConnectError:
            print(wizard_text(lang, "err_workspace"))
            continue
        return ["--workspace", str(workspace)]


def installed_python(install, connector, home, *, lang: str = DEFAULT_LANG):
    runtime = ROOT / "runtime"
    executable = Path(sys.executable).resolve(strict=True)
    if not executable.is_relative_to(runtime):
        return executable
    key = connector.digest(executable.read_bytes())
    directory = connector.ensure_dir(home / ".cloud-memory-hub/setup-python", private=True)
    target = directory / f"{platform.python_version()}-{key}"
    relative = executable.relative_to(runtime)
    with connector.exclusive_lock(directory):
        target = connector.checked_path(target)
        if not target.exists():
            print(wizard_text(lang, "preparing_python"), flush=True)
            with tempfile.TemporaryDirectory(prefix=".runtime-", dir=directory) as temporary:
                staged = Path(temporary) / "runtime"
                shutil.copytree(runtime, staged, symlinks=True)
                staged.chmod(0o700)
                staged.rename(target)
        connector.check_private(target)
        python = connector.checked_path(target / relative)
        if not python.is_file() or connector.digest(python.read_bytes()) != key:
            raise install.InstallError("setup_runtime_invalid")
    return python


def open_docker_guide():
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/open", DOCKER_GUIDE], check=False)
    else:
        import webbrowser

        webbrowser.open(DOCKER_GUIDE)


def wait_for_docker(install, *, lang: str = DEFAULT_LANG):
    local = install.load_local_installer()
    print(wizard_text(lang, "wait_docker"), flush=True)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            local.Docker()
        except local.LocalInstallError:
            time.sleep(3)
        else:
            print(wizard_text(lang, "docker_ready"))
            return True
    return False


def wait_for_preflight(install, options, mode, *, lang: str = DEFAULT_LANG):
    while install.main([*options, "--preflight"]) != 0:
        prompt = wizard_text(lang, "preflight_retry")
        if mode == "local":
            prompt += wizard_text(lang, "preflight_docker_opt")
        suffix = ": " if lang == "en" else "："
        answer = input(prompt + suffix).strip().lower()
        if answer == "q":
            return False
        if answer == "o" and mode == "local":
            open_docker_guide()
            if wait_for_docker(install, lang=lang):
                return True
    return True


def _extract_lang_arg(arguments: list[str]) -> tuple[list[str], str | None, str | None]:
    remaining: list[str] = []
    raw_lang: str | None = None
    index = 0
    while index < len(arguments):
        arg = arguments[index]
        if arg == "--lang":
            if index + 1 >= len(arguments):
                return remaining, None, ""
            raw_lang = arguments[index + 1]
            index += 2
            continue
        if arg.startswith("--lang="):
            raw_lang = arg.split("=", 1)[1]
            index += 1
            continue
        remaining.append(arg)
        index += 1
    if raw_lang is not None and normalize_lang(raw_lang) is None:
        return remaining, None, raw_lang
    return remaining, raw_lang, None


def main(argv=None):
    sys.path.insert(0, str(ROOT))
    from scripts import install_hub as install

    raw_args = list(sys.argv[1:] if argv is None else argv)
    arguments, cli_lang, invalid_lang = _extract_lang_arg(raw_args)
    if invalid_lang is not None:
        print(wizard_text("en", "invalid_lang", value=invalid_lang))
        print(wizard_text("zh-CN", "invalid_lang", value=invalid_lang))
        return 2
    lang = resolve_lang(cli_lang)
    if arguments:
        if "--preflight" not in arguments and arguments != ["--help"]:
            print(wizard_text(lang, "usage_error"))
            return 2
        return install.main(arguments)
    if not sys.stdin.isatty():
        print(wizard_text(lang, "tty_required"))
        return 2
    connector = install.load_connector()
    try:
        home = Path.home().resolve(strict=True)
        state = home / ".cloud-memory-hub/setup/last-target.json"
        saved = connector.read_file(state, private=True)
        print(wizard_text(lang, "header", system=platform.system(), machine=platform.machine()))
        location = choose_location(
            install,
            connector,
            connector.parse_json(saved) if saved else None,
            lang=lang,
        )
        if location is None:
            return 0
        options = deploy_options(location)
        connector.ensure_dir(state.parent, private=True)
        connector.atomic_write(state, connector.json_bytes(location))
        if not wait_for_preflight(install, options, location["mode"], lang=lang):
            return 1
        agent = choose_agent(home, lang=lang)
        if agent == "quit":
            return 1
        if agent:
            options += [
                "--agent",
                agent,
                *workspace_options(connector, home, agent, lang=lang),
            ]
        elif location["mode"] == "nas":
            options += ["--nas-only"]
        if input(wizard_text(lang, "confirm_start")).strip().lower() == "q":
            return 1
        python = installed_python(install, connector, home, lang=lang) if agent else sys.executable
        return subprocess.run(
            [str(python), "-I", str(ROOT / "scripts/install_hub.py"), *options],
            cwd=home,
            check=False,
        ).returncode
    except (EOFError, KeyboardInterrupt):
        print(wizard_text(lang, "paused"))
        return 1
    except (OSError, ValueError, KeyError, TypeError, install.InstallError, connector.ConnectError):
        print(wizard_text(lang, "fatal"), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
