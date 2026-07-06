"""Dashboard configuration + design tokens (Phase 5, FR6).

Env-driven so the same app runs locally and on ECS (Phase 6). Defaults target
the dev deployment; override via environment variables for other environments.
"""

from __future__ import annotations

import os

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
GLUE_DATABASE = os.environ.get("GLUE_DATABASE", "calendly_mktg")
# Athena needs an S3 location to stage query results.
ATHENA_S3_STAGING_DIR = os.environ.get(
    "ATHENA_S3_STAGING_DIR",
    "s3://calendly-mktg-dev-artifacts-561764228129/athena-results/",
)
ATHENA_WORKGROUP = os.environ.get("ATHENA_WORKGROUP", "primary")
QUERY_CACHE_TTL_SECONDS = int(os.environ.get("QUERY_CACHE_TTL_SECONDS", "300"))

# Gold table names (physical, layer-prefixed — see data_model.md §7).
GOLD = {
    "daily_calls": "gold_daily_calls_by_source",
    "cpb": "gold_cpb_by_channel",
    "trend": "gold_bookings_trend",
    "attribution": "gold_channel_attribution",
    "timeslot": "gold_volume_by_timeslot",
    "meeting_load": "gold_meeting_load_per_employee",
}

# --- Design tokens (from the validated reference categorical palette) --------
# Color follows the CHANNEL entity, not its rank — a fixed map so filtering never
# repaints survivors. Slots 1-3 (blue/aqua/yellow), assigned in fixed order.
CHANNEL_ORDER = ["facebook_paid_ads", "youtube_paid_ads", "tiktok_paid_ads"]
CHANNEL_COLORS = {
    "facebook_paid_ads": "#2a78d6",  # slot 1 blue
    "youtube_paid_ads": "#1baf7a",   # slot 2 aqua
    "tiktok_paid_ads": "#eda100",    # slot 3 yellow
}
CHANNEL_LABELS = {
    "facebook_paid_ads": "Facebook",
    "youtube_paid_ads": "YouTube",
    "tiktok_paid_ads": "TikTok",
}

# Sequential blue ramp (heatmaps) — light -> dark, step 100..700.
SEQUENTIAL_BLUE = [
    "#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b",
]

# Full 8-slot categorical palette (validated ordering) — used where the series is
# NOT channel (e.g. the day-of-week pie). Assign in order, never cycled.
CATEGORICAL_PALETTE = [
    "#2a78d6", "#1baf7a", "#eda100", "#008300",
    "#4a3aa7", "#e34948", "#e87ba4", "#eb6834",
]

# Ink / chrome (light surface).
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#898781"
GRID = "#e1e0d9"
SURFACE = "#fcfcfb"

DOW_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def channel_scale_domain_range() -> tuple[list[str], list[str]]:
    """(domain, range) for an Altair color scale bound to channel identity."""
    return CHANNEL_ORDER, [CHANNEL_COLORS[c] for c in CHANNEL_ORDER]
