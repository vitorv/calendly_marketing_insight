"""Test configuration.

Puts the deployment source roots on ``sys.path`` so imports resolve exactly as
they do in the deployed artifacts:

* ``src/ingestion/webhook_receiver`` -> Lambda zip root (``import handler`` etc.)
* ``src/ingestion/glue``             -> ingestion --extra-py-files (``import common.*``)
* ``src/transform/glue``             -> transform --extra-py-files
                                        (``import transform_common.*``, job modules)

The two Glue artifacts deliberately name their shared package differently
(``common`` vs ``transform_common``) so all copies can coexist in one pytest
process and the config-drift test can compare them.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WEBHOOK_DIR = REPO_ROOT / "src" / "ingestion" / "webhook_receiver"
GLUE_DIR = REPO_ROOT / "src" / "ingestion" / "glue"
TRANSFORM_GLUE_DIR = REPO_ROOT / "src" / "transform" / "glue"
DASHBOARD_DIR = REPO_ROOT / "src" / "dashboard"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Each artifact's modules go on sys.path as they are at deploy time. Module names
# are kept collision-free across artifacts (the Lambda uses `config`; the
# dashboard uses `settings`; the two Glue libs use `common` vs `transform_common`).
for path in (str(WEBHOOK_DIR), str(GLUE_DIR), str(TRANSFORM_GLUE_DIR), str(DASHBOARD_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES


def load_fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def load_json():
    return load_fixture


@pytest.fixture(scope="session")
def spark():
    """A local SparkSession for transform tests.

    Skips the whole test cleanly if PySpark isn't installed or a session can't
    start (e.g. no JVM), so the default `pip install -r requirements-dev.txt`
    (no PySpark) still yields a green run — the Spark tests just skip.
    """
    pytest.importorskip("pyspark", reason="PySpark not installed (see requirements-spark.txt)")

    # Spark launches Python workers as `python3` by default; on Windows point it
    # at the current interpreter so the workers start.
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

    from pyspark.sql import SparkSession

    try:
        session = (
            SparkSession.builder.master("local[1]")
            .appName("phase4-tests")
            .config("spark.sql.session.timeZone", "UTC")
            .config("spark.sql.shuffle.partitions", "1")
            .config("spark.ui.enabled", "false")
            .getOrCreate()
        )
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"could not start Spark: {exc}")

    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()
