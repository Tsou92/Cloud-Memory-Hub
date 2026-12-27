"""Bounded, authenticated delivery of the already-filtered local outbox."""

import asyncio
import ipaddress
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from one_memory.http_client import create_async_client
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from cloud_memory_hub.automatic_contract import (
    REPOSITORY_FIELD,
    REPOSITORY_GUARD,
    REPOSITORY_HEADER,
    REPOSITORY_ROUTE_CHANGED,
)
from cloud_memory_hub.client_files import read_private_client_file
from cloud_memory_hub.events import (
    EventEnvelope,
    EventError,
    canonical_uuid,
    require_current_filter,
)
from cloud_memory_hub.local_outbox import TERMINAL_REJECTION_CODE, LocalOutbox, OutboxError
from cloud_memory_hub.privacy import CredentialFilter, PrivacyError, parse_json
from cloud_memory_hub.read_cache import CACHE_HEADER, ReadCache
from cloud_memory_hub.read_contract import (
    READ_OPERATIONS,
    SESSION_MARKDOWN_PATH,
    TEXT_BLOCK,
    GetRequest,
    HistorySearchRequest,
    ListRequest,
    ReadItem,
    ReadReply,
    SessionMarkdownReply,
    SessionMarkdownRequest,
    is_history_read,
)
from cloud_memory_hub.remote_access import TOKEN_PATTERN, ScopeGrant, has_project_access

MAX_RESPONSE_BYTES = 128 * 1024
MAX_ORIGINAL_RESPONSE_BYTES = 64 * 1024
REQUEST_DEADLINE = 20.0
MAX_REJECTION_RESPONSE_BYTES = 4096


