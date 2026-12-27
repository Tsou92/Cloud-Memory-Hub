"""Explicit project capture, composing upstream source adapters and local delivery."""

import asyncio
import hashlib
import json
import os
import stat
from collections import Counter
from pathlib import Path
from typing import Literal

from one_memory.imports.access import AuthorizedSourceRoot, SourceAccessError, opaque_workspace_id
from one_memory.imports.adapters import (
    ScanFailure,
    ScanIssueCode,
    ScannedEvidence,
    ScanOptions,
    ScanSkip,
    StorageKind,
)
from one_memory.imports.discovery import SourceFileDiscoveryFailure, discover_source_files
from one_memory.imports.sources.claude_code import create_claude_code_adapter
from one_memory.imports.sources.codex import create_codex_adapter
from one_memory.imports.sources.common import (
    ParsedSkip,
    discovery_failure_code,
    is_unchanged,
    newest_first,
)
from one_memory.imports.sources.workbuddy import create_workbuddy_adapter
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from cloud_memory_hub.capture_store import (
    CaptureError,
    CaptureStore,
    capture_lock,
    read_capture_file,
)
from cloud_memory_hub.dsh_source import create_dsh_adapter
from cloud_memory_hub.events import canonical_uuid
from cloud_memory_hub.host_sources import (
    create_antigravity_adapter,
    create_cursor_history_adapter,
    create_hermes_history_adapter,
    create_opencode_history_adapter,
    create_windsurf_history_adapter,
)
from cloud_memory_hub.media_privacy import AttachmentPrivacyFilter
from cloud_memory_hub.media_text import (
    UNSUPPORTED_MEDIA,
    MediaExtractionOptions,
    MediaTextError,
    is_media_block,
    reject_unsupported_media,
    rewrite_record_media,
)
from cloud_memory_hub.privacy import MAX_CONTENT_BYTES, parse_json
from cloud_memory_hub.t3_source import WorkspaceMismatchSkip, create_t3_adapter


class SourceConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    schema_version: Literal[1] = 1
    adapter_id: Literal[
        "claude-code",
        "codex",
        "deepseek-harness",
        "t3-code",
        "opencode",
        "workbuddy",
        "hermes",
        "antigravity",
        "cursor",
        "windsurf",
    ]
    source_id: str
    scope_id: str
    source_root: str = Field(min_length=1, max_length=4096, repr=False)
    workspace: str = Field(min_length=1, max_length=4096, repr=False)
    source_version: str | None = Field(default=None, min_length=1, max_length=128)
    media_text_extraction: bool = False
    media_ocr_extraction: bool = False
    media_design_extraction: bool = False

    @field_validator("schema_version", mode="before")
    @classmethod
    def version(cls, value):
        if type(value) is not int or value != 1:
            raise ValueError("unsupported_source_version")
        return value

    @field_validator(
        "media_text_extraction",
        "media_ocr_extraction",
        "media_design_extraction",
        mode="before",
    )
    @classmethod
    def media_text_boolean(cls, value):
        if type(value) is not bool:
            raise ValueError("invalid_media_text_extraction")
        return value

    @field_validator("source_id", "scope_id")
    @classmethod
    def identifier(cls, value):
        return canonical_uuid(value)

    @field_validator("source_root", "workspace")
    @classmethod
    def absolute_path(cls, value):
        if not Path(value).is_absolute() or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("invalid_source_path")
        return value

    @classmethod
    def from_file(cls, path):
        if path is None:
            raise CaptureError("source_configuration_required")
        try:
            return cls.model_validate(parse_json(read_capture_file(path, limit=16 * 1024)))
        except (ValidationError, ValueError):
            raise CaptureError("source_configuration_invalid") from None

    def binding_digest(self):
        # A version upgrade or a local extraction toggle is not authorization
        # to change roots/scopes.
        value = self.model_dump(
            exclude={
                "source_version",
                "media_text_extraction",
                "media_ocr_extraction",
                "media_design_extraction",
            }
        )
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _is_media_block(value):
    return is_media_block(value)


def _reject_unsupported_media(record):
    try:
        reject_unsupported_media(record)
    except MediaTextError as error:
        raise CaptureError(error.code) from None


