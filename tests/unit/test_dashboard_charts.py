"""Tests for the dashboard chart builders (Altair specs; no Streamlit/Athena).

Skips if altair/pandas aren't installed (they're dashboard deps, not in the
default dev install).
"""

from __future__ import annotations

import pytest

pytest.importorskip("altair")
pytest.importorskip("pandas")

import pandas as pd  # noqa: E402

import charts  # noqa: E402
from settings import CHANNEL_COLORS, CHANNEL_LABELS  # noqa: E402


def _daily():
    return pd.DataFrame({
        "booking_date": ["2026-06-02", "2026-06-03"],
        "source": ["facebook_paid_ads", "youtube_paid_ads"],
        "bookings": [3, 1],
    })


def test_color_is_bound_to_channel_entity_in_fixed_order():
    # The color scale domain->range must be the fixed channel map, so filtering
    # never repaints survivors (dataviz non-negotiable).
    spec = charts.daily_calls_line(_daily()).to_dict()
    color = spec["encoding"]["color"]
    assert color["scale"]["domain"] == [CHANNEL_LABELS[c] for c in ["facebook_paid_ads", "youtube_paid_ads", "tiktok_paid_ads"]]
    assert color["scale"]["range"] == [CHANNEL_COLORS[c] for c in ["facebook_paid_ads", "youtube_paid_ads", "tiktok_paid_ads"]]


def test_label_channels_maps_codes_to_friendly_names():
    d = charts._label_channels(_daily(), "source")
    assert set(d["Channel"]) == {"Facebook", "YouTube"}


def test_builders_return_valid_chart_specs():
    cpb = pd.DataFrame({"channel": ["facebook_paid_ads"], "total_bookings": [10],
                        "total_spend": [1000.0], "cpb": [100.0]})
    load = pd.DataFrame({"host_uri": ["u/1"], "host_name": ["Zan"], "total_meetings": [8],
                         "weeks": [4], "avg_meetings_per_week": [2.0]})
    ts = pd.DataFrame({"meeting_dow": ["Monday"], "dow_index": [1], "meeting_hour": [12],
                       "source": ["facebook_paid_ads"], "bookings": [2]})
    # to_dict() raises if the Altair spec is malformed; layered charts expose "layer".
    assert "layer" in charts.cpb_bar(cpb).to_dict()          # bars + value labels
    assert "layer" in charts.meeting_load_bar(load).to_dict()  # bars + value labels
    assert charts.timeslot_heatmap(ts).to_dict()["encoding"]["color"]
    assert charts.bookings_by_dow_donut(ts).to_dict()["encoding"]["theta"]


def test_heatmap_uses_sequential_not_categorical():
    ts = pd.DataFrame({"meeting_dow": ["Monday"], "dow_index": [1], "meeting_hour": [12],
                       "source": ["facebook_paid_ads"], "bookings": [2]})
    color = charts.timeslot_heatmap(ts).to_dict()["encoding"]["color"]
    # single-hue sequential ramp (>=5 ordered steps), not a categorical set
    assert len(color["scale"]["range"]) >= 5
