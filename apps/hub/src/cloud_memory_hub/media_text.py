"""Local text extraction for supported attachments.

Phase 1 deliberately supports only text-bearing documents: the PDF text layer
and text files. Images, scanned PDFs and binary office documents stay rejected,
and the original bytes never leave the source device.
"""

import base64
import binascii
import hashlib
import io
from collections.abc import Callable
from dataclasses import dataclass

from cloud_memory_hub.media_privacy import AttachmentPrivacyFilter, scrub_filename
from cloud_memory_hub.privacy import PrivacyError

MAX_MEDIA_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 50
MAX_EXTRACTED_CHARS = 64 * 1024
MAX_FILENAME_CHARS = 200

_TEXT_MEDIA_TYPES = frozenset({"text/plain", "text/markdown", "text/x-markdown"})
_TEXT_SUFFIXES = (".txt", ".md", ".markdown")
_DOCUMENT_BLOCK_TYPES = frozenset({"document"})


# A permanent format refusal is local to one record. Missing files, malformed
# inputs, resource limits and access errors still stop at the failed cursor.
UNSUPPORTED_MEDIA = frozenset(
    {
        "source_media_not_supported",
        "media_source_unsupported",
        "media_type_unsupported",
        "media_pdf_encrypted",
        "media_pdf_no_text",
        "media_ocr_no_text",
        "media_design_no_text",
        "media_vision_consent_required",
        "media_vision_revoked",
        "media_vision_expired",
        "media_vision_grant_mismatch",
        "media_vision_grant_consumed",
    }
)


@dataclass(frozen=True)
class MediaExtractionOptions:
    text_enabled: bool = False
    ocr_enabled: bool = False
    design_enabled: bool = False
    ocr_backend: object | None = None
    pdf_rasterizer: Callable[[bytes], list[bytes]] | None = None
    privacy_filter: AttachmentPrivacyFilter | None = None
    vision_handler: Callable[..., str] | None = None

    @property
    def any_enabled(self) -> bool:
        return bool(
            self.text_enabled
            or self.ocr_enabled
            or self.design_enabled
            or self.vision_handler is not None
        )


