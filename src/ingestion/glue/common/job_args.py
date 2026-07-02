"""Tiny arg resolver that works both in AWS Glue and locally.

AWS Glue passes job parameters as ``--KEY value`` on ``sys.argv`` and provides
``awsglue.utils.getResolvedOptions``. Locally (and in unit tests) awsglue is not
installed, so we fall back to a plain ``--KEY value`` scan of ``argv``. Keeping
this here means the job modules stay import-clean off-cluster.
"""

from __future__ import annotations

import sys
from typing import Iterable


def resolve_options(
    argv: list[str] | None,
    required: Iterable[str],
    optional: dict[str, str] | None = None,
) -> dict[str, str]:
    """Resolve ``--key value`` options.

    Args:
        argv: Argument list (defaults to ``sys.argv``).
        required: Keys that must be present (raises ``KeyError`` if missing).
        optional: Mapping of optional key -> default value.

    Returns:
        Dict of resolved option values.
    """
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
            parsed[key] = "true"  # bare flag
        i += 1

    resolved: dict[str, str] = {}
    for key in required:
        if key not in parsed:
            raise KeyError(f"missing required job argument: --{key}")
        resolved[key] = parsed[key]
    for key, default in optional.items():
        resolved[key] = parsed.get(key, default)
    return resolved
