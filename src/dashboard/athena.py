"""Athena access layer (PyAthena → pandas). Streamlit-free so it stays testable.

Uses the default AWS credential chain (locally: your configured CLI creds; on
ECS: the task role). Caching is applied by the app via ``st.cache_data``.
"""

from __future__ import annotations

import pandas as pd

import settings

_conn = None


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
    return _connection().cursor().execute(sql).as_pandas()
