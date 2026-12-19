"""T-C: a harvest run of a STAC API against a real Postgres (M5-19 plan §3, §4, §11).

The source is synthetic (``httpx.MockTransport``, plan A5); nothing here reaches a real catalogue. The run commits as
it goes (its lease must be seen by other runs), so every test harvests a source of its own and deletes its rows after.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any

import httpx
import psycopg
import pytest

from earthx.catalog.harvest_store import HarvestBusy, start_run
from earthx.catalog.registry import Maturity
from earthx.catalog.sources import SourceConfig, SourceProtocol, StacFilter
from earthx.discovery import harvest as harvest_module
from earthx.discovery.harvest import report, run_harvest
from earthx.discovery.stac import extract_collection as _extract
from earthx.gateway import Gateway, HostResting, Policy

pytestmark = pytest.mark.anyio

HOST = "stac.example.org"
ROOT = f"https://{HOST}/api/v1"


def _collection(key: str, **changes: Any) -> dict[str, Any]:
    collection = {
        "type": "Collection",
        "id": key,
        "title": f"Collection {key}",
        "description": "Synthetic.",
        "license": "CC-BY-4.0",
        "providers": [{"name": "Example Office", "roles": ["licensor"]}],
        "contacts": [{"name": "Jane Doe", "emails": [{"value": "jane@example.org"}]}],
        "extent": {"spatial": {"bbox": [[6.0, 46.0, 7.0, 47.0]]}, "temporal": {"interval": [[None, None]]}},
        "links": [],
    }
    collection.update(changes)
    return collection


class Catalogue:
    """A STAC API of collections on pages of ``size``; counts what it is asked."""

    def __init__(self, collections: list[dict[str, Any]], *, size: int = 2, etag: str | None = None) -> None:
        self.collections, self.size, self.etag = collections, size, etag
        self.asked: list[httpx.Request] = []
        self.robots = "User-agent: *\nAllow: /\n"
        self.status = 200
        self.next_of: Callable[[int], str | None] | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=self.robots)
        self.asked.append(request)
        if self.status != 200:
            return httpx.Response(self.status, text="broken")
        if self.etag is not None and request.headers.get("if-none-match") == self.etag:
            return httpx.Response(304)
        page = int(request.url.params.get("page", "0"))
        chunk = self.collections[page * self.size : (page + 1) * self.size]
        links = []
        following = (
            self.next_of(page)
            if self.next_of
            else (
                f"{ROOT}/collections?limit=100&page={page + 1}"
                if (page + 1) * self.size < len(self.collections)
                else None
            )
        )
        if following:
            links.append({"rel": "next", "href": following, "type": "application/json"})
        headers = {"etag": self.etag} if self.etag else {}
        return httpx.Response(200, content=json.dumps({"collections": chunk, "links": links}), headers=headers)


def _gateway(catalogue: Catalogue) -> Gateway:
    async def sleep(seconds: float) -> None:
        return None

    policy = Policy(allowed_hosts=frozenset({HOST}), obey_robots=True)
    return Gateway(
        policy,
        transport=httpx.MockTransport(catalogue.handle),
        resolve=lambda host, port: ("93.184.216.34",),
        sleep=sleep,
    )


@pytest.fixture
def source() -> SourceConfig:
    return SourceConfig(
        source_id=f"t-{uuid.uuid4().hex[:12]}",
        protocol=SourceProtocol.STAC_API,
        endpoint=ROOT,
        catalog_page="https://stac.example.org/browser/#/collections/{id}",
        filter=StacFilter(()),
        max_requests_per_run=20,
        max_pages_per_run=None,
        rows_per_page=None,
        full_every_days=1,
        robots_exception=None,
        maturity=Maturity.STABLE,
        enabled=True,
        country=None,
        dedupe_rank=1,
    )


@pytest.fixture
def db(require_postgres_env: None, source: SourceConfig) -> Iterator[psycopg.Connection]:
    """A connection in autocommit, as the command opens it; the rows of the test's source go afterwards."""
    connection = psycopg.connect(autocommit=True)
    try:
        yield connection
    finally:
        for table in (
            "earthx_state_transition",
            "earthx_record_state",
            "earthx_raw_record",
            "earthx_harvest_source",
            "earthx_harvest_run",
        ):
            connection.execute(f"DELETE FROM public.{table} WHERE source_id = %s", (source.source_id,))
        connection.close()


