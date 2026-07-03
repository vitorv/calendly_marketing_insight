"""Pure (Spark-free) business logic for the transforms.

These functions define the *intended* semantics of the derivations and are unit
tested directly. The Glue jobs implement the same semantics with equivalent
Spark column expressions (e.g. ``sha2(concat(salt,email),256)`` mirrors
``hash_email``); keeping a pure reference here documents the contract and guards
the scalar math (CPB divide-by-zero, campaign fallback) without a Spark session.
"""

from __future__ import annotations

import hashlib

from .config import EVENT_TYPE_TO_CHANNEL, UNATTRIBUTED


def channel_for(event_type_uri: str | None) -> str | None:
    """Map a Calendly event_type URI to its campaign channel (None if unknown)."""
    if not event_type_uri:
        return None
    return EVENT_TYPE_TO_CHANNEL.get(event_type_uri)


def hash_email(email: str | None, salt: str) -> str | None:
    """Salted SHA-256 of an email (hex). None for empty input.

    Mirrors the Spark expression ``sha2(concat(lit(salt), email), 256)`` — salt
    is prepended, UTF-8, hex digest. The raw email never leaves Bronze.
    """
    if not email:
        return None
    return hashlib.sha256(f"{salt}{email}".encode("utf-8")).hexdigest()


def cpb(total_spend: float | None, total_bookings: int | None) -> float | None:
    """Cost Per Booking = spend / bookings, guarding divide-by-zero.

    Returns None when there are no bookings (metric is undefined), matching the
    ``spend / NULLIF(bookings, 0)`` guard in the Gold SQL.
    """
    if not total_bookings:  # None or 0
        return None
    if total_spend is None:
        return None
    return total_spend / total_bookings


def campaign_of(utm_campaign: str | None, channel: str | None) -> str:
    """Attribution campaign label: UTM campaign, else channel, else unattributed.

    Metric 1.4 degrades gracefully to channel-level while UTM is all-null.
    """
    return utm_campaign or channel or UNATTRIBUTED