def _guarded_adapter(adapter, *, adapter_id, media_text_extraction=False, media_options=None):
    original_parser = adapter.parser
    active = media_text_extraction or (media_options is not None and media_options.any_enabled)

    def checked(record, context):
        try:
            if active:
                rewrite_record_media(record, adapter_id=adapter_id, options=media_options)
            _reject_unsupported_media(record)
        except (MediaTextError, CaptureError) as error:
            code = error.code if isinstance(error, MediaTextError) else str(error)
            if code in UNSUPPORTED_MEDIA:
                # ADR-0086: no part of a mixed record reaches the text parser.
                return ParsedSkip(ScanIssueCode.NO_TEXT, report_issue=True)
            raise CaptureError(code) from None
        result = original_parser(record, context)
        if hasattr(result, "rows"):
            for row in result.rows():
                if len(row.verbatim.encode()) > MAX_CONTENT_BYTES:
                    raise CaptureError("source_record_too_large")
        return result

    adapter.parser = checked
    return adapter


def _claude_adapter(
    grant, source_version, media_text_extraction=False, *, workspace=None, media_options=None
):
    del workspace
    return _guarded_adapter(
        create_claude_code_adapter(grant, source_version=source_version),
        adapter_id="claude-code",
        media_text_extraction=media_text_extraction,
        media_options=media_options,
    )


def _codex_adapter(
    grant, source_version, media_text_extraction=False, *, workspace=None, media_options=None
):
    del workspace
    return _guarded_adapter(
        create_codex_adapter(grant, source_version=source_version),
        adapter_id="codex",
        media_text_extraction=media_text_extraction,
        media_options=media_options,
    )


def _dsh_adapter(
    grant, source_version, media_text_extraction=False, *, workspace=None, media_options=None
):
    del workspace
    return _guarded_adapter(
        create_dsh_adapter(grant, source_version=source_version),
        adapter_id="deepseek-harness",
        media_text_extraction=media_text_extraction,
        media_options=media_options,
    )


def _t3_adapter(
    grant, source_version, media_text_extraction=False, *, workspace=None, media_options=None
):
    return create_t3_adapter(
        grant,
        source_version=source_version,
        media_text_extraction=media_text_extraction,
        workspace=workspace,
        media_options=media_options,
    )


def _workbuddy_adapter(
    grant, source_version, media_text_extraction=False, *, workspace=None, media_options=None
):
    del workspace
    return _guarded_adapter(
        create_workbuddy_adapter(grant, source_version=source_version),
        adapter_id="workbuddy",
        media_text_extraction=media_text_extraction,
        media_options=media_options,
    )


def _opencode_adapter(
    grant, source_version, media_text_extraction=False, *, workspace=None, media_options=None
):
    return create_opencode_history_adapter(
        grant,
        source_version=source_version,
        media_text_extraction=media_text_extraction,
        workspace=workspace,
        media_options=media_options,
    )


def _hermes_adapter(
    grant, source_version, media_text_extraction=False, *, workspace=None, media_options=None
):
    return create_hermes_history_adapter(
        grant,
        source_version=source_version,
        media_text_extraction=media_text_extraction,
        workspace=workspace,
        media_options=media_options,
    )


def _antigravity_adapter(
    grant, source_version, media_text_extraction=False, *, workspace=None, media_options=None
):
    return _guarded_adapter(
        create_antigravity_adapter(grant, source_version=source_version, workspace=workspace),
        adapter_id="antigravity",
        media_text_extraction=media_text_extraction,
        media_options=media_options,
    )


def _cursor_adapter(
    grant, source_version, media_text_extraction=False, *, workspace=None, media_options=None
):
    return create_cursor_history_adapter(
        grant,
        source_version=source_version,
        media_text_extraction=media_text_extraction,
        workspace=workspace,
        media_options=media_options,
    )


def _windsurf_adapter(
    grant, source_version, media_text_extraction=False, *, workspace=None, media_options=None
):
    return create_windsurf_history_adapter(
        grant,
        source_version=source_version,
        media_text_extraction=media_text_extraction,
        workspace=workspace,
        media_options=media_options,
    )


