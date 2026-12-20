"""T-C: which listed entries stage 1 of ``a21-probe`` reads (A21c, plan §17.2): published and hidden entries with a
table at a plain ``https`` address, best resource first. Rows invented; read inside the test's transaction."""

from __future__ import annotations

import json

import psycopg

from earthx.discovery.table_trial_probe import read_candidates
from tests.integration.listed_rows import insert_row


def _entry(conn: psycopg.Connection, dataset_id: str, resources: list[dict], state: str = "published") -> None:
    insert_row(conn, dataset_id, state=state)
    conn.execute("UPDATE public.earthx_listed_entry SET content = content || jsonb_build_object("
                 "'earthx:distributions', %s::jsonb) WHERE dataset_id = %s", (json.dumps(resources), dataset_id))


def test_tables_of_published_and_hidden_entries_are_read_best_first(conn: psycopg.Connection) -> None:
    _entry(conn, "t-pub", [{"format": "JSON", "href": "https://stat.example.org/a.json"},
                           {"format": "CSV", "href": "https://stat.example.org/a.csv"},
                           {"format": "GeoJSON", "href": "https://stat.example.org/a.geojson"}])
    _entry(conn, "t-hidden", [{"media_type": "text/csv", "href": "https://stat.example.org/b"}], state="not_geodata")
    _entry(conn, "t-http", [{"format": "CSV", "href": "http://stat.example.org/c.csv"}])
    _entry(conn, "t-review", [{"format": "CSV", "href": "https://stat.example.org/d.csv"}], state="in_review")
    _entry(conn, "t-pdf", [{"format": "PDF", "href": "https://stat.example.org/e.pdf"}])
    found = {c.dataset_id: c for c in read_candidates(conn) if c.dataset_id.startswith("t-")}
    assert sorted(found) == ["t-hidden", "t-pub"]
    assert [r["format"] for r in found["t-pub"].resources] == ["CSV", "JSON"]
    assert found["t-hidden"].state == "not_geodata"
