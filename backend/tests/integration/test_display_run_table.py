"""T-C: tables of statistics offices through the display step (A21c; plan §8.1–§8.3, §17, F30–F32).

The step probes a table with a ``HEAD``, writes the block and the request of its import with the country of the source,
and leaves the block unseen (no route before A21d). The gateway is faked; addresses lie under ``example.org``; a built
boundary set is put in by hand at a stand no ``boundaries.yaml`` names, inside the test's transaction.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from types import MappingProxyType

import psycopg
import pytest

from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_checks import due_blocks
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.catalog.table_imports import built_levels, request_table_import
from earthx.discovery.display_run import run_display, run_numbers, summary_text
from earthx.discovery.steering import Steering
from earthx.gateway import GatewayResponse
from tests.integration.listed_rows import insert_row

OFFICE = "Statistikamt Muster"
RULES = DisplayRules(paid_offer=False, statistics_publishers=(OFFICE,))
DAY = date(2026, 12, 20)
PROFILES = read_display_profiles()
COUNTRIES = {"src-1": "DE", "src-ch": "CH"}


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({"lic-k1": _term("lic-k1", "K1")})


@dataclass
class _Tables:
    status: int = 200
    content_type: str = "text/csv"
    asked: list[str] = field(default_factory=list)


def _open(tables: _Tables) -> Callable:
    @asynccontextmanager
    async def open_gateway(policy) -> AsyncIterator:
        class _Gateway:
            async def head(self, url: str, **_: object) -> GatewayResponse:
                assert url.split("/")[2] in policy.allowed_hosts
                tables.asked.append(url.rsplit("/", 1)[-1])
                return GatewayResponse(tables.status, {"etag": '"t1"', "content-type": tables.content_type,
                                                       "content-length": "4000"}, b"")

            async def get(self, url: str, **_: object) -> GatewayResponse:
                raise AssertionError("the step never reads a table: the import reads it once (F32)")

            def crawl_delay(self, host: str) -> None:
                return None

        yield _Gateway()

    return open_gateway


@pytest.fixture
def built(conn: psycopg.Connection) -> None:
    conn.execute(
        """
        INSERT INTO public.earthx_boundary_set (set_id, stand, source_id, country, level, source, layer, key_field,
            name_field, key_form, area_km2, licence_ref, attribution, status, built_sha256, pinned, areas, area_sum_km2,
            tiles, tiles_bytes, largest_tile_bytes, west, south, east, north, min_zoom, max_zoom, built_at)
        VALUES ('de-municipality', '2099-12-31', 'de-example', 'DE', 'municipality', 'https://boundaries.example.org/a',
            'layer', 'ars', 'gen', 'ars', 1000, 'lic-k1', 'Example', 'built', repeat('a', 64), false, 3, 1000,
            1, 100, 100, 5, 47, 15, 55, 0, 12, now())
        """
    )


def _entry(conn: psycopg.Connection, dataset_id: str, *, title: str = "Einwohner nach Gemeinden",
           state: str = "published", publisher: str = "Any Office", source_id: str = "src-1",
           resources: list[dict] | None = None) -> None:
    insert_row(conn, dataset_id, title=title, state=state, publisher=publisher, source_id=source_id)
    resources = resources or [{"format": "CSV", "href": f"https://stat.example.org/{dataset_id}.csv"}]
    conn.execute(
        "UPDATE public.earthx_listed_entry SET license_ref = 'lic-k1',"
        " content = content || jsonb_build_object('earthx:distributions', %s::jsonb) WHERE dataset_id = %s",
        (json.dumps(resources), dataset_id),
    )


def _run(conn: psycopg.Connection, tmp_path: Path, tables: _Tables, countries=COUNTRIES):
    return run_display(conn, rules=RULES, profiles=PROFILES, terms=TERMS, blocked=(), steering=Steering(), hosts={},
                       approvals=tmp_path, day=DAY, dry_run=False, open_gateway=_open(tables), countries=countries)


def _import(conn: psycopg.Connection, dataset_id: str) -> tuple | None:
    return conn.execute("SELECT status, country, host, version FROM public.earthx_table_import WHERE dataset_id = %s",
                        (dataset_id,)).fetchone()


def _block(conn: psycopg.Connection, dataset_id: str) -> tuple | None:
    return conn.execute("SELECT kind, art, state, artifact IS NOT NULL, boundary_set FROM public.earthx_listed_display"
                        " WHERE dataset_id = %s", (dataset_id,)).fetchone()


def test_a_table_with_a_level_is_probed_and_its_import_asked(conn, tmp_path, built) -> None:
    _entry(conn, "t-pub")
    _entry(conn, "t-hidden", state="not_geodata", publisher=OFFICE, title="Einwohner nach Gemeinden, 2024")
    tables = _Tables()
    run = _run(conn, tmp_path, tables)
    assert sorted(tables.asked) == ["t-hidden.csv", "t-pub.csv"]
    for dataset_id in ("t-pub", "t-hidden"):
        # Unseen until it has a set and a route (A21d); the worker reads the table in the scheme of Germany.
        assert _block(conn, dataset_id) == ("table", "table", "display_review", True, None)
        status, country, host, version = _import(conn, dataset_id)
        assert (status, country, host) == ("queued", "DE", "stat.example.org") and len(version) == 16
        assert conn.execute("SELECT outcome, reason FROM public.earthx_display_check WHERE dataset_id = %s"
                            " AND art = 'table'", (dataset_id,)).fetchone() == ("unchecked", "import_pending")
    numbers = run_numbers(run)
    assert numbers["tables"] == {"requested": 2} and numbers["blocks_made"] == {"table-file": 2}
    assert "Tabellen-Importe: {'requested': 2}" in summary_text(run)
    # The next run neither probes nor checks the table again: it waits for its import.
    again = _Tables()
    _run(conn, tmp_path, again)
    assert again.asked == []
    # Nor is it due: a block without a check of its own would hold the turn of the other blocks of its entry (A23).
    due = due_blocks(conn, RULES, datetime(2026, 12, 21, tzinfo=UTC))
    assert not [block for block in due if block.address.kind is DisplayKind.TABLE]


def test_tables_outside_the_scope_are_neither_probed_nor_written(conn, tmp_path, built) -> None:
    _entry(conn, "t-none", title="Haushalte insgesamt")
    _entry(conn, "t-district", title="Einwohner nach Kreisen")  # no set built for districts in this test
    _entry(conn, "t-ch", source_id="src-ch")
    _entry(conn, "t-library", state="not_geodata", publisher="Bibliothek Muster")
    _entry(conn, "t-map", state="not_geodata", publisher=OFFICE,
           resources=[{"format": "WMS", "href": "https://maps.example.org/wms?service=WMS"}])
    tables = _Tables()
    run = _run(conn, tmp_path, tables)
    assert tables.asked == []
    assert all(_block(conn, d) is None and _import(conn, d) is None
               for d in ("t-none", "t-district", "t-ch", "t-library", "t-map"))
    numbers = run_numbers(run)
    stops = {(s, p): n for s, p, n in numbers["queue"]["stops"]}
    assert stops[("no_level", "table-file")] >= 1 and stops[("no_boundaries", "table-file")] >= 2
    assert numbers["queue"]["tables_outside"]["not_statistics"] >= 1


def test_without_the_countries_of_the_sources_no_table_goes(conn, tmp_path, built) -> None:
    _entry(conn, "t-pub")
    tables = _Tables()
    _run(conn, tmp_path, tables, countries=None)
    assert tables.asked == [] and _block(conn, "t-pub") is None


@pytest.mark.parametrize(("status", "content_type", "reason"), [(200, "text/html", "not_a_table"), (404, "text/csv",
                                                                                                    "http_404")])
def test_a_page_or_a_missing_table_is_a_note_without_block(conn, tmp_path, built, status, content_type, reason) -> None:
    _entry(conn, "t-pub")
    _run(conn, tmp_path, _Tables(status=status, content_type=content_type))
    assert _block(conn, "t-pub") is None and _import(conn, "t-pub") is None
    assert conn.execute("SELECT outcome, reason FROM public.earthx_display_check WHERE dataset_id = 't-pub'"
                        " AND art = 'table'").fetchone() == ("noted", reason)


def test_the_levels_of_built_sets_are_what_a_table_can_match(conn, built) -> None:
    assert ("DE", "municipality") in built_levels(conn)
    conn.execute("UPDATE public.earthx_boundary_set SET status = 'pending', built_sha256 = NULL")
    assert built_levels(conn) == []


def test_a_request_is_new_kept_confirmed_or_renewed(conn) -> None:
    insert_row(conn, "t-req")
    values = {"source": "https://stat.example.org/t.csv", "host": "stat.example.org", "country": "DE"}
    assert request_table_import(conn, "t-req", version="aaaa0001", **values) == "requested"
    assert request_table_import(conn, "t-req", version="aaaa0001", **values) == "kept"
    # A new version right after the last request waits (MIN_DAYS_BETWEEN_VERSIONS).
    assert request_table_import(conn, "t-req", version="aaaa0002", **values) == "kept"
    conn.execute("UPDATE public.earthx_table_import SET status = 'done', outcome = 'failed',"
                 " check_reason = 'keys_unmatched', format = 'csv', checked_at = now() WHERE dataset_id = 't-req'")
    assert request_table_import(conn, "t-req", version="aaaa0001", **values) == "confirmed"
    conn.execute("UPDATE public.earthx_table_import SET checked_at = now() - interval '30 days'"
                 " WHERE dataset_id = 't-req'")
    assert request_table_import(conn, "t-req", version="aaaa0002", **values) == "requested"
    row = conn.execute("SELECT status, version, outcome, format, checked_at FROM public.earthx_table_import"
                       " WHERE dataset_id = 't-req'").fetchone()
    assert row == ("queued", "aaaa0002", None, None, None)


@pytest.mark.parametrize("country", ["", "de", "DEU"])
def test_a_request_without_a_country_code_is_refused(conn, country: str) -> None:
    insert_row(conn, "t-req")
    with pytest.raises(ValueError, match="ISO 3166-1"):
        request_table_import(conn, "t-req", version="aaaa0001", source="https://stat.example.org/t.csv",
                             host="stat.example.org", country=country)


def test_the_table_shows_only_with_its_set(conn) -> None:
    insert_row(conn, "t-shown")
    insert = ("INSERT INTO public.earthx_listed_display (dataset_id, kind, endpoint, version, artifact, checked_at,"
              " tier, state, approved_on, boundary_set, boundary_stand) VALUES ('t-shown', %s,"
              " 'https://stat.example.org/t.csv', 'aaaa0001', 'display/t-shown/aaaa0001/', now(), 'display', %s,"
              " '2026-12-20', %s, %s)")
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute(insert, ("table", "display_visible", None, None))
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute(insert, ("vector", "display_review", "de-municipality", "2025-12-31"))
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute(insert, ("table", "display_review", "de-municipality", None))
    conn.execute(insert, ("table", "display_visible", "de-municipality", "2025-12-31"))