ADAPTERS = {
    "claude-code": _claude_adapter,
    "codex": _codex_adapter,
    "deepseek-harness": _dsh_adapter,
    "t3-code": _t3_adapter,
    "opencode": _opencode_adapter,
    "workbuddy": _workbuddy_adapter,
    "hermes": _hermes_adapter,
    "antigravity": _antigravity_adapter,
    "cursor": _cursor_adapter,
    "windsurf": _windsurf_adapter,
}


def _open_source(outbox, config, *, initialize=False, media_options=None):
    try:
        grant = AuthorizedSourceRoot.grant(
            source_id=config.adapter_id,
            root=Path(config.source_root),
            user_confirmed=True,
            home=Path.home(),
        )
    except (SourceAccessError, OSError, ValueError):
        raise CaptureError("source_access_denied") from None
    store = CaptureStore(
        outbox,
        config.source_id,
        config.binding_digest(),
        grant.root_identity,
        initialize=initialize,
    )
    return store, ADAPTERS[config.adapter_id](
        grant,
        config.source_version,
        config.media_text_extraction,
        workspace=config.workspace,
        media_options=media_options,
    )


def initialize_capture(outbox, config, *, from_now=False):
    with capture_lock(outbox):
        store, adapter = _open_source(outbox, config, initialize=True)
        if not from_now:
            return {"source_id": config.source_id, "status": "registered", "scanned": False}
        seed = getattr(adapter, "seed_from_now", None)
        if seed is None:
            raise CaptureError("from_now_unsupported")
        existing = store.cursors()
        seeded = 0
        try:
            for discovered, cursor in seed():
                if cursor.file_key in existing:
                    continue
                try:
                    changed_ns = discovered.path.stat(follow_symlinks=False).st_ctime_ns
                except OSError:
                    raise CaptureError("source_access_denied") from None
                wal_state, wal_unsafe = _wal_stat(discovered.path)
                if wal_unsafe:
                    raise CaptureError("source_access_denied")
                store.changed_times[cursor.file_key] = changed_ns
                store.wal_states[cursor.file_key] = wal_state
                store.advance(cursor)
                seeded += 1
        except SourceAccessError:
            raise CaptureError("source_access_denied") from None
    return {
        "source_id": config.source_id,
        "status": "registered",
        "scanned": False,
        "from_now": True,
        "seeded_cursors": seeded,
    }


def _content(evidence, config, *, capture_kind="history_import"):
    return {
        "messages": [{"role": evidence.role, "text": evidence.verbatim}],
        "metadata": {
            "adapter_id": config.adapter_id,
            "capture_kind": capture_kind,
            "native_conversation_id": evidence.conversation_id,
            "native_message_id": evidence.message_id,
            "native_correlation_id": evidence.correlation_id,
            "native_source_ordinal": (
                evidence.source_ordinal
                if not (evidence.message_id or evidence.correlation_id)
                else None
            ),
            "origin": {
                str(origin): metadata.model_dump(mode="json")
                for origin, metadata in evidence.origin_meta.items()
            },
        },
    }


def _wal_stat(db_path):
    wal = db_path.with_name(db_path.name + "-wal")
    try:
        info = os.lstat(wal)
    except FileNotFoundError:
        return None, False
    except OSError:
        return None, True
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        return None, True
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns), False


