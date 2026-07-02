"""Tests for the Bronze invitee-parsing helper."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from common.invitees import InviteeParseError, parse_bronze_row


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_parse_extracts_bronze_columns():
    raw = (FIXTURES / "invitee_created_facebook.json").read_text(encoding="utf-8")
    row = parse_bronze_row(raw)

    assert row["webhook_event"] == "invitee.created"
    assert row["webhook_created_at"] == "2026-06-28T14:22:10.000000Z"
    assert row["event_type_uri"].endswith("d639ecd3-8718-4068-955a-436b10d72c78")
    assert row["invitee_uri"].endswith("9f8e7d6c-aaaa-bbbb-cccc-1234567890ab")
    # Raw payload preserved verbatim for replay.
    assert row["raw_payload"] == raw


def test_missing_invitee_uri_raises():
    raw = json.dumps({"event": "invitee.created", "payload": {"scheduled_event": {}}})
    with pytest.raises(InviteeParseError, match="invitee URI"):
        parse_bronze_row(raw)


def test_invalid_json_raises():
    with pytest.raises(InviteeParseError, match="invalid JSON"):
        parse_bronze_row("{not valid")


def test_handles_missing_scheduled_event():
    raw = json.dumps(
        {
            "event": "invitee.created",
            "created_at": "2026-06-28T00:00:00Z",
            "payload": {"uri": "https://api.calendly.com/.../invitees/abc"},
        }
    )
    row = parse_bronze_row(raw)
    assert row["event_type_uri"] is None
    assert row["invitee_uri"].endswith("abc")