class MediaTextError(Exception):
    """Only fixed reason codes; never retain the rejected content."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _clean_name(value):
    name = value.strip().replace("\r", " ").replace("\n", " ")
    name = "".join(ch for ch in name if ord(ch) >= 32 and ord(ch) != 127)
    # Keep the basename; local directory layout is not shared.
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    return name[:MAX_FILENAME_CHARS] or "attachment"


def _filename(block, source):
    for value in (
        block.get("title"),
        block.get("name"),
        source.get("filename"),
        source.get("name"),
    ):
        if isinstance(value, str) and value.strip():
            return _clean_name(value)
    return "attachment"


_MEDIA_BLOCK_TYPES = frozenset(
    {
        "image",
        "document",
        "audio",
        "video",
        "file",
        "input_image",
        "input_file",
        "input_audio",
        "input_video",
    }
)
_MEDIA_FIELDS = frozenset({"image_url", "file_url", "file_data"})
# A schema may declare a property *named* attachments; only real entries are files.
_SCHEMA_KEYS = frozenset({"properties", "input_schema", "json_schema", "parameters"})


def is_media_block(value):
    """True only for a real content block, not any dict carrying a 'type' key.

    Tool results embed JSON Schema fragments where 'type' is a list such as
    ["object", "null"], and schemas can declare a property called
    'attachments'. Treating those as media aborted a whole capture batch.
    """
    if not isinstance(value, dict):
        return False
    kind = value.get("type")
    if isinstance(kind, str) and kind in _MEDIA_BLOCK_TYPES:
        return True
    if _MEDIA_FIELDS.intersection(value) and not _SCHEMA_KEYS.intersection(value):
        return True
    attachments = value.get("attachments")
    if isinstance(attachments, list) and attachments:
        return not _SCHEMA_KEYS.intersection(value)
    return False


def reject_unsupported_media(record):
    # The upstream text parser intentionally omits media blocks; do not let a
    # mixed text+image record silently pass as a complete import.
    pending = [(record, 0)]
    count = 0
    while pending:
        value, depth = pending.pop()
        count += 1
        if count > 20_000 or depth > 24:
            raise MediaTextError("source_record_too_complex")
        if isinstance(value, dict):
            if is_media_block(value):
                raise MediaTextError("source_media_not_supported")
            pending.extend((child, depth + 1) for child in value.values())
        elif isinstance(value, list):
            pending.extend((child, depth + 1) for child in value)


def decode_base64(value):
    return _decode_base64(value)


def _decode_base64(value):
    if not isinstance(value, str):
        raise MediaTextError("media_source_invalid")
    if len(value) > (MAX_MEDIA_BYTES * 4 // 3) + 8:
        raise MediaTextError("media_too_large")
    if value.startswith("data:"):
        _, _, value = value.partition(",")
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise MediaTextError("media_source_invalid") from None
    if len(raw) > MAX_MEDIA_BYTES:
        raise MediaTextError("media_too_large")
    return raw


def _text_media_type(media_type, name):
    if isinstance(media_type, str):
        normalized = media_type.split(";", 1)[0].strip().lower()
        return normalized if normalized in _TEXT_MEDIA_TYPES else None
    if isinstance(name, str) and name.lower().endswith(_TEXT_SUFFIXES):
        return "text/plain"
    return None


def _pdf_text(raw):
    import pypdf

    try:
        reader = pypdf.PdfReader(io.BytesIO(raw), strict=False)
        if reader.is_encrypted:
            raise MediaTextError("media_pdf_encrypted")
        pages = len(reader.pages)
        if pages > MAX_PDF_PAGES:
            raise MediaTextError("media_pdf_too_many_pages")
        chunks = [page.extract_text() or "" for page in reader.pages]
    except MediaTextError:
        raise
    except Exception:
        raise MediaTextError("media_extract_failed") from None
    text = "\n\n".join(chunk.strip() for chunk in chunks if chunk.strip()).strip()
    if not text:
        raise MediaTextError("media_pdf_no_text")
    return text, pages, f"pypdf/{pypdf.__version__}"


def _format_document(
    raw,
    *,
    name,
    media_type,
    pages,
    extractor,
    text,
    privacy_filter=None,
    already_scrubbed=False,
):
    if len(text) > MAX_EXTRACTED_CHARS:
        raise MediaTextError("media_text_too_large")
    scrubber = privacy_filter or AttachmentPrivacyFilter()
    body = text.strip()
    if not already_scrubbed:
        try:
            body = scrubber.scrub_text(body).text.strip()
        except PrivacyError:
            raise MediaTextError("media_source_invalid") from None
        if len(body) > MAX_EXTRACTED_CHARS:
            raise MediaTextError("media_text_too_large")
    digest = hashlib.sha256(raw).hexdigest()
    raw_name = _clean_name(name) if isinstance(name, str) and name.strip() else "attachment"
    clean = scrub_filename(raw_name, scrubber)
    header = (
        f"[附件 {clean} | {media_type} | {pages} 页 | "
        f"{len(raw)} bytes | sha256:{digest[:16]} | {extractor}]"
    )
    return header + "\n" + body


def _is_raster_candidate(raw, *, name, normalized_mime):
    from cloud_memory_hub.media_ocr import OCR_IMAGE_MIMES, OCR_IMAGE_SUFFIXES, _sniff_raster_mime

    if _sniff_raster_mime(raw) is not None:
        return True
    if normalized_mime in OCR_IMAGE_MIMES or normalized_mime == "image/jpg":
        return True
    if isinstance(name, str) and name.lower().endswith(OCR_IMAGE_SUFFIXES):
        return True
    return False


def extract_raw_document(raw, *, name=None, media_type=None, options=None):
    """Extract formatted derived text from already-read local document bytes."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) > MAX_MEDIA_BYTES:
        raise MediaTextError("media_too_large")
    raw = bytes(raw)
    clean = _clean_name(name) if isinstance(name, str) and name.strip() else "attachment"
    normalized_mime = (
        media_type.split(";", 1)[0].strip().lower() if isinstance(media_type, str) else None
    )
    privacy_filter = options.privacy_filter if options is not None else None
    if options is not None and options.design_enabled:
        from cloud_memory_hub.media_ocr import extract_design_spec, is_design_spec

        if is_design_spec(clean, media_type):
            scrubbed, canonical_mime, pages, extractor = extract_design_spec(
                raw, name=clean, media_type=media_type, privacy_filter=privacy_filter
            )
            return _format_document(
                raw,
                name=clean,
                media_type=canonical_mime,
                pages=pages,
                extractor=extractor,
                text=scrubbed,
                privacy_filter=privacy_filter,
                already_scrubbed=True,
            )
    if options is not None and _is_raster_candidate(
        raw, name=clean, normalized_mime=normalized_mime
    ):
        if options.vision_handler is not None:
            return options.vision_handler(raw, name=clean, media_type=media_type)
        if options.ocr_enabled:
            from cloud_memory_hub.media_ocr import extract_ocr_image

            scrubbed, canonical_mime, pages, extractor = extract_ocr_image(
                raw,
                name=clean,
                media_type=media_type,
                backend=options.ocr_backend,
                privacy_filter=privacy_filter,
            )
            return _format_document(
                raw,
                name=clean,
                media_type=canonical_mime,
                pages=pages,
                extractor=extractor,
                text=scrubbed,
                privacy_filter=privacy_filter,
                already_scrubbed=True,
            )
    if normalized_mime == "application/pdf" or (
        normalized_mime in {None, "application/octet-stream"} and clean.lower().endswith(".pdf")
    ):
        try:
            text, pages, extractor = _pdf_text(raw)
        except MediaTextError as error:
            if error.code == "media_pdf_no_text" and options is not None and options.ocr_enabled:
                from cloud_memory_hub.media_ocr import extract_scanned_pdf_ocr

                scrubbed, pages, extractor = extract_scanned_pdf_ocr(
                    raw,
                    name=clean,
                    backend=options.ocr_backend,
                    rasterizer=options.pdf_rasterizer,
                    privacy_filter=privacy_filter,
                )
                return _format_document(
                    raw,
                    name=clean,
                    media_type="application/pdf",
                    pages=pages,
                    extractor=extractor,
                    text=scrubbed,
                    privacy_filter=privacy_filter,
                    already_scrubbed=True,
                )
            raise
        normalized_mime = "application/pdf"
    else:
        normalized_mime = _text_media_type(media_type, clean)
        if normalized_mime is None:
            raise MediaTextError("media_type_unsupported")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise MediaTextError("media_text_decode_failed") from None
        pages, extractor = 1, "text"
    return _format_document(
        raw,
        name=clean,
        media_type=normalized_mime,
        pages=pages,
        extractor=extractor,
        text=text,
        privacy_filter=privacy_filter,
    )


