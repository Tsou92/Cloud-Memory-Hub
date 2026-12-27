"""Native hooks for automatic capture and session continuation."""

import asyncio
import hashlib
import json
import sys
from dataclasses import replace
from pathlib import Path
from uuid import UUID

from cloud_memory_hub.agent_access import AgentAccessError
from cloud_memory_hub.agent_config import AgentSettings
from cloud_memory_hub.claude_hook import error_category, failure, output_context
from cloud_memory_hub.privacy import parse_json
from cloud_memory_hub.recall import prepare_search_query, render_context
from cloud_memory_hub.transport import TransportError

MAX_HOOK_BYTES = 64 * 1024
HOOK_NETWORK_DEADLINE = 8.0
DEVICE_HOOK_NETWORK_DEADLINE = 6.0
EVENTS = {"UserPromptSubmit": ("prompt", "user"), "Stop": ("last_assistant_message", "assistant")}
CURSOR_EVENTS = {
    "beforeSubmitPrompt": ("prompt", "user"),
    "afterAgentResponse": ("text", "assistant"),
}
WINDSURF_EVENTS = {
    "pre_user_prompt": ("user_prompt", "user"),
    "post_cascade_response": ("response", "assistant"),
}
# DeepSeek Harness has no shell hooks; packages/dsh-plugin forwards the same events.
TURN_FIELDS = {
    "claude-code": "prompt_id",
    "codex": "turn_id",
    "deepseek-harness": "turn_id",
    "opencode": "turn_id",
    "hermes": "turn_id",
    "workbuddy": "generation_id",
    "cursor": "generation_id",
    "windsurf": "execution_id",
}
SILENT = {"continue": True, "suppressOutput": True}
CURSOR_SILENT = {"continue": True}
WINDSURF_SILENT = {}
DENIED = {
    "device_authentication_required",
    "source_permission_required",
    "scope_permission_required",
    "recall_authority_changed",
}


def _identifier(value):
    if type(value) is not str or not value.strip() or len(value) > 512:
        raise AgentAccessError("hook_identity_missing_or_invalid")
    return value


def _identity(*parts):
    value = json.dumps(["cmh-visible-hook-v1", *parts], ensure_ascii=False).encode()
    return str(UUID(bytes=hashlib.sha256(value).digest()[:16], version=4))


def _require_workspace(raw, workspace):
    """Validate the binding before touching private configuration or native helpers."""
    if workspace is None:
        raise AgentAccessError("hook_workspace_required")
    workspace = Path(workspace)
    reported_cwd = raw.get("cwd")
    if (
        not workspace.is_absolute()
        or workspace.resolve() != workspace
        or Path.cwd() != workspace
        or type(reported_cwd) is not str
        or not Path(reported_cwd).is_absolute()
    ):
        raise AgentAccessError("hook_workspace_mismatch")
    try:
        reported_workspace = Path(reported_cwd).resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise AgentAccessError("hook_workspace_mismatch") from None
    if reported_workspace != workspace:
        raise AgentAccessError("hook_workspace_mismatch")


def _reported_cwd(raw, *, adapter):
    if adapter in {"cursor", "windsurf"}:
        roots = raw.get("workspace_roots")
        if isinstance(roots, list) and roots and type(roots[0]) is str and roots[0]:
            return roots[0]
    return raw.get("cwd")


def _cursor_context_output(text):
    return {"continue": True, "additional_context": text}


def _cursor_failure_output(code, *, denied=False):
    # Cursor treats non-zero exit or arbitrary text as a blocked turn. Fail open silently.
    return CURSOR_SILENT, {
        "state": "denied" if denied else "unavailable",
        "error_category": error_category(code, denied=denied),
    }


def _windsurf_failure_output(code, *, denied=False):
    return WINDSURF_SILENT, {
        "state": "denied" if denied else "unavailable",
        "error_category": error_category(code, denied=denied),
    }


