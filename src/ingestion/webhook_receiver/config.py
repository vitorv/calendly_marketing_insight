"""Configuration for the Calendly webhook receiver Lambda (FR1).

Reads runtime settings from environment variables (wired by Terraform) and
holds the campaign ``event_type`` allowlist.

The allowlist below is the authoritative copy for the *speed layer* (Lambda).
The Glue side keeps its own copy in ``src/ingestion/glue/common/config.py`` so
that each deployment artifact (Lambda zip vs. Glue script) stays self-contained.
``tests/unit/test_config_drift.py`` asserts the two copies never diverge.

Source of truth for the UUIDs: ``context_vault/reference/api_notes.md`` §2.
"""

from __future__ import annotations

import os

# event_type URI (Calendly) -> business channel name.
# Only these three campaign event types are in scope (FR1).
EVENT_TYPE_TO_CHANNEL: dict[str, str] = {
    "https://api.calendly.com/event_types/d639ecd3-8718-4068-955a-436b10d72c78": "facebook_paid_ads",
    "https://api.calendly.com/event_types/dbb4ec50-38cd-4bcd-bbff-efb7b5a6f098": "youtube_paid_ads",
    "https://api.calendly.com/event_types/bb339e98-7a67-4af2-b584-8dbf95564312": "tiktok_paid_ads",
}

# The only webhook event we subscribe to / accept.
EXPECTED_WEBHOOK_EVENT = "invitee.created"


class Settings:
    """Environment-derived settings, resolved once per Lambda cold start."""

    def __init__(self) -> None:
        # S3 raw-landing target (one JSON object per accepted event).
        self.landing_bucket: str = os.environ["LANDING_BUCKET"]
        self.landing_prefix: str = os.environ.get("LANDING_PREFIX", "invitees").strip("/")

        # SQS dead-letter queue for events we received but failed to land.
        self.dlq_url: str = os.environ.get("DLQ_URL", "")

        # Secrets Manager ARN holding the Calendly webhook signing key.
        self.signing_key_secret_arn: str = os.environ.get("SIGNING_KEY_SECRET_ARN", "")

        # Allow disabling signature verification for local/dev only. Never in prod.
        self.verify_signature: bool = (
            os.environ.get("VERIFY_SIGNATURE", "true").lower() == "true"
        )

        # Reject deliveries whose signature timestamp is older than this (seconds).
        # 0 disables the replay-window check.
        self.signature_tolerance_seconds: int = int(
            os.environ.get("SIGNATURE_TOLERANCE_SECONDS", "300")
        )

    def is_in_scope(self, event_type_uri: str | None) -> bool:
        """True if the event_type URI is one of the three campaign types."""
        return event_type_uri in EVENT_TYPE_TO_CHANNEL
