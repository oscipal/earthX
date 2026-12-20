"""T-C: Collection Search with ``display`` on the API (adr/0039 A12a; plan
``docs/plans/anzeige/a12-anzeige-in-der-suche.md`` §2.2–§2.4, §3).

The running `api` app over the registry in pgstac and invented listed entries with a visible block in Postgres,
committed like those of ``test_api_listed.py`` and deleted before a test of another file runs. The licences come from a
made-up catalogue that replaces the one of the image after the start. Nothing goes out: no tile is asked for.
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import replace

import httpx
import psycopg
import pytest

from earthx.api.main import app
from earthx.api.map_image_route import MapImages
from earthx.catalog.display_store import apply_search_extents
from earthx.catalog.search_index import write_listed_search_index
from tests.catalog.entries import REGISTRY
from tests.conftest import log_line_without_timestamp
from tests.integration.conftest import Catalogue
from tests.integration.display_rows import OFF, TERMS, area_of, entry, shown

pytestmark = pytest.mark.anyio

FULL = [config.dataset_id for config in REGISTRY]
MUNICH = area_of(11.4, 48.1, 11.7, 48.2)
_EXACT_LON, _EXACT_LAT = "11.412345", "48.123456"


def _commit(work: Callable[[psycopg.Connection], None]) -> None:
    with psycopg.connect() as conn:
        work(conn)
        apply_search_extents(conn, {}, {"state": 0.0, "subdivision": 0.0})
        write_listed_search_index(conn, FULL)
        conn.commit()


def _rows(conn: psycopg.Connection) -> None:
    # Five hits for Munich of different fit, one of them without a footprint and one with a K4 licence (a hit while
    # there is no paid offer), one of a host to block, one far away.
    shown(conn, "city", bbox=(11.5, 48.12, 11.6, 48.18), bounds=(11.5, 48.12, 11.6, 48.18), span="[2019-01-01, 2023-12-31]")
    shown(conn, "region", bbox=(10.0, 47.0, 13.0, 50.0), bounds=(10.0, 47.0, 13.0, 50.0))
    shown(conn, "state", bbox=(5.9, 47.3, 15.0, 55.0), bounds=(5.9, 47.3, 15.0, 55.0), span="[2001-01-01, 2002-12-31]")
    shown(conn, "borrowed", bbox=None, bounds=(11.0, 48.0, 12.0, 48.5))
    shown(conn, "noncommercial", licence="lic-k4", bbox=(11.5, 48.12, 11.6, 48.18), bounds=(11.5, 48.12, 11.6, 48.18))
    shown(conn, "blocked-host", host="blocked.example.org")
    shown(conn, "elsewhere", bbox=(100.0, 10.0, 101.0, 11.0), bounds=(100.0, 10.0, 101.0, 11.0))
    # Between a harvest and the next catalogue load a listed row can carry the id of a full entry: the full one wins.
    shown(conn, FULL[0], bbox=(11.5, 48.12, 11.6, 48.18), bounds=(11.5, 48.12, 11.6, 48.18))
    entry(conn, "no-block", bbox=(11.5, 48.12, 11.6, 48.18), title="No block")
    # Vector blocks are for A12c; entry and block exist, the filter does not ask for them.
    shown(conn, "vector", kind="vector", bounds=None)


@pytest.fixture
def catalogue(catalogue_state: Catalogue) -> None:
    catalogue_state.ensure(
        "listed entries of test_api_display_search.py",
        setup=lambda: _commit(_rows),
        undo=lambda: _commit(lambda conn: conn.execute("DELETE FROM public.earthx_listed_entry")),
        owner="display_search_catalogue",
    )


@asynccontextmanager
async def _running(rules=OFF, blocked=frozenset({"blocked.example.org"})) -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        real = app.state.earthx_map_images
        app.state.earthx_map_images = MapImages(object(), TERMS, rules, blocked, real.reader)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
                yield http
        finally:
            app.state.earthx_map_images = real


@pytest.fixture
async def client(catalogue: None, wms_switch) -> AsyncIterator[httpx.AsyncClient]:
    wms_switch(True)
    async with _running() as http:
        yield http


def _ids(response: httpx.Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [collection["id"] for collection in response.json()["collections"]]


def _next(response: httpx.Response) -> dict | None:
    return next((link for link in response.json()["links"] if link["rel"] == "next"), None)


async def _walk(client: httpx.AsyncClient, body: dict) -> tuple[list[str], list[httpx.Response]]:
    seen, pages = [], []
    while True:
        response = await client.post("/stac/collections", json=body)
        pages.append(response)
        seen += _ids(response)
        if (link := _next(response)) is None:
            return seen, pages
        assert link["method"] == "POST"
        body = link["body"]


def _token(parts: list) -> str:
    return base64.urlsafe_b64encode(json.dumps(parts).encode()).decode()


# --- what is found ----------------------------------------------------------------------------------------------------


async def test_the_hits_of_an_area_come_in_the_order_of_fit(client):
    response = await client.post("/stac/collections", json={"display": ["map"], "intersects": MUNICH})
    body = response.json()
    # The box of the city (0.006 square degrees) in an area of 0.03 fits best (0.2), twice, by title; then the borrowed
    # box of 0.5 (0.06), the region (0.003), the state.
    assert _ids(response) == ["city", "noncommercial", "borrowed", "region", "state"]
    assert body["earthx:order"] == "fit" and body["numberMatched"] == 5 and body["numberReturned"] == 5


async def test_a_hit_is_a_collection_with_its_display_and_no_address(client):
    response = await client.post("/stac/collections", json={"display": ["map"], "intersects": MUNICH})
    city = next(c for c in response.json()["collections"] if c["id"] == "city")
    assert city["earthx:entry"] == "listed"
    assert city["earthx:display"]["kind"] == "map_wms" and city["earthx:display"]["bounds"] == [11.5, 48.12, 11.6, 48.18]
    assert "maps.example.org" not in response.text and "layer-a" not in response.text


async def test_a_listed_row_with_the_id_of_a_full_entry_is_no_hit(client):
    response = await client.post("/stac/collections", json={"display": ["map"], "intersects": MUNICH})
    assert FULL[0] not in _ids(response) and response.json()["numberReturned"] == 5


async def test_the_search_finds_what_the_tile_route_serves_and_nothing_else(client):
    response = await client.post("/stac/collections", json={"display": ["map"]})
    assert set(_ids(response)) == {"city", "noncommercial", "region", "state", "borrowed", "elsewhere"}  # not blocked, not vector
    assert response.json()["earthx:order"] == "title"  # without an area there is no fit


async def test_wms_is_a_kind_the_route_takes(client):
    response = await client.post("/stac/collections", json={"display": ["wms"], "intersects": MUNICH})
    assert response.status_code == 200
    assert {c["earthx:display"]["kind"] for c in response.json()["collections"]} == {"map_wms"}
    refused = await client.post("/stac/collections", json={"display": ["wmts"]})
    assert refused.status_code == 400 and "map, wms" in refused.text


async def test_with_a_paid_offer_a_k4_entry_is_no_hit_and_without_one_it_is(catalogue):
    async with _running() as http:
        assert "noncommercial" in _ids(await http.post("/stac/collections", json={"display": ["map"]}))
    async with _running(rules=replace(OFF, paid_offer=True)) as http:
        assert "noncommercial" not in _ids(await http.post("/stac/collections", json={"display": ["map"]}))


async def test_a_blocked_host_is_a_hit_when_it_is_not_blocked(catalogue):
    async with _running(blocked=frozenset()) as http:
        assert "blocked-host" in _ids(await http.post("/stac/collections", json={"display": ["map"]}))


async def test_the_period_is_that_of_the_entry_and_one_without_stays(client):
    response = await client.post(
        "/stac/collections", json={"display": ["map"], "intersects": MUNICH, "datetime": "2022-01-01T00:00:00Z/2022-12-31T00:00:00Z"}
    )
    assert set(_ids(response)) == {"city", "noncommercial", "borrowed", "region"}  # the state's period ended in 2002
    body = response.json()
    assert body["ignored_filters"] == ["datetime"]
    assert set(body["ignored_filters_by_collection"]) == {"noncommercial", "borrowed", "region"}


async def test_get_takes_display_and_ids(client):
    response = await client.get(
        "/stac/collections", params={"display": "map", "ids": "city,region,state", "bbox": "11.4,48.1,11.7,48.2"}
    )
    assert set(_ids(response)) == {"city", "region", "state"}


async def test_ids_hold_the_hits_to_those_entries_under_the_same_filters(client):
    response = await client.post(
        "/stac/collections", json={"display": ["map"], "ids": ["city", "elsewhere", "no-block", "vector"], "intersects": MUNICH}
    )
    assert _ids(response) == ["city"]


# --- pages and orders -------------------------------------------------------------------------------------------------


async def test_pages_follow_each_other_in_one_order_by_the_token(client):
    seen, pages = await _walk(client, {"display": ["map"], "intersects": MUNICH, "limit": 1})
    assert seen == ["city", "noncommercial", "borrowed", "region", "state"] and len(pages) == 5
    assert [page.json()["earthx:order"] for page in pages] == ["fit"] * 5
    # Only the first page counts.
    assert "numberMatched" in pages[0].json() and all("numberMatched" not in p.json() for p in pages[1:])


async def test_above_the_limit_the_order_is_by_title_and_stays_so_on_every_page(catalogue):
    async with _running(rules=replace(OFF, search_rank_up_to=3)) as http:
        seen, pages = await _walk(http, {"display": ["map"], "intersects": MUNICH, "limit": 2})
        assert [page.json()["earthx:order"] for page in pages] == ["title"] * 3
        assert seen == ["borrowed", "city", "noncommercial", "region", "state"]
        assert pages[0].json()["numberMatched"] == 5  # the count is exact up to 10 000, whatever the limit of the order


async def test_as_many_hits_as_the_limit_are_still_in_the_order_of_fit(catalogue):
    async with _running(rules=replace(OFF, search_rank_up_to=5)) as http:
        response = await http.post("/stac/collections", json={"display": ["map"], "intersects": MUNICH})
    assert response.json()["earthx:order"] == "fit" and _ids(response)[0] == "city"


async def test_an_entry_listed_as_a_collection_by_the_catalogue_page_is_not_changed(client):
    response = await client.post("/stac/collections", json={"entry": "listed", "limit": 100})
    assert "earthx:order" not in response.json() and "city" in _ids(response)


async def test_the_group_raster_is_asked_for_and_finds_only_raster_blocks(client):
    """A14b: the raster files are a group of their own; the rows here have none that a tile can be drawn of."""
    assert _ids(await client.post("/stac/collections", json={"display": ["raster"], "intersects": MUNICH})) == []
    assert _ids(await client.get("/stac/collections", params={"display": "raster"})) == []


# --- what is refused -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"display": ["vector"]},  # A12c
        {"display": ["unknown"]},
        {"display": []},
        {"display": "map"},
        {"display": ["map"], "entry": "full"},
        {"display": ["map"], "q": "wasser"},
        {"ids": ["city"]},  # ids is for display
        {"display": ["map"], "ids": []},
        {"display": ["map"], "ids": [""]},
        {"display": ["map"], "ids": ["x" * 257]},
        {"display": ["map"], "ids": [f"e{i}" for i in range(1001)]},
        {"display": ["map"], "offset": 5},
        {"display": ["map"], "token": "!!!"},
        {"display": ["map"], "token": _token(["a", "b"])},  # a token of the catalogue's order
        {"display": ["map"], "token": _token(["f", -1, "a", "b"])},
        {"display": ["map"], "token": _token(["f", 1.5, "a", "b"])},
        {"display": ["map"], "token": _token(["f", True, "a", "b"])},
        {"display": ["map"], "token": _token(["x", "a", "b"])},
        {"display": ["map"], "token": _token(["f", 5, "a", "b"])},  # a token of the order by fit, and no area
        {"display": ["map"], "limit": 0},
        {"display": ["map"], "intersects": {"type": "Polygon", "coordinates": [[[500, 0], [501, 0], [501, 1], [500, 0]]]}},
    ],
)
async def test_a_search_that_is_none_is_a_400(client, body):
    response = await client.post("/stac/collections", json=body)
    assert response.status_code == 400, response.text


async def test_a_token_of_a_search_with_display_is_none_for_the_catalogue(client):
    first = await client.post("/stac/collections", json={"display": ["map"], "limit": 1})
    token = _next(first)["body"]["token"]
    assert (await client.post("/stac/collections", json={"token": token})).status_code == 400
    assert (await client.get("/stac/collections", params={"token": token})).status_code == 400


async def test_get_refuses_what_post_refuses(client):
    for params in ({"display": "vector"}, {"display": "map", "entry": "full"}, {"ids": "city"}, {"display": "map", "q": "x"}):
        assert (await client.get("/stac/collections", params=params)).status_code == 400, params


async def test_the_error_of_a_400_repeats_neither_the_area_nor_the_token(client):
    area = area_of(float(_EXACT_LON), float(_EXACT_LAT), 12, 49)
    response = await client.post("/stac/collections", json={"display": ["nonsense"], "intersects": area})
    assert response.status_code == 400
    assert _EXACT_LON not in response.text and _EXACT_LAT not in response.text


async def test_the_search_is_503_where_the_display_is_not_set_up(catalogue):
    async with app.router.lifespan_context(app):
        real = app.state.earthx_map_images
        app.state.earthx_map_images = None
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
                response = await http.post("/stac/collections", json={"display": ["map"]})
        finally:
            app.state.earthx_map_images = real
    assert response.status_code == 503


# --- logs -------------------------------------------------------------------------------------------------------------


async def test_the_area_reaches_neither_a_url_nor_a_log(client, access_log_lines, caplog):
    area = area_of(float(_EXACT_LON), float(_EXACT_LAT), 11.7, 48.2)
    caplog.set_level(logging.DEBUG)
    first = await client.post("/stac/collections", json={"display": ["map"], "intersects": area, "limit": 1})
    assert first.is_success
    link = _next(first)
    assert _EXACT_LON not in link["href"] and "display" not in link["href"]  # the area rides in the body, not the URL
    assert (await client.post("/stac/collections", json=link["body"])).is_success
    assert (await client.post("/stac/collections", json={"display": ["x"], "intersects": area})).status_code == 400
    token = link["body"]["token"]
    assert len(access_log_lines) == 3
    for raw in access_log_lines:
        line = log_line_without_timestamp(raw)
        for secret in (_EXACT_LON, _EXACT_LAT, token, "display", "intersects", "city"):
            assert secret not in line
    everything = "\n".join(record.getMessage() + json.dumps(getattr(record, "__dict__", {}), default=str) for record in caplog.records)
    for secret in (_EXACT_LON, _EXACT_LAT, token, "city", "borrowed", "maps.example.org"):
        assert secret not in everything


async def test_while_wms_is_off_no_search_names_a_wms(catalogue, wms_switch):
    """A20: the hits of ``display`` hold no WMS and say nothing of one; a kind that no longer has a hit is no error."""
    wms_switch(False)
    async with _running(rules=replace(OFF, show_wms=False)) as http:
        for kinds in (["wms"], ["map"]):
            response = await http.post("/stac/collections", json={"display": kinds, "intersects": MUNICH})
            assert response.status_code == 200, response.text
            assert response.json()["collections"] == [] and response.json()["numberMatched"] == 0
            assert "map_wms" not in response.text
        listing = await http.post("/stac/collections", json={"limit": 100})
        assert "map_wms" not in listing.text and "maps.example.org" not in listing.text
        one = await http.get("/stac/collections/city")
        assert one.status_code == 200 and "earthx:display" not in one.json()
        assert (await http.get("/catalogue/display")).json() == {"wms": False}
