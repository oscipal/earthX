"""T-C: which listed entries stage 1 of ``a21-probe`` reads (A21c, plan §17.2): published and hidden entries with a
table at a plain ``https`` address, best resource first. Rows invented; read inside the test's transaction."""

from __future__ import annotations

import json

import psycopg

from earthx.discovery.table_trial_probe import bfs_resources, office_publishers, read_candidates
from tests.integration.listed_rows import insert_row


def _entry(conn: psycopg.Connection, dataset_id: str, resources: list[dict], state: str = "published",
           publisher: str = "Any Office") -> None:
    insert_row(conn, dataset_id, state=state, publisher=publisher)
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


def test_the_publishers_at_the_hosts_of_offices_are_counted_as_they_are_spelt(conn: psycopg.Connection) -> None:
    # Only rows of the test; the host of an office is matched exactly, another host is not counted.
    for n in range(3):
        _entry(conn, f"t-nrw-{n}", [{"format": "CSV", "href": f"https://www.landesdatenbank.nrw.de/t{n}.csv"}],
               state="not_geodata", publisher="Test-Amt NRW")
    _entry(conn, "t-nrw-x", [{"format": "PDF", "href": "https://www.landesdatenbank.nrw.de/x.pdf"}],
           publisher="Zweites Test-Amt")
    _entry(conn, "t-other", [{"format": "CSV", "href": "https://stat.example.org/t.csv"}], publisher="Elsewhere")
    found = office_publishers(conn)["www.landesdatenbank.nrw.de"]
    assert ["Test-Amt NRW", 3] in found and ["Zweites Test-Amt", 1] in found
    assert not any(name == "Elsewhere" for names in office_publishers(conn).values() for name, _ in names)


def test_the_resources_of_the_bfs_are_counted_by_format_and_extension(conn: psycopg.Connection) -> None:
    before = {(fmt, ext): n for fmt, ext, n in bfs_resources(conn)}
    _entry(conn, "t-bfs-1", [{"format": "PC-Axis", "href": "https://bfs.example.org/a.px"},
                             {"format": "", "href": "https://bfs.example.org/b?x=1"}],
           publisher="Bundesamt für Statistik BFS")
    after = {(fmt, ext): n for fmt, ext, n in bfs_resources(conn)}
    assert after.get(("PCAXIS", "px"), 0) - before.get(("PCAXIS", "px"), 0) == 1
    assert after.get(("-", "-"), 0) - before.get(("-", "-"), 0) == 1
