"""Opt-in Hermes terminal hooks for an explicitly bound workspace."""

import json
import os
import stat
import subprocess
from pathlib import Path

MAX_BYTES = 64 * 1024
MAX_BINDINGS_BYTES = 1024 * 1024


def _binding(workspace):
    path = Path(__file__).with_name("bindings.json")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            return None
        raw = file.read(MAX_BINDINGS_BYTES + 1)
    if len(raw) > MAX_BINDINGS_BYTES:
        return None
    value = json.loads(raw)
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        return None
    entries = value.get("bindings")
    if not isinstance(entries, list):
        return None
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("workspace") != str(workspace):
            continue
        command = entry.get("command")
        if (
            isinstance(command, list)
            and len(command) == 6
            and all(isinstance(argument, str) for argument in command)
            and Path(command[0]).is_absolute()
            and Path(command[0]).name == "cloud-memory-agent"
            and command[1] == "--config-file"
            and Path(command[2]).is_absolute()
            and command[3:] == ["hermes-hook", "--workspace", str(workspace)]
        ):
            return command
    return None


def _forward(context, event, field, text, session_id, turn_id):
    if not all(isinstance(value, str) and value.strip() for value in (text, session_id, turn_id)):
        return None
    try:
        if (
            context.session_surface() != "cli"
            or context.in_delegated_child(include_subprocesses=True)
            or context.fork_origin()
            or context.turn_origin() is not None
        ):
            return None
        reported = context.session_cwd()
        if not reported or not Path(reported).is_absolute():
            return None
        workspace = Path(reported).resolve(strict=True)
        command = _binding(workspace)
        if not command:
            return None
        hook = {
            "hook_event_name": event,
            "cwd": str(workspace),
            "session_id": session_id,
            "turn_id": turn_id,
            field: text,
        }
        request = json.dumps(hook, ensure_ascii=False).encode("utf-8")
        if len(request) > MAX_BYTES:
            return None
        # Hermes may export dependencies for a different Python interpreter.
        environment = os.environ.copy()
        environment.pop("PYTHONHOME", None)
        environment.pop("PYTHONPATH", None)
        completed = subprocess.run(
            command,
            input=request,
            capture_output=True,
            cwd=workspace,
            env=environment,
            timeout=11,
            check=False,
        )
        if completed.returncode:
            return None
        return json.loads(completed.stdout)
    except (AttributeError, OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return None


def register(context):
    def before(**event):
        result = _forward(
            context,
            "UserPromptSubmit",
            "prompt",
            event.get("user_message"),
            event.get("session_id"),
            event.get("turn_id"),
        )
        hook = result.get("hookSpecificOutput") if isinstance(result, dict) else None
        text = hook.get("additionalContext") if isinstance(hook, dict) else None
        return {"context": text} if isinstance(text, str) and text.strip() else None

    def after(**event):
        _forward(
            context,
            "Stop",
            "last_assistant_message",
            event.get("assistant_response"),
            event.get("session_id"),
            event.get("turn_id"),
        )

    context.register_hook("pre_llm_call", before)
    context.register_hook("post_llm_call", after)
