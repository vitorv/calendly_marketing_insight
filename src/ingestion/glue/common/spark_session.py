"""SparkSession factory configured for Delta Lake on S3.

Works both inside AWS Glue (launch the job with the ``--datalake-formats delta``
parameter so the Delta jars are on the classpath) and locally for development
(``pip install pyspark delta-spark``). The Delta SQL extension + catalog config
below is what turns ``format("delta")`` reads/writes and ``MERGE INTO`` on.
"""

from __future__ import annotations

from pyspark.sql import SparkSession


def build_spark_session(app_name: str) -> SparkSession:
    """Return a Delta-enabled SparkSession (idempotent get-or-create)."""
    builder = (
        SparkSession.builder.appName(app_name)
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        # Safer schema handling for evolving Bronze payloads.
        .config("spark.databricks.delta.schema.autoMerge.enabled", "true")
    )
    return builder.getOrCreate()