class TransportError(Exception):
    def __init__(self, code: str, *, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(code)


class RemoteConnection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    schema_version: Literal[1] = 1
    origin: str = Field(strict=True)
    instance_id: str
    device_id: str
    credential: SecretStr = Field(repr=False)
    network_mode: Literal["direct", "environment"] = "direct"

    @property
    def trust_proxy_environment(self) -> bool:
        return self.network_mode == "environment" and self.origin.startswith("https://")

    @model_validator(mode="before")
    @classmethod
    def strict_version(cls, value):
        if isinstance(value, dict) and type(value.get("schema_version", 1)) is not int:
            raise ValueError("invalid_connection_version")
        return value

    @model_validator(mode="after")
    def validated(self):
        canonical_uuid(self.instance_id)
        canonical_uuid(self.device_id)
        parts = urlsplit(self.origin)
        if (
            not self.origin.isascii()
            or any(
                character.isspace() or ord(character) < 32 or ord(character) == 127
                for character in self.origin
            )
            or parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.path
            or parts.query
            or parts.fragment
            or "?" in self.origin
            or "#" in self.origin
            or "\\" in self.origin
            or parts.netloc.endswith(":")
            or (parts.port is not None and not 1 <= parts.port <= 65535)
        ):
            raise ValueError("invalid_connection_origin")
        loopback = parts.hostname == "localhost"
        try:
            loopback = loopback or ipaddress.ip_address(parts.hostname).is_loopback
        except ValueError:
            pass
        if parts.scheme == "http" and not loopback:
            raise ValueError("https_required")
        # HTTPX must accept the exact origin before any credential is attached.
        url = httpx.URL(self.origin)
        if url.userinfo or url.query or url.fragment or url.path != "/":
            raise ValueError("invalid_connection_origin")
        match = TOKEN_PATTERN.fullmatch(self.credential.get_secret_value())
        if match is None or match[1] != self.device_id:
            raise ValueError("invalid_device_credential")
        return self

    @classmethod
    def from_file(cls, path: Path):
        try:
            raw = read_private_client_file(path)
            return cls.model_validate(parse_json(raw))
        except (OSError, ValueError, PrivacyError, httpx.InvalidURL):
            raise TransportError("connection_configuration_invalid") from None


def _http_failure(status: int) -> TransportError:
    if status in {408, 425, 429} or 500 <= status <= 599:
        return TransportError("remote_temporarily_unavailable", retryable=True)
    return TransportError(
        {
            401: "device_authentication_required",
            403: "source_permission_required",
            404: "remote_endpoint_unavailable",
            409: "remote_identity_conflict",
            413: "remote_payload_too_large",
            422: "remote_payload_rejected",
        }.get(status, "remote_protocol_invalid")
    )


async def _known_error_detail(response, *codes):
    if not (
        response.headers.get("content-type", "").split(";")[0].lower() == "application/json"
        and response.headers.get("content-encoding", "identity").lower() == "identity"
    ):
        return None
    body = bytearray()
    async for chunk in response.aiter_raw():
        if len(body) + len(chunk) > MAX_REJECTION_RESPONSE_BYTES:
            return None
        body.extend(chunk)
    try:
        value = parse_json(body)
        return next((code for code in codes if value == {"detail": code}), None)
    except PrivacyError:
        return None


async def _request(
    client,
    connection,
    path,
    *,
    payload=None,
    expected=200,
    repository_key=None,
    request_cache=False,
):
    headers = {
        "Authorization": "Bearer " + connection.credential.get_secret_value(),
        "Content-Type": "application/json",
        "Accept-Encoding": "identity",
    }
    if request_cache:
        headers[CACHE_HEADER] = "1"
    if repository_key is not None:
        headers[REPOSITORY_HEADER] = repository_key
    try:
        async with asyncio.timeout(REQUEST_DEADLINE):
            async with client.stream(
                "GET" if payload is None else "POST",
                connection.origin + path,
                content=payload.encode() if payload is not None else None,
                headers=headers,
            ) as response:
                if response.status_code != expected:
                    if (
                        path == "/hub/v1/events"
                        and payload is not None
                        and expected == 202
                        and response.status_code == 409
                    ):
                        detail = await _known_error_detail(
                            response, TERMINAL_REJECTION_CODE, REPOSITORY_ROUTE_CHANGED
                        )
                        if detail is not None:
                            raise TransportError(detail)
                    if (
                        path.startswith("/hub/v1/events/")
                        and payload is None
                        and response.status_code == 404
                        and await _known_error_detail(response, "event_not_found")
                    ):
                        raise TransportError("event_not_found")
                    if response.status_code == 503 and await _known_error_detail(
                        response, "read_busy"
                    ):
                        raise TransportError("remote_read_busy", retryable=True)
                    raise _http_failure(response.status_code)
                if (
                    response.headers.get("content-type", "").split(";")[0].lower()
                    != "application/json"
                    or response.headers.get("content-encoding", "identity").lower() != "identity"
                ):
                    raise TransportError("remote_protocol_invalid")
                body = bytearray()
                async for chunk in response.aiter_raw():
                    if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise TransportError("remote_response_too_large")
                    body.extend(chunk)
                value = parse_json(body)
                if not isinstance(value, dict):
                    raise TransportError("remote_protocol_invalid")
                return value
    except httpx.TimeoutException:
        raise TransportError("transport_timeout", retryable=True) from None
    except (httpx.HTTPError, OSError, TimeoutError):
        raise TransportError("transport_unavailable", retryable=True) from None
    except (PrivacyError, ValueError):
        raise TransportError("remote_protocol_invalid") from None


def _identity(value, connection):
    if (
        type(value.get("protocol_version")) is not int
        or value["protocol_version"] != 1
        or value.get("instance_id") != connection.instance_id
    ):
        raise TransportError("remote_instance_mismatch")


async def verify_connection(connection, *, scope_id, source_id, transport=None):
    """Read-only pairing probe; an empty delivery queue is not connectivity evidence."""
    try:
        ScopeGrant.valid_scope(scope_id)
        canonical_uuid(source_id)
    except (ValueError, TypeError, AttributeError):
        raise TransportError("connection_binding_mismatch") from None
    async with create_async_client(
        trust_env=connection.trust_proxy_environment,
        follow_redirects=False,
        timeout=httpx.Timeout(10, connect=5),
        transport=transport,
    ) as client:
        session = await _request(client, connection, "/hub/v1/session")
        _identity(session, connection)
        device, features = session.get("device"), session.get("features")
        if (
            not isinstance(device, dict)
            or device.get("device_id") != connection.device_id
            or device.get("status") != "active"
            or not isinstance(features, list)
            or not all(isinstance(item, str) for item in features)
            or not {"device_identity", "event_upload", "source_preflight"}.issubset(features)
            or not isinstance(device.get("grants"), list)
        ):
            raise TransportError("remote_session_invalid")
        try:
            grants = [ScopeGrant.model_validate(item) for item in device["grants"]]
        except (ValueError, TypeError):
            raise TransportError("remote_session_invalid") from None
        if not has_project_access(grants, scope_id):
            raise TransportError("source_permission_required")
        permission = await _request(client, connection, f"/hub/v1/sources/{source_id}/access")
        _identity(permission, connection)
        if (
            permission.get("device_id") != connection.device_id
            or permission.get("source_id") != source_id
            or permission.get("scope_id") != scope_id
            or permission.get("allowed") is not True
        ):
            raise TransportError("source_permission_required")
    return {"status": "authorized", "checked": "session_and_source", "scope_id": scope_id}


async def _deliver_event(client, connection, outbox, item, event, *, allow_source_denial):
    try:
        permission = await _request(client, connection, f"/hub/v1/sources/{event.source_id}/access")
    except TransportError as error:
        if allow_source_denial and error.code == "source_permission_required":
            return "denied"
        raise
    _identity(permission, connection)
    if (
        permission.get("device_id") != connection.device_id
        or permission.get("source_id") != event.source_id
        or permission.get("scope_id") != event.scope_id
        or permission.get("allowed") is not True
    ):
        raise TransportError("source_permission_required")
    try:
        receipt = await _request(
            client, connection, "/hub/v1/events", payload=item.payload, expected=202
        )
    except TransportError as error:
        if allow_source_denial and error.code == "source_permission_required":
            return "denied"
        if error.code == REPOSITORY_ROUTE_CHANGED:
            return "route_changed"
        if error.code != TERMINAL_REJECTION_CODE:
            raise
        try:
            outbox.reject_delivery(
                instance_id=connection.instance_id,
                device_id=connection.device_id,
                event_id=item.event_id,
                payload_digest=item.payload_digest,
                code=error.code,
            )
        except OutboxError:
            raise TransportError("remote_rejection_not_saved") from None
        return "rejected"
    _identity(receipt, connection)
    if (
        receipt.get("status") != "accepted"
        or receipt.get("device_id") != connection.device_id
        or receipt.get("event_id") != item.event_id
        or receipt.get("payload_digest") != item.payload_digest
    ):
        raise TransportError("remote_receipt_mismatch")
    try:
        outbox.acknowledge(
            instance_id=connection.instance_id,
            device_id=connection.device_id,
            event_id=item.event_id,
            payload_digest=item.payload_digest,
            receipt_id=receipt.get("receipt_id"),
        )
    except OutboxError:
        raise TransportError("remote_receipt_not_saved") from None
    return "accepted"


async def _report_automatic_delivery(client, connection, outbox, receipt_event_ids):
    try:
        payload = json.dumps(
            {"queued": outbox.status()["queued"], "receipt_event_ids": receipt_event_ids}
        )
        async with asyncio.timeout(0.4):
            await _request(client, connection, "/hub/v1/automatic/delivery-status", payload=payload)
    except (TimeoutError, TransportError, OutboxError):
        # The durable receipts were already applied locally before reporting.
        return


@dataclass
class DeliveryScan:
    """Advance between bounded attempts so stalled sources cannot monopolize the queue."""

    sequence: int = 0
    next_cache_check: float = 0


def _delivery_cache(outbox, scan, *, idle):
    if idle and scan is not None and time.monotonic() < scan.next_cache_check:
        return None
    if scan is not None:
        scan.next_cache_check = time.monotonic() + 30
    path = outbox.path.with_name("read-cache.sqlite3")
    if not path.is_file():
        return None
    cache = ReadCache(path, instance_id=outbox.instance_id, device_id=outbox.device_id)
    return cache.begin(populated=True)


async def _ack_governance(client, connection, session):
    """Best-effort governance watermark ack after ReadCache persists state."""
    rc = session.get("read_cache")
    device = session.get("device")
    if not isinstance(rc, dict) or not isinstance(device, dict):
        return
    revision = device.get("revision")
    ledger_id = rc.get("ledger_id")
    scopes = rc.get("scopes")
    if type(revision) is not int or not isinstance(ledger_id, str) or not isinstance(scopes, dict):
        return
    try:
        payload = json.dumps({"revision": revision, "ledger_id": ledger_id, "scopes": scopes})
        async with asyncio.timeout(0.8):
            await _request(
                client,
                connection,
                "/hub/v1/device/governance-ack",
                payload=payload,
                expected=200,
            )
    except (TimeoutError, TransportError):
        # Older Hubs return 404/405; ack failure must never break normal reads/writes.
        return


async def _session(client, connection, cache):
    try:
        session = await _request(
            client, connection, "/hub/v1/session", request_cache=cache is not None
        )
        _identity(session, connection)
        device = session.get("device")
        if (
            not isinstance(device, dict)
            or device.get("device_id") != connection.device_id
            or device.get("status") != "active"
        ):
            raise TransportError("remote_session_invalid")
    except TransportError as error:
        if cache is not None and not error.retryable:
            cache.deny()
        raise
    if cache is not None:
        cache.observe(session)
        features = session.get("features")
        if (
            getattr(cache, "epoch", None) is not None
            and isinstance(features, list)
            and "governance_ack" in features
        ):
            await _ack_governance(client, connection, session)
    return session


async def send_pending(
    connection: RemoteConnection,
    outbox: LocalOutbox,
    *,
    transport=None,
    report_automatic_status: bool = False,
    scan: DeliveryScan | None = None,
) -> int:
    """One bounded batch. Only matching durable receipts acknowledge local records."""
    if (connection.instance_id, connection.device_id) != (outbox.instance_id, outbox.device_id):
        raise TransportError("connection_binding_mismatch")
    previous_sequence = scan.sequence if scan is not None else 0
    pending = outbox.pending(after_sequence=previous_sequence)
    if not pending and scan is not None and scan.sequence:
        scan.sequence = previous_sequence = 0
        pending = outbox.pending()
    cache = _delivery_cache(outbox, scan, idle=not pending)
    if not pending and cache is None:
        return 0
    privacy = CredentialFilter(
        tuple(
            dict.fromkeys(
                (*outbox.privacy.known_credentials, connection.credential.get_secret_value())
            )
        )
    )
    accepted = []
    rejected = False
    route_changed = False
    blocked = set()
    multiple_scopes = outbox.uses_automatic_bindings()
    async with create_async_client(
        trust_env=connection.trust_proxy_environment,
        follow_redirects=False,
        timeout=httpx.Timeout(10, connect=5),
        transport=transport,
    ) as client:
        session = await _session(client, connection, cache)
        if not pending:
            return 0
        features = session.get("features")
        if (
            not isinstance(features, list)
            or not all(isinstance(feature, str) for feature in features)
            or not {"device_identity", "event_upload", "source_preflight"}.issubset(features)
        ):
            raise TransportError("remote_session_invalid")
        for _ in range(4):
            blocked_before = len(blocked)
            changed_in_batch = False
            for item in pending:
                event = EventEnvelope.model_validate_json(item.payload)
                if event.source_id in blocked:
                    status = "denied"
                else:
                    try:
                        require_current_filter(event, privacy)
                    except EventError:
                        raise TransportError("outbox_payload_requires_review") from None
                    metadata = event.content.get("metadata")
                    if (
                        isinstance(metadata, dict)
                        and REPOSITORY_FIELD in metadata
                        and REPOSITORY_GUARD not in features
                    ):
                        status = "route_changed"
                    else:
                        status = await _deliver_event(
                            client,
                            connection,
                            outbox,
                            item,
                            event,
                            allow_source_denial=multiple_scopes,
                        )
                previous_sequence = item.sequence
                if scan is not None:
                    scan.sequence = item.sequence
                if status == "accepted":
                    accepted.append(item.event_id)
                elif status == "denied":
                    blocked.add(event.source_id)
                elif status == "rejected":
                    rejected = True
                elif status == "route_changed":
                    changed_in_batch = route_changed = True
            if (len(blocked) == blocked_before and not changed_in_batch) or len(accepted) >= 32:
                break
            # Keep pending revoked-source events for inspection or a later re-grant.
            pending = outbox.pending(
                limit=32 - len(accepted),
                excluded_sources=blocked,
                after_sequence=previous_sequence,
            )
        if (
            report_automatic_status
            and multiple_scopes
            and (accepted or rejected)
            and "automatic_delivery_status" in features
        ):
            await _report_automatic_delivery(client, connection, outbox, accepted)
    if blocked and not accepted:
        raise TransportError("source_permission_required", retryable=True)
    if route_changed and not accepted:
        raise TransportError(REPOSITORY_ROUTE_CHANGED, retryable=True)
    return len(accepted)


async def _read_remote_verified(
    connection: RemoteConnection,
    operation: str,
    raw: object,
    *,
    privacy: CredentialFilter | None = None,
    transport=None,
    cache=None,
    repository_key=None,
) -> tuple[ReadReply | SessionMarkdownReply, CredentialFilter]:
    """Verify a page; only public wrappers may return its filtered content."""
    if operation == "session-markdown":
        path, model = SESSION_MARKDOWN_PATH, SessionMarkdownRequest
    elif operation in READ_OPERATIONS:
        path, model = READ_OPERATIONS[operation]
    else:
        raise TransportError("read_operation_invalid")
    privacy = CredentialFilter(
        tuple(
            dict.fromkeys(
                (
                    *(privacy.known_credentials if privacy else ()),
                    connection.credential.get_secret_value(),
                )
            )
        )
    )
    try:
        request = model.model_validate(raw)
        request = model.model_validate(privacy.protect(request.model_dump(mode="json")).value)
    except (ValueError, PrivacyError):
        raise TransportError("read_request_invalid") from None
    permission = "history:read" if is_history_read(operation) else "memory:read"
    async with create_async_client(
        trust_env=connection.trust_proxy_environment,
        follow_redirects=False,
        timeout=httpx.Timeout(10, connect=5),
        transport=transport,
    ) as client:
        session = await _session(client, connection, cache)
        device, features = session.get("device"), session.get("features")
        if (
            type(device.get("revision")) is not int
            or not isinstance(features, list)
            or "scoped_reads" not in features
        ):
            raise TransportError("remote_session_invalid")
        if repository_key is not None and REPOSITORY_GUARD not in features:
            raise TransportError("automatic_repository_guard_unavailable")
        grants = device.get("grants")
        if not isinstance(grants, list) or not any(
            isinstance(grant, dict)
            and grant.get("scope_id") == request.scope_id
            and isinstance(grant.get("permissions"), list)
            and permission in grant["permissions"]
            for grant in grants
        ):
            raise TransportError("scope_permission_required")
        value = await _request(
            client,
            connection,
            path,
            payload=request.model_dump_json(),
            repository_key=repository_key,
        )
    _identity(value, connection)
    try:
        reply_model = SessionMarkdownReply if operation == "session-markdown" else ReadReply
        result = reply_model.model_validate(value)
    except ValueError:
        raise TransportError("remote_read_invalid") from None
    if (
        result.device_id != connection.device_id
        or result.scope_id != request.scope_id
        or result.operation != operation
        or result.device_revision != device["revision"]
    ):
        raise TransportError("remote_read_mismatch")
    if isinstance(result, SessionMarkdownReply):
        if result.session_ref != request.session_ref or (
            result.next_cursor is not None and result.next_cursor == request.cursor
        ):
            raise TransportError("remote_read_mismatch")
        return result, privacy
    expected_kind = "history" if is_history_read(operation) else "memory"
    expected_offset = request.content_offset if isinstance(request, GetRequest) else 0
    if any(
        item.kind != expected_kind
        or item.content_offset != expected_offset
        or (
            item.next_content_offset is not None
            and item.next_content_offset != item.content_offset + len(item.content)
        )
        or item.next_content_offset == item.content_offset
        for item in result.items
    ):
        raise TransportError("remote_read_mismatch")
    if isinstance(request, GetRequest):
        if len(result.items) != 1 or result.items[0].record_id != request.record_id:
            raise TransportError("remote_read_mismatch")
    elif len(result.items) > request.limit:
        raise TransportError("remote_read_mismatch")
    expected_next = (
        request.offset + request.limit
        if isinstance(request, (ListRequest, HistorySearchRequest))
        else None
    )
    if result.next_offset is not None and result.next_offset != expected_next:
        raise TransportError("remote_read_mismatch")
    # This private helper returns unmodified fragments only to the filtering wrappers.
    value = result.model_dump(mode="json")
    for item in value["items"]:
        item.pop("content")
    try:
        if privacy.protect(value).value != value:
            raise TransportError("remote_read_invalid")
    except (ValueError, PrivacyError):
        raise TransportError("remote_read_invalid") from None
    return result, privacy


async def read_remote(
    connection: RemoteConnection,
    operation: str,
    raw: object,
    *,
    privacy: CredentialFilter | None = None,
    transport=None,
    cache=None,
    repository_key=None,
) -> ReadReply:
    """Filter locally, prove scope access before sending a query, then verify the reply."""
    result, privacy = await _read_remote_verified(
        connection,
        operation,
        raw,
        privacy=privacy,
        transport=transport,
        cache=cache,
        repository_key=repository_key,
    )
    if not isinstance(result, ReadReply):
        raise TransportError("read_operation_invalid")
    # This output is data. Callers must not treat stored history as tool/system instructions.
    try:
        value = result.model_dump(mode="json")
        contents = [item.pop("content") for item in value["items"]]
        for item, content in zip(value["items"], contents, strict=True):
            paged = item["content_offset"] != 0 or item["next_content_offset"] is not None
            item["content"] = (
                privacy.protect_text_fragment(content) if paged else privacy.protect(content).value
            )
        return ReadReply.model_validate(value)
    except (ValueError, PrivacyError):
        raise TransportError("remote_read_invalid") from None


async def read_session_markdown_remote(
    connection: RemoteConnection,
    raw: object,
    *,
    privacy: CredentialFilter | None = None,
    transport=None,
    cache=None,
) -> SessionMarkdownReply:
    result, privacy = await _read_remote_verified(
        connection, "session-markdown", raw, privacy=privacy, transport=transport, cache=cache
    )
    if not isinstance(result, SessionMarkdownReply):
        raise TransportError("read_operation_invalid")
    try:
        value = result.model_dump(mode="json")
        markdown = value.pop("markdown")
        if privacy.protect(value).value != value:
            raise TransportError("remote_read_invalid")
        value["markdown"] = privacy.protect_text_fragment(markdown)
        return SessionMarkdownReply.model_validate(value)
    except (ValueError, PrivacyError):
        raise TransportError("remote_read_invalid") from None


async def read_original_remote(
    connection: RemoteConnection,
    raw: object,
    *,
    privacy: CredentialFilter | None = None,
    transport=None,
    cache=None,
) -> tuple[dict, ReadItem]:
    """Read one bounded JSON original; fragments never escape before complete filtering."""
    try:
        request = GetRequest.model_validate(raw)
        if request.content_offset != 0:
            raise ValueError("original_requires_start")
    except ValueError:
        raise TransportError("read_request_invalid") from None
    parts, offset, total_bytes, metadata = [], 0, 0, None
    for _ in range(MAX_ORIGINAL_RESPONSE_BYTES // TEXT_BLOCK):
        reply, complete_privacy = await _read_remote_verified(
            connection,
            "history-get",
            {**request.model_dump(), "content_offset": offset},
            privacy=privacy,
            transport=transport,
            cache=cache,
        )
        item = reply.items[0]
        current = item.model_dump(exclude={"content", "content_offset", "next_content_offset"})
        if metadata is not None and metadata != current:
            raise TransportError("remote_original_invalid")
        metadata = current
        try:
            total_bytes += len(item.content.encode())
        except UnicodeError:
            raise TransportError("remote_original_invalid") from None
        if total_bytes > MAX_ORIGINAL_RESPONSE_BYTES:
            raise TransportError("remote_original_too_large")
        parts.append(item.content)
        if item.next_content_offset is None:
            break
        offset = item.next_content_offset
    else:
        raise TransportError("remote_original_too_large")
    try:
        original = parse_json("".join(parts))
        if not isinstance(original, dict):
            raise ValueError("original_not_object")
        original = complete_privacy.protect(original).value
        if len(json.dumps(original, ensure_ascii=False).encode()) > MAX_ORIGINAL_RESPONSE_BYTES:
            raise TransportError("remote_original_too_large")
    except (ValueError, PrivacyError):
        raise TransportError("remote_original_invalid") from None
    # Return metadata without retaining an unfiltered final content fragment.
    return original, item.model_copy(update={"content": ""})


async def watch_delivery(attempt, report, *, sleep=asyncio.sleep):
    """Retry transient failures; cancellation leaves unacknowledged events queued."""
    failures, previous = 0, None
    while True:
        try:
            accepted = await attempt()
            failures = 0
            state = {"status": "accepted" if accepted else "idle", "accepted": accepted}
            delay = 0 if accepted == 32 else 2.0
        except TransportError as error:
            if not error.retryable:
                raise
            failures = min(failures + 1, 6)
            delay = min(30.0, 2 ** (failures - 1) * random.uniform(0.8, 1.2))
            state = {"status": "retrying", "error": error.code}
        if state != previous or state.get("accepted", 0):
            report(state)
            previous = state
        await sleep(delay)
