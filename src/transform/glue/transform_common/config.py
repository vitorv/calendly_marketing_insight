"""Shared constants for the transform (Silver/Gold) Glue jobs.

This is the transform-side copy of the campaign ``event_type`` allowlist — the
third self-contained copy alongside the Lambda receiver and the ingestion Glue
jobs (see the Phase-3 convention). ``tests/unit/test_transform_config_drift.py``
asserts all copies stay identical.

Source of truth for the UUIDs: ``context_vault/reference/api_notes.md`` §2.
"""

from __future__ import annotations

# event_type URI (Calendly) -> business channel name (the 3 campaigns).
EVENT_TYPE_TO_CHANNEL: dict[str, str] = {
    "https://api.calendly.com/event_types/d639ecd3-8718-4068-955a-436b10d72c78": "facebook_paid_ads",
    "https://api.calendly.com/event_types/dbb4ec50-38cd-4bcd-bbff-efb7b5a6f098": "youtube_paid_ads",
    "https://api.calendly.com/event_types/bb339e98-7a67-4af2-b584-8dbf95564312": "tiktok_paid_ads",
}

CAMPAIGN_CHANNELS: frozenset[str] = frozenset(EVENT_TYPE_TO_CHANNEL.values())

# Booking/meeting timestamps are UTC; we normalize to this zone before extracting
# calendar dates so the booking<->spend join aligns on the same day and metric
# 1.5 (hour / day-of-week) reflects local demand. See data_model.md §1.1 / §6.
REPORTING_TIMEZONE = "America/New_York"

# Metric 1.4: when UTM tagging is absent, campaign attribution falls back to the
# channel; this label is used only if even the channel is unknown.
UNATTRIBUTED = "(unattributed)"

# Catalog table names (single Glue database, layer-prefixed for silver/gold;
# bronze keeps its Phase-3 names `calendly_invitees` / `spend`).
SILVER_BOOKINGS = "silver_bookings"
SILVER_MEETING_HOSTS = "silver_meeting_hosts"
SILVER_SPEND = "silver_spend"

GOLD_DAILY_CALLS_BY_SOURCE = "gold_daily_calls_by_source"
GOLD_CPB_BY_CHANNEL = "gold_cpb_by_channel"
GOLD_BOOKINGS_TREND = "gold_bookings_trend"
GOLD_CHANNEL_ATTRIBUTION = "gold_channel_attribution"
GOLD_VOLUME_BY_TIMESLOT = "gold_volume_by_timeslot"
GOLD_MEETING_LOAD_PER_EMPLOYEE = "gold_meeting_load_per_employee"