def _states(db: psycopg.Connection, source: SourceConfig) -> dict[str, tuple[str, str | None, bool | None]]:
    rows = db.execute(
        "SELECT source_key, state, reason, extent_known FROM public.earthx_record_state WHERE source_id = %s",
        (source.source_id,),
    ).fetchall()
    return {key: (state, reason, extent) for key, state, reason, extent in rows}


def _transitions(db: psycopg.Connection, source: SourceConfig) -> int:
    return db.execute(
        "SELECT count(*) FROM public.earthx_state_transition WHERE source_id = %s", (source.source_id,)
    ).fetchone()[0]


THREE = [_collection("a"), _collection("b", extent=None), _collection("c", title=None)]


async def test_a_first_run_keeps_every_find_and_drops_none(db: psycopg.Connection, source: SourceConfig) -> None:
    catalogue = Catalogue(THREE)
    result = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert (result.status, result.stop_reason) == ("done", None)
    c = result.counts
    assert (c.requests, c.found_new, c.found_changed, c.found_unchanged, c.invalid) == (2, 3, 0, 0, 1)
    # Otto, 17.11.2026: a find without an extent stays, marked; only the one without a title is invalid.
    assert _states(db, source) == {
        "a": ("extracted", None, True),
        "b": ("extracted", None, False),
        "c": ("invalid", "no_title", None),
    }
    assert c.extent_unknown == 1
    assert _transitions(db, source) == 3


async def test_no_person_is_kept_in_the_intermediate_form(db: psycopg.Connection, source: SourceConfig) -> None:
    await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    stored = db.execute(
        "SELECT extracted::text FROM public.earthx_record_state WHERE source_id = %s AND state = 'extracted'",
        (source.source_id,),
    ).fetchall()
    assert stored and not any("Jane" in text or "jane@" in text for (text,) in stored)


async def test_a_second_run_without_change_does_no_work(db: psycopg.Connection, source: SourceConfig) -> None:
    # Acceptance M5 §7 point 3 for a listing without ETag: the list once, decided by the hash.
    await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    before = _transitions(db, source)
    result = await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    c = result.counts
    assert (c.found_new, c.found_changed, c.found_unchanged, c.gone) == (0, 0, 3, 0)
    assert _transitions(db, source) == before


async def test_a_changed_and_a_removed_find(db: psycopg.Connection, source: SourceConfig) -> None:
    await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    result = await run_harvest(db, source, gateway=_gateway(Catalogue([_collection("a", title="New"), THREE[1]])))
    c = result.counts
    assert (c.found_new, c.found_changed, c.found_unchanged, c.gone) == (0, 1, 1, 1)
    assert _states(db, source)["c"] == ("gone", None, None)
    again = await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    assert again.counts.found_new == 1 and _states(db, source)["c"] == ("invalid", "no_title", None)


async def test_a_one_page_listing_is_asked_with_its_etag(db: psycopg.Connection, source: SourceConfig) -> None:
    catalogue = Catalogue(THREE, size=10, etag='W/"v1"')
    await run_harvest(db, source, gateway=_gateway(catalogue))
    result = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert catalogue.asked[-1].headers["if-none-match"] == 'W/"v1"'
    c = result.counts
    assert (c.requests, c.not_modified, c.found_unchanged, c.found_new, c.gone) == (1, 1, 3, 0, 0)


async def test_a_longer_listing_is_never_asked_conditionally(db: psycopg.Connection, source: SourceConfig) -> None:
    # A 304 on its first page would not say that the later pages are unchanged.
    catalogue = Catalogue(THREE, size=2, etag='W/"v1"')
    await run_harvest(db, source, gateway=_gateway(catalogue))
    await run_harvest(db, source, gateway=_gateway(catalogue))
    assert not any("if-none-match" in request.headers for request in catalogue.asked)


