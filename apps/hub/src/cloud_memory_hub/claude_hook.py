"""Non-blocking Claude stdin/stdout adapter; ordinary Agent settings stay untouched."""

import asyncio
import json
import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from cloud_memory_hub.capture_store import CaptureError
from cloud_memory_hub.privacy import PrivacyError, parse_json
from cloud_memory_hub.recall import recall_context
from cloud_memory_hub.source_capture import SourceConfiguration
from cloud_memory_hub.transport import TransportError

MAX_HOOK_BYTES = 64 * 1024


class PromptInput(BaseModel):
    model_config = ConfigDict(extra="ignore", hide_input_in_errors=True)
    session_id: str = Field(min_length=1, max_length=512)
    cwd: str = Field(min_length=1, max_length=4096)
    prompt: str = Field(min_length=1, max_length=MAX_HOOK_BYTES, repr=False)


def output_context(text):
    return {
        "continue": True,
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": text,
        },
    }


_ERROR_CATEGORIES = {
    "hook_network_deadline_exceeded": "timeout",
    "recall_deadline_exceeded": "timeout",
    "transport_timeout": "timeout",
    "remote_read_busy": "hub_busy",
    "read_busy": "hub_busy",
    "transport_unavailable": "network_unreachable",
    "hook_network_unavailable": "network_unreachable",
    "device_authentication_required": "denied",
    "source_permission_required": "denied",
    "scope_permission_required": "denied",
    "recall_authority_changed": "denied",
    "automatic_repository_route_changed": "denied",
    "read_authorization_changed": "denied",
    "hook_input_invalid": "invalid",
    "hook_input_too_large": "invalid",
    "hook_identity_missing_or_invalid": "invalid",
    "hook_visible_text_missing": "invalid",
    "hook_visible_text_invalid": "invalid",
    "hook_workspace_required": "invalid",
    "hook_workspace_mismatch": "invalid",
    "hook_configuration_or_input_invalid": "invalid",
    "connection_configuration_required": "invalid",
    "connection_configuration_invalid": "invalid",
    "connection_binding_mismatch": "invalid",
    "agent_binding_invalid": "invalid",
    "recall_query_invalid": "invalid",
    "read_request_invalid": "invalid",
    "read_operation_invalid": "invalid",
    "remote_protocol_invalid": "invalid",
    "remote_instance_mismatch": "invalid",
    "remote_session_invalid": "invalid",
    "remote_read_invalid": "invalid",
    "remote_read_mismatch": "invalid",
    "remote_response_too_large": "invalid",
    "remote_payload_too_large": "invalid",
    "remote_payload_rejected": "invalid",
    "remote_identity_conflict": "invalid",
    "request_identity_conflict": "invalid",
    "recall_response_invalid": "invalid",
    "automatic_routes_invalid": "invalid",
    "privacy_rejected": "invalid",
    "agent_event_invalid": "invalid",
    "invalid_json": "invalid",
    "duplicate_json_key": "invalid",
    "content_too_large": "invalid",
    "invalid_content": "invalid",
    "source_configuration_required": "invalid",
    "source_configuration_invalid": "invalid",
}


def error_category(code: str, *, denied: bool = False) -> str:
    """Map fixed failure codes to a concise, privacy-safe category."""
    if denied:
        return "denied"
    return _ERROR_CATEGORIES.get(code, "unavailable")


def failure(code, *, denied=False):
    category = error_category(code, denied=denied)
    text = (
        "Cloud Memory Hub access to the configured scopes was denied. "
        "Do not retry with other credentials or broaden access."
        if denied
        else f"Cloud Memory Hub recall is unavailable for this turn ({category}). "
        "Continue without assuming that remembered facts were retrieved."
    )
    return output_context(text), {
        "state": "denied" if denied else "unavailable",
        "error": code,
        "error_category": category,
    }


def run_hook_process(args, configuration_loader):
    try:
        data = sys.stdin.buffer.read(MAX_HOOK_BYTES + 1)
        if len(data) > MAX_HOOK_BYTES:
            raise CaptureError("hook_input_too_large")
        raw = parse_json(data)
        if not isinstance(raw, dict):
            raise CaptureError("hook_input_invalid")
        if raw.get("hook_event_name") != "UserPromptSubmit":
            print(json.dumps({"continue": True, "suppressOutput": True}))
            return 0
        prompt = PromptInput.model_validate(raw)
        source = SourceConfiguration.from_file(args.source_file)
        if prompt.cwd != source.workspace or str(Path.cwd()) != source.workspace:
            raise CaptureError("hook_workspace_mismatch")
        connection, options = configuration_loader(args)
        if connection is None:
            raise TransportError("connection_configuration_required")
        context = asyncio.run(
            recall_context(
                connection,
                source.scope_id,
                prompt.prompt,
                include_global=args.include_global,
                privacy=options["privacy"],
            )
        )
        output = output_context(context.text)
        status = {
            "state": context.state,
            "records": context.records,
            "truncated": context.truncated,
        }
    except TransportError as error:
        denied = error.code in {
            "device_authentication_required",
            "source_permission_required",
            "scope_permission_required",
            "recall_authority_changed",
        }
        output, status = failure(error.code, denied=denied)
    except (PrivacyError, CaptureError) as error:
        output, status = failure(str(error))
    except (ValidationError, OSError, ValueError):
        output, status = failure("hook_configuration_or_input_invalid")
    except Exception:
        # Unexpected upstream errors must not print raw prompts, paths or tokens.
        output, status = failure("hook_unavailable")
    print(json.dumps(output, ensure_ascii=False))
    print(json.dumps({"component": "claude_hook", **status}), file=sys.stderr)
    return 0
