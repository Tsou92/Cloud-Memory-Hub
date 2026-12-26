"""Antigravity lifecycle hooks for authorized device and project turns."""

import asyncio
import json
import os
import re
import stat
import sys
from pathlib import Path

from cloud_memory_hub.agent_access import MAX_CAPTURE_BYTES, AgentAccessError
from cloud_memory_hub.agent_hook import (
    DENIED,
    MAX_HOOK_BYTES,
    _identifier,
    _identity,
    _run_message,
    process_message,
)
from cloud_memory_hub.claude_hook import error_category
from cloud_memory_hub.claude_hook import failure as claude_failure
from cloud_memory_hub.client_routing import reported_directory
from cloud_memory_hub.local_outbox import OutboxError
from cloud_memory_hub.onboarding.connect import ConnectError, checked_path, windows_acl
from cloud_memory_hub.privacy import parse_json

ADAPTER_ID = "antigravity"
EVENTS = frozenset({"PreInvocation", "Stop"})
SILENT = {}
_ABORTED_REASONS = frozenset({"USER_CANCELED", "ERROR"})
_MAX_TRANSCRIPT_BYTES = 64 * 1024 * 1024
_HOST_DATA = ("antigravity", "antigravity-cli", "antigravity-ide")


def antigravity_context(text):
    return {
        "injectSteps": [{"systemMessage": {"systemMessage": text}}],
        "terminationBehavior": "",
    }


def antigravity_failure(code, *, denied=False):
    claude_output, status = claude_failure(code, denied=denied)
    message = claude_output["hookSpecificOutput"]["additionalContext"]
    return antigravity_context(message), status


def _safe_transcript_path(value):
    if type(value) is not str or not value.strip() or "\x00" in value:
        return None
    path = Path(value)
    if not path.is_absolute():
        return None
    return path


def _read_jsonl_records(path):
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    expected = None
    try:
        if os.name == "nt":
            checked_path(path)
            expected = path.lstat()
            windows_acl(path, require_private=False)
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        return None
    except (ConnectError, OSError):
        raise AgentAccessError("hook_visible_text_invalid") from None
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or (os.name != "nt" and info.st_uid != os.getuid())
            or (expected is not None and not os.path.samestat(info, expected))
            or info.st_nlink != 1
            or info.st_size > _MAX_TRANSCRIPT_BYTES
        ):
            raise AgentAccessError("hook_visible_text_invalid")
        raw = stream.read(_MAX_TRANSCRIPT_BYTES + 1)
    if len(raw) > _MAX_TRANSCRIPT_BYTES:
        raise AgentAccessError("hook_input_too_large")
    try:
        lines = raw.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        raise AgentAccessError("hook_visible_text_invalid") from None
    records = []
    for line in lines:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            records.append(item)
    return records


def _current_turn(path):
    records = _read_jsonl_records(path)
    if records is None:
        return None, []
    latest_user = None
    planners = []
    for record in records:
        kind = record.get("type")
        if kind == "USER_INPUT":
            latest_user = record
            planners = []
        elif kind == "PLANNER_RESPONSE" and latest_user is not None:
            planners.append(record)
    return latest_user, planners


def _resolve_full_content(transcript_path, record):
    content = record.get("content")
    truncated = record.get("truncated_fields")
    step_index = record.get("step_index")
    kind = record.get("type")
    if (
        isinstance(truncated, list)
        and "content" in truncated
        and type(step_index) is int
        and step_index >= 0
    ):
        full_path = transcript_path.parent / "transcript_full.jsonl"
        full_records = _read_jsonl_records(full_path)
        if full_records:
            for item in reversed(full_records):
                if item.get("type") == kind and item.get("step_index") == step_index:
                    full_content = item.get("content")
                    if isinstance(full_content, str):
                        return full_content
                    break
    return content


def _matches_user_turn(user_record, last_user_input, transcript_path):
    recorded = _resolve_full_content(transcript_path, user_record)
    if type(recorded) is not str:
        return False
    if recorded == last_user_input:
        return True
    truncated = user_record.get("truncated_fields")
    return (
        isinstance(truncated, list)
        and "content" in truncated
        and last_user_input.startswith(recorded)
    )


def _check_workspace(raw, workspace):
    if workspace is None:
        raise AgentAccessError("hook_workspace_required")
    workspace = Path(workspace)
    cwd_resolved = Path.cwd().resolve()
    if (
        not workspace.is_absolute()
        or str(workspace.resolve()) != str(workspace)
        or cwd_resolved not in {workspace, workspace / ".agents"}
        or raw.get("cwd") != str(workspace)
    ):
        raise AgentAccessError("hook_workspace_mismatch")
    workspace_paths = raw.get("workspacePaths")
    if workspace_paths is not None:
        if type(workspace_paths) is not list or any(type(p) is not str for p in workspace_paths):
            raise AgentAccessError("hook_workspace_mismatch")
        if workspace_paths and str(workspace) not in workspace_paths:
            raise AgentAccessError("hook_workspace_mismatch")
    return workspace