def _document_text(block, *, options=None):
    source = block.get("source")
    if not isinstance(source, dict):
        raise MediaTextError("media_source_invalid")
    source_type = source.get("type")
    if not isinstance(source_type, str) or not source_type.strip():
        raise MediaTextError("media_source_invalid")
    if source_type not in {"base64", "text"}:
        # URL/file references are not fetched in phase 1.
        raise MediaTextError("media_source_unsupported")
    media_type = source.get("media_type") or block.get("media_type")
    name = _filename(block, source)
    privacy_filter = options.privacy_filter if options is not None else None
    if source_type == "text":
        value = source.get("data")
        if not isinstance(value, str):
            raise MediaTextError("media_source_invalid")
        raw = value.encode("utf-8")
        if options is not None and options.design_enabled:
            from cloud_memory_hub.media_ocr import extract_design_spec, is_design_spec

            if is_design_spec(name, media_type):
                scrubbed, canonical_mime, pages, extractor = extract_design_spec(
                    raw, name=name, media_type=media_type, privacy_filter=privacy_filter
                )
                return _format_document(
                    raw,
                    name=name,
                    media_type=canonical_mime,
                    pages=pages,
                    extractor=extractor,
                    text=scrubbed,
                    privacy_filter=privacy_filter,
                    already_scrubbed=True,
                )
        normalized = _text_media_type(media_type, name)
        if normalized is None:
            raise MediaTextError("media_type_unsupported")
        return _format_document(
            raw,
            name=name,
            media_type=normalized,
            pages=1,
            extractor="text",
            text=value,
            privacy_filter=privacy_filter,
        )
    raw = _decode_base64(source.get("data"))
    return extract_raw_document(raw, name=name, media_type=media_type, options=options)


