"""Per-file explicit consent ledger and optional external vision extraction (ADR-0092).

External vision calls are strictly disabled by default and have no global opt-in.
Every file requires an active, matching grant stored locally in a private 0600
SQLite ledger (`vision-grants.sqlite3`). Neither file bytes, paths, nor extracted
text are ever persisted in the ledger.
"""

from __future__ import annotations

import base64
import hashlib
import io
import ipaddress
import os
import sqlite3
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from cloud_memory_hub.client_files import check_windows_private_path
from cloud_memory_hub.events import canonical_uuid
from cloud_memory_hub.media_ocr import validate_raster_image
from cloud_memory_hub.media_privacy import AttachmentPrivacyFilter
from cloud_memory_hub.media_text import (
    MAX_EXTRACTED_CHARS,
    MediaTextError,
    _format_document,
)
from cloud_memory_hub.onboarding.connect import ConnectError, ensure_dir, secure
from cloud_memory_hub.privacy import PrivacyError, parse_json
from cloud_memory_hub.sqlite_connection import TrackedSQLiteConnection

MAX_VISION_RESPONSE_BYTES = 128 * 1024
DEFAULT_VISION_PROMPT = (
    "Extract only factual text, labels, decisions, and visible diagrams from this image. "
    "Do not invent missing details or repeat sensitive credentials."
)
_SCHEMA_SQL = """
CREATE TABLE cmh_vision_schema (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL);
INSERT INTO cmh_vision_schema VALUES (1, 1);
CREATE TABLE cmh_vision_grants (
    grant_id TEXT PRIMARY KEY,
    scope_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    file_sha256 TEXT NOT NULL,
    media_type TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    provider_origin TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('active', 'revoked', 'consumed')),
    single_use INTEGER NOT NULL CHECK(single_use IN (0, 1)),
    granted_at TEXT NOT NULL,
    expires_at TEXT,
    revoked_at TEXT,
    last_used_at TEXT
);
"""


class VisionError(MediaTextError):
    """Fixed error code only; never retains keys, image bytes, or model text."""


class VisionProviderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    provider: Literal["openai", "anthropic"]
    endpoint_url: str = Field(min_length=8, max_length=2048)
    model: str = Field(min_length=1, max_length=128)
    api_key: SecretStr = Field(repr=False)
    timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    max_tokens: int = Field(default=1024, ge=1, le=4096)

    @field_validator("endpoint_url")
    @classmethod
    def check_endpoint(cls, value: str) -> str:
        parts = urlsplit(value)
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.query
            or parts.fragment
        ):
            raise ValueError("media_vision_endpoint_invalid")
        loopback = parts.hostname == "localhost"
        try:
            loopback = loopback or ipaddress.ip_address(parts.hostname).is_loopback
        except ValueError:
            pass
        if parts.scheme == "http" and not loopback:
            raise ValueError("media_vision_https_required")
        return value

    @model_validator(mode="after")
    def check_api_key(self) -> VisionProviderConfig:
        if not self.api_key.get_secret_value().strip():
            raise ValueError("media_vision_api_key_required")
        return self

    @property
    def provider_origin(self) -> str:
        parts = urlsplit(self.endpoint_url)
        return f"{parts.scheme}://{parts.netloc.lower()}"


@dataclass(frozen=True)
class VisionGrant:
    grant_id: str
    scope_id: str
    source_id: str
    file_sha256: str
    media_type: str
    byte_size: int
    provider_origin: str
    model: str
    status: str
    single_use: bool
    granted_at: str
    expires_at: str | None
    revoked_at: str | None
    last_used_at: str | None

    def to_public_dict(self) -> dict[str, object]:
        return {
            "grant_id": self.grant_id,
            "scope_id": self.scope_id,
            "source_id": self.source_id,
            "file_sha256": self.file_sha256,
            "media_type": self.media_type,
            "byte_size": self.byte_size,
            "provider_origin": self.provider_origin,
            "model": self.model,
            "status": self.status,
            "single_use": self.single_use,
            "granted_at": self.granted_at,
            "expires_at": self.expires_at,
            "revoked_at": self.revoked_at,
            "last_used_at": self.last_used_at,
        }


@dataclass(frozen=True)
class VisionExtractionResult:
    text: str
    grant_id: str
    file_sha256: str
    media_type: str
    byte_size: int
    provider: str
    model: str
    redacted: bool
    redacted_categories: tuple[str, ...]
    input_tokens: int | None
    output_tokens: int | None


def _utc_now(now: datetime | None = None) -> datetime:
    current = now if now is not None else datetime.now(UTC)
    return current.astimezone(UTC) if current.tzinfo else current.replace(tzinfo=UTC)


