"""Deterministic credential and PII scrubbing for extracted attachment content.

Applies before any derived attachment, OCR, design-spec, or vision output
leaves the source device (ADR-0092, FR-07, FR-15).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from cloud_memory_hub.privacy import CredentialFilter, PrivacyError

PII_POLICY_VERSION = "cmh-attachment-privacy-v1"

_PEM_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)
_EMAIL = re.compile(
    r"(?i)(?<![\w.+-])[a-z0-9._%+-]+[ \t]?@[ \t]?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,24}(?![\w-])"
)
_CN_ID_CARD = re.compile(r"(?<![A-Za-z0-9])([1-9]\d{16}[\dXx])(?![A-Za-z0-9])")
_SSN = re.compile(r"(?<!\d)(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?!\d)")
_BANK_CARD = re.compile(
    r"(?<![A-Za-z0-9:])(?:\d{4}[- ]?){3}\d{1,4}(?:[- ]?\d{1,3})?(?![A-Za-z0-9])"
)
_CN_MOBILE = re.compile(r"(?<![A-Za-z0-9])(?:\+?86[- ]?)?(1[3-9]\d[- ]?\d{4}[- ]?\d{4})(?!\d)")
_INTL_PHONE = re.compile(
    r"(?<![\w+])\+[1-9]\d{0,2}[-.\s]\(?\d{1,4}\)?[-.\s]\d{3,4}[-.\s]\d{3,4}(?![\w])"
)
_CN_ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
_CN_ID_CHECK = "10X98765432"


@dataclass(frozen=True)
class AttachmentPrivacyResult:
    text: str
    redacted: bool
    categories: tuple[str, ...]
    policy_version: str = PII_POLICY_VERSION


def _valid_cn_id_card(candidate: str) -> bool:
    if len(candidate) != 18 or not candidate[:17].isdigit():
        return False
    year = int(candidate[6:10])
    month = int(candidate[10:12])
    day = int(candidate[12:14])
    if not (1900 <= year <= 2099 and 1 <= month <= 12 and 1 <= day <= 31):
        return False
    total = sum(
        int(digit) * weight for digit, weight in zip(candidate[:17], _CN_ID_WEIGHTS, strict=True)
    )
    expected = _CN_ID_CHECK[total % 11]
    return candidate[17].upper() == expected


def _valid_luhn(candidate: str) -> bool:
    digits = [int(ch) for ch in candidate if ch.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    if len(set(digits)) == 1:
        return False
    # Exclude compact YYYYMMDDHHMMSS-style timestamps that happen to pass Luhn.
    raw = "".join(str(d) for d in digits)
    if len(raw) == 14 and raw[:2] in {"19", "20"}:
        month, day = int(raw[4:6]), int(raw[6:8])
        hour, minute = int(raw[8:10]), int(raw[10:12])
        if 1 <= month <= 12 and 1 <= day <= 31 and hour <= 23 and minute <= 59:
            return False
    checksum = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


def _valid_intl_phone(candidate: str) -> bool:
    digit_count = sum(ch.isdigit() for ch in candidate)
    return 7 <= digit_count <= 15


class AttachmentPrivacyFilter:
    """Applies existing credential scrubbing plus deterministic attachment PII redaction."""

    def __init__(self, credential_filter: CredentialFilter | None = None) -> None:
        self.credential_filter = credential_filter or CredentialFilter()

    def scrub_text(self, text: str) -> AttachmentPrivacyResult:
        if not isinstance(text, str):
            raise PrivacyError("invalid_content")
        categories: list[str] = []

        def mark(category: str) -> None:
            if category not in categories:
                categories.append(category)

        pem_replaced = _PEM_PRIVATE_KEY.sub("<redacted-secret>", text)
        if pem_replaced != text:
            mark("credential")
        current = pem_replaced

        protected = self.credential_filter.protect_text_fragment(current)
        if protected != current:
            mark("credential")
        current = protected

        def replace_email(_match: re.Match[str]) -> str:
            mark("email")
            return "<redacted-pii:email>"

        current = _EMAIL.sub(replace_email, current)

        def replace_cn_id(match: re.Match[str]) -> str:
            value = match.group(1)
            if not _valid_cn_id_card(value):
                return match.group(0)
            mark("id_card")
            return "<redacted-pii:id-card>"

        current = _CN_ID_CARD.sub(replace_cn_id, current)

        def replace_bank_card(match: re.Match[str]) -> str:
            value = match.group(0)
            if not _valid_luhn(value):
                return value
            mark("bank_card")
            return "<redacted-pii:bank-card>"

        current = _BANK_CARD.sub(replace_bank_card, current)

        def replace_ssn(_match: re.Match[str]) -> str:
            mark("ssn")
            return "<redacted-pii:ssn>"

        current = _SSN.sub(replace_ssn, current)

        def replace_cn_mobile(match: re.Match[str]) -> str:
            digits = re.sub(r"\D", "", match.group(1))
            if len(digits) != 11:
                return match.group(0)
            mark("phone")
            return "<redacted-pii:phone>"

        current = _CN_MOBILE.sub(replace_cn_mobile, current)

        def replace_intl_phone(match: re.Match[str]) -> str:
            value = match.group(0)
            if not _valid_intl_phone(value):
                return value
            mark("phone")
            return "<redacted-pii:phone>"

        current = _INTL_PHONE.sub(replace_intl_phone, current)

        return AttachmentPrivacyResult(
            text=current,
            redacted=current != text,
            categories=tuple(categories),
        )


def scrub_filename(name: str, privacy_filter: AttachmentPrivacyFilter | None = None) -> str:
    """Sanitize a basename so emails, phone numbers, or credentials cannot leak via headers."""
    if not isinstance(name, str) or not name.strip():
        return "attachment"
    scrubber = privacy_filter or AttachmentPrivacyFilter()
    try:
        cleaned = scrubber.scrub_text(name).text
    except PrivacyError:
        return "attachment"
    return cleaned.strip() or "attachment"
