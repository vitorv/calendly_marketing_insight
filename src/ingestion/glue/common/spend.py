"""Pure (Spark-free) helpers for spend ingestion (FR2).

Isolating the file-selection and record-normalization logic here keeps it unit
testable without a Spark session or network access. The Glue job
(``spend_ingest.py``) wires these into a DataFrame write.

Key source facts (see data_model.md §1.2):
* ``file_index.json`` -> ``{"files": ["spend_data_YYYY-MM-DD.json", ...]}`` — a
  rolling 30-day window ending on Day-1 (yesterday).
* **Each daily file is a full 30-day snapshot**, not a single day. The latest
  file alone therefore refreshes the whole current window; Silver dedupes the
  heavy overlap. Bronze stays raw.
"""

from __future__ import annotations

import json
import re
import urllib.request
from datetime import date, datetime, timezone
from typing import Any

from .config import CAMPAIGN_CHANNELS, SPEND_BASE_URL, SPEND_FILE_INDEX

_FILENAME_DATE = re.compile(r"spend_data_(\d{4}-\d{2}-\d{2})\.json$")


class SpendIngestError(Exception):
    """Raised for malformed spend index/files or bad ingestion parameters."""


def date_from_filename(filename: str) -> date:
    """Parse the ``YYYY-MM-DD`` embedded in a spend filename."""
    match = _FILENAME_DATE.search(filename)
    if not match:
        raise SpendIngestError(f"unrecognized spend filename: {filename!r}")
    return datetime.strptime(match.group(1), "%Y-%m-%d").date()


def select_files(
    files: list[str],
    mode: str = "latest",
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[str]:
    """Pick which spend files to ingest.

    Args:
        files: Filenames from ``file_index.json`` (any order).
        mode: ``"latest"`` (newest snapshot only — the default daily path),
            ``"backfill"`` (all files whose date is within
            ``[start_date, end_date]``), or ``"all"``.
        start_date / end_date: Inclusive bounds for ``backfill`` mode.

    Returns:
        Filenames sorted ascending by embedded date.
    """
    if not files:
        raise SpendIngestError("file_index lists no files")

    dated = sorted(((date_from_filename(f), f) for f in files), key=lambda t: t[0])

    if mode == "latest":
        return [dated[-1][1]]
    if mode == "all":
        return [f for _, f in dated]
    if mode == "backfill":
        if start_date is None or end_date is None:
            raise SpendIngestError("backfill mode requires start_date and end_date")
        if start_date > end_date:
            raise SpendIngestError("start_date must be <= end_date")
        selected = [f for d, f in dated if start_date <= d <= end_date]
        if not selected:
            raise SpendIngestError(
                f"no spend files in range {start_date}..{end_date}"
            )
        return selected
    raise SpendIngestError(f"unknown mode: {mode!r}")


def normalize_records(
    records: list[dict[str, Any]],
    source_file: str,
    ingested_at: datetime | None = None,
    strict: bool = False,
) -> list[dict[str, Any]]:
    """Turn raw spend JSON objects into Bronze rows.

    Bronze keeps full fidelity (raw ``spend_date_raw`` string, raw ``spend``
    double) and stamps lineage (``source_file``, ``ingested_at``, ``ingest_date``).
    Records for channels outside the 3 campaigns are dropped (or raise when
    ``strict``); the value casting to ``decimal`` happens later in Silver.
    """
    ingested_at = ingested_at or datetime.now(timezone.utc)
    ingest_date = ingested_at.date()
    rows: list[dict[str, Any]] = []
    for rec in records:
        channel = rec.get("channel")
        if channel not in CAMPAIGN_CHANNELS:
            if strict:
                raise SpendIngestError(f"unexpected channel {channel!r} in {source_file}")
            continue
        rows.append(
            {
                "spend_date_raw": rec.get("date"),
                "channel": channel,
                "spend": float(rec["spend"]) if rec.get("spend") is not None else None,
                "source_file": source_file,
                "ingested_at": ingested_at,
                "ingest_date": ingest_date,
            }
        )
    return rows


# --- Thin I/O wrappers (not unit tested; monkeypatched in tests) -------------

def _fetch_json(url: str, timeout: int = 30) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 (public https)
        return json.loads(resp.read().decode("utf-8"))


def fetch_file_index() -> list[str]:
    """Fetch ``file_index.json`` from the public bucket and return its file list."""
    payload = _fetch_json(f"{SPEND_BASE_URL}/{SPEND_FILE_INDEX}")
    files = payload.get("files") if isinstance(payload, dict) else None
    if not isinstance(files, list):
        raise SpendIngestError("file_index.json missing a 'files' list")
    return files


def fetch_spend_file(filename: str) -> list[dict[str, Any]]:
    """Fetch one ``spend_data_*.json`` file (a full 30-day snapshot)."""
    payload = _fetch_json(f"{SPEND_BASE_URL}/{filename}")
    if not isinstance(payload, list):
        raise SpendIngestError(f"{filename} is not a JSON array of records")
    return payload