def _private_check(path: Path, *, directory: bool = False) -> None:
    if os.name == "nt":
        try:
            check_windows_private_path(path, directory=directory)
        except ValueError:
            raise VisionError("media_vision_store_unsafe") from None
        return
    try:
        info = path.lstat()
    except OSError:
        raise VisionError("media_vision_store_unsafe") from None
    kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if (
        not kind
        or info.st_mode & 0o077
        or info.st_uid != os.getuid()
        or (not directory and info.st_nlink != 1)
    ):
        raise VisionError("media_vision_store_unsafe")


def _validate_grant_media(raw: bytes, *, media_type: str | None = None) -> tuple[str, int]:
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise VisionError("media_source_invalid")
    data = bytes(raw)
    if data.startswith(b"%PDF-"):
        import pypdf

        try:
            reader = pypdf.PdfReader(io.BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise VisionError("media_pdf_encrypted")
        except VisionError:
            raise
        except Exception:
            raise VisionError("media_source_invalid") from None
        raise VisionError("media_type_unsupported")
    canonical_mime, _ = validate_raster_image(data, media_type=media_type)
    return canonical_mime, len(data)


def _normalize_origin(origin: str) -> str:
    parts = urlsplit(origin)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.path
        or parts.query
        or parts.fragment
    ):
        raise VisionError("media_vision_endpoint_invalid")
    loopback = parts.hostname == "localhost"
    try:
        loopback = loopback or ipaddress.ip_address(parts.hostname).is_loopback
    except ValueError:
        pass
    if parts.scheme == "http" and not loopback:
        raise VisionError("media_vision_https_required")
    return f"{parts.scheme}://{parts.netloc.lower()}"


