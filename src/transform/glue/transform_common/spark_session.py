"""SparkSession factory configured for Delta Lake on S3 (transform jobs).

Self-contained copy of the ingestion helper (per the per-artifact convention).
The session timezone is pinned to **UTC** so that string timestamps parsed from
the payload are treated as UTC before we explicitly convert to the reporting
timezone for date/hour extraction (data_model.md §1.1).
"""

from __future__ import annotations

from pyspark.sql import SparkSession


def build_spark_session(app_name: str) -> SparkSession:
    """Return a Delta-enabled SparkSession (idempotent get-or-create), tz=UTC."""
    builder = (
        SparkSession.builder.appName(app_name)
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        .config("spark.sql.session.timeZone", "UTC")
    )
    return builder.getOrCreate()
