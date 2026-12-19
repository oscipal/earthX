"""T-C: harvest runs of GeoSphere and of an INSPIRE ATOM feed and their report, against a real Postgres (M5-21 plan
§4, §5). The sources are synthetic (``httpx.MockTransport``); nothing here reaches a real host."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest

from earthx.catalog.licences import load_licences
from earthx.catalog.listed import load_regions
from earthx.catalog.listed_store import write_regions
from earthx.catalog.municipalities import load_municipalities, write_municipalities
from earthx.catalog.registry import Maturity
from earthx.catalog.sources import AtomFilter, GeosphereFilter, SourceConfig, SourceProtocol
from earthx.discovery import harvest as harvest_module
from earthx.discovery.harvest import report, run_harvest
from earthx.discovery.report import run_report
from earthx.gateway import Gateway, HostResting, Policy
from tests.earthx.discovery import series_feed

pytestmark = pytest.mark.anyio

API = "api.example.org"
FEEDS = "feeds.example.org"
STATEMENT = "https://docs.example.org/licence"


class World:
    def __init__(self, pages: dict[str, httpx.Response]) -> None:
        self.pages = pages
        self.asked: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        address = f"{host}{request.url.raw_path.decode()}"
        self.asked.append(address)
        return self.pages.get(address, httpx.Response(404))

    def gateway(self, host: str) -> Gateway:
        async def nosleep(_: float) -> None:
            return None

        return Gateway(
            Policy(allowed_hosts=frozenset({host}), obey_robots=True),
            transport=httpx.MockTransport(self.handle),
            resolve=lambda h, p: ("93.184.216.34",),
            sleep=nosleep,
        )


def _source(protocol: SourceProtocol, endpoint: str, page: str, filter_: Any) -> SourceConfig:
    return SourceConfig(
        source_id=f"t-{uuid.uuid4().hex[:12]}",
        protocol=protocol,
        endpoint=endpoint,
        catalog_page=page,
        filter=filter_,
        max_requests_per_run=50,
        max_pages_per_run=None,
        rows_per_page=None,
        full_every_days=1,
        robots_exception=None,
        maturity=Maturity.STABLE,
        enabled=True,
        country="AT",
        dedupe_rank=1,
    )


@pytest.fixture
def geosphere() -> SourceConfig:
    return _source(
        SourceProtocol.GEOSPHERE,
        f"https://{API}/v1",
        "https://hub.example.org/dataset/{id}",
        GeosphereFilter(("historical",), STATEMENT),
    )


@pytest.fixture
def atom() -> SourceConfig:
    return _source(
        SourceProtocol.INSPIRE_ATOM,
        f"https://{FEEDS}/atom",
        "https://feeds.example.org/records/{id}",
        AtomFilter(f"https://{FEEDS}/atom/service?uuid=1", "Example Office"),
    )


@pytest.fixture
def db(require_postgres_env: None, geosphere: SourceConfig, atom: SourceConfig) -> Iterator[psycopg.Connection]:
    with psycopg.connect() as conn:
        write_regions(conn, load_regions())
        write_municipalities(conn, load_municipalities())
        conn.commit()
    connection = psycopg.connect(autocommit=True)
    ids = [geosphere.source_id, atom.source_id]
    try:
        yield connection
    finally:
        connection.execute(
            "DELETE FROM public.earthx_listing_batch_entry WHERE batch_id IN"
            " (SELECT batch_id FROM public.earthx_listing_batch WHERE source_id = ANY(%s))",
            (ids,),
        )
        for table in (
            "earthx_listing_batch",
            "earthx_listed_entry",
            "earthx_state_transition",
            "earthx_record_state",
            "earthx_raw_record",
            "earthx_harvest_source",
            "earthx_harvest_run",
        ):
            connection.execute(f"DELETE FROM public.{table} WHERE source_id = ANY(%s)", (ids,))
        connection.close()


LISTING = {
    "/grid/historical/spartacus-v2-1d-1km": {"type": "grid", "mode": "historical"},
    "/grid/historical/winfore-v2-1d-1km": {"type": "grid", "mode": "historical"},
    "/grid/forecast/nwp-v1-1h-2500m": {"type": "grid", "mode": "forecast"},
}


def _metadata(title: str) -> httpx.Response:
    return httpx.Response(200, json={"title": title, "start_time": "1961-01-01T00:00+00:00", "parameters": []})


GEOSPHERE_PAGES = {
    f"{API}/v1/datasets": httpx.Response(200, json=LISTING),
    f"{API}/v1/grid/historical/spartacus-v2-1d-1km/metadata": _metadata("SPARTACUS daily"),
    f"{API}/v1/grid/historical/winfore-v2-1d-1km/metadata": _metadata("WINFORE daily"),
}


def _feed(*dates: str) -> httpx.Response:
    entries = "".join(
        f"<entry><title>DTM Stichtag {day}</title><updated>2025-10-01T00:00:00Z</updated>"
        "<inspire_dls:spatial_dataset_identifier_code>dtm-at</inspire_dls:spatial_dataset_identifier_code>"
        "<rights>CC BY 4.0</rights><georss:polygon>46.4 9.5 49.0 17.2</georss:polygon></entry>"
        for day in dates
    )
    xml = (
        "<feed xmlns='http://www.w3.org/2005/Atom' xmlns:georss='http://www.georss.org/georss'"
        f" xmlns:inspire_dls='http://inspire.ec.europa.eu/schemas/inspire_dls/1.0'><title>S</title>{entries}</feed>"
    )
    return httpx.Response(200, content=xml.encode(), headers={"content-type": "application/atom+xml"})


async def _harvest(db: psycopg.Connection, source: SourceConfig, world: World):  # type: ignore[no-untyped-def]
    async with world.gateway(source.host) as gateway:
        return await run_harvest(db, source, gateway=gateway)


def _states(db: psycopg.Connection, source: SourceConfig) -> dict[str, str]:
    rows = db.execute(
        "SELECT source_key, state FROM public.earthx_record_state WHERE source_id = %s", (source.source_id,)
    ).fetchall()
    return dict(rows)


async def test_geosphere_one_find_per_resource_and_a_second_run_without_change(
    db: psycopg.Connection, geosphere: SourceConfig
) -> None:
    world = World(GEOSPHERE_PAGES)
    result = await _harvest(db, geosphere, world)
    assert (result.status, result.counts.found_new) == ("done", 2)
    assert _states(db, geosphere) == {
        "grid.historical.spartacus-v2-1d-1km": "extracted",
        "grid.historical.winfore-v2-1d-1km": "extracted",
    }
    assert not any("forecast" in address for address in world.asked)
    again = await _harvest(db, geosphere, world)
    assert (again.counts.found_new, again.counts.found_changed, again.counts.found_unchanged) == (0, 0, 2)


async def test_a_resource_gone_from_the_list_is_gone(db: psycopg.Connection, geosphere: SourceConfig) -> None:
    await _harvest(db, geosphere, World(GEOSPHERE_PAGES))
    pages = {**GEOSPHERE_PAGES, f"{API}/v1/datasets": httpx.Response(200, json=dict(list(LISTING.items())[:1]))}
    result = await _harvest(db, geosphere, World(pages))
    assert result.counts.gone == 1 and _states(db, geosphere)["grid.historical.winfore-v2-1d-1km"] == "gone"


async def test_the_licence_of_the_documentation_waits_for_ottos_grade(
    db: psycopg.Connection, geosphere: SourceConfig, tmp_path: Path
) -> None:
    await _harvest(db, geosphere, World(GEOSPHERE_PAGES))
    licences = tmp_path / "licenses"
    (licences / "grants").mkdir(parents=True)
    (licences / "terms.yaml").write_text("[]\n", encoding="utf-8")
    sources = {geosphere.source_id: geosphere}
    run_report(db, geosphere, sources=sources, licences=load_licences(sources, licences), blocklist=())
    rows = db.execute(
        "SELECT verdict, waiting_reason, regions FROM public.earthx_listed_entry WHERE source_id = %s",
        (geosphere.source_id,),
    ).fetchall()
    # Never graded by the harvest: the statement waits for a rule; the extent is the state of the source.
    assert len(rows) == 2 and all(verdict == "needs_rule" and waiting for verdict, waiting, _ in rows)
    assert all("AT" in (regions or []) for _, _, regions in rows)


async def test_an_atom_feed_gives_one_find_per_dataset_and_notices_a_new_state(
    db: psycopg.Connection, atom: SourceConfig
) -> None:
    world = World({f"{FEEDS}/atom/service?uuid=1": _feed("15.09.2024", "15.09.2025")})
    result = await _harvest(db, atom, world)
    assert (result.status, result.counts.found_new) == ("done", 1) and _states(db, atom) == {"dtm-at": "extracted"}
    extracted = db.execute(
        "SELECT extracted FROM public.earthx_record_state WHERE source_id = %s", (atom.source_id,)
    ).fetchone()[0]
    assert extracted["title"] == "DTM Stichtag" and "2024-09-15, 2025-09-15" in extracted["description"]
    world.pages = {f"{FEEDS}/atom/service?uuid=1": _feed("15.09.2024", "15.09.2025", "15.09.2026")}
    again = await _harvest(db, atom, world)
    assert (again.counts.found_new, again.counts.found_changed) == (0, 1)


def _listed(db: psycopg.Connection, source: SourceConfig) -> list[tuple[str, str | None]]:
    return db.execute(
        "SELECT verdict, waiting_reason FROM public.earthx_listed_entry WHERE source_id = %s", (source.source_id,)
    ).fetchall()


async def test_a_series_source_retires_its_finds_of_single_entries_and_keeps_one_find_per_series(
    db: psycopg.Connection, atom: SourceConfig, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # QS-5: the BEV as it stood before the rule, one find per entry, every one without a valid link.
    plain = replace(atom, endpoint=series_feed.ENDPOINT, filter=AtomFilter(series_feed.SERVICE, "Example Office"))
    world = World({series_feed.SERVICE.removeprefix("https://"): httpx.Response(200, content=series_feed.feed())})
    series_titles, tile_titles = series_feed.titles()
    entries = len(series_titles) + len(tile_titles)
    first = await _harvest(db, plain, world)
    assert (first.counts.found_new, first.summary.invalid) == (entries, {"no_link": entries})
    old = set(_states(db, plain))

    # The rule comes with a new extractor version (atom.py changed).
    series = replace(plain, filter=AtomFilter(series_feed.SERVICE, "Example Office", "Serie"))
    monkeypatch.setattr(harvest_module, "extractor_version", lambda source: "qs-5")

    # A run the resting host stops before the feed derives the old finds again from their raw answers: none valid.
    gateway = world.gateway(series.host)

    async def resting(*args: object, **kwargs: object) -> None:
        raise HostResting("paused", host=series.host)

    gateway.get = resting  # type: ignore[method-assign]
    async with gateway:
        paused = await run_harvest(db, series, gateway=gateway)
    assert (paused.status, paused.stop_reason, paused.counts.requests) == ("interrupted", "host_resting", 0)
    assert paused.outdated_settled == entries and paused.counts.gone == 0
    assert paused.summary.extracted == 0 and paused.summary.invalid == {"shape": entries}
    assert set(_states(db, series).values()) == {"invalid"} and _listed(db, series) == []

    # The first full run: one find per series, the old finds gone, the tiles skipped and counted; nothing listed yet.
    full = await _harvest(db, series, world)
    assert (full.status, full.counts.found_new, full.counts.gone) == ("done", 2, entries)
    assert full.skipped == (("not_series", len(tile_titles)),) and full.without_key == 0
    assert (full.summary.extracted, full.summary.invalid) == (2, {})
    states = _states(db, series)
    assert {states[key] for key in old} == {"gone"}
    assert [state for key, state in states.items() if key not in old] == ["extracted", "extracted"]
    assert _listed(db, series) == []
    line = report(series, full)
    assert "übersprungen (keine Serie) 12" in line and "doi" not in line and "http" not in line

    # The statement of the feed is no licence; no rule grades it, so both wait for Otto.
    licences = tmp_path / "licenses"
    (licences / "grants").mkdir(parents=True)
    (licences / "terms.yaml").write_text("[]\n", encoding="utf-8")
    sources = {series.source_id: series}
    run_report(db, series, sources=sources, licences=load_licences(sources, licences), blocklist=())
    rows = _listed(db, series)
    assert len(rows) == 2 and all(verdict == "needs_rule" and waiting for verdict, waiting in rows)

    again = await _harvest(db, series, world)
    assert (again.counts.found_new, again.counts.found_unchanged, again.counts.gone) == (0, 2, 0)
    assert again.skipped == (("not_series", len(tile_titles)),)
