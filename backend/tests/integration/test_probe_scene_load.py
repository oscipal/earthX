"""The item of the one scene of ``probe-keyed`` goes into pgstac as ``load-keyed`` puts it there (M5-47 plan §4.3).

Real Postgres; the collection and the item stay in a transaction that is rolled back.
"""

from __future__ import annotations

import json
from pathlib import Path

import psycopg

from earthx.catalog.datasets import CATALOG_DIR, read_registry
from earthx.catalog.pgstac import load_collection, upsert_items
from tests.test_deploy_probe import _keys_script


def test_the_item_of_the_probe_scene_loads_into_pgstac(tmp_path: Path, catalogue_loaded: None) -> None:
    """``load.py`` writes the item of ``prepare.py`` with :func:`upsert_items`, the function a harvest uses."""
    paths = [str(tmp_path / name) for name in ("catalog", "certs", "trust", "scene")]
    assert _keys_script("prepare").main([str(CATALOG_DIR), *paths]) == 0
    registry = read_registry(tmp_path / "catalog")
    entry = registry.get("probe-keyed")
    item = json.loads((tmp_path / "scene" / "item.json").read_text(encoding="utf-8"))
    with psycopg.connect() as conn:
        try:
            load_collection(conn, entry, registry.key_provider(entry))
            assert upsert_items(conn, entry, [item]) == 1
            found = conn.execute(
                "SELECT content->'assets'->'data'->>'href' FROM pgstac.items WHERE collection = %s AND id = %s",
                ("probe-keyed", item["id"]),
            ).fetchone()
            assert found == (item["assets"]["data"]["href"],)
        finally:
            conn.rollback()
