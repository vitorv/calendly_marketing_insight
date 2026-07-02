"""Guard: the Lambda and Glue copies of the event_type allowlist must not drift.

Each deployment artifact keeps its own copy of the 3-campaign mapping (see the
module docstrings). This test fails loudly if they ever diverge.
"""

from __future__ import annotations

import config as lambda_config  # Lambda copy (webhook_receiver on sys.path)
from common.config import EVENT_TYPE_TO_CHANNEL as GLUE_MAP  # Glue copy


def test_event_type_maps_are_identical():
    assert lambda_config.EVENT_TYPE_TO_CHANNEL == GLUE_MAP


def test_exactly_three_campaign_types():
    assert len(GLUE_MAP) == 3
    assert set(GLUE_MAP.values()) == {
        "facebook_paid_ads",
        "youtube_paid_ads",
        "tiktok_paid_ads",
    }
