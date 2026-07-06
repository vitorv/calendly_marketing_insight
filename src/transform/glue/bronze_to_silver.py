"""Glue job: Bronze -> Silver (FR3).

Flattens, types, dedupes, and conforms the raw Bronze Delta tables into the
Silver tables defined in ``data_model.md`` §3:

* ``silver_bookings``       (grain: one invitee booking)
* ``silver_meeting_hosts``  (grain: meeting x host — exploded ``event_memberships``)
* ``silver_spend``          (grain: date x channel — deduped rolling snapshot)

Silver is a **full recompute** from Bronze (Bronze is the immutable replay
source), so every table is overwritten each run — idempotent and simple at this
data volume. PII (invitee name/email/phone) is dropped; only a salted email hash
is promoted.

Job parameters (``--key value``)
--------------------------------
* ``--bronze_invitees_path`` (required) s3://.../bronze/calendly_invitees
* ``--bronze_spend_path``    (required) s3://.../bronze/spend
* ``--silver_path``          (required) s3://.../silver   (base; per-table suffix appended)
* ``--email_hash_salt``      salt for the invitee email hash (default: dev placeholder)
* ``--glue_database``        optional; registers the Silver tables when set

Run in Glue with ``--datalake-formats delta`` and ``--enable-glue-datacatalog``.
"""

from __future__ import annotations

import logging
from itertools import chain

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

from transform_common.config import (
    EVENT_TYPE_TO_CHANNEL,
    REPORTING_TIMEZONE,
    SILVER_BOOKINGS,
    SILVER_MEETING_HOSTS,
    SILVER_SPEND,
)
from transform_common.delta_io import register_table, write_delta
from transform_common.job_args import resolve_options
from transform_common.spark_session import build_spark_session

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("bronze_to_silver")

# Partial schema of the raw webhook payload — only the fields Silver needs.
_HOST = T.StructType(
    [
        T.StructField("user", T.StringType()),
        T.StructField("user_email", T.StringType()),
        T.StructField("user_name", T.StringType()),
    ]
)
_SCHEDULED_EVENT = T.StructType(
    [
        T.StructField("uri", T.StringType()),
        T.StructField("event_type", T.StringType()),
        T.StructField("name", T.StringType()),
        T.StructField("start_time", T.StringType()),
        T.StructField("end_time", T.StringType()),
        T.StructField("event_memberships", T.ArrayType(_HOST)),
    ]
)
_TRACKING = T.StructType(
    [
        T.StructField("utm_source", T.StringType()),
        T.StructField("utm_medium", T.StringType()),
        T.StructField("utm_campaign", T.StringType()),
        T.StructField("utm_content", T.StringType()),
        T.StructField("utm_term", T.StringType()),
    ]
)
_PAYLOAD = T.StructType(
    [
        T.StructField("uri", T.StringType()),
        T.StructField("email", T.StringType()),
        T.StructField("status", T.StringType()),
        T.StructField("timezone", T.StringType()),
        T.StructField("created_at", T.StringType()),
        T.StructField("tracking", _TRACKING),
        T.StructField("scheduled_event", _SCHEDULED_EVENT),
    ]
)
WEBHOOK_SCHEMA = T.StructType(
    [
        T.StructField("event", T.StringType()),
        T.StructField("created_at", T.StringType()),
        T.StructField("payload", _PAYLOAD),
    ]
)

# Bronze invitees columns (see invitees_landing_to_bronze.py). Used to synthesize
# an empty frame when the table doesn't exist yet (no bookings landed).
_BRONZE_INVITEES_SCHEMA = T.StructType(
    [
        T.StructField("raw_payload", T.StringType()),
        T.StructField("webhook_event", T.StringType()),
        T.StructField("webhook_created_at", T.TimestampType()),
        T.StructField("event_type_uri", T.StringType()),
        T.StructField("invitee_uri", T.StringType()),
        T.StructField("received_at", T.TimestampType()),
        T.StructField("ingest_date", T.DateType()),
    ]
)


