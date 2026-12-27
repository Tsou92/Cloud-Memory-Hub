"""Explicit local history and incremental adapters for OpenCode, Hermes, and Antigravity.

Reuses pinned upstream parsing, SQLite read-only access, discovery, and JSONL
checkpoint primitives from ``one_memory.imports`` while adding Hub-required
workspace pre-filtering, ADR-0086 media isolation, and bounded WAL-safe listing.
"""

import asyncio
import hashlib
import json
import os
import sqlite3
import stat
from collections.abc import AsyncIterator, Iterator, Mapping
from dataclasses import replace
from functools import partial
from pathlib import PurePosixPath

from one_memory.derived_echo import strip_injected_memory
from one_memory.imports.access import (
    AuthorizedSourceFile,
    AuthorizedSourceRoot,
    SourceAccessError,
    opaque_workspace_id,
    safe_project_label,
)
from one_memory.imports.adapters import (
    ScanCursorTouch,
    ScanEvent,
    ScanFailure,
    ScanIssueCode,
    ScannedEvidence,
    ScanOptions,
    ScanPhase,
    ScanProgressEvent,
    ScanSkip,
    SourceCapabilities,
    SourceCursor,
    SourceDescriptor,
    StorageKind,
)
from one_memory.imports.async_bridge import iterate_in_worker
from one_memory.imports.discovery import (
    SourceFileDiscoveryFailure,
    discover_source_files,
    discovered_off_loop,
)
from one_memory.imports.models import WrittenBy
from one_memory.imports.readers import (
    DEFAULT_IMPORT_MAX_FILE_BYTES,
    RawReadFailure,
    read_jsonl,
)
from one_memory.imports.sources.common import (
    STOP_SCAN_ACCESS_CODES,
    JsonlSourceAdapter,
    ParsedMessage,
    ParsedSkip,
    SourceRecordContext,
    _map_read_failure,
    discovery_failure_code,
    followed_by_tool,
    resume_checkpoint,
    row_ordinal,
    source_cursor,
    to_evidence,
    touched_cursor,
)
from one_memory.imports.sources.cursor import CursorSourceAdapter
from one_memory.imports.sources.cursor_unified import (
    CURSOR_UNIFIED_DESCRIPTOR,
)
from one_memory.imports.sources.cursor_unified import (
    _is_store_file as _is_cursor_store_file,
)
from one_memory.imports.sources.cursor_unified import (
    _is_transcript_file as _is_cursor_transcript_file,
)
from one_memory.imports.sources.cursor_unified import (
    _parse_transcript_record as _parse_cursor_transcript_record,
)
from one_memory.imports.sources.cursor_unified import (
    _read_store_messages as _read_cursor_store_messages,
)
from one_memory.imports.sources.cursor_unified import (
    _subagent_conversation_ids as _cursor_subagent_ids,
)
from one_memory.imports.sources.hermes import (
    HERMES_DESCRIPTOR,
    _columns,
    _is_hermes_target,
    _tool_calls_text,
    _written_by,
    parse_hermes_rollout_record,
)
from one_memory.imports.sources.hermes import (
    _row_checkpoint as _hermes_row_checkpoint,
)
from one_memory.imports.sources.opencode import (
    OPENCODE_DESCRIPTOR,
    _has_columns,
    _json_object,
    _message_parts,
    _timestamp_value,
    _validated_row_checkpoint,
)
from one_memory.imports.sources.opencode import (
    _checkpoint_anchor as _opencode_checkpoint_anchor,
)
from one_memory.imports.sources.opencode import (
    _row_checkpoint as _opencode_row_checkpoint,
)
from one_memory.imports.sources.parsing import (
    conversation_from_relative_path,
    first_string,
    is_host_generated_user_turn,
    parse_timestamp,
    strip_host_wrappers,
    text_content,
    tool_evidence_text,
)
from one_memory.imports.sqlite_access import open_sqlite_readonly

from cloud_memory_hub.capture_store import CaptureError
from cloud_memory_hub.media_text import (
    UNSUPPORTED_MEDIA,
    MediaTextError,
    decode_base64,
    extract_document_text,
    extract_raw_document,
    reject_unsupported_media,
    rewrite_record_media,
)
from cloud_memory_hub.privacy import MAX_CONTENT_BYTES
from cloud_memory_hub.t3_source import WorkspaceMismatchSkip

ANTIGRAVITY_DESCRIPTOR = SourceDescriptor(
    source_id="antigravity",
    display_name="Antigravity",
    storage_kinds=frozenset({StorageKind.JSONL}),
    capabilities=SourceCapabilities(
        can_append=True,
        can_observe_edits=True,
        can_observe_deletes=False,
        can_reconcile_complete_set=False,
    ),
)

WINDSURF_DESCRIPTOR = SourceDescriptor(
    source_id="windsurf",
    display_name="Windsurf",
    storage_kinds=frozenset({StorageKind.JSONL}),
    capabilities=SourceCapabilities(
        can_append=True,
        can_observe_edits=True,
        can_observe_deletes=False,
        can_reconcile_complete_set=False,
    ),
)

_MAX_METADATA_BYTES = 1024 * 1024
_TEXT_BLOCK_TYPES = frozenset({"text", "input_text", "output_text"})


class _InvalidPartPayload(Exception):
    pass


def _check_content_size(text: str) -> None:
    if len(text.encode("utf-8")) > MAX_CONTENT_BYTES:
        raise CaptureError("source_record_too_large")


def _prepare_opencode_parts(
    raw_parts: object, *, media_text_extraction: bool, media_options=None
) -> list[dict[str, object]]:
    active = media_text_extraction or (media_options is not None and media_options.any_enabled)
    phase2 = media_options is not None and (
        media_options.ocr_enabled
        or media_options.design_enabled
        or media_options.vision_handler is not None
    )
    if raw_parts is None:
        return []
    if not isinstance(raw_parts, str):
        raise _InvalidPartPayload()
    try:
        entries = json.loads(raw_parts)
    except json.JSONDecodeError:
        raise _InvalidPartPayload() from None
    if not isinstance(entries, list):
        raise _InvalidPartPayload()
    clean: list[dict[str, object]] = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            raise _InvalidPartPayload()
        data = _json_object(entry.get("raw_data"))
        if data is None:
            raise _InvalidPartPayload()
        part_type = data.get("type")
        if part_type == "document":
            if not active:
                raise MediaTextError("source_media_not_supported")
            extracted = extract_document_text(data, options=media_options)
            if extracted is None:
                raise MediaTextError("source_media_not_supported")
            data = {"type": "text", "text": extracted}
        elif part_type == "file" or (phase2 and part_type in {"image", "input_image"}):
            if not active:
                raise MediaTextError("source_media_not_supported")
            url = data.get("url")
            if isinstance(url, str) and url.startswith("data:"):
                header, sep, body = url.partition(",")
                if not sep:
                    raise MediaTextError("media_source_invalid")
                if ";base64" not in header.lower():
                    raise MediaTextError("media_source_unsupported")
                raw = decode_base64(body)
                mime = (
                    data.get("mime")
                    or data.get("media_type")
                    or header[5:].split(";", 1)[0]
                    or None
                )
                name = data.get("filename") or data.get("name") or "attachment"
                extracted = extract_raw_document(
                    raw, name=name, media_type=mime, options=media_options
                )
                data = {"type": "text", "text": extracted}
            elif phase2 and isinstance(data.get("source"), dict):
                extracted = extract_document_text(data, options=media_options)
                if extracted is None:
                    raise MediaTextError("source_media_not_supported")
                data = {"type": "text", "text": extracted}
            elif isinstance(url, str) and url.startswith(("http://", "https://", "file://")):
                raise MediaTextError("media_source_unsupported")
            else:
                raise MediaTextError("source_media_not_supported")
        else:
            reject_unsupported_media(data)
        if data.get("type") in {"text", "tool"}:
            clean.append({"id": entry["id"], "data": data})
    return clean


