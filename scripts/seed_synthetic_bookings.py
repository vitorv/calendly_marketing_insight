"""DEV-ONLY seed tool — synthetic `invitee.created` bookings into the landing zone.

Generates realistic fake bookings and writes them to the S3 landing prefix using
the **same object-key convention the receiver Lambda uses**, so the *real*
pipeline can then run end-to-end (invitees-bronze → bronze-to-silver →
silver-to-gold) and populate Gold for dashboard development — before the live
Calendly webhook exists.

This bypasses only the webhook edge (signature verify + filter); everything
downstream is the production code path. Synthetic bookings deliberately join
against the **real** spend already in Bronze, so CPB/attribution are realistic.

NOT for production. Emails/hosts/names are fake. Purge with:
    aws s3 rm s3://<landing-bucket>/<prefix>/ --recursive

Usage:
    python scripts/seed_synthetic_bookings.py \
        --landing-bucket calendly-mktg-dev-landing-<ACCOUNT_ID> [--count 60] [--seed 7]
"""

from __future__ import annotations

import argparse
import json
import random
import uuid
from datetime import datetime, timedelta, timezone

import boto3

# The 3 campaign event types (channel <- event_type). Mirrors the vault allowlist.
EVENT_TYPES = {
    "facebook_paid_ads": "https://api.calendly.com/event_types/d639ecd3-8718-4068-955a-436b10d72c78",
    "youtube_paid_ads": "https://api.calendly.com/event_types/dbb4ec50-38cd-4bcd-bbff-efb7b5a6f098",
    "tiktok_paid_ads": "https://api.calendly.com/event_types/bb339e98-7a67-4af2-b584-8dbf95564312",
}
# Weighted channel mix (facebook heaviest) for a realistic spread.
CHANNEL_WEIGHTS = {"facebook_paid_ads": 0.45, "youtube_paid_ads": 0.30, "tiktok_paid_ads": 0.25}

HOSTS = [
    {"user": "https://api.calendly.com/users/HOST_ZAN", "user_email": "zan@dataengineeracademy.com", "user_name": "Zan Strmec"},
    {"user": "https://api.calendly.com/users/HOST_AVI", "user_email": "avi@dataengineeracademy.com", "user_name": "Avirup Sen"},
    {"user": "https://api.calendly.com/users/HOST_NIN", "user_email": "ninad@dataengineeracademy.com", "user_name": "Ninad Magdum"},
    {"user": "https://api.calendly.com/users/HOST_KAR", "user_email": "kareem@dataengineeracademy.com", "user_name": "Kareem A"},
]

# Booking-created window — inside the spend range (Bronze spend covers ~last 30 days).
CREATED_START = datetime(2026, 6, 3, tzinfo=timezone.utc)
CREATED_END = datetime(2026, 6, 30, tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


def _random_created(rng: random.Random) -> datetime:
    span = int((CREATED_END - CREATED_START).total_seconds())
    return CREATED_START + timedelta(seconds=rng.randint(0, span))


def _weighted_channel(rng: random.Random) -> str:
    r = rng.random()
    cum = 0.0
    for channel, w in CHANNEL_WEIGHTS.items():
        cum += w
        if r <= cum:
            return channel
    return "facebook_paid_ads"


def make_payload(rng: random.Random) -> tuple[str, str, str]:
    """Return (channel, invitee_uuid, raw_payload_json)."""
    channel = _weighted_channel(rng)
    event_type = EVENT_TYPES[channel]
    inv_uuid = str(uuid.uuid4())
    evt_uuid = str(uuid.uuid4())

    created = _random_created(rng)
    # Meeting happens 1-7 days after booking, on an 8:00-17:00 UTC slot.
    start = (created + timedelta(days=rng.randint(1, 7))).replace(
        hour=rng.randint(8, 17), minute=rng.choice([0, 15, 30, 45]), second=0, microsecond=0
    )
    end = start + timedelta(minutes=30)
    host = rng.choice(HOSTS)

    payload = {
        "created_at": _iso(created),
        "created_by": "https://api.calendly.com/users/ORG",
        "event": "invitee.created",
        "payload": {
            "uri": f"https://api.calendly.com/scheduled_events/{evt_uuid}/invitees/{inv_uuid}",
            "email": f"lead-{inv_uuid[:8]}@example.com",
            "name": f"Synthetic Lead {inv_uuid[:6]}",
            "status": "active",
            "timezone": rng.choice(["America/New_York", "Asia/Calcutta", "Europe/London"]),
            "created_at": _iso(created),
            "tracking": {  # UTM all-null, matching the real feed
                "utm_source": None, "utm_medium": None, "utm_campaign": None,
                "utm_content": None, "utm_term": None, "salesforce_uuid": None,
            },
            "scheduled_event": {
                "uri": f"https://api.calendly.com/scheduled_events/{evt_uuid}",
                "event_type": event_type,
                "name": "Data Engineer Academy Info Session",
                "start_time": _iso(start),
                "end_time": _iso(end),
                "status": "active",
                "invitees_counter": {"total": 1, "active": 1, "limit": 1},
                "location": {"type": "custom", "location": "Zoom"},
                "event_memberships": [host],
            },
        },
    }
    return channel, inv_uuid, json.dumps(payload)


def main() -> None:
    ap = argparse.ArgumentParser(description="Seed synthetic bookings into the landing zone (dev only).")
    ap.add_argument("--landing-bucket", required=True)
    ap.add_argument("--landing-prefix", default="invitees")
    ap.add_argument("--count", type=int, default=60)
    ap.add_argument("--region", default="us-east-1")
    ap.add_argument("--seed", type=int, default=7, help="RNG seed for reproducibility.")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    s3 = boto3.client("s3", region_name=args.region)
    ingest_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    prefix = args.landing_prefix.strip("/")

    per_channel: dict[str, int] = {}
    for _ in range(args.count):
        channel, inv_uuid, body = make_payload(rng)
        key = f"{prefix}/channel={channel}/ingest_date={ingest_date}/{inv_uuid}.json"
        s3.put_object(
            Bucket=args.landing_bucket, Key=key, Body=body.encode("utf-8"),
            ContentType="application/json",
        )
        per_channel[channel] = per_channel.get(channel, 0) + 1

    print(f"Seeded {args.count} synthetic bookings to s3://{args.landing_bucket}/{prefix}/ "
          f"(ingest_date={ingest_date})")
    for ch, n in sorted(per_channel.items()):
        print(f"  {ch}: {n}")
    print("\nNext: run the invitees-bronze -> bronze-to-silver -> silver-to-gold Glue jobs.")


if __name__ == "__main__":
    main()