def visible_message(raw, workspace, *, adapter="claude-code", automatic=False):
    if type(raw) is not dict or adapter not in TURN_FIELDS:
        raise AgentAccessError("hook_input_invalid")
    if adapter == "cursor":
        event = raw.get("hook_event_name")
        if event not in CURSOR_EVENTS:
            return None
        if not automatic:
            _require_workspace({"cwd": _reported_cwd(raw, adapter=adapter)}, workspace)
        session = _identifier(raw.get("conversation_id"))
        prompt = _identifier(raw.get("generation_id"))
        field, role = CURSOR_EVENTS[event]
        text = raw.get(field)
        if type(text) is not str:
            raise AgentAccessError("hook_visible_text_missing")
        if len(text.encode()) > MAX_HOOK_BYTES:
            raise AgentAccessError("hook_input_too_large")
        from one_memory.live_capture import _messages

        rows = _messages("cursor", {"hook_event_name": event, field: text, "generation_id": prompt})
        if not rows:
            return None
        if len(rows) != 1 or rows[0][0] != role:
            raise AgentAccessError("hook_visible_text_invalid")
        return event, role, rows[0][2], session, prompt
    if adapter == "windsurf":
        event = raw.get("agent_action_name")
        if event not in WINDSURF_EVENTS:
            return None
        if not automatic:
            _require_workspace({"cwd": _reported_cwd(raw, adapter=adapter)}, workspace)
        session = _identifier(raw.get("trajectory_id"))
        prompt = _identifier(raw.get("execution_id"))
        field, role = WINDSURF_EVENTS[event]
        tool_info = raw.get("tool_info")
        if type(tool_info) is not dict:
            raise AgentAccessError("hook_visible_text_missing")
        text = tool_info.get(field)
        if type(text) is not str:
            raise AgentAccessError("hook_visible_text_missing")
        if len(text.encode()) > MAX_HOOK_BYTES:
            raise AgentAccessError("hook_input_too_large")
        from one_memory.live_capture import _messages

        # Normalize to the upstream visible-text filter without reading transcript files.
        synth_event = "beforeSubmitPrompt" if role == "user" else "afterAgentResponse"
        synth_field = "prompt" if role == "user" else "text"
        rows = _messages(
            "windsurf",
            {"hook_event_name": synth_event, synth_field: text, "execution_id": prompt},
        )
        if not rows:
            return None
        if len(rows) != 1 or rows[0][0] != role:
            raise AgentAccessError("hook_visible_text_invalid")
        return event, role, rows[0][2], session, prompt
    event = raw.get("hook_event_name")
    if event not in EVENTS or "cursor_version" in raw:
        return None
    if adapter == "workbuddy" and any(
        raw.get(flag) is True
        for flag in ("is_internal_continuation", "stop_hook_active", "is_truncation_recovery")
    ):
        return None
    if not automatic:
        _require_workspace(raw, workspace)
    session = _identifier(raw.get("session_id"))
    turn_field = TURN_FIELDS[adapter]
    prompt = _identifier(raw.get(turn_field))
    field, role = EVENTS[event]
    text = raw.get(field)
    if type(text) is not str:
        raise AgentAccessError("hook_visible_text_missing")
    if len(text.encode()) > MAX_HOOK_BYTES:
        raise AgentAccessError("hook_input_too_large")
    from one_memory.live_capture import _messages

    # Do not pass transcript paths, alternate identities, tools or role lists.
    rows = _messages(adapter, {"hook_event_name": event, field: text, turn_field: prompt})
    if not rows:
        return None
    if len(rows) != 1 or rows[0][0] != role:
        raise AgentAccessError("hook_visible_text_invalid")
    if adapter == "workbuddy" and role == "user" and rows[0][1].value != "person":
        return None
    return event, role, rows[0][2], session, prompt


