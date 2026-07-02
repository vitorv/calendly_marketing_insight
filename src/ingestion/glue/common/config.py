"""Shared constants for the Glue ingestion jobs (batch / Bronze side).

This is the Glue-side copy of the campaign ``event_type`` allowlist. It is kept
separate from the Lambda copy (``src/ingestion/webhook_receiver/config.py``) so
each deployment artifact is self-contained; ``tests/unit/test_config_drift.py``
guarantees the two never diverge.

Source of truth for the UUIDs: ``context_vault/reference/api_notes.md`` §2.
"""

from __future__ import annotations

# event_type URI (Calendly) -> business channel name (the 3 campaigns, FR1).
EVENT_TYPE_TO_CHANNEL: dict[str, str] = {
    "https://api.calendly.com/event_types/d639ecd3-8718-4068-955a-436b10d72c78": "facebook_paid_ads",
    "https://api.calendly.com/event_types/dbb4ec50-38cd-4bcd-bbff-efb7b5a6f098": "youtube_paid_ads",
    "https://api.calendly.com/event_types/bb339e98-7a67-4af2-b584-8dbf95564312": "tiktok_paid_ads",
}

# The three channels are also the join dimension against spend (they match the
# spend file's ``channel`` values exactly — see data_model.md §1.2).
CAMPAIGN_CHANNELS: frozenset[str] = frozenset(EVENT_TYPE_TO_CHANNEL.values())

# Public marketing-spend source (FR2). Region us-east-1.
SPEND_BUCKET = "dea-data-bucket"
SPEND_PREFIX = "calendly_spend_data"
SPEND_FILE_INDEX = "file_index.json"
SPEND_BASE_URL = f"https://{SPEND_BUCKET}.s3.us-east-1.amazonaws.com/{SPEND_PREFIX}"

# Bronze Delta table names (registered in the Glue Data Catalog database).
BRONZE_INVITEES_TABLE = "calendly_invitees"
BRONZE_SPEND_TABLE = "spend"
