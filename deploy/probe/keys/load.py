"""The item of the one scene of ``probe-keyed`` into pgstac (M5-47; docs/plans/m5/m5-47-kacheln-mit-key.md §4.3).

    python load.py <item.json>

The step ``load-keyed`` runs it after ``catalog-load``, in the network of the probe, with the copy of the catalogue at
``/app/catalog`` and the pass file of the probe. It writes through the same function a harvest does, which refuses an
entry that is not materialized, and asks no source. Prints counts only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import psycopg

from earthx.catalog.datasets import registry
from earthx.catalog.pgstac import upsert_items

DATASET = "probe-keyed"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: load.py <item.json>", file=sys.stderr)
        return 2
    item = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    if item.get("collection") != DATASET:
        raise SystemExit(f"load-keyed: the item is not one of {DATASET}")
    with psycopg.connect() as conn:
        count = upsert_items(conn, registry().get(DATASET), [item])
    print(f"load-keyed: {count} item of {DATASET} in pgstac")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