async def _run_bounded_reads(requests, read, *, deadline_at):
    """Run sub-reads concurrently and return per-task results or timeout errors."""
    if deadline_at is not None and deadline_at <= asyncio.get_running_loop().time():
        return [
            AgentAccessError("hook_network_deadline_exceeded", retryable=True) for _ in requests
        ]
    tasks = [asyncio.create_task(read(*request)) for request in requests]
    try:
        timeout = (
            None
            if deadline_at is None
            else max(0.0, deadline_at - asyncio.get_running_loop().time())
        )
        _, pending = await asyncio.wait(tasks, timeout=timeout)
        if pending:
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
    except BaseException:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    results = []
    for task in tasks:
        if task in pending:
            results.append(AgentAccessError("hook_network_deadline_exceeded", retryable=True))
            continue
        try:
            results.append(task.result())
        except BaseException as error:
            results.append(error)
    return results


async def _recall(service, text, conversation_id, *, include_global=False, deadline_at=None):
    try:
        query, truncated = prepare_search_query(service.scope_id, text, service.privacy)
    except TransportError as error:
        raise AgentAccessError(error.code) from None
    requests = (
        (
            service.scope_id,
            "session-briefs",
            {"query": query.query, "limit": 3, "exclude_conversation_id": conversation_id},
        ),
        (service.scope_id, "memory-search", query.model_dump(mode="json")),
    )
    if include_global:
        requests += (("global", "memory-search", query.model_dump(mode="json")),)

    async def read(scope_id, operation, body):
        if scope_id == service.scope_id:
            return await service._read(operation, body)
        return await service._read_in_scope(scope_id, operation, body)

    results = await _run_bounded_reads(requests, read, deadline_at=deadline_at)
    if (
        isinstance(results[0], AgentAccessError)
        and results[0].code == "remote_endpoint_unavailable"
    ):
        # Older Hubs can still recall their original scoped history.
        requests = ((service.scope_id, "history-list", {"limit": 5, "offset": 0}), *requests[1:])
        results[0] = (await _run_bounded_reads((requests[0],), read, deadline_at=deadline_at))[0]
    errors = [result for result in results if isinstance(result, BaseException)]
    for error in errors:
        if isinstance(error, AgentAccessError) and (not error.retryable or error.code in DENIED):
            raise error
    if any(not isinstance(error, AgentAccessError) for error in errors):
        raise AgentAccessError("recall_unavailable", retryable=True)
    if len(errors) == len(results):
        raise errors[0]
    replies, unavailable, unavailable_errors = [], [], []
    for (scope_id, operation, _), result in zip(requests, results, strict=True):
        if isinstance(result, AgentAccessError):
            unavailable.append(operation)
            unavailable_errors.append((scope_id, operation, result.code))
            continue
        if (result.instance_id, result.device_id, result.scope_id) != (
            service.connection.instance_id,
            service.connection.device_id,
            scope_id,
        ):
            raise AgentAccessError("recall_authority_changed")
        if result.operation != operation:
            raise AgentAccessError("recall_response_invalid")
        replies.append(result)
    if len({reply.device_revision for reply in replies}) != 1:
        raise AgentAccessError("recall_authority_changed")
    unavailable_ops = tuple(dict.fromkeys(unavailable))
    context = render_context(
        replies, query_truncated=truncated, recent=True, unavailable_operations=unavailable_ops
    )
    return replace(context, unavailable_errors=tuple(unavailable_errors))