class OpenCodeHistoryAdapter:
    """Explicit OpenCode SQLite history/incremental adapter with media isolation."""

    suffixes = frozenset({".db"})

    def __init__(
        self,
        *,
        grant: AuthorizedSourceRoot,
        source_version: str | None = None,
        media_text_extraction: bool = False,
        workspace: str | None = None,
        media_options=None,
    ) -> None:
        if grant.source_id != OPENCODE_DESCRIPTOR.source_id:
            raise ValueError("OpenCode grant must use the opencode source ID")
        self.grant = grant
        self.source_version = source_version
        self.media_text_extraction = media_text_extraction
        self.workspace = workspace
        self.media_options = media_options

    @staticmethod
    def file_predicate(source_file: AuthorizedSourceFile) -> bool:
        return source_file.relative_path.name == "opencode.db"

    @property
    def descriptor(self) -> SourceDescriptor:
        return OPENCODE_DESCRIPTOR

    async def detect(self) -> bool:
        async for item in discovered_off_loop(
            self.grant, suffixes=self.suffixes, max_targets=10_000
        ):
            if isinstance(item, AuthorizedSourceFile) and self.file_predicate(item):
                return True
        return False

    async def scan(self, options: ScanOptions) -> AsyncIterator[ScanEvent]:
        emitted = 0
        async for discovered in discovered_off_loop(
            self.grant,
            suffixes=self.suffixes,
            max_targets=options.max_scan_targets or 10_000,
        ):
            yield ScanProgressEvent(phase=ScanPhase.DISCOVER, discovered_increment=1)
            if isinstance(discovered, SourceFileDiscoveryFailure):
                yield ScanFailure(reason_code=discovery_failure_code(discovered))
                continue
            if not self.file_predicate(discovered):
                continue
            async for event in self.read_listed([discovered], options):
                yield event
                if isinstance(event, ScannedEvidence):
                    emitted += 1
                    if options.max_messages is not None and emitted >= options.max_messages:
                        return
        yield ScanProgressEvent(phase=ScanPhase.DONE)

    async def read_listed(
        self, files: list[AuthorizedSourceFile], options: ScanOptions
    ) -> AsyncIterator[ScanEvent | WorkspaceMismatchSkip]:
        emitted = 0
        for listed in files:
            try:
                discovered = await asyncio.to_thread(listed.admit)
            except SourceAccessError as error:
                if error.code in STOP_SCAN_ACCESS_CODES:
                    raise
                continue
            last_cursor: SourceCursor | None = None
            failed = False
            try:
                async for event in iterate_in_worker(
                    partial(
                        self._read_file,
                        discovered,
                        options,
                        max_messages=(
                            None
                            if options.max_messages is None
                            else max(0, options.max_messages - emitted)
                        ),
                    ),
                    scope_key=self.descriptor.source_id,
                ):
                    if isinstance(event, ScanFailure):
                        failed = True
                        yield event
                        break
                    if event.cursor is not None:
                        last_cursor = event.cursor
                    yield event
                    if isinstance(event, ScannedEvidence):
                        emitted += 1
                        if options.max_messages is not None and emitted >= options.max_messages:
                            return
            except sqlite3.Error:
                yield ScanFailure(cursor=last_cursor, reason_code=ScanIssueCode.SOURCE_BUSY)
                continue
            except SourceAccessError as error:
                if error.code in STOP_SCAN_ACCESS_CODES:
                    raise
                continue
            if failed:
                continue
            yield ScanCursorTouch(
                cursor=touched_cursor(
                    discovered, options, last=last_cursor, empty_checkpoint="row:0"
                )
            )

    def _read_file(
        self,
        source_file: AuthorizedSourceFile,
        options: ScanOptions,
        *,
        max_messages: int | None,
    ) -> Iterator[ScanEvent | WorkspaceMismatchSkip]:
        if max_messages == 0:
            return
        checkpoint = resume_checkpoint(source_file, options)
        last_rowid = _opencode_row_checkpoint(checkpoint)
        previous = options.cursors.get(source_file.safe_id)
        with open_sqlite_readonly(source_file, timeout=0.5) as connection:
            connection.execute("PRAGMA busy_timeout = 200")
            if not all(
                _has_columns(connection, table, columns)
                for table, columns in (
                    ("message", {"id", "session_id", "time_created", "data"}),
                    ("part", {"id", "message_id", "time_created", "data"}),
                    ("session", {"id", "directory"}),
                )
            ):
                yield ScanFailure(reason_code=ScanIssueCode.UNSUPPORTED_SCHEMA)
                return
            last_rowid = _validated_row_checkpoint(
                connection,
                last_rowid=last_rowid,
                checkpoint_anchor=(previous.checkpoint_anchor if previous is not None else None),
            )
            rows = connection.execute(
                """
                SELECT m.rowid AS source_rowid, m.id AS message_id,
                       m.session_id, m.time_created,
                       m.data AS message_data, s.directory,
                       (
                           SELECT json_group_array(
                               json_object('id', ordered_part.id, 'raw_data', ordered_part.data)
                           )
                           FROM (
                               SELECT p.id, p.data
                               FROM part p
                               WHERE p.message_id = m.id
                               ORDER BY p.time_created, p.rowid
                           ) AS ordered_part
                       ) AS parts
                FROM message m
                LEFT JOIN session s ON s.id = m.session_id
                WHERE m.rowid > ?
                ORDER BY m.rowid
                """,
                (last_rowid,),
            )
            before = source_cursor(
                source_file,
                f"row:{last_rowid}",
                checkpoint_anchor=(
                    previous.checkpoint_anchor if previous is not None and last_rowid else None
                ),
            )
            emitted = 0
            for row in rows:
                message_id = str(row["message_id"])
                source_rowid = int(row["source_rowid"])
                conversation_id = str(row["session_id"])
                cursor = source_cursor(
                    source_file,
                    f"row:{source_rowid}",
                    checkpoint_anchor=_opencode_checkpoint_anchor(message_id),
                )
                workspace = (
                    row["directory"]
                    if isinstance(row["directory"], str) and row["directory"].strip()
                    else None
                )
                if self.workspace is not None and workspace != self.workspace:
                    yield WorkspaceMismatchSkip(cursor=cursor, conversation_id=conversation_id)
                    before = cursor
                    continue
                message_data = _json_object(row["message_data"])
                if message_data is None:
                    yield ScanFailure(
                        cursor=cursor,
                        conversation_id=conversation_id,
                        reason_code=ScanIssueCode.INVALID_JSON,
                    )
                    return
                role = message_data.get("role")
                if role not in {"user", "assistant"}:
                    yield ScanSkip(
                        cursor=cursor,
                        conversation_id=conversation_id,
                        reason_code=ScanIssueCode.TOOL_CONTENT_EXCLUDED,
                    )
                    before = cursor
                    continue
                try:
                    clean_parts = _prepare_opencode_parts(
                        row["parts"],
                        media_text_extraction=self.media_text_extraction,
                        media_options=self.media_options,
                    )
                except _InvalidPartPayload:
                    yield ScanFailure(
                        cursor=cursor,
                        conversation_id=conversation_id,
                        reason_code=ScanIssueCode.INVALID_JSON,
                    )
                    return
                except MediaTextError as error:
                    if error.code in UNSUPPORTED_MEDIA:
                        yield ScanSkip(
                            cursor=cursor,
                            conversation_id=conversation_id,
                            reason_code=ScanIssueCode.NO_TEXT,
                            report_issue=True,
                        )
                        before = cursor
                        continue
                    raise CaptureError(error.code) from None
                created_at = parse_timestamp(_timestamp_value(row["time_created"]))
                parsed_rows: list[ParsedMessage] = []
                for part_id, is_tool, text in _message_parts(json.dumps(clean_parts)):
                    if not is_tool and parsed_rows and parsed_rows[-1].role != "tool":
                        last_text = parsed_rows[-1]
                        parsed_rows[-1] = replace(
                            last_text, verbatim=f"{last_text.verbatim}\n{text}"
                        )
                        continue
                    first_text = not is_tool and not any(r.role != "tool" for r in parsed_rows)
                    parsed_rows.append(
                        ParsedMessage(
                            conversation_id=conversation_id,
                            message_id=message_id if first_text else part_id,
                            role="tool" if is_tool else str(role),
                            written_by=(
                                WrittenBy.TOOL
                                if is_tool
                                else WrittenBy.UNKNOWN
                                if role == "user"
                                else WrittenBy.AGENT
                            ),
                            created_at=created_at,
                            verbatim=text,
                            workspace=workspace,
                            record_type="tool_part" if is_tool else "message_parts",
                        )
                    )
                if not parsed_rows:
                    yield ScanSkip(
                        cursor=cursor,
                        conversation_id=conversation_id,
                        reason_code=ScanIssueCode.NO_TEXT,
                    )
                    before = cursor
                    continue
                for parsed in parsed_rows:
                    _check_content_size(parsed.verbatim)
                for index, parsed in enumerate(parsed_rows):
                    last = index == len(parsed_rows) - 1
                    yield ScannedEvidence(
                        cursor=cursor if last else before,
                        evidence=to_evidence(
                            source_id=OPENCODE_DESCRIPTOR.source_id,
                            source_file=source_file,
                            parsed=parsed,
                            ordinal=f"{source_file.safe_id}:row:{source_rowid}:{index}",
                            source_version=self.source_version,
                        ),
                    )
                    emitted += 1
                    if max_messages is not None and emitted >= max_messages:
                        return
                before = cursor


