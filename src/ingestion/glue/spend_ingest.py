"""Glue job: marketing spend (public S3) -> ``bronze.spend`` Delta (FR2).

Reads ``file_index.json`` from the public ``dea-data-bucket`` to discover files
dynamically (never hard-codes dates), then ingests either the latest 30-day
snapshot (daily path) or a backfill range, and writes raw rows to the Bronze
Delta table with lineage columns.

Idempotency / failure-reload
----------------------------
Every run stamps rows with ``ingest_date`` = today (the ingestion day, not the
spend day). The Delta write uses ``replaceWhere ingest_date = <today>`` so a
re-run of the same day replaces rather than duplicates — safe to retry from
Step Functions. Bronze stays raw and append-friendly across days; Silver dedupes
the snapshot overlap on ``(spend_date, channel)`` keeping the newest source_file.

Job parameters (``--key value``)
--------------------------------
* ``--bronze_path``   (required) s3://.../bronze/spend
* ``--mode``          latest | backfill | all   (default: latest)
* ``--start_date``    YYYY-MM-DD (backfill only)
* ``--end_date``      YYYY-MM-DD (backfill only)
* ``--glue_database`` optional; when set, registers an external Delta table

Run in Glue with job parameter ``--datalake-formats delta``.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from pyspark.sql import SparkSession
from pyspark.sql import types as T

# Absolute imports: Glue receives the `common` package via --extra-py-files
# (glue_libs.zip); tests/conftest.py puts src/ingestion/glue on sys.path so the
# same imports resolve locally.
from common import spend as spend_helpers
from common.config import BRONZE_SPEND_TABLE
from common.job_args import resolve_options
from common.spark_session import build_spark_session

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("spend_ingest")

BRONZE_SPEND_SCHEMA = T.StructType(
    [
        T.StructField("spend_date_raw", T.StringType(), True),
        T.StructField("channel", T.StringType(), True),
        T.StructField("spend", T.DoubleType(), True),
        T.StructField("source_file", T.StringType(), True),
        T.StructField("ingested_at", T.TimestampType(), True),
        T.StructField("ingest_date", T.DateType(), True),
    ]
)


def collect_rows(mode: str, start_date, end_date, ingested_at) -> list[dict]:
    """Fetch + normalize spend rows for the selected files (pure of Spark)."""
    files = spend_helpers.fetch_file_index()
    selected = spend_helpers.select_files(files, mode, start_date, end_date)
    logger.info("Selected %d spend file(s): %s", len(selected), selected)

    rows: list[dict] = []
    for filename in selected:
        records = spend_helpers.fetch_spend_file(filename)
        rows.extend(spend_helpers.normalize_records(records, filename, ingested_at))
    logger.info("Normalized %d spend rows from %d file(s)", len(rows), len(selected))
    return rows


def write_bronze(spark: SparkSession, rows: list[dict], bronze_path: str, ingest_date) -> int:
    """Write rows to the Bronze Delta table, replacing today's ingest partition."""
    if not rows:
        logger.warning("No spend rows to write; skipping Delta write")
        return 0

    df = spark.createDataFrame(rows, schema=BRONZE_SPEND_SCHEMA)
    (
        df.write.format("delta")
        .mode("overwrite")
        .option("replaceWhere", f"ingest_date = '{ingest_date}'")
        .partitionBy("ingest_date")
        .save(bronze_path)
    )
    logger.info("Wrote %d rows to %s (ingest_date=%s)", len(rows), bronze_path, ingest_date)
    return len(rows)


def register_catalog_table(spark: SparkSession, database: str, bronze_path: str) -> None:
    """Best-effort registration of the Delta location as an external table."""
    try:
        spark.sql(f"CREATE DATABASE IF NOT EXISTS {database}")
        spark.sql(
            f"CREATE TABLE IF NOT EXISTS {database}.{BRONZE_SPEND_TABLE} "
            f"USING DELTA LOCATION '{bronze_path}'"
        )
        logger.info("Registered %s.%s -> %s", database, BRONZE_SPEND_TABLE, bronze_path)
    except Exception:  # noqa: BLE001 - catalog registration must not fail ingestion
        logger.exception("Catalog registration failed (non-fatal)")


def run(argv: list[str] | None = None) -> int:
    opts = resolve_options(
        argv,
        required=["bronze_path"],
        optional={"mode": "latest", "start_date": "", "end_date": "", "glue_database": ""},
    )

    start_date = (
        datetime.strptime(opts["start_date"], "%Y-%m-%d").date() if opts["start_date"] else None
    )
    end_date = (
        datetime.strptime(opts["end_date"], "%Y-%m-%d").date() if opts["end_date"] else None
    )
    ingested_at = datetime.now(timezone.utc)
    ingest_date = ingested_at.date()

    rows = collect_rows(opts["mode"], start_date, end_date, ingested_at)

    spark = build_spark_session("bronze-spend-ingest")
    try:
        written = write_bronze(spark, rows, opts["bronze_path"], ingest_date)
        if written and opts["glue_database"]:
            register_catalog_table(spark, opts["glue_database"], opts["bronze_path"])
        return written
    finally:
        spark.stop()


if __name__ == "__main__":
    run()
