"""Glue job: Silver -> Gold (FR5) — the six business-metric tables.

Builds the Gold aggregates from Silver (data_model.md §4). The booking<->spend
join rule is ``booking_created_date == spend_date AND channel == spend.channel``.

Tables produced:
* ``gold_daily_calls_by_source``     (1.1) day x source -> bookings
* ``gold_cpb_by_channel``            (1.2) channel -> total_spend, total_bookings, cpb
* ``gold_bookings_trend``            (1.3) day x source -> bookings, cumulative, iso_week
* ``gold_channel_attribution``       (1.4) source x campaign -> bookings, spend, cpb, rank
* ``gold_volume_by_timeslot``        (1.5) hour x day_of_week x source -> bookings
* ``gold_meeting_load_per_employee`` (1.6) employee -> meetings, weeks, avg/week

Each table is a full overwrite (recomputed from Silver every run).

Job parameters (``--key value``)
--------------------------------
* ``--silver_path``   (required) s3://.../silver
* ``--gold_path``     (required) s3://.../gold
* ``--glue_database`` optional; registers the Gold tables when set

Run in Glue with ``--datalake-formats delta`` and ``--enable-glue-datacatalog``.
"""

from __future__ import annotations

import logging
from itertools import chain

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from transform_common.config import (
    GOLD_BOOKINGS_TREND,
    GOLD_CHANNEL_ATTRIBUTION,
    GOLD_CPB_BY_CHANNEL,
    GOLD_DAILY_CALLS_BY_SOURCE,
    GOLD_MEETING_LOAD_PER_EMPLOYEE,
    GOLD_VOLUME_BY_TIMESLOT,
    UNATTRIBUTED,
)
from transform_common.delta_io import register_table, write_delta
from transform_common.job_args import resolve_options
from transform_common.spark_session import build_spark_session

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("silver_to_gold")

_DOW_INDEX = {
    "Monday": 1, "Tuesday": 2, "Wednesday": 3, "Thursday": 4,
    "Friday": 5, "Saturday": 6, "Sunday": 7,
}


def _iso_week(date_col):
    """ISO-ish week label, e.g. ``2026-W27`` (year + zero-padded ISO week number)."""
    return F.concat(
        F.year(date_col).cast("string"),
        F.lit("-W"),
        F.lpad(F.weekofyear(date_col).cast("string"), 2, "0"),
    )


# --- 1.1 Daily calls booked by source ---------------------------------------

def build_daily_calls_by_source(bookings: DataFrame) -> DataFrame:
    return (
        bookings.groupBy("booking_created_date", "channel")
        .agg(F.count(F.lit(1)).alias("bookings"))
        .select(
            F.col("booking_created_date").alias("booking_date"),
            F.col("channel").alias("source"),
            "bookings",
        )
    )


# --- 1.2 Cost per booking by channel ----------------------------------------

def build_cpb_by_channel(bookings: DataFrame, spend: DataFrame) -> DataFrame:
    b = bookings.groupBy("channel").agg(F.count(F.lit(1)).alias("total_bookings"))
    s = spend.groupBy("channel").agg(F.sum("spend_usd").alias("total_spend"))
    return (
        b.join(s, "channel", "full_outer")
        .withColumn("total_bookings", F.coalesce("total_bookings", F.lit(0)))
        .withColumn("total_spend", F.coalesce("total_spend", F.lit(0).cast("decimal(18,2)")))
        .withColumn(
            "cpb",
            F.when(F.col("total_bookings") > 0, F.col("total_spend") / F.col("total_bookings")),
        )
    )


# --- 1.3 Bookings trend over time -------------------------------------------

def build_bookings_trend(bookings: DataFrame) -> DataFrame:
    daily = bookings.groupBy("booking_created_date", "channel").agg(
        F.count(F.lit(1)).alias("bookings")
    )
    running = (
        Window.partitionBy("channel")
        .orderBy("booking_created_date")
        .rowsBetween(Window.unboundedPreceding, Window.currentRow)
    )
    return daily.select(
        F.col("booking_created_date").alias("booking_date"),
        F.col("channel").alias("source"),
        "bookings",
        F.sum("bookings").over(running).alias("cumulative_bookings"),
        _iso_week(F.col("booking_created_date")).alias("iso_week"),
    )


