"""Local-only design-spec parsing and offline OCR for images and scanned PDFs.

Zero external Python dependencies are added (ADR-0092):
- SVG, Excalidraw/Figma/Tokens JSON, and Sketch ZIP archives use stdlib parsers.
- macOS uses offline system `swift` with `Vision` and `PDFKit`.
- Other platforms fall back to local `tesseract` and `pdftoppm` when installed.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from cloud_memory_hub.media_privacy import AttachmentPrivacyFilter
from cloud_memory_hub.media_text import (
    MAX_EXTRACTED_CHARS,
    MAX_MEDIA_BYTES,
    MediaTextError,
)
from cloud_memory_hub.privacy import PrivacyError, parse_json

MAX_OCR_PAGES = 10
MAX_OCR_TIMEOUT_SECONDS = 30.0
MAX_IMAGE_PIXELS = 40_000_000
MAX_DESIGN_JSON_BYTES = 10 * 1024 * 1024
MAX_DESIGN_NODES = 20_000
MAX_DESIGN_DEPTH = 64
MAX_ZIP_ENTRIES = 200
MAX_ZIP_UNCOMPRESSED_BYTES = 20 * 1024 * 1024

OCR_IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/webp", "image/tiff"})
OCR_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff")
DESIGN_MIMES = frozenset({"image/svg+xml", "application/vnd.sketch+zip"})
DESIGN_SUFFIXES = (".svg", ".excalidraw", ".fig.json", ".design.json", ".tokens.json", ".sketch")
PROPRIETARY_DESIGN_SUFFIXES = (".fig", ".psd", ".ai", ".xd")

_INLINE_DATA_URI = re.compile(r"(?i)\bdata:[^\s,]*;base64,")
_SVG_DTD = re.compile(rb"<!\s*(?:doctype|entity)\b", re.IGNORECASE)
_SVG_TEXT_TAGS = frozenset({"title", "desc", "text", "tspan"})
_DESIGN_TEXT_KEYS = ("characters", "text", "comment", "description", "$description")
_DESIGN_NAME_TYPES = frozenset(
    {
        "page",
        "frame",
        "artboard",
        "component",
        "component_set",
        "instance",
        "section",
        "canvas",
        "text",
    }
)
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SOF_MARKERS = frozenset(
    {
        0xC0,
        0xC1,
        0xC2,
        0xC3,
        0xC5,
        0xC6,
        0xC7,
        0xC9,
        0xCA,
        0xCB,
        0xCD,
        0xCE,
        0xCF,
    }
)
_MACOS_VISION_SWIFT = """
import Foundation
import Vision
import ImageIO

guard CommandLine.arguments.count == 2 else {
    fputs("missing_path\\n", stderr)
    exit(2)
}
let url = URL(fileURLWithPath: CommandLine.arguments[1])
guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
      let cgImage = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
    fputs("image_load_failed\\n", stderr)
    exit(2)
}
let req = VNRecognizeTextRequest()
req.recognitionLevel = .accurate
req.usesLanguageCorrection = true
req.recognitionLanguages = ["zh-Hans", "en-US"]
let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
try handler.perform([req])
let lines = (req.results ?? []).compactMap { $0.topCandidates(1).first?.string }
print(lines.joined(separator: "\\n"))
"""
_MACOS_PDFKIT_SWIFT = """
import Foundation
import PDFKit
import AppKit
import ImageIO
import UniformTypeIdentifiers

