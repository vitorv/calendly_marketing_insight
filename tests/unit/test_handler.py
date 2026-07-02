"""Tests for the webhook receiver Lambda handler (routing, landing, DLQ)."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

import pytest

import handler as handler_module


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class FakeS3:
    def __init__(self):
        self.puts = []
        self.fail = False

    def put_object(self, **kwargs):
        if self.fail:
            raise RuntimeError("simulated S3 outage")
        self.puts.append(kwargs)
        return {"ETag": "fake"}


class FakeSQS:
    def __init__(self):
        self.messages = []

    def send_message(self, **kwargs):
        self.messages.append(kwargs)
        return {"MessageId": "fake"}


@pytest.fixture
def receiver(monkeypatch):
    """Configure the handler module with env + fake AWS clients."""
    monkeypatch.setenv("LANDING_BUCKET", "landing-bkt")
    monkeypatch.setenv("LANDING_PREFIX", "invitees")
    monkeypatch.setenv("DLQ_URL", "https://sqs.local/dlq")
    monkeypatch.setenv("SIGNING_KEY_SECRET_ARN", "arn:aws:secrets:...:key")
    monkeypatch.setenv("VERIFY_SIGNATURE", "false")

    # Reset cached module state so env is re-read and clients are our fakes.
    handler_module._settings = None
    handler_module._signing_key = "test-signing-key"
    fake_s3 = FakeS3()
    fake_sqs = FakeSQS()
    handler_module._s3_client = fake_s3
    handler_module._sqs_client = fake_sqs

    yield handler_module, fake_s3, fake_sqs

    handler_module._settings = None
    handler_module._signing_key = None
    handler_module._s3_client = None
    handler_module._sqs_client = None


def _event(body: str, headers: dict | None = None) -> dict:
    return {"headers": headers or {}, "body": body, "isBase64Encoded": False}


def _load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_valid_campaign_booking_is_landed(receiver):
    handler, fake_s3, fake_sqs = receiver
    body = _load("invitee_created_facebook.json")

    resp = handler.lambda_handler(_event(body))

    assert resp["statusCode"] == 200
    assert len(fake_s3.puts) == 1
    put = fake_s3.puts[0]
    assert put["Bucket"] == "landing-bkt"
    # Idempotent key derived from the invitee UUID, partitioned by channel + date.
    assert put["Key"].startswith("invitees/channel=facebook_paid_ads/ingest_date=")
    assert put["Key"].endswith("9f8e7d6c-aaaa-bbbb-cccc-1234567890ab.json")
    assert fake_sqs.messages == []


def test_out_of_scope_event_type_is_dropped(receiver):
    handler, fake_s3, _ = receiver
    body = _load("invitee_created_out_of_scope.json")

    resp = handler.lambda_handler(_event(body))

    assert resp["statusCode"] == 200
    assert json.loads(resp["body"])["message"].startswith("ignored")
    assert fake_s3.puts == []


def test_non_invitee_created_event_is_dropped(receiver):
    handler, fake_s3, _ = receiver
    body = json.dumps({"event": "invitee.canceled", "payload": {}})

    resp = handler.lambda_handler(_event(body))

    assert resp["statusCode"] == 200
    assert fake_s3.puts == []


def test_unparseable_body_returns_400(receiver):
    handler, fake_s3, _ = receiver
    resp = handler.lambda_handler(_event("{not json"))
    assert resp["statusCode"] == 400
    assert fake_s3.puts == []


def test_missing_invitee_uri_returns_400(receiver):
    handler, _, _ = receiver
    body = json.dumps(
        {
            "event": "invitee.created",
            "payload": {
                "scheduled_event": {
                    "event_type": "https://api.calendly.com/event_types/d639ecd3-8718-4068-955a-436b10d72c78"
                }
            },
        }
    )
    resp = handler.lambda_handler(_event(body))
    assert resp["statusCode"] == 400


def test_s3_failure_routes_to_dlq_and_acks(receiver):
    handler, fake_s3, fake_sqs = receiver
    fake_s3.fail = True
    body = _load("invitee_created_facebook.json")

    resp = handler.lambda_handler(_event(body))

    # We keep custody in the DLQ and still ack so Calendly does not retry-storm.
    assert resp["statusCode"] == 200
    assert len(fake_sqs.messages) == 1
    assert fake_sqs.messages[0]["QueueUrl"] == "https://sqs.local/dlq"
    assert fake_sqs.messages[0]["MessageBody"] == body


def test_idempotent_key_is_stable_across_retries(receiver):
    handler, fake_s3, _ = receiver
    body = _load("invitee_created_facebook.json")

    handler.lambda_handler(_event(body))
    handler.lambda_handler(_event(body))

    assert fake_s3.puts[0]["Key"] == fake_s3.puts[1]["Key"]


def test_invalid_signature_returns_401(receiver, monkeypatch):
    handler, fake_s3, _ = receiver
    monkeypatch.setenv("VERIFY_SIGNATURE", "true")
    handler_module._settings = None  # re-read env
    body = _load("invitee_created_facebook.json")

    resp = handler.lambda_handler(_event(body, headers={"Calendly-Webhook-Signature": "t=1,v1=bad"}))

    assert resp["statusCode"] == 401
    assert fake_s3.puts == []


def test_valid_signature_is_accepted(receiver, monkeypatch):
    handler, fake_s3, _ = receiver
    monkeypatch.setenv("VERIFY_SIGNATURE", "true")
    monkeypatch.setenv("SIGNATURE_TOLERANCE_SECONDS", "0")  # ignore clock in test
    handler_module._settings = None
    body = _load("invitee_created_facebook.json")

    digest = hmac.new(b"test-signing-key", f"1000.{body}".encode(), hashlib.sha256).hexdigest()
    header = {"calendly-webhook-signature": f"t=1000,v1={digest}"}

    resp = handler.lambda_handler(_event(body, headers=header))

    assert resp["statusCode"] == 200
    assert len(fake_s3.puts) == 1
