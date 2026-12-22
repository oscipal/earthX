"""T-C: tables of statistics offices through the display step (A21c; plan §8.1–§8.3, §17, F30–F32).

The step probes a table with a ``HEAD``, writes the block and the request of its import with the country of the source,
and leaves the block unseen (no route before A21d). The gateway is faked; addresses lie under ``example.org``; a built
boundary set is put in by hand at a stand no ``boundaries.yaml`` names, inside the test's transaction.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from types import MappingProxyType

import psycopg
import pytest

from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_checks import due_blocks, servable_blocks, servable_sql
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.catalog.table_imports import built_levels, request_table_import
from earthx.discovery.display_run import run_display, run_numbers, summary_text
from earthx.discovery.steering import Steering
from earthx.gateway import GatewayResponse, RobotsDisallowed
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
    #: Tables the robots.txt of their host refuses, and the fingerprint of each host's robots.txt (A3b F17).
    refuse: set[str] = field(default_factory=set)
    robots: dict[str, str] = field(default_factory=dict)
    #: The Crawl-delay the robots.txt of every host names.
    delay: float | None = None


def _open(tables: _Tables) -> Callable:
    @asynccontextmanager
    async def open_gateway(policy) -> AsyncIterator:
        class _Gateway:
            async def head(self, url: str, **_: object) -> GatewayResponse:
                assert url.split("/")[2] in policy.allowed_hosts
                tables.asked.append(url.rsplit("/", 1)[-1])
                if url.rsplit("/", 1)[-1] in tables.refuse:
                    raise RobotsDisallowed(host=url.split("/")[2], rule=("rule:root", "depth:0"))
                return GatewayResponse(tables.status, {"etag": '"t1"', "content-type": tables.content_type,
                                                       "content-length": "4000"}, b"")

            async def get(self, url: str, **_: object) -> GatewayResponse:
                raise AssertionError("the step never reads a table: the import reads it once (F32)")

            def crawl_delay(self, host: str) -> float | None:
                return tables.delay

            def robots_fingerprint(self, host: str) -> str | None:
                return tables.robots.get(host)

            async def read_robots(self, host: str) -> str | None:
                return tables.robots.get(host)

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


def _run(conn: psycopg.Connection, tmp_path: Path, tables: _Tables, countries=COUNTRIES, profiles=PROFILES,
         tables_only: bool = False, checks_only: bool = False, chosen=None, minutes=None):
    return run_display(conn, rules=RULES, profiles=profiles, terms=TERMS, blocked=(), steering=Steering(), hosts={},
                       approvals=tmp_path, day=DAY, dry_run=False, open_gateway=_open(tables), countries=countries,
                       tables_only=tables_only, checks_only=checks_only, chosen=chosen, minutes=minutes)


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
    # The next run neither probes nor asks the table again: it is due, and waits for its import (F41: the hidden one
    # too).
    again = _Tables()
    _run(conn, tmp_path, again)
    assert again.asked == []
    due = due_blocks(conn, RULES, datetime(2026, 12, 21, tzinfo=UTC))
    assert sorted(b.dataset_id for b in due if b.address.kind is DisplayKind.TABLE) == ["t-hidden", "t-pub"]
    for dataset_id in ("t-pub", "t-hidden"):
        assert _check(conn, dataset_id) == ("unchecked", "import_pending")


def _check(conn: psycopg.Connection, dataset_id: str) -> tuple | None:
    return conn.execute("SELECT outcome, reason FROM public.earthx_display_check WHERE dataset_id = %s AND art = 'table'",
                        (dataset_id,)).fetchone()


def _done(conn: psycopg.Connection, dataset_id: str, *, bounds=(11.0, 48.0, 12.0, 49.0), outcome: str = "passed",
          reason: str = "ok", stand: str = "2099-12-31") -> None:
    """What the worker writes for a table (``earthx.jobs.table_imports.finish_done``)."""
    passed = outcome == "passed"
    conn.execute(
        "UPDATE public.earthx_table_import SET status = 'done', outcome = %s, check_reason = %s, format = 'csv',"
        " boundary_set = %s, boundary_stand = %s::date, regions = 40, matched = 40, west = %s, south = %s, east = %s,"
        " north = %s, detail = ARRAY['resting:2'], seconds = 1.5, peak_mb = 80, checked_at = now()"
        " WHERE dataset_id = %s",
        (outcome, reason, "de-municipality" if passed else None, stand if passed else None,
         *(bounds if passed else (None,) * 4), dataset_id),
    )


def _table_block(conn: psycopg.Connection, dataset_id: str) -> tuple:
    return conn.execute(
        "SELECT state, version, boundary_set, to_char(boundary_stand, 'YYYY-MM-DD'), ST_XMin(bounds), ST_YMax(bounds),"
        " legend FROM public.earthx_listed_display WHERE dataset_id = %s AND kind = 'table'", (dataset_id,)
    ).fetchone()


def test_a_passed_import_goes_into_its_block_and_only_a_published_entry_is_stacked(conn, tmp_path, built) -> None:
    _entry(conn, "t-pub")
    _entry(conn, "t-hidden", state="not_geodata", publisher=OFFICE, title="Einwohner nach Gemeinden, 2024")
    _run(conn, tmp_path, _Tables())
    for dataset_id in ("t-pub", "t-hidden"):
        _done(conn, dataset_id)
    tables = _Tables()
    run = _run(conn, tmp_path, tables)
    assert sorted(tables.asked) == ["t-hidden.csv", "t-pub.csv"], "one HEAD each (F32)"
    for dataset_id in ("t-pub", "t-hidden"):
        version = _import(conn, dataset_id)[3]
        assert _table_block(conn, dataset_id) == (
            "display_review", version, "de-municipality", "2099-12-31", 11.0, 49.0, "style"
        )
        assert _check(conn, dataset_id) == ("passed", "ok")
    numbers = run_numbers(run)
    assert numbers["tables"] == {"confirmed": 2, "taken": 2}
    # F41: a pass of the hidden entry is a geo signal and no more; it is neither stacked nor approved nor shown.
    assert run.stack == {"src-1": 1}
    stacked = conn.execute("SELECT dataset_id FROM public.earthx_display_check WHERE batch IS NOT NULL").fetchall()
    assert stacked == [("t-pub",)]
    assert conn.execute("SELECT state FROM public.earthx_listed_entry WHERE dataset_id = 't-hidden'").fetchone() == (
        "not_geodata",
    )


@pytest.mark.parametrize(
    ("done", "check"),
    [
        ({"outcome": "failed", "reason": "keys_unmatched"}, ("failed", "keys_unmatched")),
        ({"outcome": "failed", "reason": "values_constant"}, ("failed", "values_constant")),
        ({"stand": "2098-12-31"}, ("failed", "boundary_gone")),
        ({"bounds": (9.0, 53.0, 10.0, 54.0)}, ("failed", "outside_extent")),
    ],
)
def test_a_table_that_fails_its_check_stays_out_of_its_block(conn, tmp_path, built, done, check) -> None:
    _entry(conn, "t-pub")
    _run(conn, tmp_path, _Tables())
    _done(conn, "t-pub", **done)
    _run(conn, tmp_path, _Tables())
    assert _check(conn, "t-pub") == check
    assert _table_block(conn, "t-pub")[2] is None, "no set, no extent of a failed import"


def test_a_failed_import_counts_its_code_and_details(conn, tmp_path, built) -> None:
    _entry(conn, "t-pub")
    _run(conn, tmp_path, _Tables())
    conn.execute("UPDATE public.earthx_table_import SET status = 'failed', reason = 'not_a_table',"
                 " detail = ARRAY['ctype:text/html'] WHERE dataset_id = 't-pub'")
    run = _run(conn, tmp_path, _Tables())
    assert _check(conn, "t-pub") == ("failed", "not_a_table")
    assert run.note_details[("table-file", "not_a_table", "ctype:text/html")] == 1


def test_a_new_version_at_the_source_asks_for_a_new_import(conn, tmp_path, built) -> None:
    _entry(conn, "t-pub")
    _run(conn, tmp_path, _Tables())
    _done(conn, "t-pub")
    conn.execute("UPDATE public.earthx_table_import SET version = 'old00001', checked_at = now() - interval '40 days'")
    run = _run(conn, tmp_path, _Tables())
    assert _import(conn, "t-pub")[0] == "queued" and run_numbers(run)["tables"] == {"requested": 1}
    assert _check(conn, "t-pub") == ("unchecked", "import_pending")


def test_the_file_of_a_shown_table_is_confirmed_before_it_runs_out(conn, tmp_path, built) -> None:
    """F32: a block whose check is fresh is due again once its file nears the end of its term; the same version at the
    source (the HEAD names the same ETag) only confirms it, and nothing is imported anew."""
    _entry(conn, "t-pub")
    _run(conn, tmp_path, _Tables())
    _done(conn, "t-pub")
    _run(conn, tmp_path, _Tables())
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = '2026-12-20'"
                 " WHERE dataset_id = 't-pub'")
    later = datetime(2026, 12, 21, tzinfo=UTC)
    assert not [b for b in due_blocks(conn, RULES, later) if b.dataset_id == "t-pub"], "fresh check, fresh file"
    conn.execute("UPDATE public.earthx_table_import SET checked_at = now() - interval '25 days', confirmed_at = NULL")
    assert [b.dataset_id for b in due_blocks(conn, RULES, datetime.now(UTC))] == ["t-pub"]
    tables = _Tables()
    run = _run(conn, tmp_path, tables)
    assert tables.asked == ["t-pub.csv"] and run_numbers(run)["tables"] == {"confirmed": 1, "taken": 1}
    status, confirmed = conn.execute("SELECT status, confirmed_at > checked_at FROM public.earthx_table_import"
                                     " WHERE dataset_id = 't-pub'").fetchone()
    assert (status, confirmed) == ("done", True), "the worker extends the file; no new import"


def test_a_table_is_served_nowhere_before_its_route(conn) -> None:
    """F42: a visible, approved table block with its set is in neither rule of what may be served (A21d lifts it)."""
    insert_row(conn, "t-shown")
    conn.execute("UPDATE public.earthx_listed_entry SET license_ref = 'lic-k1' WHERE dataset_id = 't-shown'")
    conn.execute(
        "INSERT INTO public.earthx_listed_display (dataset_id, kind, endpoint, version, artifact, checked_at, tier,"
        " state, approved_on, boundary_set, boundary_stand, legend, bounds) VALUES ('t-shown', 'table',"
        " 'https://stat.example.org/t.csv', 'aaaa0001', 'display/t-shown/aaaa0001/', now(), 'display',"
        " 'display_visible', '2026-12-20', 'de-municipality', '2025-12-31', 'style',"
        " ST_MakeEnvelope(11, 48, 12, 49, 4326))"
    )
    assert servable_blocks(conn, TERMS, RULES, frozenset()) == {}
    condition, params = servable_sql(TERMS, RULES, frozenset())
    found = conn.execute(
        "SELECT count(*) FROM public.earthx_listed_display d JOIN public.earthx_listed_entry e"
        f" ON e.dataset_id = d.dataset_id WHERE {condition}", params
    ).fetchone()[0]
    assert found == 0
    conn.execute("UPDATE public.earthx_listed_display SET kind = 'vector', boundary_set = NULL, boundary_stand = NULL"
                 " WHERE dataset_id = 't-shown'")
    assert conn.execute(
        "SELECT count(*) FROM public.earthx_listed_display d JOIN public.earthx_listed_entry e"
        f" ON e.dataset_id = d.dataset_id WHERE {condition}", params
    ).fetchone()[0] == 1, "the same block as a vector block would be served: only the kind keeps it out"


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


def test_a_refusal_of_robots_txt_is_remembered_and_its_host_gives_no_table_while_it_stands(conn, tmp_path, built) -> None:
    """F39: the block of a table its host's robots.txt refused is not asked again, and the queue takes no other table
    of that host, while that robots.txt stands; nothing stays due forever."""
    _entry(conn, "t-pub")
    _run(conn, tmp_path, _Tables())
    _done(conn, "t-pub")
    conn.execute("UPDATE public.earthx_table_import SET checked_at = now() - interval '40 days'")
    shut = _Tables(refuse={"t-pub.csv"}, robots={"stat.example.org": "a" * 64})
    _run(conn, tmp_path, shut)
    assert shut.asked == ["t-pub.csv"] and _check(conn, "t-pub") == ("unchecked", "robots")
    assert dict(conn.execute("SELECT host, fingerprint FROM public.earthx_display_robots").fetchall()) == shut.robots

    _entry(conn, "t-new")
    again = _Tables(refuse={"t-pub.csv", "t-new.csv"}, robots=shut.robots)
    run = _run(conn, tmp_path, again)
    assert again.asked == [], "neither the refused block nor a new table of the host"
    assert run.robots_held == {"stat.example.org": 1} and run.queue["tables_robots"] == {"stat.example.org": 1}
    assert ["robots_host", "table-file", 1] in run.queue["stops"]
    assert "robots.txt des Hosts uns abwies (je Host): {'stat.example.org': 1}" in summary_text(run)

    opened = _Tables(robots={"stat.example.org": "b" * 64})  # a changed robots.txt: the host is asked again
    _run(conn, tmp_path, opened)
    assert sorted(opened.asked) == ["t-new.csv", "t-pub.csv"]


def test_without_the_table_profile_the_due_table_blocks_are_a_note(conn, tmp_path, built) -> None:
    _entry(conn, "t-pub")
    _run(conn, tmp_path, _Tables())
    tables = _Tables()
    run = _run(conn, tmp_path, tables, profiles={k: v for k, v in PROFILES.items() if k != "table-file"})
    assert tables.asked == [] and run_numbers(run)["tables"] == {"profile_missing": 1}
    assert "Tabellen-Importe: {'profile_missing': 1}" in summary_text(run)


def test_a_run_of_tables_only_asks_no_map_and_stacks_nothing(conn, tmp_path, built) -> None:
    """The check a21-import (F43): tables and table blocks only; what passed waits unstacked for the next full run."""
    _entry(conn, "t-pub")
    _entry(conn, "m-pub", resources=[{"format": "WMS", "href": "https://maps.example.org/wms?service=WMS"}])
    tables = _Tables()
    first = _run(conn, tmp_path, tables, tables_only=True)
    assert tables.asked == ["t-pub.csv"] and run_numbers(first)["tables"] == {"requested": 1}
    assert _block(conn, "m-pub") is None
    _done(conn, "t-pub")
    _entry(conn, "t-new")
    later = _Tables()
    second = _run(conn, tmp_path, later, tables_only=True, checks_only=True)
    assert later.asked == ["t-pub.csv"], "the third step checks the block and takes no new table"
    assert _block(conn, "t-new") is None and second.queue["later"] == {"table-file": 1}
    assert run_numbers(second)["tables"] == {"confirmed": 1, "taken": 1} and _check(conn, "t-pub") == ("passed", "ok")
    assert not second.stack and second.decision is None and list(tmp_path.iterdir()) == []
    assert conn.execute("SELECT count(*) FROM public.earthx_display_check WHERE batch IS NOT NULL").fetchone() == (0,)
    # The next full run stacks it.
    full = _run(conn, tmp_path, _Tables())
    assert full.stack == {"src-1": 1}


def test_a_table_waits_out_a_crawl_delay_up_to_the_bound_of_the_gateway_in_every_run(conn, tmp_path, built) -> None:
    """F44: a table is one HEAD and one download, so 2 s of GENESIS put it off in no run; above 30 s Otto decides."""
    _entry(conn, "t-pub")
    full = _run(conn, tmp_path, _Tables(delay=2.0))
    assert full.notes == Counter() and _import(conn, "t-pub") is not None
    assert run_numbers(full)["tables"] == {"requested": 1}
    _entry(conn, "t-check")
    check = _run(conn, tmp_path, _Tables(delay=2.0), tables_only=True)
    assert _import(conn, "t-check") is not None and run_numbers(check)["tables"] == {"requested": 1}
    _entry(conn, "t-far")
    over = _run(conn, tmp_path, _Tables(delay=31.0))
    assert over.note_details == Counter({("table-file", "crawl_delay", "delay:31"): 1})
    assert _import(conn, "t-far") is None


def test_the_bound_of_a_table_is_that_of_the_gateway() -> None:
    from earthx.discovery.display_table import TABLE_MAX_CRAWL_DELAY_S
    from earthx.gateway.client import MAX_CRAWL_DELAY_S

    assert TABLE_MAX_CRAWL_DELAY_S == MAX_CRAWL_DELAY_S


def test_the_chosen_tables_go_by_their_address_and_wait_for_no_earlier_note(conn, tmp_path, built) -> None:
    """B2: exactly the tables that passed in the probe, also an entry an earlier run noted."""
    _entry(conn, "t-pub")
    _entry(conn, "t-two", resources=[{"format": "CSV", "href": "https://stat.example.org/first.csv"},
                                     {"format": "CSV", "href": "https://stat.example.org/t-two.csv"}])
    _entry(conn, "t-not")
    _run(conn, tmp_path, _Tables(delay=31.0))  # notes all three as crawl_delay
    tables = _Tables()
    run = _run(conn, tmp_path, tables, tables_only=True,
               chosen={"t-pub": "https://stat.example.org/t-pub.csv", "t-two": "https://stat.example.org/t-two.csv"})
    assert sorted(tables.asked) == ["t-pub.csv", "t-two.csv"], "the chosen address of t-two, not its first"
    assert run_numbers(run)["tables"] == {"requested": 2} and _import(conn, "t-not") is None
    assert run.queue["tables_outside"] == {"not_chosen": 1}


def test_what_a_crawl_delay_pushes_past_the_budget_is_counted_and_due_again(conn, tmp_path, built) -> None:
    """F44: the budget of the run holds; a table whose turn comes after it is left for the next run, no note."""
    for name in ("t-a", "t-b", "t-c"):
        _entry(conn, name)
    run = _run(conn, tmp_path, _Tables(delay=29.0), minutes=0.05)
    assert run_numbers(run)["tables"] == {"requested": 1, "probe_left": 2} and run.notes == Counter()
    assert sum(_import(conn, name) is not None for name in ("t-a", "t-b", "t-c")) == 1
