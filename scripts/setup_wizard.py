"""Guide a new computer through a read-only check and the existing installers."""

import getpass
import platform
import shutil
import subprocess
import sys
import tempfile
import time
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


def choose_location(install, connector, saved):
    if isinstance(saved, dict) and saved.get("mode") in {"local", "nas"}:
        print("Enter 继续上次选择的部署位置")
    else:
        saved = None
    print("1 连接已有 Hub\n2 在本机新建 Hub\n3 在 NAS 新建 Hub\nq 退出")
    while True:
        answer = input("请选择：").strip().lower()
        if answer == "q":
            return None
        if not answer and saved:
            return saved
        if answer in {"1", "2"}:
            return {"mode": "existing" if answer == "1" else "local"}
        if answer == "3":
            target = input("NAS 的 SSH 地址（用户名@地址，或 SSH 别名）：").strip()
            port = input("SSH 端口（回车使用默认值）：").strip()
            origin = input("已有的 HTTPS Origin（回车使用 NAS 上已登录的 Tailscale）：").strip()
            if target == "USER@NAS" or not install.SSH_TARGET.fullmatch(target):
                print("请输入实际的 SSH 地址或别名。")
                continue
            if port and not (
                port.isascii() and port.isdecimal() and len(port) <= 5 and 1 <= int(port) <= 65535
            ):
                print("SSH 端口须是 1 到 65535 的整数。")
                continue
            if origin:
                try:
                    connector.valid_origin(origin)
                except connector.ConnectError:
                    print("请输入有效的 HTTPS Origin，例如 https://hub.example.com。")
                    continue
                if not origin.startswith("https://"):
                    print("NAS 入口需要使用 HTTPS。")
                    continue
            return {"mode": "nas", "target": target, "port": port, "origin": origin}
        print("请输入 1、2、3 或 q。")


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


def choose_agent(home, *, existing):
    agents = list(available_agents(home))
    automatic = sys.platform == "darwin" and platform.machine() == "arm64"
    for index, key in enumerate(agents, start=1):
        capability = (
            "可配置自动接续"
            if automatic and key in {"codex", "claude", "antigravity"}
            else "按需 MCP 读写"
        )
        print(f"{index} {AGENTS[key][0]} · {capability}")
    print("m 生成通用 MCP 配置" if existing else "Enter 先部署 Hub")
    if not agents:
        print("暂未检测到可接入的 Agent。安装你使用的 Agent 后可重新打开向导接入。")
    while True:
        selected = input("选择要接入的 Agent，输入 q 退出：").strip().lower()
        if selected == "q":
            return "quit"
        if selected == "m" and existing:
            return "generic"
        if not selected and not existing:
            return None
        if selected in {str(index) for index in range(1, len(agents) + 1)}:
            return agents[int(selected) - 1]
        print("请从上面的选项中选择。")


def workspace_options(connector, home, agent, *, existing):
    if agent not in {"claude", "codex", "antigravity"}:
        return []
    while True:
        value = input("已有项目的完整目录（回车使用专用项目目录）：").strip().strip('"')
        if not value and existing:
            return ["--managed-workspace"]
        if not value:
            # install_hub uses its private default project when launched from HOME.
            return []
        try:
            workspace = connector.automation_workspace(Path(value).expanduser(), home)
        except connector.ConnectError:
            print("请选择一个可访问的项目目录。")
            continue
        return ["--workspace", str(workspace)]


def installed_python(install, connector, home):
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
            print("正在准备可供 Agent 持续使用的私有运行时…", flush=True)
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


def wait_for_docker(install):
    local = install.load_local_installer()
    print("等待 Docker 就绪，最长 3 分钟。可按 Ctrl+C 稍后继续。", flush=True)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            local.Docker()
        except local.LocalInstallError:
            time.sleep(3)
        else:
            print("本机 Docker 引擎和 Compose 已就绪。")
            return True
    return False


def wait_for_preflight(install, options, mode):
    while install.main([*options, "--preflight"]) != 0:
        prompt = "处理上面的提示后按回车复测，输入 q 稍后继续"
        if mode == "local":
            prompt += "，输入 o 打开 Docker 安装说明"
        answer = input(prompt + "：").strip().lower()
        if answer == "q":
            return False
        if answer == "o" and mode == "local":
            open_docker_guide()
            if wait_for_docker(install):
                return True
    return True


def connect_existing(install, connector, home):
    while True:
        link = getpass.getpass("粘贴项目的一次性连接链接，按回车确认（留空退出）：").strip()
        if not link:
            return 1
        try:
            origin, _, _ = connector.parse_link(link)
            remote = connector.Remote(origin)
        except connector.ConnectError as error:
            print(connector.recovery_message(str(error)))
            continue
        if remote.network_status["action_required"]:
            print(connector.network_guidance(origin, "generic"))
            continue
        print("已验证 Hub 可达。请选择这台电脑要接入的 Agent。")
        break
    agent = choose_agent(home, existing=True)
    if agent == "quit":
        return 1
    options = workspace_options(connector, home, agent, existing=True)
    python = installed_python(install, connector, home)
    return subprocess.run(
        [str(python), "-I", str(install.CONNECTOR), "--link-stdin", "--agent", agent, *options],
        input=(link + "\n").encode(),
        check=False,
    ).returncode


def main(argv=None):
    sys.path.insert(0, str(ROOT))
    from scripts import install_hub as install

    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments:
        if "--preflight" not in arguments and arguments != ["--help"]:
            print("直接打开安装向导，或使用 --local / --nas 配合 --preflight 检查。")
            return 2
        return install.main(arguments)
    if not sys.stdin.isatty():
        print("请在终端中打开安装向导。")
        return 2
    connector = install.load_connector()
    try:
        home = Path.home().resolve(strict=True)
        state = home / ".cloud-memory-hub/setup/last-target.json"
        saved = connector.read_file(state, private=True)
        print(f"Cloud Memory Hub 安装向导 · {platform.system()} {platform.machine()}")
        location = choose_location(
            install, connector, connector.parse_json(saved) if saved else None
        )
        if location is None:
            return 0
        if location["mode"] == "existing":
            return connect_existing(install, connector, home)
        options = deploy_options(location)
        connector.ensure_dir(state.parent, private=True)
        connector.atomic_write(state, connector.json_bytes(location))
        if not wait_for_preflight(install, options, location["mode"]):
            return 1
        agent = choose_agent(home, existing=False)
        if agent == "quit":
            return 1
        if agent:
            options += [
                "--agent",
                agent,
                *workspace_options(connector, home, agent, existing=False),
            ]
        elif location["mode"] == "nas":
            options += ["--nas-only"]
        if input("按回车开始安装，输入 q 退出：").strip().lower() == "q":
            return 1
        python = installed_python(install, connector, home) if agent else sys.executable
        return subprocess.run(
            [str(python), "-I", str(ROOT / "scripts/install_hub.py"), *options],
            cwd=home,
            check=False,
        ).returncode
    except (EOFError, KeyboardInterrupt):
        print("\n安装已暂停。可以重新打开向导继续。")
        return 1
    except (OSError, ValueError, KeyError, TypeError, install.InstallError, connector.ConnectError):
        print("安装向导无法继续。请检查本机的安装状态目录及其权限后重试。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