# --- 1.4 Channel attribution -------------------------------------------------

def build_channel_attribution(bookings: DataFrame, spend: DataFrame) -> DataFrame:
    camp = bookings.withColumn(
        "campaign", F.coalesce("utm_campaign", "channel", F.lit(UNATTRIBUTED))
    )
    b = camp.groupBy(F.col("channel").alias("source"), "campaign").agg(
        F.count(F.lit(1)).alias("bookings")
    )
    s = spend.groupBy(F.col("channel").alias("spend_channel")).agg(
        F.sum("spend_usd").alias("spend")
    )
    joined = (
        b.join(s, b["source"] == s["spend_channel"], "left")
        .drop("spend_channel")
        .withColumn("spend", F.coalesce("spend", F.lit(0).cast("decimal(18,2)")))
        .withColumn(
            "cpb", F.when(F.col("bookings") > 0, F.col("spend") / F.col("bookings"))
        )
    )
    ranked = joined.withColumn(
        "rank", F.dense_rank().over(Window.orderBy(F.col("bookings").desc()))
    )
    return ranked


# --- 1.5 Booking volume by time slot / day of week --------------------------

def build_volume_by_timeslot(bookings: DataFrame) -> DataFrame:
    dow_map = F.create_map(
        *chain.from_iterable((F.lit(k), F.lit(v)) for k, v in _DOW_INDEX.items())
    )
    return (
        bookings.groupBy("meeting_dow", "meeting_hour", F.col("channel").alias("source"))
        .agg(F.count(F.lit(1)).alias("bookings"))
        .withColumn("dow_index", dow_map[F.col("meeting_dow")])
        .select("meeting_dow", "dow_index", "meeting_hour", "source", "bookings")
    )


# --- 1.6 Meeting load per employee ------------------------------------------

def build_meeting_load_per_employee(meeting_hosts: DataFrame) -> DataFrame:
    per_week = meeting_hosts.withColumn("iso_week", _iso_week(F.col("meeting_date"))).groupBy(
        "host_uri", "iso_week"
    ).agg(
        F.count(F.lit(1)).alias("meetings"),
        F.first("host_name", ignorenulls=True).alias("host_name"),
    )
    return (
        per_week.groupBy("host_uri")
        .agg(
            F.first("host_name", ignorenulls=True).alias("host_name"),
            F.sum("meetings").alias("total_meetings"),
            F.countDistinct("iso_week").alias("weeks"),
        )
        .withColumn(
            "avg_meetings_per_week",
            F.round(F.col("total_meetings") / F.col("weeks"), 2),
        )
    )


def run(argv: list[str] | None = None) -> None:
    opts = resolve_options(
        argv,
        required=["silver_path", "gold_path"],
        optional={"glue_database": ""},
    )
    silver = opts["silver_path"].rstrip("/")
    gold = opts["gold_path"].rstrip("/")

    spark = build_spark_session("silver-to-gold")
    try:
        bookings = spark.read.format("delta").load(f"{silver}/bookings")
        spend = spark.read.format("delta").load(f"{silver}/spend")
        hosts = spark.read.format("delta").load(f"{silver}/meeting_hosts")

        outputs = {
            GOLD_DAILY_CALLS_BY_SOURCE: build_daily_calls_by_source(bookings),
            GOLD_CPB_BY_CHANNEL: build_cpb_by_channel(bookings, spend),
            GOLD_BOOKINGS_TREND: build_bookings_trend(bookings),
            GOLD_CHANNEL_ATTRIBUTION: build_channel_attribution(bookings, spend),
            GOLD_VOLUME_BY_TIMESLOT: build_volume_by_timeslot(bookings),
            GOLD_MEETING_LOAD_PER_EMPLOYEE: build_meeting_load_per_employee(hosts),
        }
        for table, df in outputs.items():
            write_delta(df, f"{gold}/{table}")
            if opts["glue_database"]:
                register_table(spark, opts["glue_database"], table, f"{gold}/{table}")
        logger.info("Gold write complete: %d tables", len(outputs))
    finally:
        spark.stop()


if __name__ == "__main__":
    run()