class VisionGrantStore:
    """Private 0600 SQLite ledger for explicit per-file external vision consent."""

    def __init__(self, path: Path, *, initialize: bool = False) -> None:
        self.path = path
        if initialize and not self.path.exists() and not self.path.is_symlink():
            try:
                ensure_dir(self.path.parent)
                self.path.parent.chmod(0o700)
            except (ConnectError, OSError):
                raise VisionError("media_vision_store_unsafe") from None
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
            try:
                os.close(os.open(self.path, flags, 0o600))
                if os.name == "nt":
                    secure(self.path)
            except (OSError, ConnectError):
                raise VisionError("media_vision_store_unsafe") from None
            with self._connect() as db:
                db.executescript(_SCHEMA_SQL)
        else:
            self._verify_store()

    def _verify_store(self) -> None:
        _private_check(self.path, directory=False)
        with self._connect() as db:
            rows = db.execute("SELECT id, version FROM cmh_vision_schema").fetchall()
            if [tuple(row) for row in rows] != [(1, 1)]:
                raise VisionError("media_vision_store_unrecognized")

    @contextmanager
    def _connect(self):
        _private_check(self.path, directory=False)
        connection = sqlite3.connect(self.path, factory=TrackedSQLiteConnection, timeout=5.0)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        except sqlite3.Error:
            raise VisionError("media_vision_store_unrecognized") from None
        finally:
            connection.close()

    @staticmethod
    def _row_to_grant(row: sqlite3.Row) -> VisionGrant:
        return VisionGrant(
            grant_id=row["grant_id"],
            scope_id=row["scope_id"],
            source_id=row["source_id"],
            file_sha256=row["file_sha256"],
            media_type=row["media_type"],
            byte_size=row["byte_size"],
            provider_origin=row["provider_origin"],
            model=row["model"],
            status=row["status"],
            single_use=bool(row["single_use"]),
            granted_at=row["granted_at"],
            expires_at=row["expires_at"],
            revoked_at=row["revoked_at"],
            last_used_at=row["last_used_at"],
        )

    def grant_file(
        self,
        raw: bytes,
        *,
        scope_id: str,
        source_id: str,
        provider_origin: str,
        model: str,
        media_type: str | None = None,
        single_use: bool = True,
        ttl_seconds: int | None = 3600,
        now: datetime | None = None,
    ) -> VisionGrant:
        canonical_scope = canonical_uuid(scope_id)
        canonical_source = canonical_uuid(source_id)
        normalized_origin = _normalize_origin(provider_origin)
        if not isinstance(model, str) or not model.strip() or len(model) > 128:
            raise VisionError("media_vision_model_invalid")
        canonical_mime, byte_size = _validate_grant_media(raw, media_type=media_type)
        file_sha256 = hashlib.sha256(bytes(raw)).hexdigest()
        current = _utc_now(now)
        expires_at = (
            (current + timedelta(seconds=ttl_seconds)).isoformat()
            if ttl_seconds is not None
            else None
        )
        grant = VisionGrant(
            grant_id=str(uuid4()),
            scope_id=canonical_scope,
            source_id=canonical_source,
            file_sha256=file_sha256,
            media_type=canonical_mime,
            byte_size=byte_size,
            provider_origin=normalized_origin,
            model=model.strip(),
            status="active",
            single_use=bool(single_use),
            granted_at=current.isoformat(),
            expires_at=expires_at,
            revoked_at=None,
            last_used_at=None,
        )
        with self._connect() as db:
            db.execute(
                "INSERT INTO cmh_vision_grants VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    grant.grant_id,
                    grant.scope_id,
                    grant.source_id,
                    grant.file_sha256,
                    grant.media_type,
                    grant.byte_size,
                    grant.provider_origin,
                    grant.model,
                    grant.status,
                    int(grant.single_use),
                    grant.granted_at,
                    grant.expires_at,
                    None,
                    None,
                ),
            )
        return grant

    def revoke(
        self,
        grant_id: str | None = None,
        *,
        file_sha256: str | None = None,
        scope_id: str | None = None,
        now: datetime | None = None,
    ) -> int:
        if grant_id is None and file_sha256 is None:
            raise VisionError("media_vision_revoke_target_required")
        clauses = ["status='active'"]
        params: list[object] = []
        if grant_id is not None:
            clauses.append("grant_id=?")
            params.append(canonical_uuid(grant_id))
        if file_sha256 is not None:
            clauses.append("file_sha256=?")
            params.append(file_sha256.lower())
        if scope_id is not None:
            clauses.append("scope_id=?")
            params.append(canonical_uuid(scope_id))
        revoked_at = _utc_now(now).isoformat()
        with self._connect() as db:
            cursor = db.execute(
                f"UPDATE cmh_vision_grants SET status='revoked', revoked_at=? "
                f"WHERE {' AND '.join(clauses)}",
                [revoked_at, *params],
            )
            return cursor.rowcount

    def list_grants(self, *, scope_id: str | None = None) -> list[VisionGrant]:
        with self._connect() as db:
            if scope_id is not None:
                rows = db.execute(
                    "SELECT * FROM cmh_vision_grants WHERE scope_id=? ORDER BY granted_at DESC",
                    (canonical_uuid(scope_id),),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM cmh_vision_grants ORDER BY granted_at DESC"
                ).fetchall()
        return [self._row_to_grant(row) for row in rows]

    def authorize(
        self,
        *,
        scope_id: str,
        source_id: str,
        file_sha256: str,
        media_type: str,
        byte_size: int,
        provider_origin: str,
        model: str,
        now: datetime | None = None,
    ) -> VisionGrant:
        digest = file_sha256.lower()
        current = _utc_now(now)
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM cmh_vision_grants WHERE file_sha256=? ORDER BY granted_at DESC",
                (digest,),
            ).fetchall()
        if not rows:
            raise VisionError("media_vision_consent_required")
        grants = [self._row_to_grant(row) for row in rows]
        exact = [
            g
            for g in grants
            if g.scope_id == scope_id
            and g.source_id == source_id
            and g.media_type == media_type
            and g.byte_size == byte_size
            and g.provider_origin == provider_origin
            and g.model == model
        ]
        if not exact:
            raise VisionError("media_vision_grant_mismatch")
        for grant in exact:
            if grant.status != "active":
                continue
            if grant.expires_at is not None and datetime.fromisoformat(grant.expires_at) <= current:
                continue
            return grant
        latest = exact[0]
        if latest.status == "revoked":
            raise VisionError("media_vision_revoked")
        if latest.status == "consumed":
            raise VisionError("media_vision_grant_consumed")
        raise VisionError("media_vision_expired")

    def mark_used(self, grant_id: str, *, consume: bool, now: datetime | None = None) -> None:
        used_at = _utc_now(now).isoformat()
        with self._connect() as db:
            if consume:
                db.execute(
                    "UPDATE cmh_vision_grants SET status='consumed', last_used_at=? "
                    "WHERE grant_id=? AND status='active'",
                    (used_at, grant_id),
                )
            else:
                db.execute(
                    "UPDATE cmh_vision_grants SET last_used_at=? WHERE grant_id=?",
                    (used_at, grant_id),
                )


def _read_bounded_response(response: httpx.Response) -> dict:
    total = 0
    chunks: list[bytes] = []
    for chunk in response.iter_bytes():
        total += len(chunk)
        if total > MAX_VISION_RESPONSE_BYTES:
            raise VisionError("media_vision_response_invalid")
        chunks.append(chunk)
    try:
        parsed = parse_json(b"".join(chunks))
    except PrivacyError:
        raise VisionError("media_vision_response_invalid") from None
    if not isinstance(parsed, dict):
        raise VisionError("media_vision_response_invalid")
    return parsed


