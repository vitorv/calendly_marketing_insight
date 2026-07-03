"""Spark tests for the Bronze -> Silver transforms.

Feeds small in-memory Bronze DataFrames through the builder functions and
asserts the derived columns. Skips if PySpark/JVM is unavailable (see the
``spark`` fixture in conftest).
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

pytest.importorskip("pyspark")

from pyspark.sql import types as T  # noqa: E402

import bronze_to_silver as b2s  # noqa: E402

FB = "https://api.calendly.com/event_types/d639ecd3-8718-4068-955a-436b10d72c78"

_BRONZE_SCHEMA = T.StructType(
    [
        T.StructField("raw_payload", T.StringType()),
        T.StructField("event_type_uri", T.StringType()),
        T.StructField("invitee_uri", T.StringType()),
        T.StructField("received_at", T.TimestampType()),
    ]
)


def _payload(uuid, *, event_type=FB, created_at, start, end, email="lead@example.com",
             status="active", hosts=None, utm_campaign=None):
    if hosts is None:
        hosts = [{"user": "https://api.calendly.com/users/H1", "user_email": "h1@dea.com", "user_name": "Host One"}]
    return json.dumps(
        {
            "event": "invitee.created",
            "created_at": created_at,
            "payload": {
                "uri": f"https://api.calendly.com/scheduled_events/EVT/invitees/{uuid}",
                "email": email,
                "name": "Should Not Appear",
                "status": status,
                "timezone": "Asia/Calcutta",
                "created_at": created_at,
                "tracking": {"utm_campaign": utm_campaign, "utm_source": None},
                "scheduled_event": {
                    "uri": "https://api.calendly.com/scheduled_events/EVT",
                    "event_type": event_type,
                    "name": "Info Session",
                    "start_time": start,
                    "end_time": end,
                    "event_memberships": hosts,
                },
            },
        }
    )


def _bronze(spark, rows):
    return spark.createDataFrame(rows, schema=_BRONZE_SCHEMA)


def test_silver_bookings_derivations(spark):
    raw = _payload(
        "inv-1",
        created_at="2026-06-28T02:30:00.000000Z",  # 02:30 UTC -> 2026-06-27 22:30 ET
        start="2026-06-29T17:45:00Z",  # 13:45 ET, Monday
        end="2026-06-29T18:15:00Z",  # +30 min
    )
    df = _bronze(spark, [(raw, FB, ".../invitees/inv-1", dt.datetime(2026, 6, 28, 3, 0))])

    out = b2s.build_silver_bookings(df, salt="pepper")
    row = out.first()

    assert row["channel"] == "facebook_paid_ads"
    assert row["booking_created_date"] == dt.date(2026, 6, 27)  # ET shifted across midnight
    assert row["meeting_date"] == dt.date(2026, 6, 29)
    assert row["meeting_hour"] == 13
    assert row["meeting_dow"] == "Monday"
    assert row["duration_min"] == 30
    assert row["host_uri"] == "https://api.calendly.com/users/H1"
    assert len(row["invitee_email_hash"]) == 64


def test_silver_bookings_drops_pii(spark):
    raw = _payload("inv-1", created_at="2026-06-28T12:00:00Z",
                   start="2026-06-28T12:00:00Z", end="2026-06-28T12:30:00Z")
    df = _bronze(spark, [(raw, FB, ".../invitees/inv-1", dt.datetime(2026, 6, 28, 12, 1))])
    cols = set(b2s.build_silver_bookings(df, salt="s").columns)
    assert "invitee_email_hash" in cols
    assert "email" not in cols and "name" not in cols


def test_silver_bookings_dedupes_latest_received(spark):
    older = _payload("inv-1", created_at="2026-06-28T12:00:00Z",
                     start="2026-06-28T12:00:00Z", end="2026-06-28T12:30:00Z", status="OLD")
    newer = _payload("inv-1", created_at="2026-06-28T12:00:00Z",
                     start="2026-06-28T12:00:00Z", end="2026-06-28T12:30:00Z", status="NEW")
    df = _bronze(spark, [
        (older, FB, ".../invitees/inv-1", dt.datetime(2026, 6, 28, 12, 0)),
        (newer, FB, ".../invitees/inv-1", dt.datetime(2026, 6, 28, 15, 0)),  # later
    ])
    out = b2s.build_silver_bookings(df, salt="s")
    assert out.count() == 1
    assert out.first()["status"] == "NEW"


def test_silver_meeting_hosts_explodes(spark):
    hosts = [
        {"user": "https://api.calendly.com/users/H1", "user_email": "h1@dea.com", "user_name": "Host One"},
        {"user": "https://api.calendly.com/users/H2", "user_email": "h2@dea.com", "user_name": "Host Two"},
    ]
    raw = _payload("inv-1", created_at="2026-06-28T12:00:00Z",
                   start="2026-06-29T12:00:00Z", end="2026-06-29T12:30:00Z", hosts=hosts)
    df = _bronze(spark, [(raw, FB, ".../invitees/inv-1", dt.datetime(2026, 6, 28, 12, 1))])

    out = b2s.build_silver_meeting_hosts(df)
    assert out.count() == 2
    assert {r["host_uri"] for r in out.collect()} == {
        "https://api.calendly.com/users/H1",
        "https://api.calendly.com/users/H2",
    }


def test_silver_spend_dedupes_newest_source_file(spark):
    schema = T.StructType([
        T.StructField("spend_date_raw", T.StringType()),
        T.StructField("channel", T.StringType()),
        T.StructField("spend", T.DoubleType()),
        T.StructField("source_file", T.StringType()),
    ])
    df = spark.createDataFrame([
        ("2026-06-28", "facebook_paid_ads", 100.0, "spend_data_2026-06-28.json"),  # newer
        ("2026-06-28", "facebook_paid_ads", 999.0, "spend_data_2026-06-27.json"),  # older
    ], schema=schema)

    out = b2s.build_silver_spend(df)
    assert out.count() == 1
    row = out.first()
    assert float(row["spend_usd"]) == 100.0  # newest source_file wins
    assert row["source_file"] == "spend_data_2026-06-28.json"