def load_bronze_invitees_or_empty(spark, path: str) -> DataFrame:
    """Load the Bronze invitees Delta table, or an empty frame with its schema.

    Before the first real booking lands, the invitees Delta table does not exist
    (invitees-bronze no-ops on an empty landing zone). Rather than fail the whole
    medallion run — which the ENABLED daily schedule would do every day and alert
    on — we substitute an empty frame so Silver/Gold recompute to empty-but-valid
    tables and the dashboard shows clean empty states until bookings arrive.
    """
    from delta.tables import DeltaTable

    if DeltaTable.isDeltaTable(spark, path):
        return spark.read.format("delta").load(path)
    logger.warning("Bronze invitees Delta table absent at %s; using empty frame (no bookings yet)", path)
    return spark.createDataFrame([], _BRONZE_INVITEES_SCHEMA)


def _parse_utc_ts(col):
    """Parse an ISO-8601 UTC string (``...THH:MM:SS[.ffffff]Z``) to a timestamp.

    Session tz is UTC, so the parsed value represents the correct instant; we
    drop sub-second precision (not needed for any metric).
    """
    cleaned = F.regexp_replace(col, "T", " ")
    cleaned = F.regexp_replace(cleaned, "(\\.[0-9]+)?Z?$", "")
    return F.to_timestamp(cleaned, "yyyy-MM-dd HH:mm:ss")


def _to_reporting(ts_col):
    """Shift a UTC timestamp to the reporting timezone's wall clock."""
    return F.from_utc_timestamp(ts_col, REPORTING_TIMEZONE)


def _channel_col(uri_col):
    pairs = list(chain.from_iterable((F.lit(k), F.lit(v)) for k, v in EVENT_TYPE_TO_CHANNEL.items()))
    return F.create_map(*pairs)[uri_col]


def parsed_invitees(bronze_invitees: DataFrame) -> DataFrame:
    """Parse raw payloads and dedupe to the latest delivery per invitee URI."""
    parsed = bronze_invitees.withColumn("p", F.from_json(F.col("raw_payload"), WEBHOOK_SCHEMA))
    window = Window.partitionBy("invitee_uri").orderBy(F.col("received_at").desc_nulls_last())
    return (
        parsed.withColumn("_rn", F.row_number().over(window))
        .filter(F.col("_rn") == 1)
        .drop("_rn")
    )


def build_silver_bookings(bronze_invitees: DataFrame, salt: str) -> DataFrame:
    """Build ``silver_bookings`` (one row per invitee booking)."""
    df = parsed_invitees(bronze_invitees)
    se = F.col("p.payload.scheduled_event")
    payload = F.col("p.payload")
    host = F.element_at(se.getField("event_memberships"), 1)

    event_type_uri = F.coalesce(se.getField("event_type"), F.col("event_type_uri"))
    booking_created_at = _parse_utc_ts(payload.getField("created_at"))
    meeting_start_at = _parse_utc_ts(se.getField("start_time"))
    meeting_end_at = _parse_utc_ts(se.getField("end_time"))
    email = payload.getField("email")

    return df.select(
        F.col("invitee_uri").alias("booking_id"),
        se.getField("uri").alias("event_uri"),
        _channel_col(event_type_uri).alias("channel"),
        event_type_uri.alias("event_type_uri"),
        se.getField("name").alias("event_name"),
        F.when(email.isNotNull() & (email != ""), F.sha2(F.concat(F.lit(salt), email), 256))
        .alias("invitee_email_hash"),
        booking_created_at.alias("booking_created_at"),
        F.to_date(_to_reporting(booking_created_at)).alias("booking_created_date"),
        meeting_start_at.alias("meeting_start_at"),
        meeting_end_at.alias("meeting_end_at"),
        F.to_date(_to_reporting(meeting_start_at)).alias("meeting_date"),
        F.hour(_to_reporting(meeting_start_at)).alias("meeting_hour"),
        F.date_format(_to_reporting(meeting_start_at), "EEEE").alias("meeting_dow"),
        ((F.unix_timestamp(meeting_end_at) - F.unix_timestamp(meeting_start_at)) / 60)
        .cast(T.IntegerType())
        .alias("duration_min"),
        payload.getField("status").alias("status"),
        payload.getField("timezone").alias("invitee_timezone"),
        host.getField("user_email").alias("host_email"),
        host.getField("user_name").alias("host_name"),
        host.getField("user").alias("host_uri"),
        F.col("p.payload.tracking.utm_source").alias("utm_source"),
        F.col("p.payload.tracking.utm_medium").alias("utm_medium"),
        F.col("p.payload.tracking.utm_campaign").alias("utm_campaign"),
        F.col("p.payload.tracking.utm_content").alias("utm_content"),
        F.col("p.payload.tracking.utm_term").alias("utm_term"),
    )


