"""Regex-based PII redaction before persisting previews."""

from __future__ import annotations

import re
from typing import Pattern

EMAIL_PATTERN: Pattern[str] = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)
PHONE_PATTERN: Pattern[str] = re.compile(
    r"(?<!\d)(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}(?!\d)"
)
CREDIT_CARD_PATTERN: Pattern[str] = re.compile(
    r"\b(?:\d[ -]*?){13,19}\b"
)
SSN_PATTERN: Pattern[str] = re.compile(
    r"\b\d{3}-\d{2}-\d{4}\b"
)

REDACTIONS = [
    (EMAIL_PATTERN, "[REDACTED_EMAIL]"),
    (PHONE_PATTERN, "[REDACTED_PHONE]"),
    (SSN_PATTERN, "[REDACTED_SSN]"),
    (CREDIT_CARD_PATTERN, "[REDACTED_CC]"),
]


def redact_pii(text: str | None) -> str | None:
    if text is None:
        return None
    result = text
    for pattern, replacement in REDACTIONS:
        result = pattern.sub(replacement, result)
    return result
