"""Tests for the pure spend-ingestion helpers (file selection + normalization)."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from common import spend as spend_helpers
from common.spend import SpendIngestError


FILES = [
    "spend_data_2026-06-26.json",
    "spend_data_2026-06-28.json",
    "spend_data_2026-06-27.json",
]


def test_date_from_filename():
    assert spend_helpers.date_from_filename("spend_data_2026-06-28.json") == date(2026, 6, 28)


def test_date_from_filename_rejects_garbage():
    with pytest.raises(SpendIngestError):
        spend_helpers.date_from_filename("not_a_spend_file.json")


def test_select_latest_returns_newest_only():
    assert spend_helpers.select_files(FILES, mode="latest") == ["spend_data_2026-06-28.json"]


def test_select_all_is_sorted_ascending():
    assert spend_helpers.select_files(FILES, mode="all") == [
        "spend_data_2026-06-26.json",
        "spend_data_2026-06-27.json",
        "spend_data_2026-06-28.json",
    ]


def test_backfill_filters_inclusive_range():
    selected = spend_helpers.select_files(
        FILES, mode="backfill", start_date=date(2026, 6, 27), end_date=date(2026, 6, 28)
    )
    assert selected == ["spend_data_2026-06-27.json", "spend_data_2026-06-28.json"]


def test_backfill_requires_bounds():
    with pytest.raises(SpendIngestError, match="requires start_date"):
        spend_helpers.select_files(FILES, mode="backfill")


def test_backfill_empty_range_raises():
    with pytest.raises(SpendIngestError, match="no spend files"):
        spend_helpers.select_files(
            FILES, mode="backfill", start_date=date(2020, 1, 1), end_date=date(2020, 1, 2)
        )


def test_empty_index_raises():
    with pytest.raises(SpendIngestError, match="lists no files"):
        spend_helpers.select_files([], mode="latest")


def test_unknown_mode_raises():
    with pytest.raises(SpendIngestError, match="unknown mode"):
        spend_helpers.select_files(FILES, mode="sideways")


def test_normalize_drops_out_of_scope_channel_and_stamps_lineage():
    ingested = datetime(2026, 6, 29, 12, 0, tzinfo=timezone.utc)
    records = [
        {"date": "2026-06-28", "channel": "facebook_paid_ads", "spend": 622.0},
        {"date": "2026-06-28", "channel": "linkedin_paid_ads", "spend": 99.99},  # not in scope
    ]
    rows = spend_helpers.normalize_records(records, "spend_data_2026-06-28.json", ingested)

    assert len(rows) == 1
    row = rows[0]
    assert row["spend_date_raw"] == "2026-06-28"
    assert row["channel"] == "facebook_paid_ads"
    assert row["spend"] == pytest.approx(622.0)
    assert row["source_file"] == "spend_data_2026-06-28.json"
    assert row["ingested_at"] == ingested
    assert row["ingest_date"] == date(2026, 6, 29)


def test_normalize_strict_raises_on_unexpected_channel():
    with pytest.raises(SpendIngestError, match="unexpected channel"):
        spend_helpers.normalize_records(
            [{"date": "2026-06-28", "channel": "linkedin_paid_ads", "spend": 1.0}],
            "f.json",
            strict=True,
        )


def test_fetch_helpers_parse_index_and_file(monkeypatch, load_json):
    responses = {
        "file_index.json": load_json("file_index.json"),
        "spend_data_2026-06-28.json": load_json("spend_data_2026-06-28.json"),
    }

    def fake_fetch(url, timeout=30):
        for name, payload in responses.items():
            if url.endswith(name):
                return payload
        raise AssertionError(f"unexpected url {url}")

    monkeypatch.setattr(spend_helpers, "_fetch_json", fake_fetch)

    files = spend_helpers.fetch_file_index()
    assert "spend_data_2026-06-28.json" in files

    records = spend_helpers.fetch_spend_file("spend_data_2026-06-28.json")
    assert len(records) == 7  # includes the out-of-scope linkedin row (filtered later)


def test_fetch_file_index_rejects_bad_shape(monkeypatch):
    monkeypatch.setattr(spend_helpers, "_fetch_json", lambda url, timeout=30: {"nope": []})
    with pytest.raises(SpendIngestError, match="missing a 'files' list"):
        spend_helpers.fetch_file_index()