def _parse_openai_response(body: dict) -> tuple[str, int | None, int | None]:
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        raise VisionError("media_vision_response_invalid")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        parts = [
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        text = "\n".join(part for part in parts if isinstance(part, str))
    elif isinstance(content, str):
        text = content
    else:
        raise VisionError("media_vision_response_invalid")
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    in_tok = usage.get("prompt_tokens") if type(usage.get("prompt_tokens")) is int else None
    out_tok = (
        usage.get("completion_tokens") if type(usage.get("completion_tokens")) is int else None
    )
    return text, in_tok, out_tok


def _parse_anthropic_response(body: dict) -> tuple[str, int | None, int | None]:
    content = body.get("content")
    if not isinstance(content, list) or not content:
        raise VisionError("media_vision_response_invalid")
    parts = [
        item.get("text", "")
        for item in content
        if isinstance(item, dict) and item.get("type") == "text"
    ]
    if not parts:
        raise VisionError("media_vision_response_invalid")
    text = "\n".join(part for part in parts if isinstance(part, str))
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    in_tok = usage.get("input_tokens") if type(usage.get("input_tokens")) is int else None
    out_tok = usage.get("output_tokens") if type(usage.get("output_tokens")) is int else None
    return text, in_tok, out_tok


def extract_with_vision(
    raw: bytes,
    *,
    name: str | None = None,
    media_type: str | None = None,
    scope_id: str,
    source_id: str,
    grant_store: VisionGrantStore,
    provider: VisionProviderConfig,
    prompt: str | None = None,
    privacy_filter: AttachmentPrivacyFilter | None = None,
    transport: httpx.BaseTransport | None = None,
    now: datetime | None = None,
) -> VisionExtractionResult:
    """Invoke an explicitly consented external vision model for one validated image."""
    canonical_mime, byte_size = _validate_grant_media(raw, media_type=media_type)
    data = bytes(raw)
    file_sha256 = hashlib.sha256(data).hexdigest()
    grant = grant_store.authorize(
        scope_id=scope_id,
        source_id=source_id,
        file_sha256=file_sha256,
        media_type=canonical_mime,
        byte_size=byte_size,
        provider_origin=provider.provider_origin,
        model=provider.model,
        now=now,
    )
    encoded = base64.b64encode(data).decode("ascii")
    instruction = prompt or DEFAULT_VISION_PROMPT
    secret = provider.api_key.get_secret_value()
    if provider.provider == "openai":
        headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"}
        payload = {
            "model": provider.model,
            "max_tokens": provider.max_tokens,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": instruction},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{canonical_mime};base64,{encoded}"},
                        },
                    ],
                }
            ],
        }
    else:
        headers = {
            "x-api-key": secret,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": provider.model,
            "max_tokens": provider.max_tokens,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": instruction},
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": canonical_mime,
                                "data": encoded,
                            },
                        },
                    ],
                }
            ],
        }

    try:
        with httpx.Client(
            follow_redirects=False,
            transport=transport,
            timeout=provider.timeout_seconds,
            trust_env=False,
        ) as client:
            with client.stream(
                "POST", provider.endpoint_url, headers=headers, json=payload
            ) as response:
                if response.status_code != 200:
                    raise VisionError("media_vision_request_failed")
                body = _read_bounded_response(response)
    except VisionError:
        raise
    except httpx.TimeoutException:
        raise VisionError("media_vision_timeout") from None
    except (httpx.HTTPError, OSError, TimeoutError):
        raise VisionError("media_vision_request_failed") from None

    if provider.provider == "openai":
        raw_text, in_tok, out_tok = _parse_openai_response(body)
    else:
        raw_text, in_tok, out_tok = _parse_anthropic_response(body)
    cleaned_raw = raw_text.strip()
    if not cleaned_raw:
        raise VisionError("media_vision_empty")
    if len(cleaned_raw) > MAX_EXTRACTED_CHARS:
        raise VisionError("media_text_too_large")

    grant_store.mark_used(grant.grant_id, consume=grant.single_use, now=now)

    scrubber = privacy_filter or AttachmentPrivacyFilter()
    try:
        scrubbed = scrubber.scrub_text(cleaned_raw)
    except PrivacyError:
        raise VisionError("media_vision_response_invalid") from None
    if not scrubbed.text.strip():
        raise VisionError("media_vision_empty")
    formatted = _format_document(
        data,
        name=name or "image",
        media_type=canonical_mime,
        pages=1,
        extractor=f"vision/{provider.provider}:{provider.model}",
        text=scrubbed.text,
    )
    return VisionExtractionResult(
        text=formatted,
        grant_id=grant.grant_id,
        file_sha256=file_sha256,
        media_type=canonical_mime,
        byte_size=byte_size,
        provider=provider.provider,
        model=provider.model,
        redacted=scrubbed.redacted,
        redacted_categories=scrubbed.categories,
        input_tokens=in_tok,
        output_tokens=out_tok,
    )
