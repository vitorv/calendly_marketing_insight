"""Delta write + Glue Catalog registration helpers shared by the transform jobs.

``delta`` is imported lazily inside functions so the transform modules can be
imported (and their builder functions unit-tested) without the Delta package.
"""

from __future__ import annotations

import logging

from pyspark.sql import DataFrame, SparkSession

logger = logging.getLogger("delta_io")


def write_delta(df: DataFrame, path: str, partition_by: list[str] | None = None) -> None:
    """Full-overwrite write of a Delta table (Silver/Gold are recomputed each run)."""
    writer = df.write.format("delta").mode("overwrite").option("overwriteSchema", "true")
    if partition_by:
        writer = writer.partitionBy(*partition_by)
    writer.save(path)


def register_table(spark: SparkSession, database: str, table: str, path: str) -> None:
    """Best-effort external-table registration in the Glue Data Catalog.

    Requires the Glue database to have a ``location_uri`` (see known-issue #1) —
    otherwise ``CREATE TABLE ... USING DELTA LOCATION`` fails to resolve a path.
    Non-fatal: registration must never fail the transform (Delta on S3 is the
    source of truth).
    """
    try:
        spark.sql(f"CREATE DATABASE IF NOT EXISTS {database}")
        spark.sql(f"CREATE TABLE IF NOT EXISTS {database}.{table} USING DELTA LOCATION '{path}'")
        logger.info("Registered %s.%s -> %s", database, table, path)
    except Exception:  # noqa: BLE001
        logger.exception("Catalog registration failed for %s (non-fatal)", table)
