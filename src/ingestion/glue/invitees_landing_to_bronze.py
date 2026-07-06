"""Glue job: landed webhook JSON -> ``bronze.calendly_invitees`` Delta (FR1/FR3).

The webhook receiver Lambda lands each accepted ``invitee.created`` delivery as a
raw JSON object under ``<landing>/invitees/channel=.../ingest_date=YYYY-MM-DD/<uuid>.json``.
This micro-batch job folds one landing partition into the Bronze Delta table,
preserving the raw payload for replay and parsing only the minimal Bronze
columns (data_model.md §2). Silver does the real flattening.

Idempotency / failure-reload
----------------------------
Bronze is append-only and keyed on ``invitee_uri``. The write is a Delta
``MERGE ... WHEN NOT MATCHED INSERT`` so replays (Calendly retries, Lambda DLQ
replays, or a full re-run of a landing partition) never double-insert a booking.

Job parameters (``--key value``)
--------------------------------
* ``--landing_path``  (required) s3://.../landing/invitees
* ``--bronze_path``   (required) s3://.../bronze/calendly_invitees
* ``--ingest_date``   YYYY-MM-DD landing partition to process (default: today, UTC)
* ``--glue_database`` optional; when set, registers an external Delta table

Run in Glue with job parameter ``--datalake-formats delta``.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql import types as T

# Absolute imports: Glue receives the `common` package via --extra-py-files
# (glue_libs.zip); tests/conftest.py puts src/ingestion/glue on sys.path so the
# same imports resolve locally.
from common.config import BRONZE_INVITEES_TABLE
from common.invitees import InviteeParseError, parse_bronze_row
from common.job_args import resolve_options
from common.spark_session import build_spark_session

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("invitees_landing_to_bronze")

# Struct returned by the parsing UDF (raw_payload is added separately).
_PARSED_SCHEMA = T.StructType(
    [
        T.StructField("webhook_event", T.StringType(), True),
        T.StructField("webhook_created_at", T.StringType(), True),
        T.StructField("event_type_uri", T.StringType(), True),
        T.StructField("invitee_uri", T.StringType(), True),
    ]
)


def _parse_safe(raw_payload: str):
    """UDF body: parse a landed object, returning None on unusable input."""
    try:
        row = parse_bronze_row(raw_payload)
    except InviteeParseError:
        return None
    return (
        row["webhook_event"],
        row["webhook_created_at"],
        row["event_type_uri"],
        row["invitee_uri"],
    )


def landing_glob_has_files(spark: SparkSession, landing_glob: str) -> bool:
    """True if at least one object matches the landing glob.

    ``spark.read.text`` raises ``AnalysisException: Path does not exist`` when the
    glob resolves to nothing — e.g. an empty landing zone before the first booking
    lands, or a scheduled run for a day with no bookings. We probe with the Hadoop
    FileSystem first so that case is a clean no-op instead of a job failure (which
    would otherwise fire an SNS alert on every scheduled run). ``globStatus``
    returns null/empty for a non-existent path rather than raising.
    """
    jvm = spark.sparkContext._jvm
    hadoop_conf = spark.sparkContext._jsc.hadoopConfiguration()
    path = jvm.org.apache.hadoop.fs.Path(landing_glob)
    fs = path.getFileSystem(hadoop_conf)
    statuses = fs.globStatus(path)
    return statuses is not None and len(statuses) > 0


def build_bronze_frame(spark: SparkSession, landing_glob: str, ingest_date):
    """Read landed JSON files and shape them into the Bronze frame."""
    parse_udf = F.udf(_parse_safe, _PARSED_SCHEMA)

    raw = (
        spark.read.option("wholetext", "true")
        .text(landing_glob)
        .withColumnRenamed("value", "raw_payload")
    )

    parsed = (
        raw.withColumn("parsed", parse_udf(F.col("raw_payload")))
        .filter(F.col("parsed").isNotNull())
        .select(
            "raw_payload",
            F.col("parsed.webhook_event").alias("webhook_event"),
            F.to_timestamp(F.col("parsed.webhook_created_at")).alias("webhook_created_at"),
            F.col("parsed.event_type_uri").alias("event_type_uri"),
            F.col("parsed.invitee_uri").alias("invitee_uri"),
        )
        .withColumn("received_at", F.current_timestamp())
        .withColumn("ingest_date", F.lit(str(ingest_date)).cast(T.DateType()))
        # Idempotency guard: if the same invitee is landed twice in one batch,
        # keep a single row before the MERGE.
        .dropDuplicates(["invitee_uri"])
    )
    return parsed


def merge_into_bronze(spark: SparkSession, src, bronze_path: str) -> None:
    """Append-only idempotent MERGE on ``invitee_uri``."""
    from delta.tables import DeltaTable

    if DeltaTable.isDeltaTable(spark, bronze_path):
        target = DeltaTable.forPath(spark, bronze_path)
        (
            target.alias("t")
            .merge(src.alias("s"), "t.invitee_uri = s.invitee_uri")
            .whenNotMatchedInsertAll()
            .execute()
        )
        logger.info("MERGEd landing batch into existing Bronze at %s", bronze_path)
    else:
        (
            src.write.format("delta")
            .mode("append")
            .partitionBy("ingest_date")
            .save(bronze_path)
        )
        logger.info("Initialized Bronze Delta table at %s", bronze_path)


def register_catalog_table(spark: SparkSession, database: str, bronze_path: str) -> None:
    try:
        spark.sql(f"CREATE DATABASE IF NOT EXISTS {database}")
        spark.sql(
            f"CREATE TABLE IF NOT EXISTS {database}.{BRONZE_INVITEES_TABLE} "
            f"USING DELTA LOCATION '{bronze_path}'"
        )
        logger.info("Registered %s.%s -> %s", database, BRONZE_INVITEES_TABLE, bronze_path)
    except Exception:  # noqa: BLE001
        logger.exception("Catalog registration failed (non-fatal)")


def run(argv: list[str] | None = None) -> None:
    opts = resolve_options(
        argv,
        required=["landing_path", "bronze_path"],
        optional={"ingest_date": "", "glue_database": ""},
    )
    ingest_date = (
        datetime.strptime(opts["ingest_date"], "%Y-%m-%d").date()
        if opts["ingest_date"]
        else datetime.now(timezone.utc).date()
    )
    landing_base = opts["landing_path"].rstrip("/")
    landing_glob = f"{landing_base}/channel=*/ingest_date={ingest_date}/*.json"
    logger.info("Reading landing objects from %s", landing_glob)

    spark = build_spark_session("bronze-invitees-fold")
    try:
        # Probe first: an empty/absent landing path makes spark.read.text raise
        # rather than return an empty frame, so guard before reading.
        if not landing_glob_has_files(spark, landing_glob):
            logger.warning("No landing objects match %s; nothing to do", landing_glob)
            return
        src = build_bronze_frame(spark, landing_glob, ingest_date)
        count = src.count()
        if count == 0:
            logger.warning("No landed objects for ingest_date=%s; nothing to do", ingest_date)
            return
        logger.info("Folding %d landed booking(s) into Bronze", count)
        merge_into_bronze(spark, src, opts["bronze_path"])
        if opts["glue_database"]:
            register_catalog_table(spark, opts["glue_database"], opts["bronze_path"])
    finally:
        spark.stop()


if __name__ == "__main__":
    run()
