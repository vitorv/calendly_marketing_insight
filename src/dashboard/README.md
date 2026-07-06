# Dashboard — Streamlit over Gold via Athena (Phase 5, FR6)

Interactive dashboard for the six marketing metrics, reading the `gold_*` Delta
tables through Athena.

## Run locally
```bash
pip install -r src/dashboard/requirements.txt
# uses your AWS credential chain; override defaults as needed:
export GLUE_DATABASE=calendly_mktg
export AWS_REGION=us-east-1
export ATHENA_S3_STAGING_DIR=s3://<artifacts-bucket>/athena-results/
streamlit run src/dashboard/app.py
```
Opens at http://localhost:8501.

## What it shows (per `requirements.md`)
| Tab | Metric | Views |
| --- | --- | --- |
| 1.1 | Daily calls by source | line + table |
| 1.2 | Cost per booking by channel | KPIs, bar (labeled), sortable table |
| 1.3 | Bookings trend | daily line + cumulative area |
| 1.4 | Channel attribution | ranked bar + leaderboard table |
| 1.5 | Volume by time slot | hour×day heatmap, hour histogram, day-of-week donut |
| 1.6 | Meeting load per employee | KPIs, bar (avg/week), table |

## Design
Colors follow the validated categorical palette, **bound to the channel entity**
(Facebook=blue, YouTube=aqua, TikTok=yellow) so the channel filter never repaints
survivors. Every chart has a legend and/or direct labels plus a table view
(the relief rule for the lower-contrast slots). Time-slot heatmap uses a single
sequential blue ramp.

## Config (env vars)
`GLUE_DATABASE`, `AWS_REGION`, `ATHENA_S3_STAGING_DIR`, `ATHENA_WORKGROUP`,
`QUERY_CACHE_TTL_SECONDS`. Defaults target the dev deployment (see `settings.py`).

## Deploy
A `Dockerfile` is included for **ECS Fargate** (IAM task role, no static creds) —
the container build + ECS service are wired up in **Phase 6** (with CI/CD). No
credentials are baked into the image.

## Notes
- Data is empty until Gold is populated (live webhook, or the dev seed +
  transform jobs). The app degrades gracefully with an info message per tab.
- The Athena query layer (`athena.py`) and SQL (`queries.py`) are separate from
  the Streamlit UI so they stay unit-testable.