async def process_message(
    service,
    message,
    *,
    adapter="claude-code",
    recall_event="UserPromptSubmit",
    context_output=output_context,
    failure_output=failure,
    silent_output=SILENT,
    automatic=False,
    include_global=False,
):
    event, role, text, native_session, native_prompt = message
    binding = (
        service.connection.instance_id,
        service.connection.device_id,
        service.scope_id,
        service.source_id,
    )
    arguments = {
        "adapter_id": adapter,
        "role": role,
        "text": text,
        "request_id": _identity(*binding, native_session, native_prompt, role),
        "session_id": _identity(*binding, native_session),
    }
    # Project DSH uses distinct message IDs; Antigravity may report different step
    # indices. Only link hooks with the same native turn key in both callbacks.
    if (
        role == "assistant"
        and adapter in TURN_FIELDS
        and (adapter != "deepseek-harness" or automatic)
    ):
        arguments["reply_to_record_id"] = _identity(*binding, native_session, native_prompt, "user")
    saved = await service.capture_message(**arguments)
    status = {
        "event": event,
        "capture": saved["status"],
        "recall": "not_requested",
        "processing_state": "not_checked",
    }
    output = silent_output
    try:
        deadline = DEVICE_HOOK_NETWORK_DEADLINE if automatic else HOOK_NETWORK_DEADLINE
        loop = asyncio.get_running_loop()
        outer_deadline_at = loop.time() + deadline
        async with asyncio.timeout_at(outer_deadline_at):
            if not (automatic and event == recall_event):
                delivery_error = await service._deliver()
                if delivery_error is not None:
                    status["capture_error"] = delivery_error.code
            if event == recall_event:
                remaining = max(0.0, outer_deadline_at - loop.time())
                recall_deadline_at = loop.time() + max(0.0, remaining - min(0.25, remaining * 0.25))
                try:
                    context = await _recall(
                        service,
                        text,
                        arguments["session_id"],
                        include_global=include_global,
                        deadline_at=recall_deadline_at,
                    )
                    output = context_output(context.text)
                    status.update(
                        recall=context.state, records=context.records, truncated=context.truncated
                    )
                    if context.unavailable_errors:
                        status["unavailable_operations"] = list(context.unavailable_operations)
                        status["partial_errors"] = [
                            {
                                "operation": operation,
                                "scope": "global" if scope_id == "global" else "project",
                                "error": code,
                                "error_category": error_category(code),
                            }
                            for scope_id, operation, code in context.unavailable_errors
                        ]
                except AgentAccessError as error:
                    denied = error.code in DENIED
                    output, recall_status = failure_output(error.code, denied=denied)
                    status.update(
                        recall=recall_status["state"],
                        recall_error=error.code,
                        error_category=recall_status.get(
                            "error_category", error_category(error.code, denied=denied)
                        ),
                    )
    except TimeoutError:
        status["delivery_error"] = "hook_network_deadline_exceeded"
        if event == recall_event:
            output, recall_status = failure_output("hook_network_deadline_exceeded")
            status.update(
                recall="unavailable",
                recall_error="hook_network_deadline_exceeded",
                error_category=recall_status.get(
                    "error_category", error_category("hook_network_deadline_exceeded")
                ),
            )
    except Exception:
        status["delivery_error"] = "hook_network_unavailable"
        if event == recall_event:
            output, recall_status = failure_output("hook_network_unavailable")
            status.update(
                recall="unavailable",
                recall_error="hook_network_unavailable",
                error_category=recall_status.get(
                    "error_category", error_category("hook_network_unavailable")
                ),
            )
    # Local receipt lookup also runs after cancellation; a queued write stays visible.
    saved = await service.capture_message(**arguments)
    status["capture"] = saved["status"]
    if saved["status"] == "rejected":
        status["capture_error"] = saved["error"]
    elif automatic and saved["status"] == "accepted":
        status["receipt_event_id"] = arguments["request_id"]
    return output, status


