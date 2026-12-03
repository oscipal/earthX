"""T-C: ``GetFeatureInfo`` in a run of the check step (A13 plan §2.2, §2.4, §6, F13).

The fake gateway of ``test_display_run_maps`` with the operation put into the capabilities and a query that answers as the
test says. Rows under ``example.org`` on the rolled-back connection of the tests; no source is asked.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from types import MappingProxyType

import psycopg
import pytest

from earthx.catalog.display_approvals import read_display_approvals
from earthx.catalog.display_checks import apply_display_approvals
from earthx.catalog.display_tiles import split_query, unquote_value
from earthx.discovery.cycle import display_file
from earthx.discovery.display_run import run_display, run_numbers, summary_text
from earthx.discovery.steering import Steering
from earthx.gateway import GatewayResponse, HostResting
from tests.integration.listed_rows import insert_row
from tests.integration.test_display_run_maps import DAY, PROFILES, RULES, TERMS, _entry, _Services, _term

K5_TERMS = MappingProxyType({**TERMS, "lic-k5": _term("lic-k5", "K5")})
FEATURES = json.dumps({"type": "FeatureCollection", "features": [{"properties": {"name": "Isar"}}]}).encode()
NOTHING = json.dumps({"type": "FeatureCollection", "features": []}).encode()
JSON = {"content-type": "application/json"}


class _InfoServices(_Services):
    """``water`` of the fixture with ``GetFeatureInfo`` offered (JSON and plain text) and its top layer queryable; a host
    called ``noinfo…`` offers none, one called ``quietinfo…`` is resting for the query only."""

    def __init__(self, info: GatewayResponse | None = None) -> None:
        super().__init__()
        self.info = info or GatewayResponse(200, JSON, FEATURES)
        self.queries: list[dict[str, str]] = []

    def answer(self, url: str) -> GatewayResponse:
        host = url.split("/")[2]
        query = {key.upper(): unquote_value(value) for key, value in split_query(url)[1]}
        if query.get("REQUEST") == "GetFeatureInfo":
            self.asked.append((host, "GetFeatureInfo"))
            self.queries.append(query)
            if host.startswith("quietinfo"):
                raise HostResting("the host was paused after repeated failures", host=host)
            return self.info
        response = super().answer(url)
        if query.get("REQUEST") == "GetCapabilities" and not host.startswith("noinfo"):
            text = response.content.decode("utf-8").replace(
                "</GetMap>", "</GetMap><GetFeatureInfo><Format>text/plain</Format><Format>application/json</Format>"
                "</GetFeatureInfo>").replace("<Layer>\n      <Name>water", '<Layer queryable="1">\n      <Name>water', 1)
            return GatewayResponse(200, {"content-type": "text/xml"}, text.encode("utf-8"))
        return response


def _open(services: _InfoServices, loads: dict[str, dict[tuple[str, str, int], int]] | None = None) -> Callable:
    @asynccontextmanager
    async def open_gateway(policy) -> AsyncIterator:
        class _Gateway:
            async def get(self, url: str, **_: object) -> GatewayResponse:
                assert url.split("/")[2] in policy.allowed_hosts
                return services.answer(url)

            def crawl_delay(self, host: str) -> float | None:
                return None

            def robots_fingerprint(self, host: str) -> str | None:
                return None

            def address_load(self) -> dict[tuple[str, str, int], int]:
                return dict((loads or {}).get("sent", {}))

        yield _Gateway()

    return open_gateway


def _run(conn: psycopg.Connection, tmp_path: Path, services: _InfoServices, *, day=DAY, terms=K5_TERMS,
         loads: dict | None = None, rules=RULES, dry_run: bool = False, **options: object):
    return run_display(conn, rules=rules, profiles=PROFILES, terms=terms, blocked=(), steering=Steering(), hosts={},
                       approvals=tmp_path, day=day, dry_run=dry_run, open_gateway=_open(services, loads), **options)


def _row(conn: psycopg.Connection, dataset_id: str) -> tuple:
    return conn.execute(
        "SELECT info_state, info_layers, info_format, info_checked_at IS NOT NULL, info_endpoint IS NOT NULL, state"
        " FROM public.earthx_listed_display WHERE dataset_id = %s", (dataset_id,)).fetchone()


def _visible(conn: psycopg.Connection, tmp_path: Path, services: _InfoServices) -> None:
    """Two runs and the approval: the blocks of ``_entry`` are visible afterwards."""
    _run(conn, tmp_path, services)
    _run(conn, tmp_path, services, day=DAY + timedelta(days=1))
    apply_display_approvals(conn, read_display_approvals(tmp_path))


def _forget_the_query(conn: psycopg.Connection) -> None:
    """The state of a block made before A13."""
    conn.execute("UPDATE public.earthx_listed_display SET info_endpoint = NULL, info_layers = NULL, info_format = NULL,"
                 " info_state = NULL, info_checked_at = NULL")


def test_a_new_block_whose_service_answers_the_query_is_offered_and_counted(conn: psycopg.Connection,
                                                                           tmp_path: Path) -> None:
    _entry(conn, "entry-water", "maps.example.org", "lic-k1")
    services = _InfoServices()
    run = _run(conn, tmp_path, services)
    assert _row(conn, "entry-water") == ("offered", "water", "application/json", True, True, "display_review")
    assert run.info == {("new", "map-wms", "K1", "offered_json"): 1}
    assert run.info_offered == {("new", "map-wms", "K1", "json"): 1, ("new", "map-wms", "K1", "plain"): 1}
    assert run.info_layers == {("new", "map-wms", "K1", "all"): 1} and not run.info_empty.total()
    (query,) = services.queries
    assert query["QUERY_LAYERS"] == "water" and query["INFO_FORMAT"] == "application/json" and query["I"].isdigit()
    assert [r for h, r in services.asked].count("GetFeatureInfo") == 1


def test_the_numbers_and_the_page_carry_the_counts_and_no_host_entry_or_address(conn: psycopg.Connection,
                                                                                 tmp_path: Path) -> None:
    _entry(conn, "entry-secret-water", "maps.example.org", "lic-k1")
    run = _run(conn, tmp_path, _InfoServices(),
               loads={"sent": {("203.0.113.9", "maps.example.org", 5): 3, ("203.0.113.9", "other.example.org", 5): 2}})
    numbers = run_numbers(run)
    assert ["new", "map-wms", "K1", "offered_json", 1] in numbers["info"]
    peaks = numbers["address_load"]
    assert peaks["hosts"] == 2 and peaks["requests"] >= 5 and peaks["per_minute"] >= 5
    page, text = display_file(numbers), summary_text(run)
    assert "## GetFeatureInfo" in page and "- new map-wms K1 offered_json: 1" in page
    assert "Hosts auf einer Adresse: 2" in page and "Höchste Last je Adresse: Hosts 2" in text
    for output in (json.dumps(numbers), page, text):
        assert "203.0.113.9" not in output and "entry-secret" not in output
    assert "example.org" not in page.split("## Prüfung je Profil")[0].split("## GetFeatureInfo")[1]


def test_an_answer_without_features_still_offers_the_query_and_is_counted_as_empty(conn: psycopg.Connection,
                                                                                    tmp_path: Path) -> None:
    _entry(conn, "entry-water", "maps.example.org", "lic-k1")
    run = _run(conn, tmp_path, _InfoServices(GatewayResponse(200, JSON, NOTHING)))
    assert _row(conn, "entry-water")[0] == "offered" and run.info_empty == {("new", "map-wms", "K1"): 1}


@pytest.mark.parametrize(
    ("answer", "result"),
    [
        (GatewayResponse(200, {"content-type": "text/html"}, b"<html><body>Login</body></html>"), "failed_info_unparsed"),
        (GatewayResponse(200, {"content-type": "image/png"}, b"\x89PNG"), "failed_info_type"),
        (GatewayResponse(200, {"content-type": "text/xml"}, b"<ServiceExceptionReport><ServiceException>x"
                                                            b"</ServiceException></ServiceExceptionReport>"),
         "failed_service_exception"),
    ],
)
def test_a_source_that_answers_in_a_form_that_is_none_is_failed_and_the_image_stays(
    conn: psycopg.Connection, tmp_path: Path, answer: GatewayResponse, result: str
) -> None:
    """A13 §6: a failed query never hides the image and does not count for the guard."""
    _entry(conn, "entry-water", "maps.example.org", "lic-k1")
    run = _run(conn, tmp_path, _InfoServices(answer))
    state, _, _, checked, has_endpoint, block = _row(conn, "entry-water")
    assert state == "failed" and checked and has_endpoint and block == "display_review"
    assert dict(run.info) == {("new", "map-wms", "K1", result): 1}
    assert run.checked == {("map-wms", "passed", "ok"): 1} and run.hidden == 0 and not run.missed


def test_a_source_without_the_operation_gets_no_query_and_no_request(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "entry-water", "noinfo.example.org", "lic-k1")
    services = _InfoServices()
    run = _run(conn, tmp_path, services)
    assert _row(conn, "entry-water") == (None, None, None, False, False, "display_review")
    assert run.info == {("new", "map-wms", "K1", "info_none"): 1} and not services.queries


def test_a_host_that_gives_no_answer_to_the_query_leaves_the_block_to_the_next_run(conn: psycopg.Connection,
                                                                                    tmp_path: Path) -> None:
    _entry(conn, "entry-water", "quietinfo.example.org", "lic-k1")
    run = _run(conn, tmp_path, _InfoServices())
    assert _row(conn, "entry-water")[0] is None and _row(conn, "entry-water")[3] is False
    assert run.info == {("new", "map-wms", "K1", "unchecked_host_resting"): 1}
    assert run.checked == {("map-wms", "passed", "ok"): 1}


def test_a_block_of_k5_is_never_asked_for_a_query(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "entry-k5", "maps.example.org", "lic-k5")
    services = _InfoServices()
    run = _run(conn, tmp_path, services)
    assert not services.queries and not run.info and _row(conn, "entry-k5")[0] is None


# --- The step for blocks made before A13 --------------------------------------------------------------------------------


def test_a_visible_block_made_before_is_asked_by_the_step_alone_and_a_dry_run_changes_nothing(
    conn: psycopg.Connection, tmp_path: Path
) -> None:
    _entry(conn, "entry-water", "maps.example.org", "lic-k1")
    services = _InfoServices()
    _visible(conn, tmp_path, services)
    _forget_the_query(conn)
    services.queries.clear()
    before = _row(conn, "entry-water")
    assert before[0] is None and before[5] == "display_visible"

    dry = _run(conn, tmp_path, services, day=DAY + timedelta(days=3), info_only=True, dry_run=True)
    assert dry.info == {("recheck", "map-wms", "K1", "offered_json"): 1} and dry.info_only
    assert _row(conn, "entry-water") == before  # rolled back

    run = _run(conn, tmp_path, services, day=DAY + timedelta(days=3), info_only=True)
    assert _row(conn, "entry-water") == ("offered", "water", "application/json", True, True, "display_visible")
    assert run.info == {("recheck", "map-wms", "K1", "offered_json"): 1}
    assert run.queue == {} and run.checked == {} and run.decision is None
    assert "nur GetFeatureInfo" in summary_text(run)

    again = _run(conn, tmp_path, services, day=DAY + timedelta(days=4), info_only=True)
    assert not again.info  # asked: not due again for recheck_days


def test_the_step_asks_again_after_recheck_days_and_takes_back_what_the_service_dropped(
    conn: psycopg.Connection, tmp_path: Path
) -> None:
    _entry(conn, "entry-water", "maps.example.org", "lic-k1")
    services = _InfoServices()
    _visible(conn, tmp_path, services)
    assert _row(conn, "entry-water")[0] == "offered"
    conn.execute("UPDATE public.earthx_listed_display SET info_checked_at = info_checked_at - interval '31 days'")
    _run(conn, tmp_path, services, day=DAY + timedelta(days=40), info_only=True)
    assert _row(conn, "entry-water")[0] == "offered"
    conn.execute("UPDATE public.earthx_listed_display SET info_checked_at = info_checked_at - interval '31 days'")

    class _Dropping(_InfoServices):
        """The service of the block, with the operation taken out of its capabilities."""

        def answer(self, url: str) -> GatewayResponse:
            return _Services.answer(self, url)

    run = run_display(conn, rules=RULES, profiles=PROFILES, terms=K5_TERMS, blocked=(), steering=Steering(), hosts={},
                      approvals=tmp_path, day=DAY + timedelta(days=80), dry_run=False, info_only=True,
                      open_gateway=_open(_Dropping()))
    assert run.info == {("recheck", "map-wms", "K1", "info_none"): 1}
    assert _row(conn, "entry-water") == (None, None, None, True, False, "display_visible")


def test_a_block_of_k5_and_a_hidden_block_are_not_in_the_step(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "entry-k5", "maps.example.org", "lic-k5")
    _entry(conn, "entry-hidden", "maps2.example.org", "lic-k1")
    services = _InfoServices()
    _visible(conn, tmp_path, services)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_hidden', hidden_reason = 'check_failed'"
                 " WHERE dataset_id = 'entry-hidden'")
    _forget_the_query(conn)
    services.queries.clear()
    run = _run(conn, tmp_path, services, day=DAY + timedelta(days=3), info_only=True)
    assert not run.info and not services.queries


def test_the_step_takes_at_most_the_number_asked_for_and_lets_the_others_wait(conn: psycopg.Connection,
                                                                               tmp_path: Path) -> None:
    for n in range(3):
        _entry(conn, f"entry-{n}", f"maps{n}.example.org", "lic-k1")
    services = _InfoServices()
    _visible(conn, tmp_path, services)
    _forget_the_query(conn)
    run = _run(conn, tmp_path, services, day=DAY + timedelta(days=3), info_only=True, max_per_profile=2)
    assert sum(run.info.values()) == 2
    rest = _run(conn, tmp_path, services, day=DAY + timedelta(days=3), info_only=True)
    assert sum(rest.info.values()) == 1  # the one never asked comes first, nothing is asked twice


def test_a_service_that_gives_no_answer_keeps_a_visible_block_as_it_was(conn: psycopg.Connection,
                                                                         tmp_path: Path) -> None:
    _entry(conn, "entry-water", "maps.example.org", "lic-k1")
    services = _InfoServices()
    _visible(conn, tmp_path, services)
    _forget_the_query(conn)
    services.info = GatewayResponse(429, {}, b"")
    run = _run(conn, tmp_path, services, day=DAY + timedelta(days=3), info_only=True)
    assert run.info == {("recheck", "map-wms", "K1", "unchecked_http_429"): 1}
    assert _row(conn, "entry-water") == (None, None, None, False, False, "display_visible")


def test_the_unrelated_tables_and_other_entries_are_left_alone(conn: psycopg.Connection, tmp_path: Path) -> None:
    """The step writes only the five columns of the blocks it asked."""
    _entry(conn, "entry-water", "maps.example.org", "lic-k1")
    insert_row(conn, "entry-other")
    services = _InfoServices()
    _visible(conn, tmp_path, services)
    count = conn.execute("SELECT count(*) FROM public.earthx_listed_display").fetchone()
    _forget_the_query(conn)
    _run(conn, tmp_path, services, day=DAY + timedelta(days=3), info_only=True)
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_display").fetchone() == count
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_entry WHERE dataset_id = 'entry-other'").fetchone() == (1,)


# --- The columns (migration 048) ------------------------------------------------------------------------------------------


def _set(conn: psycopg.Connection, dataset_id: str, **columns: object) -> None:
    names = ", ".join(f"{name} = %s" for name in columns)
    conn.execute(f"UPDATE public.earthx_listed_display SET {names} WHERE dataset_id = %s", (*columns.values(), dataset_id))


def _block_for(conn: psycopg.Connection, kind: str = "map_wms") -> None:
    from tests.integration.display_rows import block, entry

    entry(conn, "entry-x", licence="lic-k1", bbox=(11.2, 48.2, 11.6, 48.4), title="x")
    block(conn, "entry-x", kind=kind, bounds=(11.2, 48.2, 11.6, 48.4))


_ADDRESS = "https://maps.example.org/ows?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetFeatureInfo&CRS=EPSG:3857"


def test_a_complete_query_with_its_state_is_stored(conn: psycopg.Connection) -> None:
    _block_for(conn)
    _set(conn, "entry-x", info_endpoint=_ADDRESS, info_layers="a,b", info_format="text/plain", info_state="offered",
         info_checked_at="2026-12-03T10:00:00Z")
    assert conn.execute("SELECT info_state, info_layers FROM public.earthx_listed_display").fetchone() == ("offered", "a,b")


@pytest.mark.parametrize(
    "columns",
    [
        {"info_endpoint": _ADDRESS},  # the address alone
        {"info_layers": "a", "info_format": "text/plain"},  # without an address
        {"info_endpoint": _ADDRESS, "info_layers": "a"},  # without a format
        {"info_endpoint": "http://maps.example.org/ows?", "info_layers": "a", "info_format": "text/plain"},
        {"info_endpoint": "https://user:secret@maps.example.org/ows?", "info_layers": "a", "info_format": "text/plain"},
        {"info_endpoint": _ADDRESS, "info_layers": "", "info_format": "text/plain"},
        {"info_endpoint": _ADDRESS, "info_layers": "a", "info_format": ""},
        {"info_state": "offered", "info_checked_at": "2026-12-03T10:00:00Z"},  # a state without an address
        {"info_endpoint": _ADDRESS, "info_layers": "a", "info_format": "text/plain", "info_state": "offered"},  # no time
        {"info_endpoint": _ADDRESS, "info_layers": "a", "info_format": "text/plain", "info_state": "maybe",
         "info_checked_at": "2026-12-03T10:00:00Z"},
    ],
)
def test_a_half_written_or_unsafe_query_is_refused_by_the_database(conn: psycopg.Connection, columns: dict) -> None:
    _block_for(conn)
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        _set(conn, "entry-x", **columns)


def test_only_a_map_image_of_a_wms_has_a_query(conn: psycopg.Connection) -> None:
    _block_for(conn, kind="map_wmts")
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        _set(conn, "entry-x", info_endpoint=_ADDRESS, info_layers="a", info_format="text/plain")


def test_a_source_without_a_query_may_still_carry_the_day_it_was_asked(conn: psycopg.Connection) -> None:
    _block_for(conn)
    _set(conn, "entry-x", info_checked_at="2026-12-03T10:00:00Z")
    assert conn.execute("SELECT info_endpoint, info_checked_at IS NOT NULL FROM public.earthx_listed_display"
                        ).fetchone() == (None, True)


def test_the_way_back_takes_the_columns_and_leaves_the_rest() -> None:
    from earthx.catalog.schema import MIGRATIONS_DIR

    down = (MIGRATIONS_DIR / "down" / "048_display_info.sql").read_text(encoding="utf-8")
    for name in ("info_endpoint", "info_layers", "info_format", "info_checked_at", "info_state",
                 "earthx_listed_display_info"):
        assert name in down
    assert "DROP TABLE" not in down.upper()
    assert down.upper().count("DELETE FROM") == 1 and "DELETE FROM PUBLIC.EARTHX_MIGRATIONS" in down.upper()
