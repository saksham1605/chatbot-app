"""Tests for PII redaction regexes."""

from __future__ import annotations

from ingestion_service_compat import redact_pii


def test_redacts_email() -> None:
    text = "Contact me at user@example.com please"
    assert "[REDACTED_EMAIL]" in redact_pii(text)
    assert "user@example.com" not in redact_pii(text)


def test_redacts_phone() -> None:
    text = "Call me at (555) 123-4567"
    assert "[REDACTED_PHONE]" in redact_pii(text)


def test_redacts_ssn() -> None:
    text = "SSN 123-45-6789 on file"
    assert "[REDACTED_SSN]" in redact_pii(text)


def test_redacts_credit_card_like_sequence() -> None:
    text = "Card 4111 1111 1111 1111"
    assert "[REDACTED_CC]" in redact_pii(text)


def test_none_input() -> None:
    assert redact_pii(None) is None
