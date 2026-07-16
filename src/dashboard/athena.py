"""Athena access layer (PyAthena → pandas). Streamlit-free so it stays testable.

Uses the default AWS credential chain (locally: your configured CLI creds; on
ECS: the task role). Caching is applied by the app via ``st.cache_data``.
"""

from __future__ import annotations

from decimal import Decimal

import pandas as pd

import settings

_conn = None


def _coerce_decimals(df: pd.DataFrame) -> pd.DataFrame:
    """Convert Athena DECIMAL columns (returned as ``decimal.Decimal`` objects) to float.

    PandasCursor maps DECIMAL to Python ``Decimal``, leaving the column dtype
    ``object``. Altair then serializes those values as JSON *strings*, so a
    quantitative (``:Q``) encoding can't compute a scale domain or bar length —
    the chart renders empty (e.g. CPB / attribution). Coercing to float64 here,
    once, fixes every downstream chart. Nulls (e.g. CPB where bookings=0) become
    NaN, which Altair/Vega handle correctly.
    """
    for col in df.columns:
        if df[col].dtype == object:
            non_null = df[col].dropna()
            if len(non_null) and non_null.map(lambda v: isinstance(v, Decimal)).all():
                df[col] = df[col].astype("float64")
    return df


def _connection():
    global _conn
    if _conn is None:
        from pyathena import connect
        from pyathena.pandas.cursor import PandasCursor

        _conn = connect(
            s3_staging_dir=settings.ATHENA_S3_STAGING_DIR,
            region_name=settings.AWS_REGION,
            work_group=settings.ATHENA_WORKGROUP,
            cursor_class=PandasCursor,
        )
    return _conn


def run_query(sql: str) -> pd.DataFrame:
    """Execute SQL on Athena and return a pandas DataFrame (native PandasCursor)."""
    return _coerce_decimals(_connection().cursor().execute(sql).as_pandas())