def extract_document_text(block, *, options=None):
    """Return derived text for a supported document block, or None."""
    if not isinstance(block, dict):
        return None
    kind = block.get("type")
    if kind in _DOCUMENT_BLOCK_TYPES:
        return _document_text(block, options=options)
    if options is None or not (
        options.ocr_enabled or options.design_enabled or options.vision_handler is not None
    ):
        return None
    if kind in {"image", "input_image", "file", "input_file"}:
        source = block.get("source")
        if isinstance(source, dict) and source.get("type") in {"base64", "text"}:
            return _document_text(block, options=options)
        for field_name in ("image_url", "file_data", "url"):
            candidate = block.get(field_name)
            if isinstance(candidate, dict):
                candidate = candidate.get("url")
            if isinstance(candidate, str) and candidate.startswith("data:"):
                header, sep, body = candidate.partition(",")
                if not sep or ";base64" not in header.lower():
                    raise MediaTextError("media_source_invalid")
                raw = _decode_base64(body)
                mime = (
                    block.get("media_type")
                    or block.get("mime")
                    or header[5:].split(";", 1)[0]
                    or None
                )
                return extract_raw_document(
                    raw, name=_filename(block, {}), media_type=mime, options=options
                )
    return None


def rewrite_record_media(record, *, adapter_id, options=None):
    """Replace supported document blocks with derived text blocks in place.

    Unknown media is left untouched so the existing guard still fails closed.
    Returns the number of replaced blocks.
    """
    if not isinstance(record, dict):
        return 0
    lists = []
    message = record.get("message")
    if (
        adapter_id == "claude-code"
        and isinstance(message, dict)
        and isinstance(message.get("content"), list)
    ):
        lists.append(message["content"])
    payload = record.get("payload")
    if (
        adapter_id == "codex"
        and isinstance(payload, dict)
        and isinstance(payload.get("content"), list)
    ):
        lists.append(payload["content"])
    if adapter_id == "deepseek-harness":
        data = record.get("data")
        if isinstance(data, dict):
            if record.get("type") == "assistant/message":
                message = data.get("message")
                if isinstance(message, dict) and isinstance(message.get("content"), list):
                    lists.append(message["content"])
            elif record.get("type") == "user/message":
                if isinstance(data.get("content"), list):
                    lists.append(data["content"])
    if adapter_id == "workbuddy":
        if isinstance(record.get("content"), list):
            lists.append(record["content"])
        if isinstance(message, dict) and isinstance(message.get("content"), list):
            lists.append(message["content"])
    if adapter_id == "hermes":
        if isinstance(record.get("content"), list):
            lists.append(record["content"])
        if isinstance(payload, dict) and isinstance(payload.get("content"), list):
            lists.append(payload["content"])
    if adapter_id == "cursor":
        if isinstance(message, dict) and isinstance(message.get("content"), list):
            lists.append(message["content"])
    if adapter_id == "windsurf":
        if isinstance(record.get("content"), list):
            lists.append(record["content"])
        if isinstance(message, dict) and isinstance(message.get("content"), list):
            lists.append(message["content"])
    if adapter_id == "antigravity" and isinstance(record.get("content"), list):
        lists.append(record["content"])
    text_type = "input_text" if adapter_id == "codex" else "text"
    replaced = 0
    for blocks in lists:
        for index, block in enumerate(blocks):
            text = extract_document_text(block, options=options)
            if text is None:
                continue
            blocks[index] = {"type": text_type, "text": text}
            replaced += 1
    return replaced
