"""``--key value`` argument resolver that works in AWS Glue and locally.

Self-contained copy of the ingestion helper (per the per-artifact convention).
"""

from __future__ import annotations

import sys
from typing import Iterable


def resolve_options(
    argv: list[str] | None,
    required: Iterable[str],
    optional: dict[str, str] | None = None,
) -> dict[str, str]:
    """Resolve ``--key value`` options from argv (defaults to ``sys.argv``)."""
    argv = list(sys.argv if argv is None else argv)
    optional = optional or {}

    parsed: dict[str, str] = {}
    i = 0
    while i < len(argv):
        token = argv[i]
        if token.startswith("--"):
            key = token[2:]
            if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
                parsed[key] = argv[i + 1]
                i += 2
                continue
            parsed[key] = "true"
        i += 1

    resolved: dict[str, str] = {}
    for key in required:
        if key not in parsed:
            raise KeyError(f"missing required job argument: --{key}")
        resolved[key] = parsed[key]
    for key, default in optional.items():
        resolved[key] = parsed.get(key, default)
    return resolved