def create_opencode_history_adapter(
    grant: AuthorizedSourceRoot,
    *,
    source_version: str | None = None,
    media_text_extraction: bool = False,
    workspace: str | None = None,
    media_options=None,
) -> OpenCodeHistoryAdapter:
    return OpenCodeHistoryAdapter(
        grant=grant,
        source_version=source_version,
        media_text_extraction=media_text_extraction,
        workspace=workspace,
        media_options=media_options,
    )


def _hermes_anchor(session_id: str, message_id: int) -> str:
    return hashlib.sha256(f"{session_id}\0{message_id}".encode()).hexdigest()


class HermesHistoryAdapter:
    """Explicit Hermes state.db + sessions/*.jsonl adapter with media isolation."""

    suffixes = frozenset({".jsonl", ".db"})

    def __init__(
        self,
        *,
        grant: AuthorizedSourceRoot,
        source_version: str | None = None,
        media_text_extraction: bool = False,
        workspace: str | None = None,
        media_options=None,
    ) -> None:
        if grant.source_id != HERMES_DESCRIPTOR.source_id:
            raise ValueError("Hermes grant must use the hermes source ID")
        self.grant = grant
        self.source_version = source_version
        self.media_text_extraction = media_text_extraction
        self.workspace = workspace
        self.media_options = media_options

    @staticmethod
    def file_predicate(source_file: AuthorizedSourceFile) -> bool:
        return _is_hermes_target(source_file.relative_path.as_posix())

    @property
    def descriptor(self) -> SourceDescriptor:
        return HERMES_DESCRIPTOR

    async def detect(self) -> bool:
        async for item in discovered_off_loop(
            self.grant, suffixes=self.suffixes, max_targets=10_000
        ):
            if isinstance(item, AuthorizedSourceFile) and self.file_predicate(item):
                return True
        return False

    async def scan(self, options: ScanOptions) -> AsyncIterator[ScanEvent]:
        emitted = 0
        async for discovered in discovered_off_loop(
            self.grant,
            suffixes=self.suffixes,
            max_targets=options.max_scan_targets or 10_000,
        ):
            yield ScanProgressEvent(phase=ScanPhase.DISCOVER, discovered_increment=1)
            if isinstance(discovered, SourceFileDiscoveryFailure):
                yield ScanFailure(reason_code=discovery_failure_code(discovered))
                continue
            if not self.file_predicate(discovered):
                continue
            async for event in self.read_listed([discovered], options):
                yield event
                if isinstance(event, ScannedEvidence):
                    emitted += 1
                    if options.max_messages is not None and emitted >= options.max_messages:
                        return
        yield ScanProgressEvent(phase=ScanPhase.DONE)

    async def read_listed(
        self, files: list[AuthorizedSourceFile], options: ScanOptions
    ) -> AsyncIterator[ScanEvent | WorkspaceMismatchSkip]:
        emitted = 0
        for listed in files:
            try:
                discovered = await asyncio.to_thread(listed.admit)
            except SourceAccessError as error:
                if error.code in STOP_SCAN_ACCESS_CODES:
                    raise
                continue
            is_db = discovered.relative_path.name == "state.db"
            remaining = (
                None if options.max_messages is None else max(0, options.max_messages - emitted)
            )
            factory = partial(
                self._read_state_db if is_db else self._read_rollout,
                discovered,
                options,
                max_messages=remaining,
            )
            last_cursor: SourceCursor | None = None
            failed = False
            try:
                async for event in iterate_in_worker(factory, scope_key=self.descriptor.source_id):
                    if isinstance(event, ScanFailure):
                        failed = True
                        yield event
                        break
                    if event.cursor is not None:
                        last_cursor = event.cursor
                    yield event
                    if isinstance(event, ScannedEvidence):
                        emitted += 1
                        if options.max_messages is not None and emitted >= options.max_messages:
                            return
            except sqlite3.Error:
                yield ScanFailure(cursor=last_cursor, reason_code=ScanIssueCode.SOURCE_BUSY)
                continue
            except SourceAccessError as error:
                if error.code in STOP_SCAN_ACCESS_CODES:
                    raise
                continue
            if failed:
                continue
            yield ScanCursorTouch(
                cursor=touched_cursor(
                    discovered,
                    options,
                    last=last_cursor,
                    empty_checkpoint="row:0" if is_db else "byte:0",
                )
            )

    def _read_rollout(
        self,
        source_file: AuthorizedSourceFile,
        options: ScanOptions,
        *,
        max_messages: int | None,
    ) -> Iterator[ScanEvent | WorkspaceMismatchSkip]:
        if max_messages == 0:
            return
        checkpoint = resume_checkpoint(source_file, options)
        budget = (
            options.max_source_file_bytes
            if options.max_source_file_bytes is not None
            else DEFAULT_IMPORT_MAX_FILE_BYTES
        )
        previous = options.cursors.get(source_file.safe_id)
        before = (
            previous
            if checkpoint is not None and previous is not None and previous.checkpoint == checkpoint
            else source_cursor(source_file, "byte:0")
        )
        emitted = 0
        for raw in read_jsonl(source_file, checkpoint=checkpoint, max_bytes=budget):
            cursor = source_cursor(
                source_file,
                raw.checkpoint,
                checkpoint_anchor=raw.checkpoint_anchor,
            )
            if isinstance(raw, RawReadFailure):
                yield ScanFailure(cursor=cursor, reason_code=_map_read_failure(raw.reason_code))
                return
            try:
                if self.media_text_extraction or (
                    self.media_options is not None and self.media_options.any_enabled
                ):
                    rewrite_record_media(raw.value, adapter_id="hermes", options=self.media_options)
                reject_unsupported_media(raw.value)
            except MediaTextError as error:
                if error.code in UNSUPPORTED_MEDIA:
                    yield ScanSkip(
                        cursor=cursor,
                        reason_code=ScanIssueCode.NO_TEXT,
                        report_issue=True,
                    )
                    before = cursor
                    continue
                raise CaptureError(error.code) from None
            context = SourceRecordContext(
                file_key=source_file.safe_id,
                relative_path=source_file.relative_path.as_posix(),
                ordinal=f"{source_file.safe_id}:{raw.checkpoint}",
                modified_ns=source_file.modified_ns,
            )
            parsed = parse_hermes_rollout_record(raw.value, context)
            if isinstance(parsed, ParsedSkip):
                yield ScanSkip(
                    cursor=cursor,
                    conversation_id=parsed.conversation_id,
                    reason_code=parsed.reason_code,
                    report_issue=parsed.report_issue,
                )
                before = cursor
                continue
            if self.workspace is not None and parsed.workspace != self.workspace:
                yield WorkspaceMismatchSkip(cursor=cursor, conversation_id=parsed.conversation_id)
                before = cursor
                continue
            rows = parsed.rows()
            for item in rows:
                _check_content_size(item.verbatim)
            for index, item in enumerate(rows):
                yield ScannedEvidence(
                    cursor=cursor if index == len(rows) - 1 else before,
                    evidence=to_evidence(
                        source_id=HERMES_DESCRIPTOR.source_id,
                        source_file=source_file,
                        parsed=item,
                        ordinal=row_ordinal(context.ordinal, index),
                        source_version=self.source_version,
                    ),
                )
                emitted += 1
                if max_messages is not None and emitted >= max_messages:
                    return
            before = cursor

    def _read_state_db(
        self,
        source_file: AuthorizedSourceFile,
        options: ScanOptions,
        *,
        max_messages: int | None,
    ) -> Iterator[ScanEvent | WorkspaceMismatchSkip]:
        if max_messages == 0:
            return
        checkpoint = resume_checkpoint(source_file, options)
        last_id = _hermes_row_checkpoint(checkpoint)
        previous = options.cursors.get(source_file.safe_id)
        with open_sqlite_readonly(source_file, timeout=0.5) as connection:
            connection.execute("PRAGMA busy_timeout = 200")
            columns = _columns(connection, "messages")
            required = {"id", "session_id", "role", "content", "timestamp"}
            if not required.issubset(columns):
                yield ScanFailure(reason_code=ScanIssueCode.UNSUPPORTED_SCHEMA)
                return
            if last_id > 0:
                anchor_row = connection.execute(
                    "SELECT session_id FROM messages WHERE id = ?",
                    (last_id,),
                ).fetchone()
                expected_anchor = previous.checkpoint_anchor if previous is not None else None
                if (
                    anchor_row is None
                    or expected_anchor is None
                    or _hermes_anchor(str(anchor_row["session_id"]), last_id) != expected_anchor
                ):
                    last_id = 0
            select = {
                "platform_message_id": "NULL",
                "active": "NULL",
                "tool_name": "NULL",
                "tool_calls": "NULL",
            }
            for name in select:
                if name in columns:
                    select[name] = f'"{name}"'
            session_columns = _columns(connection, "sessions")
            session_select, session_join = "NULL AS session_source, NULL AS session_cwd", ""
            if "id" in session_columns and ({"source", "cwd"} & session_columns):
                source_col = 'sessions."source"' if "source" in session_columns else "NULL"
                cwd_col = 'sessions."cwd"' if "cwd" in session_columns else "NULL"
                session_select = f"{source_col} AS session_source, {cwd_col} AS session_cwd"
                session_join = "LEFT JOIN sessions ON sessions.id = messages.session_id"
            rows = connection.execute(
                f"""
                SELECT messages.id AS id, messages.session_id AS session_id,
                       messages.role AS role, messages.content AS content,
                       messages.timestamp AS timestamp,
                       {select["platform_message_id"]} AS platform_message_id,
                       {select["active"]} AS active,
                       {select["tool_name"]} AS tool_name,
                       {select["tool_calls"]} AS tool_calls,
                       {session_select}
                FROM messages
                {session_join}
                WHERE messages.id > ? AND messages.role IN ('user', 'assistant', 'tool')
                ORDER BY messages.id
                """,
                (last_id,),
            )
            before = source_cursor(
                source_file,
                f"row:{last_id}",
                checkpoint_anchor=(
                    previous.checkpoint_anchor if previous is not None and last_id else None
                ),
            )
            emitted = 0
            for row in rows:
                row_id = int(row["id"])
                session_id = str(row["session_id"])
                cursor = source_cursor(
                    source_file,
                    f"row:{row_id}",
                    checkpoint_anchor=_hermes_anchor(session_id, row_id),
                )
                workspace = first_string(row["session_cwd"])
                if self.workspace is not None and workspace != self.workspace:
                    yield WorkspaceMismatchSkip(cursor=cursor, conversation_id=session_id)
                    before = cursor
                    continue
                if row["active"] == 0:
                    yield ScanSkip(
                        cursor=cursor,
                        conversation_id=session_id,
                        reason_code=ScanIssueCode.UNKNOWN_RECORD,
                    )
                    before = cursor
                    continue
                raw_content = row["content"]
                content_value: object = raw_content
                if isinstance(raw_content, str) and raw_content.lstrip()[:1] in {"[", "{"}:
                    parsed_json = None
                    try:
                        parsed_json = json.loads(raw_content)
                    except json.JSONDecodeError:
                        parsed_json = None
                    if isinstance(parsed_json, (list, dict)):
                        try:
                            if (
                                self.media_text_extraction
                                or (
                                    self.media_options is not None
                                    and self.media_options.any_enabled
                                )
                            ) and isinstance(parsed_json, list):
                                for index, block in enumerate(parsed_json):
                                    text = extract_document_text(block, options=self.media_options)
                                    if text is not None:
                                        parsed_json[index] = {"type": "text", "text": text}
                            reject_unsupported_media(parsed_json)
                        except MediaTextError as error:
                            if error.code in UNSUPPORTED_MEDIA:
                                yield ScanSkip(
                                    cursor=cursor,
                                    conversation_id=session_id,
                                    reason_code=ScanIssueCode.NO_TEXT,
                                    report_issue=True,
                                )
                                before = cursor
                                continue
                            raise CaptureError(error.code) from None
                        if isinstance(parsed_json, list):
                            content_value = (
                                text_content(parsed_json, allowed_block_types=_TEXT_BLOCK_TYPES)
                                or ""
                            )
                role = row["role"]
                message_id = row["platform_message_id"] or f"{session_id}:{row_id}"
                if role == "tool":
                    tool_text = tool_evidence_text(
                        {"tool_name": row["tool_name"], "content": content_value}
                    )
                    if tool_text is None:
                        yield ScanSkip(
                            cursor=cursor,
                            conversation_id=session_id,
                            reason_code=ScanIssueCode.TOOL_CONTENT_EXCLUDED,
                        )
                        before = cursor
                        continue
                    _check_content_size(tool_text)
                    yield ScannedEvidence(
                        cursor=cursor,
                        evidence=to_evidence(
                            source_id=HERMES_DESCRIPTOR.source_id,
                            source_file=source_file,
                            parsed=ParsedMessage(
                                conversation_id=session_id,
                                message_id=str(message_id),
                                role="tool",
                                written_by=WrittenBy.TOOL,
                                created_at=parse_timestamp(row["timestamp"]),
                                verbatim=tool_text,
                                workspace=workspace,
                                project=safe_project_label(workspace),
                                record_type="state_db_message.tool",
                            ),
                            ordinal=f"{source_file.safe_id}:row:{row_id}",
                            source_version=self.source_version,
                        ),
                    )
                    emitted += 1
                    before = cursor
                    if max_messages is not None and emitted >= max_messages:
                        return
                    continue
                calls = _tool_calls_text(row["tool_calls"]) if role == "assistant" else None
                has_text = bool(str(content_value or "").strip())
                if role not in {"user", "assistant"} or (not has_text and calls is None):
                    yield ScanSkip(
                        cursor=cursor,
                        conversation_id=session_id,
                        reason_code=ScanIssueCode.NO_TEXT,
                    )
                    before = cursor
                    continue
                parsed = ParsedMessage(
                    conversation_id=session_id,
                    message_id=str(message_id),
                    role=str(role) if has_text else "tool",
                    written_by=(
                        _written_by(role, row["session_source"]) if has_text else WrittenBy.TOOL
                    ),
                    created_at=parse_timestamp(row["timestamp"]),
                    verbatim=str(content_value) if has_text else str(calls),
                    workspace=workspace,
                    project=safe_project_label(workspace),
                    record_type="state_db_message" if has_text else "state_db_message.tool",
                )
                rows_here = followed_by_tool(parsed, calls).rows() if has_text else (parsed,)
                for item in rows_here:
                    _check_content_size(item.verbatim)
                for index, item in enumerate(rows_here):
                    yield ScannedEvidence(
                        cursor=cursor if index == len(rows_here) - 1 else before,
                        evidence=to_evidence(
                            source_id=HERMES_DESCRIPTOR.source_id,
                            source_file=source_file,
                            parsed=item,
                            ordinal=row_ordinal(f"{source_file.safe_id}:row:{row_id}", index),
                            source_version=self.source_version,
                        ),
                    )
                    emitted += 1
                    if max_messages is not None and emitted >= max_messages:
                        return
                before = cursor