def _device_workspace(raw):
    reported = raw.get("cwd")
    directory = reported_directory(reported)
    roots = raw.get("workspacePaths", [])
    if (
        type(roots) is not list
        or len(roots) > 32
        or (directory is None and (reported not in (None, "") or roots))
    ):
        raise AgentAccessError("hook_workspace_mismatch")
    workspaces = [reported_directory(root) for root in roots]
    if any(root is None or ".." in root.parts for root in workspaces) or (
        directory is not None
        and (
            ".." in directory.parts
            or workspaces
            and not any(directory.resolve().is_relative_to(root.resolve()) for root in workspaces)
        )
    ):
        raise AgentAccessError("hook_workspace_mismatch")


def _device_transcript(raw_path, conversation_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", conversation_id):
        raise AgentAccessError("hook_identity_missing_or_invalid")
    if raw_path is None:
        return None
    if type(raw_path) is not str or len(raw_path) > 4096:
        raise AgentAccessError("hook_visible_text_invalid")
    home = Path.home()
    if raw_path.startswith("~/"):
        raw_path = str(home / raw_path[2:])
    path = _safe_transcript_path(raw_path)
    # Antigravity 2.42 also supplies the full transcript directly in hook payloads.
    expected = {
        home / ".gemini" / host / "brain" / conversation_id / ".system_generated/logs" / filename
        for host in _HOST_DATA
        for filename in ("transcript.jsonl", "transcript_full.jsonl")
    }
    if path not in expected:
        raise AgentAccessError("hook_visible_text_invalid")
    try:
        checked_path(path)
    except (ConnectError, OSError, ValueError):
        raise AgentAccessError("hook_visible_text_invalid") from None
    return path


def _device_turn_id(step_index, prompt):
    return f"step:{step_index}:{_identity('antigravity-user', prompt)}"


def antigravity_message(raw, workspace, *, automatic=False):
    """Validate Antigravity hook input and extract a bounded visible turn event."""
    if type(raw) is not dict:
        raise AgentAccessError("hook_input_invalid")
    event = raw.get("hookEventName")
    if event not in EVENTS or "cursor_version" in raw:
        return None
    if automatic:
        _device_workspace(raw)
    else:
        _check_workspace(raw, workspace)
    conversation_id = _identifier(raw.get("conversationId"))
    transcript_raw = raw.get("transcriptPath")
    if automatic:
        transcript_path = _device_transcript(transcript_raw, conversation_id)
    else:
        transcript_path = _safe_transcript_path(transcript_raw)
        if transcript_raw is not None and transcript_path is None:
            raise AgentAccessError("hook_visible_text_invalid")

    from one_memory.live_capture import _plain, _user_text

    if event == "PreInvocation":
        raw_text = raw.get("lastUserInput")
        if type(raw_text) is not str:
            raise AgentAccessError("hook_visible_text_missing")
        if len(raw_text.encode()) > MAX_HOOK_BYTES:
            raise AgentAccessError("hook_input_too_large")
        text, _ = _user_text(ADAPTER_ID, raw_text)
        if text is None:
            return None
        latest_user = None
        initial_steps = raw.get("initialNumSteps")
        if transcript_path is not None:
            latest_user, planners = _current_turn(transcript_path)
            if (
                latest_user is not None
                and planners
                and _matches_user_turn(latest_user, raw_text, transcript_path)
            ):
                last_planner_step = planners[-1].get("step_index")
                if (
                    type(initial_steps) is not int
                    or initial_steps < 0
                    or type(last_planner_step) is not int
                    or last_planner_step >= initial_steps
                    or (
                        automatic
                        and type(raw.get("invocationNum")) is int
                        and raw["invocationNum"] > 0
                        and planners[-1].get("tool_calls")
                    )
                ):
                    return None
        if type(initial_steps) is int and initial_steps >= 0:
            turn_id = (
                _device_turn_id(initial_steps, raw_text)
                if automatic
                else f"invocation:{initial_steps}"
            )
        elif (
            latest_user is not None
            and type(latest_user.get("step_index")) is int
            and latest_user["step_index"] >= 0
            and _matches_user_turn(latest_user, raw_text, transcript_path)
        ):
            step_index = latest_user["step_index"]
            turn_id = _device_turn_id(step_index, raw_text) if automatic else f"step:{step_index}"
        else:
            raise AgentAccessError("hook_identity_missing_or_invalid")
        return event, "user", text, conversation_id, turn_id

    if raw.get("terminationReason") in _ABORTED_REASONS or (
        automatic and raw.get("fullyIdle") is False
    ):
        return None
    if transcript_path is None:
        raise AgentAccessError("hook_visible_text_missing")
    latest_user, planners = _current_turn(transcript_path)
    final_planner = None
    for record in reversed(planners):
        if record.get("status") not in {None, "DONE"} or record.get("tool_calls"):
            continue
        content = record.get("content")
        if isinstance(content, str) and content.strip():
            final_planner = record
            break
    if final_planner is None:
        return None
    if automatic:
        last_prompt = raw.get("lastUserInput")
        if latest_user is None or (
            last_prompt is not None
            and (
                type(last_prompt) is not str
                or not _matches_user_turn(latest_user, last_prompt, transcript_path)
            )
        ):
            return None
    step_index = (latest_user if automatic else final_planner).get("step_index")
    if type(step_index) is not int or step_index < 0:
        raise AgentAccessError("hook_identity_missing_or_invalid")
    full_content = _resolve_full_content(transcript_path, final_planner)
    if type(full_content) is not str:
        raise AgentAccessError("hook_visible_text_missing")
    if len(full_content.encode()) > MAX_CAPTURE_BYTES:
        raise AgentAccessError("hook_input_too_large")
    cleaned = _plain(full_content)
    if cleaned is None:
        return None
    turn_id = f"step:{step_index}"
    if automatic:
        prompt = (
            last_prompt
            if last_prompt is not None
            else _resolve_full_content(transcript_path, latest_user)
        )
        if type(prompt) is not str or len(prompt.encode()) > MAX_HOOK_BYTES:
            raise AgentAccessError("hook_visible_text_invalid")
        turn_id = _device_turn_id(step_index, prompt)
    return event, "assistant", cleaned, conversation_id, turn_id


async def process_antigravity_message(
    service, message, *, adapter=ADAPTER_ID, automatic=False, include_global=False
):
    event, role, text, native_session, native_prompt = message
    if event == "PreInvocation":
        binding = (
            service.connection.instance_id,
            service.connection.device_id,
            service.scope_id,
            service.source_id,
        )
        request_id = _identity(*binding, native_session, native_prompt, role)
        session_id = _identity(*binding, native_session)
        prepared = service.prepare_event(
            {
                "messages": [{"role": role, "text": text}],
                "metadata": {
                    "adapter_id": adapter,
                    "capture_kind": "visible_hook",
                    "capture_version": 1,
                },
            },
            request_id=request_id,
            session_id=session_id,
            kind="conversation_turn",
        )
        try:
            state = service.outbox.event_state(prepared.event_id, prepared.payload_digest())
        except OutboxError as error:
            code = (
                "request_identity_conflict"
                if str(error) == "event_identity_conflict"
                else "agent_outbox_unavailable"
            )
            raise AgentAccessError(code) from None
        if state == "conflict":
            raise AgentAccessError("request_identity_conflict")
        if state == "matching":
            return SILENT, {
                "event": event,
                "capture": "replayed",
                "recall": "not_requested",
                "processing_state": "not_checked",
            }
    return await process_message(
        service,
        message,
        adapter=adapter,
        recall_event="PreInvocation",
        context_output=antigravity_context,
        failure_output=antigravity_failure,
        silent_output=SILENT,
        automatic=automatic,
        include_global=include_global,
    )


def run_antigravity_hook_process(config_file, workspace, *, automatic=False):
    event = None
    try:
        data = sys.stdin.buffer.read(MAX_HOOK_BYTES + 1)
        if len(data) > MAX_HOOK_BYTES:
            raise AgentAccessError("hook_input_too_large")
        raw = parse_json(data)
        if type(raw) is dict and raw.get("hookEventName") in EVENTS:
            event = raw["hookEventName"]
        message = antigravity_message(raw, workspace, automatic=automatic)
        if message is None:
            print(json.dumps(SILENT))
            return 0
        fallback_native_prompt = None
        if automatic and event == "Stop":
            # PreInvocation reports a step count. It can already include the current user step.
            _, step, prompt_tag = message[4].split(":")
            fallback_native_prompt = f"step:{int(step) + 1}:{prompt_tag}"
        output, status = asyncio.run(
            _run_message(
                config_file,
                raw,
                message,
                ADAPTER_ID,
                automatic=automatic,
                recall_event="PreInvocation",
                processor=process_antigravity_message,
                silent_output=SILENT,
                fallback_native_prompt=fallback_native_prompt,
            )
        )
    except Exception as error:
        code = (
            error.code
            if isinstance(error, AgentAccessError)
            else "hook_configuration_or_input_invalid"
        )
        denied = code in DENIED
        output, failure_status = (
            antigravity_failure(code, denied=denied) if event == "PreInvocation" else (SILENT, None)
        )
        status = {
            "capture": "unavailable",
            "recall": failure_status["state"] if failure_status else "not_requested",
            "error": code,
            "error_category": (
                failure_status["error_category"]
                if failure_status
                else error_category(code, denied=denied)
            ),
        }
    print(json.dumps(output, ensure_ascii=False))
    if status is not None:
        print(json.dumps({"component": "agent_hook", **status}), file=sys.stderr)
    return 0
