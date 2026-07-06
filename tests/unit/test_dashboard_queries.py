"""Tests for the dashboard Athena SQL builders (pure — no connection)."""

from __future__ import annotations

import queries
from settings import GLUE_DATABASE


def test_each_query_targets_its_gold_table():
    assert f"{GLUE_DATABASE}.gold_daily_calls_by_source" in queries.daily_calls_sql()
    assert f"{GLUE_DATABASE}.gold_cpb_by_channel" in queries.cpb_sql()
    assert f"{GLUE_DATABASE}.gold_bookings_trend" in queries.trend_sql()
    assert f"{GLUE_DATABASE}.gold_channel_attribution" in queries.attribution_sql()
    assert f"{GLUE_DATABASE}.gold_volume_by_timeslot" in queries.timeslot_sql()
    assert f"{GLUE_DATABASE}.gold_meeting_load_per_employee" in queries.meeting_load_sql()


def test_queries_select_expected_columns():
    assert "cumulative_bookings" in queries.trend_sql()
    assert "avg_meetings_per_week" in queries.meeting_load_sql()
    assert "rank" in queries.attribution_sql()
    assert "dow_index" in queries.timeslot_sql()


def test_queries_are_ordered_for_display():
    assert "ORDER BY" in queries.daily_calls_sql()
    assert "ORDER BY rank" in queries.attribution_sql()