async def _run_message(
    config_file,
    raw,
    message,
    adapter,
    *,
    automatic,
    recall_event="UserPromptSubmit",
    processor=process_message,
    silent_output=SILENT,
    fallback_native_prompt=None,
):
    service = AgentSettings.from_file(config_file).open()
    include_global = False
    at_prompt = message[0] in {"UserPromptSubmit", "beforeSubmitPrompt", "pre_user_prompt"}
    if automatic:
        from cloud_memory_hub.client_routing import (
            automatic_service,
            managed_project_hook,
            report_activity,
            reported_directory,
        )

        event, _, _, native_session, native_prompt = message
        cwd = reported_directory(_reported_cwd(raw, adapter=adapter))
        if at_prompt and managed_project_hook(cwd, adapter, event, service.connection.instance_id):
            return silent_output, None
        prepared = await automatic_service(
            service,
            config_file,
            adapter,
            turn_key=_identity("device-turn", adapter, native_session, native_prompt),
            cwd=cwd,
            at_prompt=at_prompt,
            fallback_turn_key=(
                _identity("device-turn", adapter, native_session, fallback_native_prompt)
                if fallback_native_prompt is not None
                else None
            ),
        )
        if prepared is None:
            return silent_output, None
        service, include_global = prepared
    if adapter == "cursor":
        output, status = await processor(
            service,
            message,
            adapter=adapter,
            automatic=automatic,
            include_global=include_global,
            recall_event=recall_event,
            context_output=_cursor_context_output,
            failure_output=_cursor_failure_output,
            silent_output=CURSOR_SILENT,
        )
    elif adapter == "windsurf":
        output, status = await processor(
            service,
            message,
            adapter=adapter,
            automatic=automatic,
            include_global=include_global,
            recall_event=None,
            context_output=lambda _text: WINDSURF_SILENT,
            failure_output=_windsurf_failure_output,
            silent_output=WINDSURF_SILENT,
        )
    else:
        output, status = await processor(
            service,
            message,
            adapter=adapter,
            automatic=automatic,
            include_global=include_global,
            recall_event=recall_event,
        )
    if automatic:
        await report_activity(
            service,
            adapter,
            action="prompt" if at_prompt else "stop",
            recall=status["recall"],
            receipt_event_id=status.pop("receipt_event_id", None),
        )
    return output, status


def run_hook_process(config_file, workspace, *, adapter="claude-code", automatic=False):
    event = None
    recall_event = (
        "beforeSubmitPrompt"
        if adapter == "cursor"
        else None
        if adapter == "windsurf"
        else "UserPromptSubmit"
    )
    silent_output = (
        CURSOR_SILENT
        if adapter == "cursor"
        else WINDSURF_SILENT
        if adapter == "windsurf"
        else SILENT
    )
    try:
        data = sys.stdin.buffer.read(MAX_HOOK_BYTES + 1)
        if len(data) > MAX_HOOK_BYTES:
            raise AgentAccessError("hook_input_too_large")
        raw = parse_json(data)
        if type(raw) is dict:
            if adapter == "cursor" and raw.get("hook_event_name") in CURSOR_EVENTS:
                event = raw["hook_event_name"]
            elif adapter == "windsurf" and raw.get("agent_action_name") in WINDSURF_EVENTS:
                event = raw["agent_action_name"]
            elif raw.get("hook_event_name") in EVENTS:
                event = raw["hook_event_name"]
        message = visible_message(raw, workspace, adapter=adapter, automatic=automatic)
        if message is None:
            if adapter != "workbuddy":
                print(json.dumps(silent_output))
            return 0
        output, status = asyncio.run(
            _run_message(
                config_file,
                raw,
                message,
                adapter,
                automatic=automatic,
                recall_event=recall_event,
                silent_output=silent_output,
            )
        )
    except Exception as error:
        code = (
            error.code
            if isinstance(error, AgentAccessError)
            else "hook_configuration_or_input_invalid"
        )
        denied = code in DENIED
        if adapter == "cursor":
            output, failure_status = (
                _cursor_failure_output(code, denied=denied)
                if event == "beforeSubmitPrompt"
                else (CURSOR_SILENT, None)
            )
        elif adapter == "windsurf":
            output, failure_status = (WINDSURF_SILENT, None)
        else:
            output, failure_status = (
                failure(code, denied=denied) if event != "Stop" else (SILENT, None)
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
    if adapter != "workbuddy" or output != SILENT:
        print(json.dumps(output, ensure_ascii=False))
    if status is not None:
        print(json.dumps({"component": "agent_hook", **status}), file=sys.stderr)
    return 0
