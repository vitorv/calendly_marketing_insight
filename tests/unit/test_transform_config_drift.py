"""Guard: all three copies of the event_type allowlist must stay identical.

Lambda receiver, ingestion Glue, and transform Glue each keep a self-contained
copy so their deployment artifacts are independent. This fails loudly on drift.
"""

from __future__ import annotations

import config as lambda_config  # Lambda copy (webhook_receiver on sys.path)
from common.config import EVENT_TYPE_TO_CHANNEL as INGEST_MAP  # ingestion Glue copy
from transform_common.config import EVENT_TYPE_TO_CHANNEL as TRANSFORM_MAP  # transform Glue copy


def test_all_three_event_type_maps_match():
    assert lambda_config.EVENT_TYPE_TO_CHANNEL == INGEST_MAP == TRANSFORM_MAP


def test_transform_map_has_three_campaigns():
    assert set(TRANSFORM_MAP.values()) == {
        "facebook_paid_ads",
        "youtube_paid_ads",
        "tiktok_paid_ads",
    }