guard CommandLine.arguments.count == 4,
      let maxPages = Int(CommandLine.arguments[3]) else {
    fputs("invalid_args\\n", stderr)
    exit(2)
}
let pdfURL = URL(fileURLWithPath: CommandLine.arguments[1])
let outDir = URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true)
guard let doc = PDFDocument(url: pdfURL) else {
    fputs("pdf_open_failed\\n", stderr)
    exit(2)
}
if doc.isLocked {
    fputs("pdf_encrypted\\n", stderr)
    exit(3)
}
let count = min(doc.pageCount, maxPages)
let scale: CGFloat = 200.0 / 72.0
for index in 0..<count {
    guard let page = doc.page(at: index) else { continue }
    let box = page.bounds(for: .mediaBox)
    let width = max(1, Int((box.width * scale).rounded()))
    let height = max(1, Int((box.height * scale).rounded()))
    guard let colorSpace = CGColorSpace(name: CGColorSpace.sRGB),
          let ctx = CGContext(
              data: nil,
              width: width,
              height: height,
              bitsPerComponent: 8,
              bytesPerRow: 0,
              space: colorSpace,
              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
          ) else {
        fputs("bitmap_failed\\n", stderr)
        exit(2)
    }
    ctx.setFillColor(red: 1, green: 1, blue: 1, alpha: 1)
    ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
    ctx.scaleBy(x: scale, y: scale)
    ctx.translateBy(x: -box.origin.x, y: -box.origin.y)
    page.draw(with: .mediaBox, to: ctx)
    guard let image = ctx.makeImage() else {
        fputs("render_failed\\n", stderr)
        exit(2)
    }
    let outURL = outDir.appendingPathComponent(String(format: "page-%03d.png", index + 1))
    guard let dest = CGImageDestinationCreateWithURL(
        outURL as CFURL, UTType.png.identifier as CFString, 1, nil
    ) else {
        fputs("encode_failed\\n", stderr)
        exit(2)
    }
    CGImageDestinationAddImage(dest, image, nil)
    if !CGImageDestinationFinalize(dest) {
        fputs("finalize_failed\\n", stderr)
        exit(2)
    }
}
"""


class LocalOcrBackend(Protocol):
    name: str

    def recognize_image(self, raw: bytes, *, media_type: str) -> str: ...


def _write_private_temp(directory: Path, name: str, data: bytes) -> Path:
    path = directory / name
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)
    return path


def _png_dimensions(raw: bytes) -> tuple[int, int] | None:
    if len(raw) < 24 or raw[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", raw[16:24])
    return (width, height) if width > 0 and height > 0 else None


def _jpeg_dimensions(raw: bytes) -> tuple[int, int] | None:
    index = 2
    size = len(raw)
    while index + 3 < size:
        if raw[index] != 0xFF:
            return None
        while index < size and raw[index] == 0xFF:
            index += 1
        if index >= size:
            return None
        marker = raw[index]
        index += 1
        if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
            continue
        if index + 2 > size:
            return None
        length = struct.unpack(">H", raw[index : index + 2])[0]
        if length < 2 or index + length > size:
            return None
        if marker in _JPEG_SOF_MARKERS and length >= 7:
            height, width = struct.unpack(">HH", raw[index + 3 : index + 7])
            return (width, height) if width > 0 and height > 0 else None
        index += length
    return None


def _webp_dimensions(raw: bytes) -> tuple[int, int] | None:
    if len(raw) < 20:
        return None
    chunk = raw[12:16]
    if chunk == b"VP8X" and len(raw) >= 30:
        width = 1 + int.from_bytes(raw[24:27], "little")
        height = 1 + int.from_bytes(raw[27:30], "little")
        return width, height
    if chunk == b"VP8 " and len(raw) >= 30 and raw[23:26] == b"\x9d\x01\x2a":
        width = struct.unpack("<H", raw[26:28])[0] & 0x3FFF
        height = struct.unpack("<H", raw[28:30])[0] & 0x3FFF
        return (width, height) if width > 0 and height > 0 else None
    if chunk == b"VP8L" and len(raw) >= 25 and raw[20] == 0x2F:
        bits = struct.unpack("<I", raw[21:25])[0]
        width = (bits & 0x3FFF) + 1
        height = ((bits >> 14) & 0x3FFF) + 1
        return width, height
    return None


def _tiff_dimensions(raw: bytes) -> tuple[int, int] | None:
    if len(raw) < 8:
        return None
    endian = "<" if raw[:4] == b"II*\x00" else ">"
    ifd_offset = struct.unpack(endian + "I", raw[4:8])[0]
    if ifd_offset + 2 > len(raw):
        return None
    count = struct.unpack(endian + "H", raw[ifd_offset : ifd_offset + 2])[0]
    width = height = None
    pos = ifd_offset + 2
    for _ in range(min(count, 128)):
        if pos + 12 > len(raw):
            break
        tag, field_type, field_count = struct.unpack(endian + "HHI", raw[pos : pos + 8])
        if field_count == 1 and tag in {256, 257}:
            if field_type == 3:
                value = struct.unpack(endian + "H", raw[pos + 8 : pos + 10])[0]
            elif field_type == 4:
                value = struct.unpack(endian + "I", raw[pos + 8 : pos + 12])[0]
            else:
                value = None
            if value is not None:
                if tag == 256:
                    width = value
                else:
                    height = value
        pos += 12
    return (width, height) if width and height else None


def _sniff_raster_mime(raw: bytes) -> str | None:
    if raw.startswith(_PNG_SIGNATURE):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw[:4] in {b"II*\x00", b"MM\x00*"}:
        return "image/tiff"
    return None


def _normalized_mime(media_type: str | None) -> str | None:
    if not isinstance(media_type, str) or not media_type.strip():
        return None
    return media_type.split(";", 1)[0].strip().lower()


def validate_raster_image(
    raw: bytes, *, media_type: str | None = None, name: str | None = None
) -> tuple[str, tuple[int, int] | None]:
    """Validate raster image size, magic bytes, declared MIME, and pixel count."""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise MediaTextError("media_source_invalid")
    if len(raw) > MAX_MEDIA_BYTES:
        raise MediaTextError("media_too_large")
    data = bytes(raw)
    sniffed = _sniff_raster_mime(data)
    declared = _normalized_mime(media_type)
    if sniffed is None:
        if declared and declared in OCR_IMAGE_MIMES:
            raise MediaTextError("media_source_invalid")
        if isinstance(name, str) and name.lower().endswith(OCR_IMAGE_SUFFIXES):
            raise MediaTextError("media_source_invalid")
        raise MediaTextError("media_type_unsupported")
    if declared and declared not in {"application/octet-stream", sniffed}:
        # Allow image/jpg alias only for image/jpeg.
        if not (declared == "image/jpg" and sniffed == "image/jpeg"):
            raise MediaTextError("media_source_invalid")
    if sniffed == "image/png":
        dims = _png_dimensions(data)
    elif sniffed == "image/jpeg":
        dims = _jpeg_dimensions(data)
    elif sniffed == "image/webp":
        dims = _webp_dimensions(data)
    else:
        dims = _tiff_dimensions(data)
    if dims is None:
        raise MediaTextError("media_source_invalid")
    width, height = dims
    if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
        raise MediaTextError("media_image_too_large")
    return sniffed, dims


def is_design_spec(name: str | None, media_type: str | None) -> bool:
    mime = _normalized_mime(media_type)
    lower = name.lower() if isinstance(name, str) else ""
    if mime in DESIGN_MIMES:
        return True
    if lower.endswith(PROPRIETARY_DESIGN_SUFFIXES) or lower.endswith(DESIGN_SUFFIXES):
        return True
    return False


def _clean_fragment(value: str) -> str:
    stripped = value.replace("\x0c", "\n").strip()
    if not stripped or _INLINE_DATA_URI.search(stripped):
        return ""
    return stripped


def _extract_svg(raw: bytes) -> list[str]:
    if _SVG_DTD.search(raw):
        raise MediaTextError("media_source_invalid")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise MediaTextError("media_text_decode_failed") from None
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise MediaTextError("media_source_invalid") from None
    lines: list[str] = []
    stack = [(root, 0)]
    nodes = 0
    while stack:
        element, depth = stack.pop()
        nodes += 1
        if nodes > MAX_DESIGN_NODES or depth > MAX_DESIGN_DEPTH:
            raise MediaTextError("media_source_invalid")
        tag = element.tag.rsplit("}", 1)[-1].lower()
        if tag in {"script", "style"}:
            continue
        aria = element.attrib.get("aria-label")
        if isinstance(aria, str):
            cleaned = _clean_fragment(aria)
            if cleaned:
                lines.append(cleaned)
        if tag in _SVG_TEXT_TAGS:
            joined = " ".join(part.strip() for part in element.itertext() if part.strip())
            cleaned = _clean_fragment(joined)
            if cleaned:
                lines.append(cleaned)
            continue
        children = list(element)
        for child in reversed(children):
            stack.append((child, depth + 1))
    return lines


def _extract_json_design_lines(data: object) -> list[str]:
    lines: list[str] = []
    nodes = 0

    def walk(value: object, path: tuple[str, ...], depth: int) -> None:
        nonlocal nodes
        nodes += 1
        if nodes > MAX_DESIGN_NODES or depth > MAX_DESIGN_DEPTH:
            raise MediaTextError("media_source_invalid")
        if isinstance(value, dict):
            if "$value" in value:
                token_value = value["$value"]
                desc = value.get("$description")
                if isinstance(token_value, (str, int, float, bool)):
                    val_text = _clean_fragment(str(token_value))
                    if val_text:
                        label = ".".join(path) or "token"
                        suffix = (
                            f" — {_clean_fragment(desc)}"
                            if isinstance(desc, str) and _clean_fragment(desc)
                            else ""
                        )
                        lines.append(f"{label}: {val_text}{suffix}")
                return
            node_type = value.get("type")
            if isinstance(node_type, str) and node_type.lower() in _DESIGN_NAME_TYPES:
                node_name = value.get("name")
                if isinstance(node_name, str):
                    cleaned = _clean_fragment(node_name)
                    if cleaned:
                        lines.append(cleaned)
            for key in _DESIGN_TEXT_KEYS:
                entry = value.get(key)
                if isinstance(entry, str):
                    cleaned = _clean_fragment(entry)
                    if cleaned:
                        lines.append(cleaned)
            for key, child in value.items():
                if key in _DESIGN_TEXT_KEYS or key in {"data", "image", "imageData", "files"}:
                    continue
                if isinstance(child, (dict, list)):
                    walk(child, (*path, str(key)) if len(path) < 8 else path, depth + 1)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, (dict, list)):
                    walk(item, path, depth + 1)

    walk(data, (), 0)
    return lines


def _extract_design_json(raw: bytes) -> list[str]:
    if len(raw) > MAX_DESIGN_JSON_BYTES:
        raise MediaTextError("media_too_large")
    try:
        data = parse_json(raw)
    except PrivacyError:
        raise MediaTextError("media_source_invalid") from None
    return _extract_json_design_lines(data)


def _safe_zip_entry(info: zipfile.ZipInfo) -> bool:
    name = info.filename
    if "\\" in name or name.startswith("/") or name.startswith(".."):
        return False
    parts = [part for part in name.split("/") if part]
    if any(part == ".." for part in parts):
        return False
    mode = info.external_attr >> 16
    if mode and (mode & 0o170000) == 0o120000:
        return False
    return True


def _extract_sketch_zip(raw: bytes) -> tuple[list[str], int]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise MediaTextError("media_source_invalid") from None
    lines: list[str] = []
    pages = 0
    total_read = 0
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise MediaTextError("media_too_large")
        for info in infos:
            if info.flag_bits & 0x1:
                raise MediaTextError("media_source_invalid")
            if not _safe_zip_entry(info):
                raise MediaTextError("media_source_invalid")
            if info.is_dir():
                continue
            if info.file_size < 0 or total_read + info.file_size > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise MediaTextError("media_too_large")
            name = info.filename
            if name != "meta.json" and not (name.startswith("pages/") and name.endswith(".json")):
                continue
            with archive.open(info, "r") as stream:
                payload = stream.read(MAX_ZIP_UNCOMPRESSED_BYTES - total_read + 1)
            total_read += len(payload)
            if total_read > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise MediaTextError("media_too_large")
            if name.startswith("pages/"):
                pages += 1
            try:
                data = parse_json(payload)
            except PrivacyError:
                raise MediaTextError("media_source_invalid") from None
            if name == "meta.json" and isinstance(data, dict):
                pages_meta = data.get("pagesAndArtboards")
                if isinstance(pages_meta, dict):
                    for item in pages_meta.values():
                        if isinstance(item, dict) and isinstance(item.get("name"), str):
                            cleaned = _clean_fragment(item["name"])
                            if cleaned:
                                lines.append(cleaned)
            else:
                lines.extend(_extract_sketch_layer_lines(data))
    return lines, max(1, pages)


def _extract_sketch_layer_lines(data: object) -> list[str]:
    lines: list[str] = []
    nodes = 0

    def walk(value: object, depth: int) -> None:
        nonlocal nodes
        nodes += 1
        if nodes > MAX_DESIGN_NODES or depth > MAX_DESIGN_DEPTH:
            raise MediaTextError("media_source_invalid")
        if isinstance(value, dict):
            cls = str(value.get("_class") or "").lower()
            if cls in {"page", "artboard", "symbolmaster", "text"}:
                name = value.get("name")
                if isinstance(name, str):
                    cleaned = _clean_fragment(name)
                    if cleaned:
                        lines.append(cleaned)
            attr = value.get("attributedString")
            if isinstance(attr, dict) and isinstance(attr.get("string"), str):
                cleaned = _clean_fragment(attr["string"])
                if cleaned:
                    lines.append(cleaned)
            for key in ("layers", "pages"):
                children = value.get(key)
                if isinstance(children, list):
                    for child in children:
                        walk(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                walk(child, depth + 1)

    walk(data, 0)
    return lines


def extract_design_spec(
    raw: bytes,
    *,
    name: str | None = None,
    media_type: str | None = None,
    privacy_filter: AttachmentPrivacyFilter | None = None,
) -> tuple[str, str, int, str]:
    """Return (scrubbed_text, canonical_mime, page_count, extractor_label)."""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise MediaTextError("media_source_invalid")
    if len(raw) > MAX_MEDIA_BYTES:
        raise MediaTextError("media_too_large")
    data = bytes(raw)
    lower = name.lower() if isinstance(name, str) else ""
    if lower.endswith(PROPRIETARY_DESIGN_SUFFIXES):
        raise MediaTextError("media_type_unsupported")
    mime = _normalized_mime(media_type)
    pages = 1
    if mime == "image/svg+xml" or lower.endswith(".svg"):
        lines = _extract_svg(data)
        canonical_mime = "image/svg+xml"
        extractor = "design/svg"
    elif mime == "application/vnd.sketch+zip" or lower.endswith(".sketch"):
        lines, pages = _extract_sketch_zip(data)
        canonical_mime = "application/vnd.sketch+zip"
        extractor = "design/sketch"
    elif lower.endswith((".excalidraw", ".fig.json", ".design.json", ".tokens.json")):
        lines = _extract_design_json(data)
        canonical_mime = "application/json"
        extractor = "design/json"
    else:
        raise MediaTextError("media_type_unsupported")
    deduped = list(dict.fromkeys(line for line in lines if line))
    if not deduped:
        raise MediaTextError("media_design_no_text")
    joined = "\n".join(deduped)
    if len(joined) > MAX_EXTRACTED_CHARS:
        raise MediaTextError("media_text_too_large")
    scrubber = privacy_filter or AttachmentPrivacyFilter()
    try:
        scrubbed = scrubber.scrub_text(joined).text.strip()
    except PrivacyError:
        raise MediaTextError("media_source_invalid") from None
    if not scrubbed:
        raise MediaTextError("media_design_no_text")
    if len(scrubbed) > MAX_EXTRACTED_CHARS:
        raise MediaTextError("media_text_too_large")
    return scrubbed, canonical_mime, pages, extractor


class MacOSVisionOcrBackend:
    """Offline macOS Vision framework OCR invoked via /usr/bin/swift."""

    name = "macos-vision"

    def __init__(self, *, timeout_seconds: float = MAX_OCR_TIMEOUT_SECONDS) -> None:
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def is_available() -> bool:
        return sys.platform == "darwin" and Path("/usr/bin/swift").exists()

    def recognize_image(self, raw: bytes, *, media_type: str) -> str:
        if not self.is_available():
            raise MediaTextError("media_ocr_unavailable")
        suffix = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/webp": ".webp",
            "image/tiff": ".tiff",
        }.get(media_type, ".img")
        with tempfile.TemporaryDirectory(prefix="cmh-ocr-") as temp_dir:
            root = Path(temp_dir)
            root.chmod(0o700)
            image_path = _write_private_temp(root, "input" + suffix, raw)
            try:
                result = subprocess.run(
                    ["/usr/bin/swift", "-", str(image_path)],
                    input=_MACOS_VISION_SWIFT,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_seconds,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                raise MediaTextError("media_ocr_failed") from None
        if result.returncode != 0:
            raise MediaTextError("media_ocr_failed")
        return result.stdout


class TesseractCliOcrBackend:
    """Offline Tesseract CLI OCR backend when installed locally."""

    name = "tesseract"

    def __init__(
        self,
        *,
        executable: str | None = None,
        timeout_seconds: float = MAX_OCR_TIMEOUT_SECONDS,
    ) -> None:
        self.executable = executable or shutil.which("tesseract")
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        return bool(self.executable)

    def recognize_image(self, raw: bytes, *, media_type: str) -> str:
        if not self.executable:
            raise MediaTextError("media_ocr_unavailable")
        suffix = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/webp": ".webp",
            "image/tiff": ".tiff",
        }.get(media_type, ".img")
        with tempfile.TemporaryDirectory(prefix="cmh-ocr-") as temp_dir:
            root = Path(temp_dir)
            root.chmod(0o700)
            image_path = _write_private_temp(root, "input" + suffix, raw)
            try:
                result = subprocess.run(
                    [self.executable, str(image_path), "stdout", "--psm", "6"],
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_seconds,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                raise MediaTextError("media_ocr_failed") from None
        if result.returncode != 0:
            raise MediaTextError("media_ocr_failed")
        return result.stdout


def detect_local_ocr_backend() -> LocalOcrBackend | None:
    if MacOSVisionOcrBackend.is_available():
        return MacOSVisionOcrBackend()
    tesseract = TesseractCliOcrBackend()
    if tesseract.is_available():
        return tesseract
    return None


def rasterize_pdf_pages(
    raw: bytes,
    *,
    max_pages: int = MAX_OCR_PAGES,
    timeout_seconds: float = MAX_OCR_TIMEOUT_SECONDS,
) -> list[bytes]:
    """Rasterize up to `max_pages` of a non-encrypted PDF into PNG bytes offline."""
    import pypdf

    try:
        reader = pypdf.PdfReader(io.BytesIO(raw), strict=False)
        if reader.is_encrypted:
            raise MediaTextError("media_pdf_encrypted")
        page_count = len(reader.pages)
    except MediaTextError:
        raise
    except Exception:
        raise MediaTextError("media_extract_failed") from None
    if page_count == 0:
        raise MediaTextError("media_pdf_no_text")
    if page_count > max_pages:
        raise MediaTextError("media_pdf_too_many_pages")

    if sys.platform == "darwin" and Path("/usr/bin/swift").exists():
        with tempfile.TemporaryDirectory(prefix="cmh-pdfocr-") as temp_dir:
            root = Path(temp_dir)
            root.chmod(0o700)
            pdf_path = _write_private_temp(root, "input.pdf", raw)
            out_dir = root / "pages"
            out_dir.mkdir(mode=0o700)
            try:
                result = subprocess.run(
                    ["/usr/bin/swift", "-", str(pdf_path), str(out_dir), str(max_pages)],
                    input=_MACOS_PDFKIT_SWIFT,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                raise MediaTextError("media_ocr_failed") from None
            if result.returncode == 3:
                raise MediaTextError("media_pdf_encrypted")
            if result.returncode != 0:
                raise MediaTextError("media_ocr_failed")
            png_paths = sorted(out_dir.glob("page-*.png"))
            if not png_paths:
                raise MediaTextError("media_ocr_failed")
            return [path.read_bytes() for path in png_paths]

    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise MediaTextError("media_pdf_ocr_unavailable")
    with tempfile.TemporaryDirectory(prefix="cmh-pdfocr-") as temp_dir:
        root = Path(temp_dir)
        root.chmod(0o700)
        pdf_path = _write_private_temp(root, "input.pdf", raw)
        prefix = root / "page"
        try:
            result = subprocess.run(
                [pdftoppm, "-png", "-r", "150", str(pdf_path), str(prefix)],
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise MediaTextError("media_ocr_failed") from None
        if result.returncode != 0:
            raise MediaTextError("media_ocr_failed")
        png_paths = sorted(root.glob("page-*.png"))
        if not png_paths:
            raise MediaTextError("media_ocr_failed")
        return [path.read_bytes() for path in png_paths]


def extract_ocr_image(
    raw: bytes,
    *,
    name: str | None = None,
    media_type: str | None = None,
    backend: LocalOcrBackend | None = None,
    privacy_filter: AttachmentPrivacyFilter | None = None,
) -> tuple[str, str, int, str]:
    """Validate a raster image, run local OCR, and scrub credentials + PII."""
    del name
    canonical_mime, _ = validate_raster_image(raw, media_type=media_type)
    engine = backend if backend is not None else detect_local_ocr_backend()
    if engine is None:
        raise MediaTextError("media_ocr_unavailable")
    try:
        raw_text = engine.recognize_image(bytes(raw), media_type=canonical_mime)
    except MediaTextError:
        raise
    except Exception:
        raise MediaTextError("media_ocr_failed") from None
    normalized = raw_text.replace("\x0c", "\n").strip()
    if not normalized:
        raise MediaTextError("media_ocr_no_text")
    if len(normalized) > MAX_EXTRACTED_CHARS:
        raise MediaTextError("media_text_too_large")
    scrubber = privacy_filter or AttachmentPrivacyFilter()
    try:
        scrubbed = scrubber.scrub_text(normalized).text.strip()
    except PrivacyError:
        raise MediaTextError("media_source_invalid") from None
    if not scrubbed:
        raise MediaTextError("media_ocr_no_text")
    if len(scrubbed) > MAX_EXTRACTED_CHARS:
        raise MediaTextError("media_text_too_large")
    return scrubbed, canonical_mime, 1, f"ocr/{engine.name}"


def extract_scanned_pdf_ocr(
    raw: bytes,
    *,
    name: str | None = None,
    backend: LocalOcrBackend | None = None,
    rasterizer: Callable[[bytes], list[bytes]] | None = None,
    privacy_filter: AttachmentPrivacyFilter | None = None,
) -> tuple[str, int, str]:
    """Rasterize a scanned PDF offline, run local OCR per page, and scrub PII."""
    del name
    engine = backend if backend is not None else detect_local_ocr_backend()
    if engine is None:
        raise MediaTextError("media_ocr_unavailable")
    render = rasterizer if rasterizer is not None else rasterize_pdf_pages
    page_images = render(bytes(raw))
    if not page_images:
        raise MediaTextError("media_ocr_no_text")
    if len(page_images) > MAX_OCR_PAGES:
        raise MediaTextError("media_pdf_too_many_pages")
    chunks: list[str] = []
    for image in page_images:
        validate_raster_image(image, media_type="image/png")
        try:
            page_text = engine.recognize_image(image, media_type="image/png")
        except MediaTextError:
            raise
        except Exception:
            raise MediaTextError("media_ocr_failed") from None
        cleaned = page_text.replace("\x0c", "\n").strip()
        if cleaned:
            chunks.append(cleaned)
    combined = "\n\n".join(chunks).strip()
    if not combined:
        raise MediaTextError("media_ocr_no_text")
    if len(combined) > MAX_EXTRACTED_CHARS:
        raise MediaTextError("media_text_too_large")
    scrubber = privacy_filter or AttachmentPrivacyFilter()
    try:
        scrubbed = scrubber.scrub_text(combined).text.strip()
    except PrivacyError:
        raise MediaTextError("media_source_invalid") from None
    if not scrubbed:
        raise MediaTextError("media_ocr_no_text")
    if len(scrubbed) > MAX_EXTRACTED_CHARS:
        raise MediaTextError("media_text_too_large")
    return scrubbed, len(page_images), f"ocr/{engine.name}"
