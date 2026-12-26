"""FR-07/15, ADR-0092: PII filtering, design-spec parsing, local OCR, and opt-in vision."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import os
import socket
import struct
import subprocess
import sys
import zipfile
import zlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from cloud_memory_hub import connector
from cloud_memory_hub.capture_store import CaptureError
from cloud_memory_hub.media_ocr import (
    MacOSVisionOcrBackend,
    extract_design_spec,
    extract_ocr_image,
    extract_scanned_pdf_ocr,
    rasterize_pdf_pages,
    validate_raster_image,
)
from cloud_memory_hub.media_privacy import AttachmentPrivacyFilter, scrub_filename
from cloud_memory_hub.media_text import MediaTextError
from cloud_memory_hub.media_vision import (
    VisionError,
    VisionGrantStore,
    VisionProviderConfig,
    extract_with_vision,
)
from cloud_memory_hub.privacy import CredentialFilter
from cloud_memory_hub.source_capture import collect_source
from pypdf import PdfReader
from test_source_capture import append, claude_config, native, payloads


def _make_png(
    width: int = 2, height: int = 2, rgb: tuple[int, int, int] = (255, 255, 255)
) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_rows = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw_rows))
        + chunk(b"IEND", b"")
    )


def _make_jpeg_bytes(width: int = 16, height: int = 12) -> bytes:
    sof0 = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8\xff\xe0\x00\x04ok" + sof0 + b"\xff\xd9"


def _make_webp_vp8x(width: int = 20, height: int = 10) -> bytes:
    vp8x_body = b"\x00" * 4 + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    return (
        b"RIFF"
        + struct.pack("<I", 12 + len(vp8x_body))
        + b"WEBP"
        + b"VP8X"
        + struct.pack("<I", len(vp8x_body))
        + vp8x_body
    )


def _make_tiff_le(width: int = 8, height: int = 6) -> bytes:
    header = b"II*\x00" + struct.pack("<I", 8)
    entries = struct.pack("<HHII", 256, 3, 1, width) + struct.pack("<HHII", 257, 3, 1, height)
    return header + struct.pack("<H", 2) + entries + struct.pack("<I", 0)


def _image_only_pdf(png_raw: bytes, width: int = 612, height: int = 200) -> bytes:
    """Create a PDF with zero text operators containing only an embedded RGB image."""

    def png_pixels(data: bytes) -> tuple[int, int, bytes]:
        pos = 8
        idat = bytearray()
        w = h = color_type = 0
        while pos < len(data):
            length = struct.unpack(">I", data[pos : pos + 4])[0]
            kind = data[pos + 4 : pos + 8]
            body = data[pos + 8 : pos + 8 + length]
            if kind == b"IHDR":
                w, h, _bit_depth, color_type = struct.unpack(">IIBB", body[:10])
            elif kind == b"IDAT":
                idat.extend(body)
            pos += 12 + length
        bpp = 3 if color_type == 2 else (4 if color_type == 6 else 1)
        raw_scan = zlib.decompress(bytes(idat))
        stride = w * bpp
        rgb = bytearray()
        prev = bytearray(stride)
        for row in range(h):
            offset = row * (stride + 1)
            filt = raw_scan[offset]
            cur = bytearray(raw_scan[offset + 1 : offset + 1 + stride])
            if filt == 1:
                for i in range(bpp, stride):
                    cur[i] = (cur[i] + cur[i - bpp]) & 0xFF
            elif filt == 2:
                for i in range(stride):
                    cur[i] = (cur[i] + prev[i]) & 0xFF
            elif filt == 3:
                for i in range(stride):
                    left = cur[i - bpp] if i >= bpp else 0
                    cur[i] = (cur[i] + ((left + prev[i]) // 2)) & 0xFF
            elif filt == 4:
                for i in range(stride):
                    a = cur[i - bpp] if i >= bpp else 0
                    b = prev[i]
                    c = prev[i - bpp] if i >= bpp else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    cur[i] = (cur[i] + pred) & 0xFF
            prev = cur
            if bpp == 3:
                rgb.extend(cur)
            elif bpp == 4:
                for i in range(0, stride, 4):
                    rgb.extend(cur[i : i + 3])
            else:
                for val in cur:
                    rgb.extend((val, val, val))
        return w, h, bytes(rgb)

    img_w, img_h, rgb = png_pixels(png_raw)
    compressed = zlib.compress(rgb)
    content = f"q {width} 0 0 {height} 0 0 cm /Im0 Do Q".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
            f"/Contents 4 0 R /Resources << /XObject << /Im0 5 0 R >> >> >>"
        ).encode(),
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        (
            f"<< /Type /XObject /Subtype /Image /Width {img_w} /Height {img_h} "
            f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode "
            f"/Length {len(compressed)} >>\nstream\n"
        ).encode()
        + compressed
        + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets[1:]:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


def _valid_cn_id() -> str:
    base17 = "11010519491231002"
    weights = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
    check = "10X98765432"[sum(int(d) * w for d, w in zip(base17, weights, strict=True)) % 11]
    return base17 + check


def _valid_luhn_card() -> str:
    return "4111" + " 1111" + " 1111" + " 1111"


class _FakeOcrBackend:
    def __init__(self, output: str = ""):
        self.name = "fake-ocr"
        self.output = output
        self.calls = 0

    def recognize_image(self, raw: bytes, *, media_type: str) -> str:
        self.calls += 1
        assert raw and media_type.startswith("image/")
        return self.output


def test_attachment_privacy_filter_scrubs_credentials_and_pii_without_false_positives():
    known_val = "CustomInternalSecretToken42"
    scrubber = AttachmentPrivacyFilter(CredentialFilter((known_val,)))
    pem = (
        "-----BEGIN "
        + "PRIVATE KEY-----\n"
        + "MIIBVAIBADANBgkqhkiG9w0BAQEFAASCAT4wggE6AgEAAkEA\n"
        + "-----END "
        + "PRIVATE KEY-----"
    )
    api_val = "sk-" + "Example" + "0123456789abcdefgh"
    jwt_val = ".".join(["eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiIxMjMifQ", "signaturepart"])
    cn_id = _valid_cn_id()
    bad_cn_id = cn_id[:-1] + ("0" if cn_id[-1] != "0" else "1")
    valid_card = _valid_luhn_card()
    invalid_card = "4111 1111 1111 1112"
    sample = "\n".join(
        [
            pem,
            "api_" + "key=" + api_val,
            "Authorization: Bearer " + jwt_val,
            "known=" + known_val,
            "email: alice.tester@example.com",
            "cn_phone: +86 139 1234 5678",
            "intl_phone: +1 (415) 555-0199",
            f"cn_id: {cn_id}",
            f"bad_cn_id: {bad_cn_id}",
            f"card: {valid_card}",
            f"bad_card: {invalid_card}",
            "ssn: 123-45-6789",
            "keep: v0.1.30 127.0.0.1 sha256:abcdef0123456789 20261226120000",
        ]
    )
    result = scrubber.scrub_text(sample)
    assert result.redacted is True
    assert set(result.categories) >= {"credential", "email", "phone", "id_card", "bank_card", "ssn"}
    for forbidden in (
        "MIIBVAIBADAN",
        api_val,
        jwt_val,
        known_val,
        "alice.tester@example.com",
        "139 1234 5678",
        "555-0199",
        cn_id,
        valid_card,
        "123-45-6789",
    ):
        assert forbidden not in result.text
    # Non-PII / failed checksum values preserved
    assert bad_cn_id in result.text
    assert invalid_card in result.text
    assert "v0.1.30 127.0.0.1 sha256:abcdef0123456789 20261226120000" in result.text
    assert "<redacted-pii:email>" in scrub_filename("notes-alice@example.com.txt", scrubber)


def test_design_spec_parsers_and_rejections(tmp_path):
    svg = (
        b'<svg xmlns="http://www.w3.org/2000/svg">'
        b"<title>Checkout Flow</title>"
        b"<desc>Contact bob@example.com</desc>"
        b'<path d="M0 0 L100 100"/>'
        b'<text aria-label="Confirm Button">Submit Order</text>'
        b"<script>alert(1)</script>"
        b"</svg>"
    )
    text, mime, pages, extractor = extract_design_spec(
        svg, name="flow.svg", media_type="image/svg+xml"
    )
    assert (mime, pages, extractor) == ("image/svg+xml", 1, "design/svg")
    assert "Checkout Flow" in text and "Submit Order" in text and "Confirm Button" in text
    assert "bob@example.com" not in text and "<redacted-pii:email>" in text
    assert "M0 0" not in text and "alert(1)" not in text

    with pytest.raises(MediaTextError, match="^media_source_invalid$"):
        extract_design_spec(
            b'<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg/>', name="x.svg"
        )

    excalidraw = json.dumps(
        {
            "type": "excalidraw",
            "elements": [
                {"type": "text", "text": "Service Diagram"},
                {"type": "frame", "name": "API"},
            ],
        }
    ).encode()
    d_text, _, _, d_ext = extract_design_spec(excalidraw, name="arch.excalidraw")
    assert d_ext == "design/json" and "Service Diagram" in d_text and "API" in d_text

    tokens = json.dumps(
        {"color": {"primary": {"$value": "#6366f1", "$description": "Brand accent"}}}
    ).encode()
    t_text, _, _, _ = extract_design_spec(tokens, name="brand.tokens.json")
    assert "color.primary: #6366f1" in t_text and "Brand accent" in t_text

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("meta.json", json.dumps({"pagesAndArtboards": {"p1": {"name": "Home"}}}))
        zf.writestr(
            "pages/page1.json",
            json.dumps(
                {
                    "_class": "page",
                    "name": "Landing",
                    "layers": [
                        {
                            "_class": "text",
                            "name": "Hero Title",
                            "attributedString": {"string": "Welcome CMH"},
                        }
                    ],
                }
            ),
        )
    s_text, s_mime, s_pages, s_ext = extract_design_spec(buf.getvalue(), name="ui.sketch")
    assert (s_mime, s_pages, s_ext) == ("application/vnd.sketch+zip", 1, "design/sketch")
    assert "Landing" in s_text and "Welcome CMH" in s_text

    traversal = io.BytesIO()
    with zipfile.ZipFile(traversal, "w") as zf:
        zf.writestr("../evil.json", "{}")
    with pytest.raises(MediaTextError, match="^media_source_invalid$"):
        extract_design_spec(traversal.getvalue(), name="evil.sketch")

    for suffix in (".fig", ".psd", ".ai", ".xd"):
        with pytest.raises(MediaTextError, match="^media_type_unsupported$"):
            extract_design_spec(b"binary", name="mock" + suffix)

    # Default off isolates design spec; enabling collects without changing binding digest
    outbox, cfg, path = claude_config(tmp_path)
    cfg_on = cfg.model_copy(update={"media_design_extraction": True})
    assert cfg.binding_digest() == cfg_on.binding_digest()
    append(
        path,
        native(
            cfg,
            [
                {
                    "type": "document",
                    "name": "flow.svg",
                    "source": {
                        "type": "base64",
                        "media_type": "image/svg+xml",
                        "data": base64.b64encode(svg).decode(),
                    },
                }
            ],
        ),
    )
    assert asyncio.run(collect_source(outbox, cfg))["skipped"] == {"source_media_not_supported": 1}
    assert asyncio.run(collect_source(outbox, cfg_on))["queued"] == 1
    assert "Checkout Flow" in json.dumps(payloads(outbox))


def test_raster_validation_and_injectable_ocr_contracts(tmp_path, monkeypatch):
    assert validate_raster_image(_make_png(4, 3), media_type="image/png")[0] == "image/png"
    assert (
        validate_raster_image(_make_jpeg_bytes(16, 12), media_type="image/jpeg")[0] == "image/jpeg"
    )
    assert (
        validate_raster_image(_make_webp_vp8x(20, 10), media_type="image/webp")[0] == "image/webp"
    )
    assert validate_raster_image(_make_tiff_le(8, 6), media_type="image/tiff")[0] == "image/tiff"

    with pytest.raises(MediaTextError, match="^media_image_too_large$"):
        validate_raster_image(_make_png(10000, 5000), media_type="image/png")
    with pytest.raises(MediaTextError, match="^media_source_invalid$"):
        validate_raster_image(b"not an image", media_type="image/png")

    backend = _FakeOcrBackend("Invoice contact ocr@example.com")
    text, mime, pages, ext = extract_ocr_image(
        _make_png(8, 8), media_type="image/png", backend=backend
    )
    assert (mime, pages, ext) == ("image/png", 1, "ocr/fake-ocr")
    assert "ocr@example.com" not in text and "<redacted-pii:email>" in text

    empty_backend = _FakeOcrBackend("   \f  ")
    with pytest.raises(MediaTextError, match="^media_ocr_no_text$"):
        extract_ocr_image(_make_png(8, 8), media_type="image/png", backend=empty_backend)

    monkeypatch.setattr("cloud_memory_hub.media_ocr.detect_local_ocr_backend", lambda: None)
    with pytest.raises(MediaTextError, match="^media_ocr_unavailable$"):
        extract_ocr_image(_make_png(8, 8), media_type="image/png")

    # Scanned PDF OCR with injected rasterizer
    pdf_bytes = _image_only_pdf(_make_png(4, 4))
    assert not (PdfReader(io.BytesIO(pdf_bytes)).pages[0].extract_text() or "").strip()
    ocr_text, ocr_pages, _ = extract_scanned_pdf_ocr(
        pdf_bytes,
        backend=_FakeOcrBackend("Scanned page text"),
        rasterizer=lambda _raw: [_make_png(4, 4), _make_png(4, 4)],
    )
    assert ocr_pages == 2 and "Scanned page text" in ocr_text

    # Default off isolates image; media_ocr_extraction=True enables without changing binding digest
    outbox, cfg, path = claude_config(tmp_path)
    cfg_ocr = cfg.model_copy(update={"media_ocr_extraction": True})
    assert cfg.binding_digest() == cfg_ocr.binding_digest()
    png_b64 = base64.b64encode(_make_png(4, 4)).decode()
    append(
        path,
        native(
            cfg,
            [
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/png", "data": png_b64},
                }
            ],
        ),
    )
    assert asyncio.run(collect_source(outbox, cfg))["skipped"] == {"source_media_not_supported": 1}
    assert asyncio.run(collect_source(outbox, cfg_ocr, ocr_backend=backend))["queued"] == 1
    assert "Invoice contact" in json.dumps(payloads(outbox))
    assert png_b64 not in json.dumps(payloads(outbox))

    # Missing OCR backend fails closed without skipping past cursor
    (tmp_path / "fail").mkdir()
    outbox2, cfg2, path2 = claude_config(tmp_path / "fail")
    cfg2_ocr = cfg2.model_copy(update={"media_ocr_extraction": True})
    append(
        path2,
        native(
            cfg2,
            [
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/png", "data": png_b64},
                }
            ],
        ),
    )
    with pytest.raises(CaptureError, match="^media_ocr_unavailable$"):
        asyncio.run(collect_source(outbox2, cfg2_ocr))


@pytest.mark.skipif(
    sys.platform != "darwin" or not Path("/usr/bin/swift").exists(),
    reason="macOS Vision OCR requires Darwin and /usr/bin/swift",
)
def test_real_macos_offline_vision_ocr_on_png_and_scanned_pdf(tmp_path, monkeypatch):
    def no_network(*_args, **_kwargs):
        raise AssertionError("external_network_not_allowed")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    if not (
        Path("/opt/homebrew/bin/pdftoppm").exists() or Path("/usr/local/bin/pdftoppm").exists()
    ):
        pytest.skip("pdftoppm not available to generate synthetic raster fixture")

    # Build a crisp high-contrast PNG from a temporary text PDF (fixture generation only).
    src_pdf = tmp_path / "fixture.pdf"
    stream = (
        b"BT /F1 28 Tf 40 120 Td (CMH OCR VERIFY 2026) Tj "
        b"0 -40 Td (mail: ocr.check@example.org) Tj ET"
    )
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 200] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets[1:]:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    src_pdf.write_bytes(bytes(out))

    pdftoppm = (
        "/opt/homebrew/bin/pdftoppm"
        if Path("/opt/homebrew/bin/pdftoppm").exists()
        else "/usr/local/bin/pdftoppm"
    )
    subprocess.run(
        [pdftoppm, "-png", "-r", "150", str(src_pdf), str(tmp_path / "page")], check=True
    )
    png_raw = (tmp_path / "page-1.png").read_bytes()

    backend = MacOSVisionOcrBackend()
    img_text, _, _, ext = extract_ocr_image(png_raw, media_type="image/png", backend=backend)
    assert ext == "ocr/macos-vision"
    assert "CMH OCR VERIFY 2026" in img_text
    assert "ocr.check@example.org" not in img_text and "<redacted-pii:email>" in img_text

    # Convert PNG into a genuine image-only PDF (zero PDF text operators) and test PDFKit rasterizer
    scanned_pdf = _image_only_pdf(png_raw)
    assert not (PdfReader(io.BytesIO(scanned_pdf)).pages[0].extract_text() or "").strip()
    rendered_pages = rasterize_pdf_pages(scanned_pdf)
    assert len(rendered_pages) == 1
    pdf_ocr_text, pdf_pages, pdf_ext = extract_scanned_pdf_ocr(scanned_pdf, backend=backend)
    assert pdf_pages == 1 and pdf_ext == "ocr/macos-vision"
    assert "CMH OCR VERIFY 2026" in pdf_ocr_text
    assert "ocr.check@example.org" not in pdf_ocr_text and "<redacted-pii:email>" in pdf_ocr_text


def test_per_file_opt_in_vision_consent_protocols_revocation_and_failures(
    tmp_path, monkeypatch, capsys
):
    png = _make_png(6, 6)
    scope = str(uuid4())
    source = str(uuid4())
    ledger_path = tmp_path / "state" / "vision-grants.sqlite3"
    store = VisionGrantStore(ledger_path, initialize=True)
    openai_key = "-".join(["sk", "synth", "1234567890"])
    anthropic_key = "-".join(["sk", "ant", "synth", "1234567890"])
    openai_cfg = VisionProviderConfig(
        provider="openai",
        endpoint_url="https://vision.example.test/v1/chat/completions",
        model="gpt-vision-synth",
        api_key=openai_key,
    )
    anthropic_cfg = VisionProviderConfig(
        provider="anthropic",
        endpoint_url="https://anthropic.example.test/v1/messages",
        model="claude-vision-synth",
        api_key=anthropic_key,
    )

    calls = 0

    def openai_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": (
                                "Diagram shows alice@example.com and token="
                                + "".join(["abc", "123", "def"])
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 25},
            },
        )

    def anthropic_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "Architecture box: Gateway -> Hub"}],
                "usage": {"input_tokens": 80, "output_tokens": 15},
            },
        )

    # 1. No consent -> fail closed, 0 network calls
    with pytest.raises(VisionError, match="^media_vision_consent_required$"):
        extract_with_vision(
            png,
            media_type="image/png",
            scope_id=scope,
            source_id=source,
            grant_store=store,
            provider=openai_cfg,
            transport=httpx.MockTransport(openai_handler),
        )
    assert calls == 0

    # 2. Non-HTTPS remote endpoint rejected
    with pytest.raises(ValueError):
        VisionProviderConfig(
            provider="openai",
            endpoint_url="http://remote.example.test/v1/chat/completions",
            model="m",
            api_key="k",
        )

    # 3. Single-use grant succeeds (OpenAI), scrubs PII/credential, then refuses reuse
    g_openai = store.grant_file(
        png,
        scope_id=scope,
        source_id=source,
        provider_origin=openai_cfg.provider_origin,
        model=openai_cfg.model,
        single_use=True,
    )
    assert png not in ledger_path.read_bytes()
    res = extract_with_vision(
        png,
        name="arch.png",
        media_type="image/png",
        scope_id=scope,
        source_id=source,
        grant_store=store,
        provider=openai_cfg,
        transport=httpx.MockTransport(openai_handler),
    )
    assert calls == 1
    assert res.input_tokens == 100 and res.output_tokens == 25
    assert "vision/openai:gpt-vision-synth" in res.text
    assert "alice@example.com" not in res.text and "".join(["abc", "123", "def"]) not in res.text
    assert "<redacted-pii:email>" in res.text

    with pytest.raises(VisionError, match="^media_vision_grant_consumed$"):
        extract_with_vision(
            png,
            media_type="image/png",
            scope_id=scope,
            source_id=source,
            grant_store=store,
            provider=openai_cfg,
            transport=httpx.MockTransport(openai_handler),
        )
    assert calls == 1

    # 4. Anthropic success + mismatch + expiry + revoke by id and sha256
    store.grant_file(
        png,
        scope_id=scope,
        source_id=source,
        provider_origin=anthropic_cfg.provider_origin,
        model=anthropic_cfg.model,
        single_use=False,
    )
    res_ant = extract_with_vision(
        png,
        media_type="image/png",
        scope_id=scope,
        source_id=source,
        grant_store=store,
        provider=anthropic_cfg,
        transport=httpx.MockTransport(anthropic_handler),
    )
    assert calls == 2 and "Gateway -> Hub" in res_ant.text and res_ant.output_tokens == 15

    # Tampered bytes (1 byte changed) -> 0 calls
    with pytest.raises(VisionError, match="^media_vision_consent_required$"):
        extract_with_vision(
            _make_png(6, 6, (10, 20, 30)),
            media_type="image/png",
            scope_id=scope,
            source_id=source,
            grant_store=store,
            provider=anthropic_cfg,
            transport=httpx.MockTransport(anthropic_handler),
        )
    # Wrong scope -> mismatch, 0 calls
    with pytest.raises(VisionError, match="^media_vision_grant_mismatch$"):
        extract_with_vision(
            png,
            media_type="image/png",
            scope_id=str(uuid4()),
            source_id=source,
            grant_store=store,
            provider=anthropic_cfg,
            transport=httpx.MockTransport(anthropic_handler),
        )
    assert calls == 2

    # Revoke by sha256 -> 0 calls
    assert store.revoke(file_sha256=hashlib.sha256(png).hexdigest()) == 1
    with pytest.raises(VisionError, match="^media_vision_revoked$"):
        extract_with_vision(
            png,
            media_type="image/png",
            scope_id=scope,
            source_id=source,
            grant_store=store,
            provider=anthropic_cfg,
            transport=httpx.MockTransport(anthropic_handler),
        )
    assert calls == 2

    # Expired grant -> 0 calls (distinct image so prior consumed grant doesn't supersede it)
    expired_png = _make_png(7, 7, (240, 240, 240))
    past = datetime.now(UTC) - timedelta(hours=2)
    store.grant_file(
        expired_png,
        scope_id=scope,
        source_id=source,
        provider_origin=openai_cfg.provider_origin,
        model=openai_cfg.model,
        single_use=False,
        ttl_seconds=60,
        now=past,
    )
    with pytest.raises(VisionError, match="^media_vision_expired$"):
        extract_with_vision(
            expired_png,
            media_type="image/png",
            scope_id=scope,
            source_id=source,
            grant_store=store,
            provider=openai_cfg,
            transport=httpx.MockTransport(openai_handler),
        )
    assert calls == 2

    # 5. Failure paths: HTTP 500, timeout, invalid JSON, empty text, oversized response
    store.grant_file(
        png,
        scope_id=scope,
        source_id=source,
        provider_origin=openai_cfg.provider_origin,
        model=openai_cfg.model,
        single_use=False,
    )

    def fail_500(_r):
        return httpx.Response(500, text="boom")

    def fail_timeout(_r):
        raise httpx.ReadTimeout("timeout")

    def fail_json(_r):
        return httpx.Response(200, content=b"{not-json")

    def fail_empty(_r):
        return httpx.Response(200, json={"choices": [{"message": {"content": "   "}}]})

    def fail_huge(_r):
        return httpx.Response(200, content=b"x" * (200 * 1024))

    for handler, expected in (
        (fail_500, "media_vision_request_failed"),
        (fail_timeout, "media_vision_timeout"),
        (fail_json, "media_vision_response_invalid"),
        (fail_empty, "media_vision_empty"),
        (fail_huge, "media_vision_response_invalid"),
    ):
        with pytest.raises(VisionError, match=f"^{expected}$"):
            extract_with_vision(
                png,
                media_type="image/png",
                scope_id=scope,
                source_id=source,
                grant_store=store,
                provider=openai_cfg,
                transport=httpx.MockTransport(handler),
            )

    # Corrupted image rejected before network
    with pytest.raises(MediaTextError, match="^media_source_invalid$"):
        extract_with_vision(
            b"corrupt",
            media_type="image/png",
            scope_id=scope,
            source_id=source,
            grant_store=store,
            provider=openai_cfg,
            transport=httpx.MockTransport(openai_handler),
        )

    # 6. CLI commands: vision-grant, vision-list, vision-revoke
    img_path = tmp_path / "sample.png"
    img_path.write_bytes(png)
    os.chmod(img_path, 0o600)
    cli_state = tmp_path / "cli-state"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cloud-memory-connector",
            "vision-grant",
            "--state-dir",
            str(cli_state),
            "--file",
            str(img_path),
            "--scope-id",
            scope,
            "--source-id",
            source,
            "--provider-origin",
            "https://vision.example.test",
            "--model",
            "gpt-vision-synth",
        ],
    )
    assert connector.main() == 0
    granted = json.loads(capsys.readouterr().out)
    assert granted["grant_id"] and granted["status"] == "active"

    monkeypatch.setattr(
        sys,
        "argv",
        ["cloud-memory-connector", "vision-list", "--state-dir", str(cli_state)],
    )
    assert connector.main() == 0
    listed = json.loads(capsys.readouterr().out)["grants"]
    assert len(listed) == 1 and str(img_path) not in json.dumps(listed)

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cloud-memory-connector",
            "vision-revoke",
            "--state-dir",
            str(cli_state),
            "--grant-id",
            granted["grant_id"],
        ],
    )
    assert connector.main() == 0
    assert json.loads(capsys.readouterr().out) == {"revoked": 1}

    # 7. Unsafe permissions and symlink rejected
    os.chmod(ledger_path, 0o644)
    with pytest.raises(VisionError, match="^media_vision_store_unsafe$"):
        VisionGrantStore(ledger_path)
    os.chmod(ledger_path, 0o600)
    link_path = tmp_path / "state" / "link.sqlite3"
    link_path.symlink_to(ledger_path)
    with pytest.raises(VisionError, match="^media_vision_store_unsafe$"):
        VisionGrantStore(link_path)
    assert g_openai.grant_id