def create_hermes_history_adapter(
    grant: AuthorizedSourceRoot,
    *,
    source_version: str | None = None,
    media_text_extraction: bool = False,
    workspace: str | None = None,
    media_options=None,
) -> HermesHistoryAdapter:
    return HermesHistoryAdapter(
        grant=grant,
        source_version=source_version,
        media_text_extraction=media_text_extraction,
        workspace=workspace,
        media_options=media_options,
    )


def _is_antigravity_transcript(source_file: AuthorizedSourceFile) -> bool:
    name = source_file.relative_path.name
    if name == "transcript_full.jsonl":
        return True
    if name == "transcript.jsonl":
        sibling = source_file.path.with_name("transcript_full.jsonl")
        try:
            info = os.lstat(sibling)
        except OSError:
            return True
        if stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode):
            return False
        return True
    return False


def _extract_workspace(mapping: Mapping[str, object], expected_workspace: str | None) -> str | None:
    direct = first_string(
        mapping.get("cwd"),
        mapping.get("workspace"),
        mapping.get("workspacePath"),
    )
    if direct is not None:
        return direct
    roots = mapping.get("workspacePaths")
    if isinstance(roots, list) and all(isinstance(item, str) and item.strip() for item in roots):
        if expected_workspace is not None and expected_workspace in roots:
            return expected_workspace
        if len(roots) == 1:
            return roots[0]
    return None