def build_silver_meeting_hosts(bronze_invitees: DataFrame) -> DataFrame:
    """Build ``silver_meeting_hosts`` by exploding ``event_memberships``."""
    df = parsed_invitees(bronze_invitees)
    se = F.col("p.payload.scheduled_event")
    meeting_start_at = _parse_utc_ts(se.getField("start_time"))
    exploded = df.select(
        F.col("invitee_uri").alias("booking_id"),
        se.getField("uri").alias("event_uri"),
        F.to_date(_to_reporting(meeting_start_at)).alias("meeting_date"),
        F.explode(se.getField("event_memberships")).alias("host"),
    )
    return exploded.select(
        "booking_id",
        "event_uri",
        "meeting_date",
        F.col("host.user").alias("host_uri"),
        F.col("host.user_name").alias("host_name"),
        F.col("host.user_email").alias("host_email"),
    )


def build_silver_spend(bronze_spend: DataFrame) -> DataFrame:
    """Build ``silver_spend``: typed + deduped to the newest snapshot per (date, channel)."""
    window = Window.partitionBy("spend_date", "channel").orderBy(F.col("source_file").desc_nulls_last())
    return (
        bronze_spend.withColumn("spend_date", F.to_date(F.col("spend_date_raw")))
        .withColumn("_rn", F.row_number().over(window))
        .filter(F.col("_rn") == 1)
        .select(
            "spend_date",
            "channel",
            F.col("spend").cast(T.DecimalType(10, 2)).alias("spend_usd"),
            "source_file",
        )
    )


def run(argv: list[str] | None = None) -> None:
    opts = resolve_options(
        argv,
        required=["bronze_invitees_path", "bronze_spend_path", "silver_path"],
        optional={"email_hash_salt": "dev-placeholder-salt", "glue_database": ""},
    )
    silver_base = opts["silver_path"].rstrip("/")
    paths = {
        SILVER_BOOKINGS: f"{silver_base}/bookings",
        SILVER_MEETING_HOSTS: f"{silver_base}/meeting_hosts",
        SILVER_SPEND: f"{silver_base}/spend",
    }

    spark = build_spark_session("bronze-to-silver")
    try:
        bronze_invitees = load_bronze_invitees_or_empty(spark, opts["bronze_invitees_path"])
        bronze_spend = spark.read.format("delta").load(opts["bronze_spend_path"])

        bookings = build_silver_bookings(bronze_invitees, opts["email_hash_salt"])
        hosts = build_silver_meeting_hosts(bronze_invitees)
        spend = build_silver_spend(bronze_spend)

        write_delta(bookings, paths[SILVER_BOOKINGS], partition_by=["booking_created_date"])
        write_delta(hosts, paths[SILVER_MEETING_HOSTS])
        write_delta(spend, paths[SILVER_SPEND])
        logger.info("Silver write complete")

        if opts["glue_database"]:
            for table, path in paths.items():
                register_table(spark, opts["glue_database"], table, path)
    finally:
        spark.stop()


if __name__ == "__main__":
    run()
