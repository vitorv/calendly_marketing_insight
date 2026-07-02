"""Verification of the Calendly ``Calendly-Webhook-Signature`` header (FR1 / security).

Calendly signs every webhook delivery with an HMAC-SHA256 over
``"{timestamp}.{raw_body}"`` using the signing key returned when the webhook
subscription is created. The header looks like::

    Calendly-Webhook-Signature: t=1633183873,v1=<hex-digest>

We recompute the digest and compare it in constant time. Deliveries that fail
verification are rejected (HTTP 401) and never reach the landing zone — this is
what stops a third party from forging booking events.

Docs: https://developer.calendly.com/api-docs (Webhook Signatures).
"""

from __future__ import annotations

import hashlib
import hmac
import time


class SignatureError(Exception):
    """Raised when a webhook signature is missing, malformed, or invalid."""


def _parse_header(header_value: str) -> tuple[str, str]:
    """Split ``t=...,v1=...`` into (timestamp, v1_digest).

    Order-independent; ignores unknown scheme versions other than v1.
    """
    parts: dict[str, str] = {}
    for chunk in header_value.split(","):
        key, _, value = chunk.strip().partition("=")
        if key and value:
            parts[key.strip()] = value.strip()

    timestamp = parts.get("t")
    v1 = parts.get("v1")
    if not timestamp or not v1:
        raise SignatureError("signature header missing 't' or 'v1' component")
    return timestamp, v1


def verify(
    raw_body: str,
    header_value: str | None,
    signing_key: str,
    tolerance_seconds: int = 300,
    now: float | None = None,
) -> None:
    """Verify a Calendly webhook signature.

    Args:
        raw_body: The exact request body bytes as a string (no re-serialization).
        header_value: The ``Calendly-Webhook-Signature`` header value.
        signing_key: The webhook signing key (from Secrets Manager).
        tolerance_seconds: Reject if the signed timestamp is older than this.
            Pass 0 to skip the freshness check.
        now: Injectable current epoch seconds (for testing).

    Raises:
        SignatureError: if the header is absent/malformed, the digest does not
            match, or the timestamp is outside the tolerance window.
    """
    if not header_value:
        raise SignatureError("missing Calendly-Webhook-Signature header")
    if not signing_key:
        raise SignatureError("no signing key configured")

    timestamp, expected_v1 = _parse_header(header_value)

    signed_payload = f"{timestamp}.{raw_body}".encode("utf-8")
    computed_v1 = hmac.new(
        signing_key.encode("utf-8"), signed_payload, hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(computed_v1, expected_v1):
        raise SignatureError("signature digest mismatch")

    if tolerance_seconds > 0:
        try:
            ts = int(timestamp)
        except ValueError as exc:
            raise SignatureError("non-numeric signature timestamp") from exc
        current = now if now is not None else time.time()
        if abs(current - ts) > tolerance_seconds:
            raise SignatureError("signature timestamp outside tolerance window")