class _AntigravityWorkspaces(Mapping[str, str]):
    """Lazily index authorized session metadata.json files on the reader thread."""

    def __init__(
        self, grant: AuthorizedSourceRoot, *, expected_workspace: str | None = None
    ) -> None:
        self._grant = grant
        self._expected_workspace = expected_workspace
        self._index: dict[str, str] | None = None

    def _resolve(self) -> dict[str, str]:
        if self._index is None:
            workspaces: dict[str, str] = {}
            for discovered in discover_source_files(
                self._grant, suffixes=frozenset({".json"}), max_targets=10_000
            ):
                if not isinstance(discovered, AuthorizedSourceFile):
                    continue
                if discovered.relative_path.name != "metadata.json":
                    continue
                if discovered.size > _MAX_METADATA_BYTES:
                    continue
                try:
                    with discovered.open_binary() as stream:
                        metadata = json.load(stream)
                except (SourceAccessError, OSError, UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if not isinstance(metadata, dict):
                    continue
                workspace = _extract_workspace(metadata, self._expected_workspace)
                if not workspace:
                    continue
                conv_id = first_string(
                    metadata.get("conversationId"),
                    metadata.get("conversation_id"),
                )
                if conv_id:
                    workspaces[conv_id] = workspace
                parts = discovered.relative_path.parts
                if len(parts) >= 2 and parts[-2] != "logs":
                    workspaces[parts[-2]] = workspace
                elif len(parts) == 1:
                    workspaces[""] = workspace
            self._index = workspaces
        return self._index

    def __getitem__(self, conversation_id: str) -> str:
        return self._resolve()[conversation_id]

    def __iter__(self) -> Iterator[str]:
        return iter(self._resolve())

    def __len__(self) -> int:
        return len(self._resolve())


def _antigravity_conversation_id(record: dict, context: SourceRecordContext) -> str:
    direct = first_string(
        record.get("conversationId"),
        record.get("conversation_id"),
        record.get("sessionId"),
    )
    if direct:
        return direct
    parts = PurePosixPath(context.relative_path).parts
    if ".system_generated" in parts:
        idx = parts.index(".system_generated")
        if idx > 0:
            return parts[idx - 1]
    return conversation_from_relative_path(context.relative_path)


def _clean_antigravity_text(raw: str) -> tuple[str | None, ScanIssueCode | None]:
    stripped = strip_host_wrappers(raw)
    if stripped is None:
        return None, ScanIssueCode.INTERNAL_REASONING_EXCLUDED
    cleaned = strip_injected_memory(stripped).strip()
    if not cleaned:
        return None, ScanIssueCode.NO_TEXT
    return cleaned, None


def parse_antigravity_record(
    record: dict,
    context: SourceRecordContext,
    *,
    workspace_by_conversation: Mapping[str, str] | None = None,
    expected_workspace: str | None = None,
) -> ParsedMessage | ParsedSkip:
    conversation_id = _antigravity_conversation_id(record, context)
    workspace = (
        _extract_workspace(record, expected_workspace)
        or (workspace_by_conversation or {}).get(conversation_id)
        or (workspace_by_conversation or {}).get("")
    )
    created_at = parse_timestamp(
        record.get("timestamp") or record.get("createdAt") or record.get("time")
    )
    kind = record.get("type")
    truncated = record.get("truncated_fields")
    is_truncated = isinstance(truncated, list) and "content" in truncated
    step_index = record.get("step_index")

    if kind == "USER_INPUT":
        if is_truncated:
            return ParsedSkip(ScanIssueCode.NO_TEXT, conversation_id)
        raw = text_content(
            record.get("content"), allowed_block_types=frozenset({"text", "input_text"})
        )
        if not raw:
            return ParsedSkip(ScanIssueCode.NO_TEXT, conversation_id)
        cleaned, skip_code = _clean_antigravity_text(raw)
        if cleaned is None:
            return ParsedSkip(skip_code or ScanIssueCode.NO_TEXT, conversation_id)
        message_id = first_string(record.get("id"), record.get("messageId")) or (
            f"step:{step_index}:user" if type(step_index) is int and step_index >= 0 else None
        )
        return ParsedMessage(
            conversation_id=conversation_id,
            message_id=message_id,
            role="user",
            written_by=(
                WrittenBy.AGENT if is_host_generated_user_turn(cleaned) else WrittenBy.PERSON
            ),
            created_at=created_at,
            verbatim=cleaned,
            workspace=workspace,
            record_type="USER_INPUT",
        )

    if kind == "PLANNER_RESPONSE":
        # Never expose `thinking` fields from planner records.
        if record.get("status") not in {None, "DONE"}:
            return ParsedSkip(ScanIssueCode.UNKNOWN_RECORD, conversation_id)
        if record.get("tool_calls"):
            return ParsedSkip(ScanIssueCode.TOOL_CONTENT_EXCLUDED, conversation_id)
        if is_truncated:
            return ParsedSkip(ScanIssueCode.NO_TEXT, conversation_id)
        raw = text_content(
            record.get("content"), allowed_block_types=frozenset({"text", "output_text"})
        )
        if not raw:
            thinking = record.get("thinking")
            reason = (
                ScanIssueCode.INTERNAL_REASONING_EXCLUDED
                if isinstance(thinking, str) and thinking.strip()
                else ScanIssueCode.NO_TEXT
            )
            return ParsedSkip(reason, conversation_id)
        cleaned, skip_code = _clean_antigravity_text(raw)
        if cleaned is None:
            return ParsedSkip(skip_code or ScanIssueCode.NO_TEXT, conversation_id)
        message_id = first_string(record.get("id"), record.get("messageId")) or (
            f"step:{step_index}:assistant" if type(step_index) is int and step_index >= 0 else None
        )
        return ParsedMessage(
            conversation_id=conversation_id,
            message_id=message_id,
            role="assistant",
            written_by=WrittenBy.AGENT,
            created_at=created_at,
            verbatim=cleaned,
            workspace=workspace,
            record_type="PLANNER_RESPONSE",
        )

    return ParsedSkip(ScanIssueCode.UNKNOWN_RECORD, conversation_id)


def create_antigravity_adapter(
    grant: AuthorizedSourceRoot,
    *,
    source_version: str | None = None,
    workspace: str | None = None,
) -> JsonlSourceAdapter:
    return JsonlSourceAdapter(
        descriptor=ANTIGRAVITY_DESCRIPTOR,
        grant=grant,
        parser=partial(
            parse_antigravity_record,
            workspace_by_conversation=_AntigravityWorkspaces(grant, expected_workspace=workspace),
            expected_workspace=workspace,
        ),
        source_version=source_version,
        suffixes=frozenset({".jsonl"}),
        file_predicate=_is_antigravity_transcript,
    )


def _cursor_workspace_matches(raw_workspace: str | None, expected_workspace: str | None) -> bool:
    if expected_workspace is None:
        return True
    if not isinstance(raw_workspace, str) or not raw_workspace.strip():
        return False
    expected_norm = expected_workspace.rstrip("/")
    expected_opaque = opaque_workspace_id("cursor", expected_workspace)
    expected_slug = expected_norm.lstrip("/").replace("/", "-")
    expected_name = PurePosixPath(expected_norm).name
    return raw_workspace.rstrip("/") in {
        expected_norm,
        expected_opaque,
        expected_slug,
        expected_name,
    }


def _cursor_legacy_workspace(source_file: AuthorizedSourceFile) -> str | None:
    candidate = source_file.path.with_name("workspace.json")
    try:
        info = candidate.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 64 * 1024:
            return None
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    folder = payload.get("folder") if isinstance(payload, dict) else None
    if isinstance(folder, str):
        return folder.removeprefix("file://")
    return None


def _parse_cursor_transcript_guarded(
    record: dict,
    context: SourceRecordContext,
    *,
    subagent_ids: set[str],
    expected_workspace: str | None,
    media_text_extraction: bool,
    media_options=None,
):
    message = record.get("message") if isinstance(record.get("message"), dict) else None
    if message is not None and isinstance(message.get("content"), list):
        try:
            active = media_text_extraction or (
                media_options is not None and media_options.any_enabled
            )
            if active:
                record = {**record, "message": {**message, "content": list(message["content"])}}
                rewrite_record_media(record, adapter_id="cursor", options=media_options)
                message = record["message"]
            for block in message["content"]:
                if isinstance(block, dict):
                    reject_unsupported_media(block)
        except MediaTextError:
            return ParsedSkip(ScanIssueCode.NO_TEXT, report_issue=True)
    parsed = _parse_cursor_transcript_record(record, context, subagent_ids=subagent_ids)
    if not isinstance(parsed, ParsedMessage):
        return parsed
    if not _cursor_workspace_matches(parsed.workspace, expected_workspace):
        return ParsedSkip(ScanIssueCode.UNKNOWN_RECORD, parsed.conversation_id)
    if parsed.role == "tool":
        return ParsedSkip(ScanIssueCode.TOOL_CONTENT_EXCLUDED, parsed.conversation_id)
    target_workspace = expected_workspace if expected_workspace is not None else parsed.workspace
    return replace(parsed, workspace=target_workspace)


class CursorHistoryAdapter:
    """Explicit Cursor history/incremental adapter reusing pinned upstream readers."""

    suffixes = frozenset({".jsonl", ".db", ".vscdb"})

    def __init__(
        self,
        *,
        grant: AuthorizedSourceRoot,
        source_version: str | None = None,
        media_text_extraction: bool = False,
        workspace: str | None = None,
        media_options=None,
    ) -> None:
        if grant.source_id != CURSOR_UNIFIED_DESCRIPTOR.source_id:
            raise ValueError("Cursor grant must use the cursor source ID")
        self.grant = grant
        self.source_version = source_version
        self.media_text_extraction = media_text_extraction
        self.workspace = workspace
        self.media_options = media_options

    @property
    def descriptor(self) -> SourceDescriptor:
        return CURSOR_UNIFIED_DESCRIPTOR

    def file_predicate(self, source_file: AuthorizedSourceFile) -> bool:
        return (
            _is_cursor_transcript_file(source_file)
            or _is_cursor_store_file(source_file)
            or source_file.relative_path.name == "state.vscdb"
        )

    async def read_listed(
        self, files: list[AuthorizedSourceFile], options: ScanOptions
    ) -> AsyncIterator[ScanEvent]:
        transcripts = [item for item in files if _is_cursor_transcript_file(item)]
        stores = [item for item in files if _is_cursor_store_file(item)]
        legacy = [item for item in files if item.relative_path.name == "state.vscdb"]
        subagent_ids = await asyncio.to_thread(_cursor_subagent_ids, self.grant)
        emitted = 0

        if transcripts:
            transcript_adapter = JsonlSourceAdapter(
                descriptor=CURSOR_UNIFIED_DESCRIPTOR,
                grant=self.grant,
                parser=partial(
                    _parse_cursor_transcript_guarded,
                    subagent_ids=subagent_ids,
                    expected_workspace=self.workspace,
                    media_text_extraction=self.media_text_extraction,
                    media_options=self.media_options,
                ),
                source_version=self.source_version,
                suffixes=frozenset({".jsonl"}),
                file_predicate=_is_cursor_transcript_file,
            )
            async for event in transcript_adapter.read_listed(transcripts, options, announce=False):
                if isinstance(event, ScannedEvidence):
                    _check_content_size(event.evidence.verbatim)
                    emitted += 1
                yield event
                if options.max_messages is not None and emitted >= options.max_messages:
                    return

        for listed in stores:
            try:
                store = await asyncio.to_thread(listed.admit)
            except SourceAccessError as error:
                if error.code in STOP_SCAN_ACCESS_CODES:
                    raise
                continue
            last: SourceCursor | None = None
            failed = False
            try:
                async for event in iterate_in_worker(
                    partial(
                        _read_cursor_store_messages,
                        store,
                        options,
                        conversation_id=store.relative_path.parent.name,
                        written_by_user=(
                            WrittenBy.PERSON
                            if "chats" in store.relative_path.parts
                            else WrittenBy.UNKNOWN
                        ),
                        source_version=self.source_version,
                    ),
                    scope_key=self.descriptor.source_id,
                ):
                    if isinstance(event, ScanFailure):
                        failed = True
                        yield event
                        continue
                    if isinstance(event, ScannedEvidence):
                        raw_ws = event.evidence.workspace
                        if not _cursor_workspace_matches(raw_ws, self.workspace):
                            last = event.cursor
                            yield WorkspaceMismatchSkip(
                                cursor=event.cursor,
                                conversation_id=event.evidence.conversation_id,
                            )
                            continue
                        target_ws = (
                            opaque_workspace_id("cursor", self.workspace)
                            if self.workspace is not None
                            else raw_ws
                        )
                        _check_content_size(event.evidence.verbatim)
                        event = ScannedEvidence(
                            cursor=event.cursor,
                            evidence=event.evidence.model_copy(update={"workspace": target_ws}),
                        )
                        last = event.cursor
                        emitted += 1
                        yield event
                        if options.max_messages is not None and emitted >= options.max_messages:
                            return
                    elif not isinstance(event, ScanProgressEvent | ScanCursorTouch):
                        last = event.cursor
                        yield event
            except SourceAccessError as error:
                if error.code in STOP_SCAN_ACCESS_CODES:
                    raise
                continue
            if not failed:
                yield ScanCursorTouch(
                    cursor=touched_cursor(store, options, last=last, empty_checkpoint="rowid:0")
                )

        if legacy:
            legacy_adapter = CursorSourceAdapter(
                grant=self.grant, source_version=self.source_version
            )
            legacy_workspaces = {item.safe_id: _cursor_legacy_workspace(item) for item in legacy}
            async for event in legacy_adapter.read_listed(legacy, options):
                if isinstance(event, ScannedEvidence):
                    raw_ws = event.evidence.workspace or legacy_workspaces.get(
                        event.cursor.file_key
                    )
                    if not _cursor_workspace_matches(raw_ws, self.workspace):
                        yield WorkspaceMismatchSkip(
                            cursor=event.cursor,
                            conversation_id=event.evidence.conversation_id,
                        )
                        continue
                    target_ws = (
                        opaque_workspace_id("cursor", self.workspace)
                        if self.workspace is not None
                        else raw_ws
                    )
                    _check_content_size(event.evidence.verbatim)
                    event = ScannedEvidence(
                        cursor=event.cursor,
                        evidence=event.evidence.model_copy(update={"workspace": target_ws}),
                    )
                    emitted += 1
                yield event
                if options.max_messages is not None and emitted >= options.max_messages:
                    return


def create_cursor_history_adapter(
    grant: AuthorizedSourceRoot,
    *,
    source_version: str | None = None,
    media_text_extraction: bool = False,
    workspace: str | None = None,
    media_options=None,
) -> CursorHistoryAdapter:
    return CursorHistoryAdapter(
        grant=grant,
        source_version=source_version,
        media_text_extraction=media_text_extraction,
        workspace=workspace,
        media_options=media_options,
    )


def _windsurf_workspace_of(record: dict) -> str | None:
    direct = first_string(record.get("workspace"), record.get("cwd"))
    if direct:
        return direct
    roots = record.get("workspace_roots")
    if isinstance(roots, list) and roots and isinstance(roots[0], str) and roots[0].strip():
        return roots[0].strip()
    return None


def parse_windsurf_record(
    record: dict,
    context: SourceRecordContext,
    *,
    expected_workspace: str | None = None,
    media_text_extraction: bool = False,
    media_options=None,
) -> ParsedMessage | ParsedSkip:
    if not isinstance(record, dict):
        return ParsedSkip(ScanIssueCode.UNKNOWN_RECORD)
    conversation_id = first_string(
        record.get("trajectory_id"),
        record.get("conversation_id"),
        record.get("session_id"),
    ) or conversation_from_relative_path(context.relative_path)
    raw_ws = _windsurf_workspace_of(record)
    if expected_workspace is not None:
        if not raw_ws or raw_ws.rstrip("/") != expected_workspace.rstrip("/"):
            return ParsedSkip(ScanIssueCode.UNKNOWN_RECORD, conversation_id)
    workspace = expected_workspace if expected_workspace is not None else raw_ws
    active = media_text_extraction or (media_options is not None and media_options.any_enabled)
    try:
        if active and isinstance(record.get("content"), list):
            record = {**record, "content": list(record["content"])}
            rewrite_record_media(record, adapter_id="windsurf", options=media_options)
        if isinstance(record.get("content"), list):
            for block in record["content"]:
                if isinstance(block, dict):
                    reject_unsupported_media(block)
        reject_unsupported_media(record)
    except MediaTextError:
        return ParsedSkip(ScanIssueCode.NO_TEXT, conversation_id, report_issue=True)

    kind = record.get("type")
    if kind in {"tool", "tool_call", "tool_result", "run_command", "view_file", "thinking"}:
        reason = (
            ScanIssueCode.INTERNAL_REASONING_EXCLUDED
            if kind == "thinking"
            else ScanIssueCode.TOOL_CONTENT_EXCLUDED
        )
        return ParsedSkip(reason, conversation_id)

    role: str | None = None
    raw_content: object = None
    if kind == "user_input" and isinstance(record.get("user_input"), dict):
        role = "user"
        raw_content = record["user_input"].get("user_response") or record["user_input"].get(
            "prompt"
        )
    elif kind == "planner_response" and isinstance(record.get("planner_response"), dict):
        role = "assistant"
        raw_content = record["planner_response"].get("response") or record["planner_response"].get(
            "text"
        )
    elif record.get("role") in {"user", "assistant"}:
        role = str(record["role"])
        raw_content = (
            record.get("content")
            or record.get("text")
            or (record.get("prompt") if role == "user" else record.get("response"))
        )
    else:
        return ParsedSkip(ScanIssueCode.UNKNOWN_RECORD, conversation_id)

    text = text_content(raw_content, allowed_block_types=_TEXT_BLOCK_TYPES)
    if not text:
        return ParsedSkip(ScanIssueCode.NO_TEXT, conversation_id)
    cleaned = strip_host_wrappers(strip_injected_memory(text))
    if not cleaned:
        return ParsedSkip(ScanIssueCode.NO_TEXT, conversation_id)
    _check_content_size(cleaned)
    created_at = parse_timestamp(record.get("timestamp") or record.get("created_at"))
    message_id = (
        first_string(
            record.get("execution_id"),
            record.get("id"),
            record.get("message_id"),
        )
        or f"windsurf:{context.ordinal}"
    )
    return ParsedMessage(
        conversation_id=conversation_id,
        message_id=message_id,
        role=role,
        written_by=(
            WrittenBy.AGENT
            if role == "assistant" or is_host_generated_user_turn(cleaned)
            else WrittenBy.PERSON
        ),
        created_at=created_at,
        verbatim=cleaned,
        workspace=workspace,
        record_type=str(kind or f"windsurf.{role}"),
    )


def create_windsurf_history_adapter(
    grant: AuthorizedSourceRoot,
    *,
    source_version: str | None = None,
    media_text_extraction: bool = False,
    workspace: str | None = None,
    media_options=None,
) -> JsonlSourceAdapter:
    # Proprietary binary .pb Cascade files are explicitly excluded and never decoded.
    return JsonlSourceAdapter(
        descriptor=WINDSURF_DESCRIPTOR,
        grant=grant,
        parser=partial(
            parse_windsurf_record,
            expected_workspace=workspace,
            media_text_extraction=media_text_extraction,
            media_options=media_options,
        ),
        source_version=source_version,
        suffixes=frozenset({".jsonl"}),
        file_predicate=lambda item: item.relative_path.suffix == ".jsonl",
    )
