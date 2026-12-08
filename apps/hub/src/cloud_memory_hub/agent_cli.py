"""Small JSON command surface for the same operations exposed over MCP."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from cloud_memory_hub.agent_config import AgentConfigurationError, AgentSettings
from cloud_memory_hub.events import EventError
from cloud_memory_hub.local_outbox import OutboxError
from cloud_memory_hub.privacy import PrivacyError, parse_json
from cloud_memory_hub.transport import TransportError

COMMANDS = {
    "search": ("search", {"query", "limit"}),
    "recent": ("recent", {"limit", "offset"}),
    "session-briefs": ("session_briefs", {"query", "limit"}),
    "session-markdown": ("session_markdown", {"session_ref", "cursor"}),
    "remember": ("remember", {"text", "request_id", "session_id"}),
    "handoff-save": (
        "handoff_save",
        {"goal", "state", "decisions", "next_steps", "blockers", "request_id", "session_id"},
    ),
    "handoff-load": ("handoff_load", {"handoff_id"}),
    "status": ("status", set()),
    "sync": ("status", set()),
}


def failure(error):
    from cloud_memory_hub.agent_access import AgentAccessError

    if isinstance(error, (TransportError, AgentAccessError)):
        return {"error": error.code, "retryable": error.retryable}
    if isinstance(
        error,
        (AgentAccessError, AgentConfigurationError, EventError, OutboxError, PrivacyError),
    ):
        return {"error": str(error), "retryable": False}
    return {"error": "agent_operation_unavailable", "retryable": False}


def handoff_markdown(result: dict) -> str:
    from cloud_memory_hub.agent_access import AgentAccessError

    if result.get("served_from_cache"):
        raise AgentAccessError("handoff_export_requires_live_read", retryable=True)

    handoff = result["handoff"]
    lines = ["# Cloud Memory Hub 项目交接卡 · v1", "", f"交接编号：{result['handoff_id']}"]
    sections = (
        ("目标", (handoff["goal"],)),
        ("当前进度", (handoff["state"],)),
        ("已定决策", handoff["decisions"]),
        ("下一步", handoff["next_steps"]),
        ("阻碍", handoff["blockers"]),
    )
    for title, entries in sections:
        lines.extend(("", f"## {title}"))
        for entry in entries or ("（未记录）",):
            lines.append("")
            # Render historical text literally, including Markdown headings and links.
            lines.extend(f"    {line}" if line.strip() else "" for line in entry.splitlines())
    return "\n".join(lines).rstrip()


async def invoke(service, command, payload):
    from cloud_memory_hub.agent_access import AgentAccessError

    name, fields = COMMANDS[command]
    if type(payload) is not dict or payload.keys() - fields:
        raise AgentAccessError("agent_arguments_invalid")
    try:
        if command == "sync":
            return await service.status(sync=True)
        return await getattr(service, name)(**payload)
    except TypeError:
        raise AgentAccessError("agent_arguments_invalid") from None


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="cloud-memory-agent")
    parser.add_argument("--config-file", type=Path, required=True)
    hooks = {
        "claude-hook": "claude-code",
        "codex-hook": "codex",
        "dsh-hook": "deepseek-harness",
        "antigravity-hook": "antigravity",
        "opencode-hook": "opencode",
        "hermes-hook": "hermes",
        "workbuddy-hook": "workbuddy",
    }
    parser.add_argument("command", choices=["init", "upgrade-outbox", *hooks, *COMMANDS])
    binding = parser.add_mutually_exclusive_group()
    binding.add_argument("--workspace", type=Path)
    binding.add_argument("--device", action="store_true")
    parser.add_argument("--backup-file", type=Path)
    parser.add_argument("--format", choices=("json", "nas-markdown"), default="json")
    args = parser.parse_args()
    if (args.command == "upgrade-outbox") != (args.backup_file is not None):
        parser.error("--backup-file is required only for upgrade-outbox")
    if args.format == "nas-markdown" and args.command != "handoff-load":
        parser.error("--format nas-markdown requires handoff-load")
    if args.command == "antigravity-hook":
        from cloud_memory_hub.antigravity_hook import run_antigravity_hook_process

        return run_antigravity_hook_process(args.config_file, args.workspace, automatic=args.device)
    if args.command in hooks:
        from cloud_memory_hub.agent_hook import run_hook_process

        return run_hook_process(
            args.config_file, args.workspace, adapter=hooks[args.command], automatic=args.device
        )
    if args.workspace is not None or args.device:
        parser.error("--workspace and --device are only accepted by Agent hooks")
    try:
        settings = AgentSettings.from_file(args.config_file)
        if args.command == "upgrade-outbox":
            print(json.dumps(settings.upgrade_outbox(args.backup_file)))
            return 0
        service = settings.open(initialize=args.command == "init")
        if args.command == "init":
            result = {"status": "initialized", **asyncio.run(service.status())}
        else:
            payload = {}
            if args.command not in {"status", "sync"}:
                data = sys.stdin.buffer.read(64 * 1024 + 1)
                if len(data) > 64 * 1024:
                    raise PrivacyError("agent_input_too_large")
                payload = parse_json(data)
            result = asyncio.run(invoke(service, args.command, payload))
        if args.format == "nas-markdown":
            print(handoff_markdown(result))
        else:
            print(json.dumps(result, ensure_ascii=False))
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        result = failure(error)
        print(json.dumps(result), file=sys.stderr)
        return 3 if result["retryable"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
