"""Calendly ``invitee.created`` webhook receiver — speed layer entrypoint (FR1).

Flow per delivery (see ``context_vault/project/architecture.md`` §1):

    API Gateway (HTTP API)  ->  this Lambda
        1. verify Calendly HMAC signature        (reject 401 if invalid)
        2. accept only  event == "invitee.created"
        3. filter to the 3 campaign event_types  (drop others, 200)
        4. write the raw JSON to the S3 landing zone, idempotently keyed
           on the invitee UUID
        5. on an unexpected failure, push the raw event to the SQS DLQ so it
           can be replayed, and still return 200 (we have durable custody)

Design notes
------------
* **Idempotency**: the landing object key is derived from the invitee URI, so a
  Calendly retry (or our own replay) overwrites the same object instead of
  creating a duplicate. Bronze also MERGEs on ``invitee_uri`` downstream.
* **Return codes**: we return 200 for anything we have safely taken custody of
  (landed *or* DLQ'd) so Calendly does not enter a retry storm. We return 401
  only for failed signature verification and 400 for unparseable bodies.
* **No Delta writes here**: the Lambda only lands raw JSON. Folding into
  ``bronze.calendly_invitees`` (Delta) happens in a Glue job — this keeps all
  Delta transaction-log writes on a single Spark engine (ADR-001).
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any

import boto3

# Absolute imports: the deployment zip places these modules at its root
# (handler is "handler.lambda_handler"). tests/conftest.py puts the same
# directory on sys.path so local imports resolve identically.
import config as config_module
from signature import SignatureError, verify

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

# Clients and settings are created once per cold start and reused on warm
# invocations. Kept at module scope but resolved lazily so unit tests can run
# without AWS credentials / env vars.
_s3_client = None
_sqs_client = None
_secrets_client = None
_settings: config_module.Settings | None = None
_signing_key: str | None = None

SIGNATURE_HEADER = "calendly-webhook-signature"


def _s3():
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client("s3")
    return _s3_client


def _sqs():
    global _sqs_client
    if _sqs_client is None:
        _sqs_client = boto3.client("sqs")
    return _sqs_client


def _secrets():
    global _secrets_client
    if _secrets_client is None:
        _secrets_client = boto3.client("secretsmanager")
    return _secrets_client


def _get_settings() -> config_module.Settings:
    global _settings
    if _settings is None:
        _settings = config_module.Settings()
    return _settings


def _get_signing_key(settings: config_module.Settings) -> str:
    """Fetch and cache the Calendly signing key from Secrets Manager."""
    global _signing_key
    if _signing_key is None:
        resp = _secrets().get_secret_value(SecretId=settings.signing_key_secret_arn)
        secret = resp.get("SecretString", "")
        # Support either a bare string secret or a JSON blob {"signing_key": ...}.
        try:
            parsed = json.loads(secret)
            _signing_key = parsed.get("signing_key", secret) if isinstance(parsed, dict) else secret
        except (json.JSONDecodeError, TypeError):
            _signing_key = secret
    return _signing_key


def _response(status_code: int, message: str, **extra: Any) -> dict[str, Any]:
    body = {"message": message, **extra}
    return {
        "statusCode": status_code,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body),
    }


def _lower_headers(event: dict[str, Any]) -> dict[str, str]:
    return {k.lower(): v for k, v in (event.get("headers") or {}).items()}


def _raw_body(event: dict[str, Any]) -> str:
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        import base64

        body = base64.b64decode(body).decode("utf-8")
    return body


def invitee_uuid_from_uri(invitee_uri: str) -> str:
    """Extract the trailing UUID from an invitee URI (the natural dedupe key)."""
    return invitee_uri.rstrip("/").rsplit("/", 1)[-1]


def build_landing_key(prefix: str, event_type_uri: str, invitee_uri: str, ingest_date: str) -> str:
    """Deterministic S3 key: same invitee URI -> same object (idempotent)."""
    channel = config_module.EVENT_TYPE_TO_CHANNEL.get(event_type_uri, "unknown")
    uuid = invitee_uuid_from_uri(invitee_uri)
    return f"{prefix}/channel={channel}/ingest_date={ingest_date}/{uuid}.json"


def _extract_event_type_uri(payload: dict[str, Any]) -> str | None:
    scheduled_event = payload.get("payload", {}).get("scheduled_event", {}) or {}
    return scheduled_event.get("event_type")


def _extract_invitee_uri(payload: dict[str, Any]) -> str | None:
    return payload.get("payload", {}).get("uri")


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    settings = _get_settings()
    headers = _lower_headers(event)
    raw_body = _raw_body(event)

    # 1. Signature verification -----------------------------------------------
    if settings.verify_signature:
        try:
            verify(
                raw_body=raw_body,
                header_value=headers.get(SIGNATURE_HEADER),
                signing_key=_get_signing_key(settings),
                tolerance_seconds=settings.signature_tolerance_seconds,
            )
        except SignatureError as exc:
            logger.warning("Rejected webhook: signature verification failed: %s", exc)
            return _response(401, "invalid signature")

    # 2. Parse body -----------------------------------------------------------
    try:
        body = json.loads(raw_body)
    except (json.JSONDecodeError, TypeError) as exc:
        logger.warning("Rejected webhook: unparseable body: %s", exc)
        return _response(400, "invalid JSON body")

    # 3. Accept only invitee.created ------------------------------------------
    webhook_event = body.get("event")
    if webhook_event != config_module.EXPECTED_WEBHOOK_EVENT:
        logger.info("Dropping webhook with event=%s (not in scope)", webhook_event)
        return _response(200, "ignored: unsupported event", event=webhook_event)

    # 4. Filter to the three campaign event types -----------------------------
    event_type_uri = _extract_event_type_uri(body)
    if not settings.is_in_scope(event_type_uri):
        logger.info("Dropping webhook with event_type=%s (not a campaign type)", event_type_uri)
        return _response(200, "ignored: event_type not in scope")

    invitee_uri = _extract_invitee_uri(body)
    if not invitee_uri:
        logger.warning("Rejected webhook: payload missing invitee uri")
        return _response(400, "payload missing invitee uri")

    # 5. Land the raw event (idempotent), DLQ on failure ----------------------
    ingest_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = build_landing_key(settings.landing_prefix, event_type_uri, invitee_uri, ingest_date)
    try:
        _s3().put_object(
            Bucket=settings.landing_bucket,
            Key=key,
            Body=raw_body.encode("utf-8"),
            ContentType="application/json",
            Metadata={
                "invitee_uri": invitee_uri,
                "event_type_uri": event_type_uri,
                "received_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        logger.info("Landed booking %s at s3://%s/%s", invitee_uri, settings.landing_bucket, key)
        return _response(200, "accepted", invitee_uri=invitee_uri)
    except Exception as exc:  # noqa: BLE001 - deliberately broad; we DLQ everything
        logger.exception("Failed to land booking %s; routing to DLQ", invitee_uri)
        _send_to_dlq(settings, raw_body, invitee_uri, str(exc))
        # We have durable custody in the DLQ, so acknowledge to stop retries.
        return _response(200, "accepted (deferred to DLQ)", invitee_uri=invitee_uri)


def _send_to_dlq(
    settings: config_module.Settings, raw_body: str, invitee_uri: str, error: str
) -> None:
    if not settings.dlq_url:
        logger.error("No DLQ configured; dropping event for %s (error: %s)", invitee_uri, error)
        return
    try:
        _sqs().send_message(
            QueueUrl=settings.dlq_url,
            MessageBody=raw_body,
            MessageAttributes={
                "invitee_uri": {"DataType": "String", "StringValue": invitee_uri},
                "error": {"DataType": "String", "StringValue": error[:1024]},
            },
        )
    except Exception:  # noqa: BLE001
        # Last resort: log loudly so CloudWatch alarms fire. Nothing else to do.
        logger.exception("Failed to enqueue %s to DLQ", invitee_uri)
