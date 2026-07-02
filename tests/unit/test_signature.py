"""Tests for Calendly webhook signature verification."""

from __future__ import annotations

import hashlib
import hmac

import pytest

from signature import SignatureError, verify


SIGNING_KEY = "test-signing-key"


def _sign(body: str, timestamp: int, key: str = SIGNING_KEY) -> str:
    digest = hmac.new(
        key.encode(), f"{timestamp}.{body}".encode(), hashlib.sha256
    ).hexdigest()
    return f"t={timestamp},v1={digest}"


def test_valid_signature_passes():
    body = '{"event":"invitee.created"}'
    header = _sign(body, 1000)
    # now within tolerance of the signed timestamp
    verify(body, header, SIGNING_KEY, tolerance_seconds=300, now=1200)


def test_tampered_body_fails():
    header = _sign('{"event":"invitee.created"}', 1000)
    with pytest.raises(SignatureError, match="digest mismatch"):
        verify('{"event":"tampered"}', header, SIGNING_KEY, tolerance_seconds=0)


def test_wrong_key_fails():
    body = "payload"
    header = _sign(body, 1000, key="attacker-key")
    with pytest.raises(SignatureError, match="digest mismatch"):
        verify(body, header, SIGNING_KEY, tolerance_seconds=0)


def test_missing_header_fails():
    with pytest.raises(SignatureError, match="missing"):
        verify("body", None, SIGNING_KEY)


def test_malformed_header_fails():
    with pytest.raises(SignatureError, match="missing 't' or 'v1'"):
        verify("body", "garbage", SIGNING_KEY)


def test_header_component_order_independent():
    body = "payload"
    digest = hmac.new(
        SIGNING_KEY.encode(), f"1000.{body}".encode(), hashlib.sha256
    ).hexdigest()
    verify(body, f"v1={digest},t=1000", SIGNING_KEY, tolerance_seconds=0)


def test_stale_timestamp_rejected():
    body = "payload"
    header = _sign(body, 1000)
    with pytest.raises(SignatureError, match="tolerance"):
        verify(body, header, SIGNING_KEY, tolerance_seconds=300, now=5000)


def test_tolerance_zero_skips_freshness_check():
    body = "payload"
    header = _sign(body, 1000)
    verify(body, header, SIGNING_KEY, tolerance_seconds=0, now=10_000_000)


def test_no_signing_key_configured():
    with pytest.raises(SignatureError, match="no signing key"):
        verify("body", "t=1,v1=abc", "")
