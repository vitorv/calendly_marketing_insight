"""Tests for the pure (Spark-free) transform logic."""

from __future__ import annotations

import hashlib

import pytest

from transform_common.logic import campaign_of, channel_for, cpb, hash_email


def test_channel_for_known_and_unknown():
    assert channel_for(
        "https://api.calendly.com/event_types/d639ecd3-8718-4068-955a-436b10d72c78"
    ) == "facebook_paid_ads"
    assert channel_for("https://api.calendly.com/event_types/unknown") is None
    assert channel_for(None) is None


def test_hash_email_prepends_salt_and_is_stable():
    # Guards the salt-prepend order against accidental change.
    assert hash_email("a", "salt") == hashlib.sha256(b"salta").hexdigest()
    assert len(hash_email("lead@example.com", "s")) == 64
    # Deterministic
    assert hash_email("x@y.com", "pepper") == hash_email("x@y.com", "pepper")
    # Salt changes the digest
    assert hash_email("x@y.com", "a") != hash_email("x@y.com", "b")


def test_hash_email_empty_is_none():
    assert hash_email(None, "salt") is None
    assert hash_email("", "salt") is None


def test_cpb_basic_and_zero_guard():
    assert cpb(100.0, 4) == 25.0
    assert cpb(100.0, 0) is None  # divide-by-zero guarded
    assert cpb(100.0, None) is None
    assert cpb(None, 4) is None


def test_campaign_of_fallback_chain():
    assert campaign_of("summer_sale", "facebook_paid_ads") == "summer_sale"
    assert campaign_of(None, "facebook_paid_ads") == "facebook_paid_ads"  # UTM absent -> channel
    assert campaign_of(None, None) == "(unattributed)"