async def test_a_find_of_foreign_shape_does_not_end_the_run(db: psycopg.Connection, source: SourceConfig) -> None:
    # Review of PR 1: NUL, a lone surrogate and wrong types in one collection; the others and the end of the listing
    # are still reached.
    odd = [
        _collection("a", title="A\x00", keywords=["x\ud800"]),
        _collection("b", keywords=3, links=4, providers=[{"name": "P", "roles": 5}]),
        _collection("c", extent={"spatial": {"bbox": "x"}}),
    ]
    await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    result = await run_harvest(db, source, gateway=_gateway(Catalogue(odd)))
    assert result.status == "done"
    assert {key: state for key, (state, _, _) in _states(db, source).items()} == {
        "a": "extracted",
        "b": "extracted",
        "c": "extracted",
    }


async def test_a_collection_listed_twice_counts_once(db: psycopg.Connection, source: SourceConfig) -> None:
    result = await run_harvest(db, source, gateway=_gateway(Catalogue([THREE[0], THREE[1], THREE[0]])))
    assert (result.counts.found_new, result.counts.found_unchanged) == (2, 0)


async def test_a_raw_answer_over_one_megabyte_is_not_kept_and_stays_invalid(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    big = _collection("big", description="x" * (1024 * 1024 + 1))
    await run_harvest(db, source, gateway=_gateway(Catalogue([big, THREE[0]])))
    kept = db.execute(
        "SELECT raw_gzip IS NULL FROM public.earthx_raw_record WHERE source_id = %s AND source_key = 'big'",
        (source.source_id,),
    ).fetchone()
    assert kept == (True,)
    await run_harvest(db, source, gateway=None, reextract=True)
    assert _states(db, source)["big"] == ("invalid", "too_large", None)


async def test_a_new_reason_of_an_invalid_find_is_a_change(db: psycopg.Connection, source: SourceConfig) -> None:
    no_link = replace(source, catalog_page=None)
    await run_harvest(db, no_link, gateway=_gateway(Catalogue([_collection("x", title=None)])))
    before = _transitions(db, source)
    result = await run_harvest(db, no_link, gateway=_gateway(Catalogue([_collection("x", title="T")])))
    assert result.counts.found_changed == 1
    assert _states(db, source)["x"] == ("invalid", "no_link", None)
    assert _transitions(db, source) == before + 1


async def test_a_run_that_lost_its_hold_stops_and_keeps_the_closed_row(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    catalogue = Catalogue(THREE)
    gateway = _gateway(catalogue)
    real_get = gateway.get

    async def slow_get(url: str, **kwargs: Any) -> Any:
        # Another run closes this one while it waits, as after a term that ran out.
        db.execute(
            "UPDATE public.earthx_harvest_run SET status = 'interrupted', stop_reason = 'lease_expired',"
            " finished_at = now() WHERE source_id = %s AND status = 'running'",
            (source.source_id,),
        )
        return await real_get(url, **kwargs)

    gateway.get = slow_get  # type: ignore[method-assign]
    result = await run_harvest(db, source, gateway=gateway)
    assert (result.status, result.stop_reason) == ("interrupted", "lease_expired")
    assert _states(db, source) == {}
    row = db.execute(
        "SELECT status, stop_reason FROM public.earthx_harvest_run WHERE run_id = %s", (result.run_id,)
    ).fetchone()
    assert row == ("interrupted", "lease_expired")


async def test_robots_txt_stops_the_run(db: psycopg.Connection, source: SourceConfig) -> None:
    catalogue = Catalogue(THREE)
    catalogue.robots = "User-agent: *\nDisallow: /api/\n"
    result = await run_harvest(db, source, gateway=_gateway(catalogue))
    # The request robots.txt forbids is never sent, so it is no request of the run.
    assert (result.status, result.stop_reason, result.counts.requests) == ("interrupted", "robots", 0)
    assert not catalogue.asked and _states(db, source) == {}


async def test_the_budget_of_requests_stops_the_run_without_marking_anything_gone(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    result = await run_harvest(db, replace(source, max_requests_per_run=1), gateway=_gateway(Catalogue(THREE)))
    assert (result.status, result.stop_reason) == ("interrupted", "request_budget")
    assert result.counts.gone == 0 and _states(db, source)["c"][0] == "invalid"


async def test_a_resting_host_interrupts_the_run_and_leaves_every_find_as_it_was(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    first = await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    before = _states(db, source)
    gateway = _gateway(Catalogue(THREE))

    async def resting(*args: object, **kwargs: object) -> None:
        raise HostResting("paused", host=HOST)

    gateway.get = resting  # type: ignore[method-assign]
    result = await run_harvest(db, source, gateway=gateway)
    assert (result.status, result.stop_reason) == ("interrupted", "host_resting")
    assert (result.counts.requests, result.counts.gone) == (0, 0) and _states(db, source) == before
    # "Stand der Quelle" is the state of the finds earlier runs read (QS-4): this run read none and judged none.
    assert result.summary == first.summary and sum(result.summary.invalid.values()) == 1


@pytest.mark.parametrize(
    ("next_of", "reason"),
    [
        (
            lambda page: (
                f"{ROOT}/collections?limit=100&page=0" if page == 1 else f"{ROOT}/collections?limit=100&page=1"
            ),
            "shape",
        ),
        (lambda page: "https://elsewhere.example.org/collections", "shape"),
    ],
)
async def test_a_listing_that_loops_or_leaves_the_host_fails(
    db: psycopg.Connection, source: SourceConfig, next_of: Callable[[int], str], reason: str
) -> None:
    catalogue = Catalogue(THREE * 3)
    catalogue.next_of = next_of
    result = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert (result.status, result.stop_reason) == ("failed", reason)


async def test_a_broken_source_fails_the_run(db: psycopg.Connection, source: SourceConfig) -> None:
    catalogue = Catalogue(THREE)
    catalogue.status = 503

    async def no_wait(seconds: float) -> None:
        return None

    # F11 = 1: asked again after 1, 2, 4, 8 min, then every 8 min, until an hour of waiting is spent.
    result = await run_harvest(db, source, gateway=_gateway(catalogue), sleep=no_wait)
    assert (result.status, result.stop_reason, result.failures, result.failure_waited_s) == (
        "failed",
        "upstream",
        9,
        3300.0,
    )


async def test_an_answer_that_is_no_listing_fails_the_run(db: psycopg.Connection, source: SourceConfig) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=b"<html>not json</html>")

    gateway = Gateway(
        Policy(allowed_hosts=frozenset({HOST}), obey_robots=True),
        transport=httpx.MockTransport(handle),
        resolve=lambda host, port: ("93.184.216.34",),
    )
    result = await run_harvest(db, source, gateway=gateway)
    assert (result.status, result.stop_reason) == ("failed", "shape")


async def test_a_second_run_of_the_same_source_waits_for_the_first(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    start_run(db, source.source_id, "full")
    with pytest.raises(HarvestBusy):
        await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))


async def test_a_run_whose_lease_ran_out_is_taken_over(db: psycopg.Connection, source: SourceConfig) -> None:
    stale = start_run(db, source.source_id, "full")
    db.execute("UPDATE public.earthx_harvest_run SET lease_until = now() - interval '1 s' WHERE run_id = %s", (stale,))
    result = await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    assert result.status == "done"
    row = db.execute("SELECT status, stop_reason FROM public.earthx_harvest_run WHERE run_id = %s", (stale,)).fetchone()
    assert row == ("interrupted", "lease_expired")


async def test_a_reextract_asks_nothing_and_finds_no_change(db: psycopg.Connection, source: SourceConfig) -> None:
    await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    result = await run_harvest(db, source, gateway=None, reextract=True)
    c = result.counts
    assert (result.status, c.requests, c.found_unchanged, c.found_changed) == ("done", 0, 3, 0)


async def test_the_report_names_numbers_never_an_address(db: psycopg.Connection, source: SourceConfig) -> None:
    result = await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    text = report(source, result)
    assert "Dieser Lauf: neu 3, geändert 0, unverändert 0, weg 0" in text
    assert "Stand der Quelle: gültig 2 (davon Ausdehnung unbekannt 1), ungültig 1 (ohne Titel 1)" in text
    assert "https://" not in text and HOST not in text


async def test_after_a_304_the_report_still_says_how_many_finds_are_invalid(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    # Otto, 17.11.2026: "unverändert 9, ungültig 0" read as if the nine were valid. The run's row and the report
    # carry the state of the source, also when a 304 left every find as it was.
    catalogue = Catalogue(THREE, size=10, etag='W/"v1"')
    await run_harvest(db, source, gateway=_gateway(catalogue))
    result = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert (result.counts.not_modified, result.counts.found_unchanged, result.counts.invalid) == (1, 3, 1)
    assert "ungültig 1 (ohne Titel 1)" in report(source, result)


async def test_a_new_extractor_version_judges_unchanged_finds_again(
    db: psycopg.Connection, source: SourceConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Otto, 17.11.2026: else a find once invalid would stay invalid for good.
    await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    monkeypatch.setattr(harvest_module, "extractor_version", lambda source: "next-version")

    def lenient(key: str, document: dict[str, Any], source: SourceConfig, shared: frozenset[str]) -> Any:
        # The new extractor accepts a collection without a title.
        return _extract(key, {**document, "title": document.get("title") or "Untitled"}, source, shared)

    monkeypatch.setitem(harvest_module._EXTRACTORS, SourceProtocol.STAC_API, lenient)
    result = await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    assert (result.counts.found_changed, result.counts.found_unchanged) == (1, 2)
    assert _states(db, source)["c"] == ("extracted", None, True)
    again = await run_harvest(db, source, gateway=_gateway(Catalogue(THREE)))
    assert (again.counts.found_changed, again.counts.found_unchanged) == (0, 3)


async def test_behind_a_304_outdated_finds_are_judged_again_from_their_raw_answers(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    # The case of Earth Search: a one-page listing with an ETag, every collection without a page of its own. Without
    # a catalogue page all are invalid (no link); once the source has one, the next run answers 304 and still turns
    # them valid, because the source's link setting is part of the extractor version.
    catalogue = Catalogue([_collection("a"), _collection("b")], size=10, etag='W/"v1"')
    no_page = replace(source, catalog_page=None)
    first = await run_harvest(db, no_page, gateway=_gateway(catalogue))
    assert first.summary.invalid == {"no_link": 2} and first.summary.extracted == 0
    second = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert (second.counts.requests, second.counts.not_modified) == (1, 1)
    assert (second.counts.found_changed, second.counts.found_unchanged) == (2, 0)
    assert second.summary.extracted == 2 and second.summary.invalid == {}
    third = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert (third.counts.found_changed, third.counts.found_unchanged) == (0, 2)


def test_listed_entries_point_to_their_run(require_postgres_env: None) -> None:
    with psycopg.connect() as connection:
        row = connection.execute(
            "SELECT confrelid::regclass::text FROM pg_constraint WHERE conname = 'earthx_listed_entry_run_fk'"
        ).fetchone()
    assert row == ("earthx_harvest_run",)


# --- Collective pages (Otto, 21.11.2026): an address that more than one find of the source names -------------------

PAGE = "https://geo.example.ch/themen/projekte"


def _naming(key: str, page: str | None = PAGE) -> dict[str, Any]:
    links = [] if page is None else [{"rel": "about", "href": page, "type": "text/html"}]
    return _collection(key, links=links)


def _links(db: psycopg.Connection, source: SourceConfig) -> dict[str, tuple[str, int]]:
    rows = db.execute(
        "SELECT source_key, extracted->>'source_url', (extracted->>'source_rank')::int"
        " FROM public.earthx_record_state WHERE source_id = %s AND state = 'extracted'",
        (source.source_id,),
    ).fetchall()
    return {key: (url, rank) for key, url, rank in rows}


def _catalogue_page(key: str) -> tuple[str, int]:
    return f"https://stac.example.org/browser/#/collections/{key}", 3


async def test_two_finds_naming_the_same_page_both_take_the_catalogue_page(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    own = "https://geo.example.ch/themen/gewaesser"
    catalogue = Catalogue([_naming("a"), _naming("b"), _naming("c", own)], size=10)
    result = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert _links(db, source) == {"a": _catalogue_page("a"), "b": _catalogue_page("b"), "c": (own, 2)}
    # They are new in this run: derived a second time at its end, and counted once.
    assert (result.counts.found_new, result.counts.found_changed, result.links_settled) == (3, 0, 2)
    assert "Link „Source“ neu abgeleitet wegen einer Sammelseite" in report(source, result)


async def test_a_page_of_one_part_is_never_a_link(db: psycopg.Connection, source: SourceConfig) -> None:
    catalogue = Catalogue([_naming("a", "https://www.sz.ch/agi"), _naming("b", "https://www.sz.ch/agi?filter=b")])
    result = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert _links(db, source) == {"a": _catalogue_page("a"), "b": ("https://www.sz.ch/agi?filter=b", 2)}
    assert result.links_settled == 0


async def test_a_find_that_comes_later_makes_a_page_collective(db: psycopg.Connection, source: SourceConfig) -> None:
    await run_harvest(db, source, gateway=_gateway(Catalogue([_naming("a")])))
    assert _links(db, source) == {"a": (PAGE, 2)}
    result = await run_harvest(db, source, gateway=_gateway(Catalogue([_naming("a"), _naming("b")])))
    # `a` did not change, but its page is no longer its own: it is derived again, and counted as changed.
    assert _links(db, source) == {"a": _catalogue_page("a"), "b": _catalogue_page("b")}
    assert (result.counts.found_new, result.counts.found_changed, result.links_settled) == (1, 1, 2)
    assert ("source_url", 1) in result.changed_fields


async def test_a_page_stops_being_collective_when_the_other_find_goes(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    await run_harvest(db, source, gateway=_gateway(Catalogue([_naming("a"), _naming("b")])))
    assert _links(db, source) == {"a": _catalogue_page("a"), "b": _catalogue_page("b")}
    result = await run_harvest(db, source, gateway=_gateway(Catalogue([_naming("a")])))
    assert result.counts.gone == 1
    assert _links(db, source) == {"a": (PAGE, 2)}


async def test_a_run_that_ended_early_settles_what_it_read(db: psycopg.Connection, source: SourceConfig) -> None:
    catalogue = Catalogue([_naming("a"), _naming("b"), _naming("c", "https://geo.example.ch/themen/x")], size=2)
    result = await run_harvest(db, replace(source, max_requests_per_run=1), gateway=_gateway(catalogue))
    assert result.stop_reason == "request_budget"
    assert _links(db, source) == {"a": _catalogue_page("a"), "b": _catalogue_page("b")}


async def test_a_find_left_with_a_stale_link_is_mended_by_the_next_run(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    # A run that did not get to settle (killed, or from before the rule) leaves `a` on a page `b` names as well.
    catalogue = Catalogue([_naming("a"), _naming("b")])
    await run_harvest(db, source, gateway=_gateway(catalogue))
    db.execute(
        "UPDATE public.earthx_record_state SET extracted = extracted || %s::jsonb"
        " WHERE source_id = %s AND source_key = 'a'",
        (json.dumps({"source_url": PAGE, "source_rank": 2}), source.source_id),
    )
    assert _links(db, source)["a"] == (PAGE, 2)
    result = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert _links(db, source)["a"] == _catalogue_page("a") and result.links_settled == 1
    again = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert again.links_settled == 0


async def test_a_reextract_derives_with_the_collective_pages_of_the_source(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    catalogue = Catalogue([_naming("a"), _naming("b")])
    await run_harvest(db, source, gateway=_gateway(catalogue))
    result = await run_harvest(db, source, gateway=None, reextract=True)
    assert (result.counts.requests, result.counts.found_changed, result.links_settled) == (0, 0, 0)
    assert _links(db, source) == {"a": _catalogue_page("a"), "b": _catalogue_page("b")}


async def test_a_find_whose_only_page_is_collective_is_invalid_until_it_is_alone(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    no_catalogue = replace(source, catalog_page=None)
    first = await run_harvest(db, no_catalogue, gateway=_gateway(Catalogue([_naming("a"), _naming("b")])))
    assert first.summary.invalid == {"no_link": 2} and first.summary.extracted == 0
    second = await run_harvest(db, no_catalogue, gateway=_gateway(Catalogue([_naming("a")])))
    assert _states(db, source)["a"][0] == "extracted" and second.summary.extracted == 1
    assert _links(db, source) == {"a": (PAGE, 2)}


async def test_the_pages_of_another_source_do_not_count(db: psycopg.Connection, source: SourceConfig) -> None:
    other = replace(source, source_id=f"t-{uuid.uuid4().hex[:12]}")
    try:
        await run_harvest(db, other, gateway=_gateway(Catalogue([_naming("a")])))
        await run_harvest(db, source, gateway=_gateway(Catalogue([_naming("a")])))
        assert _links(db, source) == {"a": (PAGE, 2)} and _links(db, other) == {"a": (PAGE, 2)}
    finally:
        for table in (
            "earthx_state_transition",
            "earthx_record_state",
            "earthx_raw_record",
            "earthx_harvest_source",
            "earthx_harvest_run",
        ):
            db.execute(f"DELETE FROM public.{table} WHERE source_id = %s", (other.source_id,))


async def test_the_links_a_find_could_take_are_kept_in_its_intermediate_form(
    db: psycopg.Connection, source: SourceConfig
) -> None:
    await run_harvest(db, replace(source, catalog_page=None), gateway=_gateway(Catalogue([_naming("a"), _naming("b")])))
    rows = dict(
        db.execute(
            "SELECT source_key, extracted FROM public.earthx_record_state WHERE source_id = %s", (source.source_id,)
        ).fetchall()
    )
    # No free link and no catalogue page: invalid, with nothing but the links it could have taken.
    assert rows == {"a": {"link_candidates": [[2, PAGE]]}, "b": {"link_candidates": [[2, PAGE]]}}
    await run_harvest(db, source, gateway=_gateway(Catalogue([_naming("a", "https://geo.example.ch/themen/a")])))
    row = db.execute(
        "SELECT extracted->'link_candidates' FROM public.earthx_record_state"
        " WHERE source_id = %s AND source_key = 'a'",
        (source.source_id,),
    ).fetchone()
    assert row == ([[2, "https://geo.example.ch/themen/a"]],)


async def test_the_run_reads_a_raw_answer_only_of_a_find_it_derives_again(
    db: psycopg.Connection, source: SourceConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Otto, 21.11.2026: the rule works on the intermediate forms; an incremental run is no dearer for it.
    catalogue = Catalogue(
        [_naming("a"), _naming("b", "https://geo.example.ch/themen/b"), _naming("c", "https://geo.example.ch/themen/c")]
    )
    await run_harvest(db, source, gateway=_gateway(catalogue))
    asked: list[list[str]] = []
    real = harvest_module.raw_of_keys

    def spy(conn: psycopg.Connection, source_id: str, keys: Any) -> Any:
        asked.append(list(keys))
        return real(conn, source_id, keys)

    read: list[str] = []
    real_records = harvest_module.raw_records

    def counting(*args: Any, **kwargs: Any) -> Any:
        # The end of every run asks for the finds another version derived (A12f); with none, no raw answer comes back.
        for key, raw, state in real_records(*args, **kwargs):
            read.append(key)
            yield key, raw, state

    monkeypatch.setattr(harvest_module, "raw_of_keys", spy)
    monkeypatch.setattr(harvest_module, "raw_records", counting)
    result = await run_harvest(db, source, gateway=_gateway(catalogue))
    assert (result.counts.found_unchanged, result.links_settled, asked, read) == (3, 0, [], [])
    # `d` names the page of `b`: `b` and `d` are derived again, `a` and `c` are not read.
    later = Catalogue([*catalogue.collections, _naming("d", "https://geo.example.ch/themen/b")])
    await run_harvest(db, source, gateway=_gateway(later))
    assert (asked, read) == ([["b", "d"]], [])
