"""Test configuration.

Puts the two deployment source roots on ``sys.path`` so imports resolve exactly
as they do in the deployed artifacts:

* ``src/ingestion/webhook_receiver`` -> Lambda zip root (``import handler`` etc.)
* ``src/ingestion/glue``             -> Glue --extra-py-files root (``import common.*``)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WEBHOOK_DIR = REPO_ROOT / "src" / "ingestion" / "webhook_receiver"
GLUE_DIR = REPO_ROOT / "src" / "ingestion" / "glue"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

for path in (str(WEBHOOK_DIR), str(GLUE_DIR)):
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
