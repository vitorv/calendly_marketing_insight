# Calendly Marketing Insights

An end-to-end AWS data pipeline that combines **Calendly booking events**
(real-time `invitee.created` webhooks for three paid-marketing campaigns) with
**daily marketing spend** (public S3) to produce marketing-performance metrics,
stored as **Delta Lake on S3** (medallion Bronze → Silver → Gold) and surfaced
through a **Streamlit** dashboard. The design follows a **Lambda architecture**
with scheduling, encryption, and a failure-reload mechanism.

> **Architecture & data model:** approved (Step-3 gate). See the design docs and
> ADR-001 for the full rationale (WHY-per-choice).

## Status — Phase 3 (ingestion → Bronze)

This repository currently implements **Phase 3: ingestion into the Bronze
layer** (FR1 + FR2):

| Component | Requirement | What it does |
| --- | --- | --- |
| **Webhook receiver Lambda** (`src/ingestion/webhook_receiver`) | FR1 | Verifies the Calendly HMAC signature, accepts only `invitee.created` for the 3 campaign `event_types`, and lands raw JSON to S3 (idempotent on the invitee UUID); failures go to an SQS DLQ. |
| **Spend ingest Glue job** (`src/ingestion/glue/spend_ingest.py`) | FR2 | Discovers files via `file_index.json`, ingests the latest 30-day snapshot (or a backfill range) → `bronze.spend` Delta. |
| **Invitees → Bronze Glue job** (`src/ingestion/glue/invitees_landing_to_bronze.py`) | FR1/FR3 | Folds landed webhook JSON → `bronze.calendly_invitees` Delta via idempotent MERGE on `invitee_uri`. |
| **Terraform** (`infra/terraform`) | FR3/FR4 | KMS CMK, S3 (landing/bronze/artifacts, SSE-KMS), Secrets Manager, SQS DLQ, Lambda + HTTP API Gateway, Glue jobs + catalog DB, least-privilege IAM. |

**Not yet built** (later phases): Silver/Gold transforms + the 6 metrics
(Phase 4), the Streamlit dashboard (Phase 5), and orchestration
(EventBridge → Step Functions) + CI/CD (Phase 6).

## Layout

```
src/ingestion/
  webhook_receiver/           # FR1 Lambda (handler, signature, config)
  glue/
    common/                   # shared, Spark-free helpers (spend, invitees, config)
    spend_ingest.py           # FR2 Glue job
    invitees_landing_to_bronze.py
infra/terraform/              # ingestion stack (see its README)
tests/unit/                   # unit tests for the pure logic + handler
tests/fixtures/               # sample webhook + spend payloads
```

## Develop & test

```bash
python -m venv .venv && . .venv/Scripts/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
```

The unit tests cover signature verification, webhook routing/landing/DLQ,
event-type config drift, spend file-selection/normalization, and invitee
parsing. They require **no** AWS credentials, network, or Spark.

## Deploy

See [`infra/terraform/README.md`](infra/terraform/README.md). In short:
`terraform apply` → send the `webhook_url` output to an SME to create the
Calendly subscription → store the returned signing key in Secrets Manager →
run the spend backfill once.
