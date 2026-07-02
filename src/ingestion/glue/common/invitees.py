"""Pure (Spark-free) helpers for folding landed webhook JSON into Bronze.

The webhook receiver Lambda lands each accepted ``invitee.created`` delivery as
a raw JSON object. This module parses the minimal set of columns Bronze needs
(``bronze.calendly_invitees`` in data_model.md §2) while preserving the full raw
payload for replay. Deeper flattening (channel lookup, timestamp normalization,
PII handling) happens in Silver, not here.
"""

from __future__ import annotations

import json
from typing import Any


class InviteeParseError(Exception):
    """Raised when a landed object is not a usable ``invitee.created`` payload."""


def parse_bronze_row(raw_payload: str) -> dict[str, Any]:
    """Extract Bronze columns from a raw webhook JSON string.

    Returns a dict with: ``raw_payload`` (verbatim), ``webhook_event``,
    ``webhook_created_at`` (top-level fired-at), ``event_type_uri`` and
    ``invitee_uri`` (both parsed for filtering/partitioning/dedupe).

    Raises:
        InviteeParseError: if the JSON is invalid or the invitee URI is absent
            (the natural dedupe key must exist).
    """
    try:
        body = json.loads(raw_payload)
    except (json.JSONDecodeError, TypeError) as exc:
        raise InviteeParseError(f"invalid JSON payload: {exc}") from exc

    payload = body.get("payload", {}) or {}
    scheduled_event = payload.get("scheduled_event", {}) or {}

    invitee_uri = payload.get("uri")
    if not invitee_uri:
        raise InviteeParseError("payload.uri (invitee URI) is required")

    return {
        "raw_payload": raw_payload,
        "webhook_event": body.get("event"),
        "webhook_created_at": body.get("created_at"),
        "event_type_uri": scheduled_event.get("event_type"),
        "invitee_uri": invitee_uri,
    }