def _capture_listing(adapter, store, cursors):
    changed = []
    is_sqlite = StorageKind.SQLITE in adapter.descriptor.storage_kinds
    for item in discover_source_files(adapter.grant, suffixes=adapter.suffixes, max_targets=10_000):
        if isinstance(item, SourceFileDiscoveryFailure):
            raise CaptureError("source_scan_" + discovery_failure_code(item).value)
        if not adapter.file_predicate(item):
            continue
        try:
            changed_ns = item.path.stat(follow_symlinks=False).st_ctime_ns
        except OSError:
            raise CaptureError("source_access_denied") from None
        previous = cursors.get(item.safe_id)
        previous_change = store.changed_times.get(item.safe_id)
        # Upstream's item.changed_ns is birth time, not ctime. It detects inode
        # replacement and must not be mistaken for an in-place edit timestamp.
        store.changed_times[item.safe_id] = changed_ns
        previous_wal = store.wal_states.get(item.safe_id)
        file_is_sqlite = is_sqlite and item.path.suffix.lower() in {
            ".sqlite",
            ".sqlite3",
            ".db",
            ".vscdb",
        }
        wal_dirty = False
        if file_is_sqlite:
            wal_state, wal_unsafe = _wal_stat(item.path)
            store.wal_states[item.safe_id] = wal_state
            wal_dirty = wal_unsafe or wal_state != previous_wal
        if previous is not None and (previous_change != changed_ns or wal_dirty):
            if not file_is_sqlite and previous.observed_size >= item.size:
                # An in-place rewrite may preserve mtime and size. Re-read it,
                # including earlier lines, with existing identity deduplication.
                cursors.pop(item.safe_id)
                store.rewind_file(item.safe_id)
            else:
                # Let the anchored/SQLite reader validate checkpoint and resume.
                cursors[item.safe_id] = previous.model_copy(update={"read_to_end": False})
        if not is_unchanged(item, cursors):
            changed.append(item)
    return newest_first(changed)


async def collect_source(
    outbox,
    config,
    *,
    max_messages=1000,
    capture_kind="history_import",
    ocr_backend=None,
    pdf_rasterizer=None,
    vision_handler=None,
):
    if type(max_messages) is not int or not 1 <= max_messages <= 1000:
        raise CaptureError("invalid_capture_batch")
    if capture_kind not in {"history_import", "incremental_capture"}:
        raise CaptureError("invalid_capture_kind")
    media_options = MediaExtractionOptions(
        text_enabled=config.media_text_extraction,
        ocr_enabled=config.media_ocr_extraction,
        design_enabled=config.media_design_extraction,
        ocr_backend=ocr_backend,
        pdf_rasterizer=pdf_rasterizer,
        privacy_filter=AttachmentPrivacyFilter(outbox.privacy),
        vision_handler=vision_handler,
    )
    replay_media = media_options.any_enabled
    with capture_lock(outbox):
        store, adapter = _open_source(outbox, config, media_options=media_options)
        expected_workspace = opaque_workspace_id(config.adapter_id, config.workspace)
        counts = Counter()
        skipped = Counter()
        try:
            cursors = store.cursors(replay_media=replay_media)
            files = await asyncio.to_thread(_capture_listing, adapter, store, cursors)
            async for event in adapter.read_listed(
                files,
                ScanOptions(
                    cursors=cursors,
                    max_messages=max_messages,
                    max_scan_targets=10_000,
                    max_source_file_bytes=8 * 1024 * 1024,
                ),
            ):
                if isinstance(event, ScanFailure):
                    # Never advance past a failed/oversized/malformed record.
                    raise CaptureError("source_scan_" + event.reason_code.value)
                if isinstance(event, WorkspaceMismatchSkip):
                    skipped["workspace_mismatch"] += 1
                    store.advance(event.cursor)
                    continue
                if isinstance(event, ScannedEvidence):
                    if event.evidence.workspace != expected_workspace:
                        skipped["workspace_mismatch"] += 1
                        store.advance(event.cursor)
                        continue
                    changed = store.record(
                        event.evidence,
                        event.cursor,
                        scope_id=config.scope_id,
                        content=_content(event.evidence, config, capture_kind=capture_kind),
                    )
                    counts["queued" if changed else "duplicates"] += 1
                elif isinstance(event, ScanSkip):
                    media = event.report_issue and event.reason_code == ScanIssueCode.NO_TEXT
                    reason = "source_media_not_supported" if media else event.reason_code.value
                    skipped[reason] += 1
                    store.advance(event.cursor, defer_media=media and not replay_media)
                elif getattr(event, "cursor", None) is not None:
                    store.advance(event.cursor)
        except SourceAccessError:
            raise CaptureError("source_access_denied") from None
        except (ValidationError, ValueError, TypeError):
            raise CaptureError("source_record_invalid") from None
    return {
        "source_id": config.source_id,
        "queued": counts["queued"],
        "duplicates": counts["duplicates"],
        "skipped": dict(skipped),
        "processed": False,
    }
