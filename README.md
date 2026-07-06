# Calendly Marketing Insights

An end-to-end AWS data pipeline that combines **Calendly booking events**
(real-time `invitee.created` webhooks for three paid-marketing campaigns) with
**daily marketing spend** (public S3) to produce marketing-performance metrics,
stored as **Delta Lake on S3** (medallion Bronze → Silver → Gold) and surfaced
through a **Streamlit** dashboard. The design follows a **Lambda architecture**
with scheduling, encryption, and a failure-reload mechanism.

> **Architecture & data model:** approved (Step-3 gate). See the design docs and
> ADR-001 for the full rationale (WHY-per-choice).

## Status — Phases 3–5 (ingestion → Bronze → Silver → Gold → dashboard)

This repository implements **ingestion into Bronze** (Phase 3, FR1+FR2,
deployed), the **Silver/Gold medallion transforms + the 6 metrics** (Phase 4,
FR3+FR5, deployed & validated end-to-end), and the **Streamlit dashboard**
(Phase 5, FR6, built & validated):

| Component | Requirement | What it does |
| --- | --- | --- |
| **Webhook receiver Lambda** (`src/ingestion/webhook_receiver`) | FR1 | Verifies the Calendly HMAC signature, accepts only `invitee.created` for the 3 campaign `event_types`, and lands raw JSON to S3 (idempotent on the invitee UUID); failures go to an SQS DLQ. |
| **Spend ingest Glue job** (`src/ingestion/glue/spend_ingest.py`) | FR2 | Discovers files via `file_index.json`, ingests the latest 30-day snapshot (or a backfill range) → `bronze.spend` Delta. |
| **Invitees → Bronze Glue job** (`src/ingestion/glue/invitees_landing_to_bronze.py`) | FR1/FR3 | Folds landed webhook JSON → `bronze.calendly_invitees` Delta via idempotent MERGE on `invitee_uri`. |
| **Bronze → Silver Glue job** (`src/transform/glue/bronze_to_silver.py`) | FR3 | Flattens/typedefs/dedupes Bronze → `silver_bookings` / `silver_meeting_hosts` / `silver_spend` (ET-normalized dates, PII dropped + salted email hash, exploded hosts). |
| **Silver → Gold Glue job** (`src/transform/glue/silver_to_gold.py`) | FR5 | Builds the 6 metric tables (`gold_*`), joining bookings⋈spend on `booking_created_date`+`channel`. |
| **Streamlit dashboard** (`src/dashboard/`) | FR6 | 6 metric tabs (KPIs, charts, tables) reading `gold_*` via Athena; validated dataviz palette. See its [README](src/dashboard/README.md). |
| **Terraform** (`infra/terraform`) | FR3/FR4 | KMS CMK, S3 (landing/bronze/silver/gold/artifacts, SSE-KMS), Secrets Manager, SQS DLQ, Lambda + HTTP API Gateway, 4 Glue jobs + catalog DB, least-privilege IAM. |

**Not yet built** (Phase 6): orchestration (EventBridge → Step Functions),
ECS Fargate hosting for the dashboard, GitHub CI/CD, and the WHY video.

## Layout

```
src/ingestion/                # Phase 3 (FR1/FR2 → Bronze)
  webhook_receiver/           # FR1 Lambda (handler, signature, config)
  glue/                       # spend_ingest, invitees→bronze + common/ helpers
src/transform/glue/           # Phase 4 (FR3/FR5 → Silver/Gold)
  transform_common/           # shared helpers (config, logic, session, delta_io)
  bronze_to_silver.py         # Silver transforms
  silver_to_gold.py           # the 6 Gold metrics
src/dashboard/                # Phase 5 (FR6): Streamlit + Athena + Altair
scripts/                      # seed_synthetic_bookings.py (dev seed tool)
infra/terraform/              # full stack (see its README)
tests/unit/                   # pure-logic + handler + dashboard tests (no Spark)
tests/spark/                  # PySpark transform tests (skip if PySpark absent)
tests/fixtures/               # sample webhook + spend payloads
```

## Develop & test

```bash
python -m venv .venv && . .venv/Scripts/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest tests/unit                     # fast, no Spark/AWS/network

# optional: the PySpark transform tests (needs Java 17/21)
pip install -r requirements-spark.txt
pytest                                # runs unit + tests/spark
```

The unit tests cover signature verification, webhook routing/landing/DLQ,
event-type config drift, spend/invitee parsing, and the pure transform logic —
**no** AWS/network/Spark. The `tests/spark/` suite exercises every Silver
derivation and all 6 Gold metrics on a local Spark session (skips cleanly if
PySpark isn't installed).

## Deploy

See [`infra/terraform/README.md`](infra/terraform/README.md). In short:
`terraform apply` → send the `webhook_url` output to an SME to create the
Calendly subscription → store the returned signing key in Secrets Manager →
run the spend backfill once.
