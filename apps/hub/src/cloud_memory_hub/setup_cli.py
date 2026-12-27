"""Install and diagnose a downloaded Hub pairing without exposing its credential."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from cloud_memory_hub.agent_cli import failure
from cloud_memory_hub.agent_config import AgentConfigurationError, AgentSettings
from cloud_memory_hub.client_service import (
    ClientServiceError,
    service_install,
    service_start,
    service_status,
    service_stop,
    service_uninstall,
)
from cloud_memory_hub.client_setup import (
    ClientSetupError,
    PairingBundle,
    client_status,
    default_client_root,
    disable_device_automation,
    import_bundle,
    import_pairing,
    install_automation,
    install_device_automation,
    mcp_configuration,
)
from cloud_memory_hub.local_outbox import OutboxError
from cloud_memory_hub.privacy import PrivacyError, parse_json
from cloud_memory_hub.repository_identity import workspace_fingerprint
from cloud_memory_hub.transport import RemoteConnection, TransportError


def _repository_register_url(key: str, config_file: Path | None) -> str | None:
    target = config_file
    if target is None:
        root = default_client_root()
        if not root.is_dir():
            return None
        candidates = sorted(root.glob("*/agent.json"))
        if len(candidates) != 1:
            return None
        target = candidates[0]
    try:
        settings = AgentSettings.from_file(target)
        connection = RemoteConnection.from_file(settings.connection_file)
    except (AgentConfigurationError, TransportError, OSError, ValueError):
        return None
    origin = connection.origin.rstrip("/")
    return f"{origin}/hub?view=devices&repository_key={key}"


def main():
    # The connection wizard captures this CLI's help and JSON output in a pipe.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="cloud-memory-setup")
    commands = parser.add_subparsers(dest="command", required=True)
    pairing = commands.add_parser("import", help="校验并安装网页下载的配对文件")
    pairing.add_argument("--pairing-file", type=Path, required=True)
    pairing.add_argument("--client-root", type=Path)
    automation = commands.add_parser("automation", help="为设备或项目启用自动记忆")
    automation.add_argument(
        "--agent",
        choices=[
            "claude",
            "codex",
            "dsh",
            "antigravity",
            "t3-code",
            "opencode",
            "hermes",
            "workbuddy",
            "cursor",
            "windsurf",
        ],
        required=True,
    )
    binding = automation.add_mutually_exclusive_group(required=True)
    binding.add_argument("--workspace", type=Path)
    binding.add_argument("--device", action="store_true")
    automation.add_argument("--home", type=Path)
    automation.add_argument(
        "--register-host", action="store_true", help="登记 DeepSeek Harness 插件"
    )
    automation.add_argument(
        "--config-file", type=Path, help="复用已有配对，省略时从标准输入接收配对"
    )
    disable = commands.add_parser("automation-disable", help="关闭本机 Agent 的自动记忆")
    disable.add_argument("--agent", required=True)
    disable.add_argument("--home", type=Path)
    disable.add_argument("--config-file", type=Path, required=True)
    repository = commands.add_parser("repository-key", help="输出当前仓库的自动归属指纹")
    repository.add_argument("--workspace", type=Path, default=Path.cwd())
    repository.add_argument(
        "--config-file", type=Path, help="可选：结合已配对设备配置输出管理页一键登记链接"
    )
    status = commands.add_parser("status", help="查看队列，可选检查实际远程授权")
    status.add_argument("--config-file", type=Path, required=True)
    status.add_argument("--check-remote", action="store_true")
    mcp = commands.add_parser("mcp-config", help="输出此设备的 MCP 配置，不修改已有 Agent")
    mcp.add_argument("--config-file", type=Path, required=True)
    mcp.add_argument("--format", choices=["json", "codex", "antigravity"], default="json")
    service = commands.add_parser("service", help="管理 Mac 登录后运行的队列补传服务")
    service.add_argument("action", choices=["install", "start", "status", "stop", "uninstall"])
    service.add_argument("--config-file", type=Path, required=True)
    args = parser.parse_args()
    if (
        args.command == "automation"
        and args.register_host
        and (not args.device or args.agent != "dsh")
    ):
        automation.error("--register-host 需要 --device --agent dsh")
    try:
        if args.command == "import":
            result = asyncio.run(import_pairing(args.pairing_file, client_root=args.client_root))
        elif args.command == "automation":
            config_file = args.config_file
            if config_file is None:
                try:
                    raw = sys.stdin.buffer.read(4097)
                    if len(raw) > 4096:
                        raise ValueError
                    bundle = PairingBundle.model_validate(parse_json(raw))
                except (ValueError, PrivacyError):
                    raise ClientSetupError("pairing_file_invalid") from None
                if args.device and bundle.automation_mode != "device":
                    raise ClientSetupError("automatic_memory_permission_required")
                imported = asyncio.run(import_bundle(bundle))
                config_file = Path(imported["config_file"])
            if args.device:
                result = asyncio.run(
                    install_device_automation(
                        config_file,
                        agent=args.agent,
                        home=args.home,
                        register_host=args.register_host,
                    )
                )
            else:
                result = install_automation(
                    config_file, agent=args.agent, workspace=args.workspace, home=args.home
                )
        elif args.command == "automation-disable":
            result = asyncio.run(
                disable_device_automation(args.config_file, agent=args.agent, home=args.home)
            )
        elif args.command == "repository-key":
            key = workspace_fingerprint(args.workspace.absolute())
            if key is None:
                raise ClientSetupError("repository_identity_unavailable")
            result = {"repository_key": key}
            register_url = _repository_register_url(key, args.config_file)
            if register_url is not None:
                result["register_url"] = register_url
        elif args.command == "status":
            result = asyncio.run(client_status(args.config_file, check_remote=args.check_remote))
        elif args.command == "mcp-config":
            result = mcp_configuration(args.config_file)
            if args.format == "codex":
                server = result["mcpServers"]["cloud-memory-hub"]
                print("[mcp_servers.cloud-memory-hub]")
                print("command = " + json.dumps(server["command"], ensure_ascii=False))
                print("args = " + json.dumps(server["args"], ensure_ascii=False))
                return 0
        else:
            actions = {
                "install": service_install,
                "start": service_start,
                "status": service_status,
                "stop": service_stop,
                "uninstall": service_uninstall,
            }
            result = actions[args.action](args.config_file)
        print(json.dumps(result, ensure_ascii=False))
        if args.command == "automation" and result.get("status") == "dsh_profile_action_required":
            return 3
        if args.command == "status" and result["remote"]["status"] == "unavailable":
            return 3 if result["remote"]["retryable"] else 2
        if args.command == "status" and result["processing"]["status"] in {
            "partial",
            "unavailable",
        }:
            return 3 if any(item.get("retryable") for item in result["processing"]["events"]) else 2
        return 0
    except ClientSetupError as error:
        print(json.dumps({"error": str(error), "retryable": False}), file=sys.stderr)
        return 2
    except ClientServiceError as error:
        print(json.dumps({"error": error.code, "retryable": False}), file=sys.stderr)
        return 2
    except (AgentConfigurationError, OutboxError, TransportError, OSError, ValueError) as error:
        result = failure(error)
        print(json.dumps(result), file=sys.stderr)
        return 3 if result["retryable"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
