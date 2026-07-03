"""Spark tests for the Silver -> Gold metric builders."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

pytest.importorskip("pyspark")

from pyspark.sql import types as T  # noqa: E402

import silver_to_gold as s2g  # noqa: E402

FB = "facebook_paid_ads"
YT = "youtube_paid_ads"

_BOOKINGS_SCHEMA = T.StructType([
    T.StructField("booking_created_date", T.DateType()),
    T.StructField("channel", T.StringType()),
    T.StructField("utm_campaign", T.StringType()),
    T.StructField("meeting_hour", T.IntegerType()),
    T.StructField("meeting_dow", T.StringType()),
])

_SPEND_SCHEMA = T.StructType([
    T.StructField("spend_date", T.DateType()),
    T.StructField("channel", T.StringType()),
    T.StructField("spend_usd", T.DecimalType(10, 2)),
])

_HOSTS_SCHEMA = T.StructType([
    T.StructField("host_uri", T.StringType()),
    T.StructField("host_name", T.StringType()),
    T.StructField("meeting_date", T.DateType()),
])

D27 = dt.date(2026, 6, 27)
D28 = dt.date(2026, 6, 28)


@pytest.fixture
def bookings(spark):
    return spark.createDataFrame([
        (D27, FB, None, 13, "Monday"),
        (D27, FB, None, 13, "Monday"),
        (D28, FB, None, 9, "Tuesday"),
        (D27, YT, None, 10, "Monday"),
    ], schema=_BOOKINGS_SCHEMA)


@pytest.fixture
def spend(spark):
    return spark.createDataFrame([
        (D27, FB, Decimal("100.00")),
        (D28, FB, Decimal("50.00")),
        (D27, YT, Decimal("20.00")),
    ], schema=_SPEND_SCHEMA)


def _by(rows, **keys):
    """Find the single row matching all key==value pairs."""
    matches = [r for r in rows if all(r[k] == v for k, v in keys.items())]
    assert len(matches) == 1, f"expected 1 row for {keys}, got {len(matches)}"
    return matches[0]


def test_daily_calls_by_source(bookings):
    rows = s2g.build_daily_calls_by_source(bookings).collect()
    assert _by(rows, booking_date=D27, source=FB)["bookings"] == 2
    assert _by(rows, booking_date=D28, source=FB)["bookings"] == 1
    assert _by(rows, booking_date=D27, source=YT)["bookings"] == 1


def test_cpb_by_channel(bookings, spend):
    rows = s2g.build_cpb_by_channel(bookings, spend).collect()
    fb = _by(rows, channel=FB)
    assert fb["total_bookings"] == 3
    assert float(fb["total_spend"]) == 150.0
    assert float(fb["cpb"]) == 50.0  # 150 / 3
    yt = _by(rows, channel=YT)
    assert float(yt["cpb"]) == 20.0  # 20 / 1


def test_cpb_zero_bookings_is_null(spark, bookings):
    # A channel with spend but no bookings -> cpb null (divide-by-zero guarded).
    spend = spark.createDataFrame([
        (D27, "tiktok_paid_ads", Decimal("77.00")),
    ], schema=_SPEND_SCHEMA)
    rows = s2g.build_cpb_by_channel(bookings, spend).collect()
    tk = _by(rows, channel="tiktok_paid_ads")
    assert tk["total_bookings"] == 0
    assert tk["cpb"] is None


def test_bookings_trend_cumulative(bookings):
    rows = s2g.build_bookings_trend(bookings).collect()
    assert _by(rows, booking_date=D27, source=FB)["cumulative_bookings"] == 2
    assert _by(rows, booking_date=D28, source=FB)["cumulative_bookings"] == 3  # running total


def test_channel_attribution_ranks_by_bookings(bookings, spend):
    rows = s2g.build_channel_attribution(bookings, spend).collect()
    fb = _by(rows, source=FB, campaign=FB)  # UTM null -> campaign falls back to channel
    assert fb["bookings"] == 3
    assert float(fb["spend"]) == 150.0
    assert float(fb["cpb"]) == 50.0
    assert fb["rank"] == 1  # most bookings
    assert _by(rows, source=YT, campaign=YT)["rank"] == 2


def test_volume_by_timeslot(bookings):
    rows = s2g.build_volume_by_timeslot(bookings).collect()
    mon = _by(rows, meeting_dow="Monday", meeting_hour=13, source=FB)
    assert mon["bookings"] == 2
    assert mon["dow_index"] == 1
    assert _by(rows, meeting_dow="Tuesday", meeting_hour=9, source=FB)["dow_index"] == 2


def test_meeting_load_per_employee(spark):
    hosts = spark.createDataFrame([
        ("u/H1", "Host One", dt.date(2026, 6, 22)),  # week of 06-22
        ("u/H1", "Host One", dt.date(2026, 6, 23)),  # same week
        ("u/H1", "Host One", dt.date(2026, 6, 29)),  # next week
        ("u/H2", "Host Two", dt.date(2026, 6, 22)),
    ], schema=_HOSTS_SCHEMA)

    rows = s2g.build_meeting_load_per_employee(hosts).collect()
    h1 = _by(rows, host_uri="u/H1")
    assert h1["total_meetings"] == 3
    assert h1["weeks"] == 2
    assert float(h1["avg_meetings_per_week"]) == 1.5
    h2 = _by(rows, host_uri="u/H2")
    assert float(h2["avg_meetings_per_week"]) == 1.0
