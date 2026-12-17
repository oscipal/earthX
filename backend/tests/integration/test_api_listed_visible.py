"""T-C: only listed entries that can be shown are on the API (A22, adr/0039 §18, F1 = 1, F2 = 1).

The running `api` app over the registry in pgstac and invented listed entries, committed like those of
``test_api_listed.py`` and deleted before a test of another file runs. The licences come from a made-up catalogue.
Nothing goes out: no tile is asked for.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace

import httpx
import psycopg
import pytest

from earthx.api.main import app
from earthx.catalog import listed_shown
from earthx.catalog.listed import HAND_SOURCE, BlockReason, BlockRule, BlockScope
from earthx.catalog.listed_store import apply_blocklist
from earthx.catalog.search_index import write_listed_search_index
from tests.catalog.entries import REGISTRY
from tests.integration.conftest import Catalogue
from tests.integration.display_rows import TERMS, entry, shown
from tests.integration.listed_rows import insert_row

pytestmark = pytest.mark.anyio

FULL = [config.dataset_id for config in REGISTRY]
SHOWN = ["shown-vector", "shown-vector-two"]
HIDDEN = ["shown-raster", "no-block", "block-in-review", "block-hidden", "unknown-licence"]


def _commit(work: Callable[[psycopg.Connection], None]) -> None:
    with psycopg.connect() as conn:
        work(conn)
        write_listed_search_index(conn, FULL)
        conn.commit()


def _rows(conn: psycopg.Connection) -> None:
    shown(conn, "shown-vector", kind="vector", bounds=None, bbox=(11.3, 48.25, 11.4, 48.3))
    shown(
        conn, "shown-vector-two", kind="vector", bounds=None, host="files.example.org", bbox=(11.3, 48.25, 11.4, 48.3)
    )
    shown(conn, "shown-raster", kind="raster", host="files.example.org", bbox=(11.3, 48.25, 11.4, 48.3))
    entry(conn, "no-block", bbox=(11.3, 48.25, 11.4, 48.3), title="Entry no-block")
    shown(conn, "block-in-review", state="display_review", approved=False, kind="vector", bounds=None)
    shown(conn, "block-hidden", state="display_hidden", approved=False, kind="vector", bounds=None)
    shown(conn, "unknown-licence", licence="lic-unknown", kind="vector", bounds=None)
    insert_row(conn, "removed-entry", source_id=HAND_SOURCE)
    apply_blocklist(
        conn,
        [
            BlockRule(
                BlockScope.ENTRY,
                BlockReason.LEGAL,
                date(2026, 11, 1),
                source_id=HAND_SOURCE,
                source_key="removed-entry",
            )
        ],
    )


@pytest.fixture
def catalogue(catalogue_state: Catalogue) -> None:
    catalogue_state.ensure(
        "listed entries of test_api_listed_visible.py",
        setup=lambda: _commit(_rows),
        undo=lambda: _commit(lambda conn: conn.execute("DELETE FROM public.earthx_listed_entry")),
        owner="listed_visible_catalogue",
    )


@pytest.fixture
def displayable(listed_switch: Callable[[str], None], monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """The licences of a made-up catalogue and no blocked host, as ``api`` reads its files once; ``switch`` sets
    ``listed_visible`` (``displayable`` from the start)."""
    monkeypatch.setattr(listed_shown, "load_licences", lambda _sources: SimpleNamespace(terms=TERMS))
    monkeypatch.setattr(listed_shown, "read_sources", lambda: {})
    monkeypatch.setattr(listed_shown, "load_blocked", lambda: ())
    listed_switch("displayable")
    return listed_switch


@asynccontextmanager
async def _running() -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            yield http


@pytest.fixture
async def client(catalogue: None, displayable: Callable[[str], None]) -> AsyncIterator[httpx.AsyncClient]:
    async with _running() as http:
        yield http


def _ids(response: httpx.Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [collection["id"] for collection in response.json()["collections"]]


async def test_the_catalogue_names_the_full_entries_and_only_the_listed_ones_that_can_be_shown(client):
    response = await client.get("/stac/collections", params={"limit": 100})
    assert sorted(_ids(response)) == sorted([*FULL, *SHOWN])
    assert response.json()["numberMatched"] == len(FULL) + len(SHOWN)


async def test_the_count_of_the_listed_entries_is_that_of_the_ones_that_can_be_shown(client):
    response = await client.get("/stac/collections", params={"entry": "listed", "limit": 100})
    assert _ids(response) == SHOWN and response.json()["numberMatched"] == len(SHOWN)


async def test_a_page_goes_on_among_the_entries_that_can_be_shown(client):
    first = await client.get("/stac/collections", params={"entry": "listed", "limit": 1})
    assert _ids(first) == ["shown-vector"]
    link = next(link for link in first.json()["links"] if link["rel"] == "next")
    second = await client.get("/stac/collections", params=dict(httpx.URL(link["href"]).params))
    assert _ids(second) == ["shown-vector-two"]
    assert not any(link["rel"] == "next" for link in second.json()["links"])


async def test_the_text_search_finds_only_the_listed_entries_that_can_be_shown(client):
    response = await client.get("/stac/collections", params={"q": "Entry", "entry": "listed", "limit": 100})
    assert sorted(_ids(response)) == SHOWN
    assert all(hidden not in response.text for hidden in HIDDEN)


async def test_a_filter_of_the_catalogue_applies_within_them(client):
    response = await client.get(
        "/stac/collections", params={"entry": "listed", "bbox": "11.0,48.0,11.6,48.5", "limit": 100}
    )
    assert sorted(_ids(response)) == SHOWN
    far = await client.get("/stac/collections", params={"entry": "listed", "bbox": "100,10,101,11"})
    assert _ids(far) == [] and far.json()["numberMatched"] == 0


async def test_the_search_for_display_blocks_is_unchanged(client):
    response = await client.post("/stac/collections", json={"display": ["map"]})
    assert response.status_code == 200 and "no-block" not in response.text


@pytest.mark.parametrize("dataset_id", SHOWN)
async def test_an_entry_that_can_be_shown_is_a_collection(client, dataset_id):
    response = await client.get(f"/stac/collections/{dataset_id}")
    assert response.status_code == 200 and response.json()["id"] == dataset_id


@pytest.mark.parametrize("dataset_id", HIDDEN)
async def test_an_entry_that_cannot_be_shown_is_a_404_like_one_nobody_knows(client, dataset_id):
    answer = await client.get(f"/stac/collections/{dataset_id}")
    unknown = await client.get("/stac/collections/nobody-knows-this")
    assert answer.status_code == unknown.status_code == 404
    assert answer.json().keys() == unknown.json().keys()
    assert answer.text.replace(dataset_id, "x") == unknown.text.replace("nobody-knows-this", "x")
    assert (await client.get(f"/stac/collections/{dataset_id}/items")).status_code == 404


async def test_a_removed_entry_is_still_a_410(client):
    assert (await client.get("/stac/collections/removed-entry")).status_code == 410


async def test_a_full_entry_is_unchanged(client):
    assert (await client.get(f"/stac/collections/{FULL[0]}")).status_code == 200


async def test_with_listed_visible_all_every_published_entry_is_named_as_before(catalogue, displayable):
    displayable("all")
    async with _running() as http:
        response = await http.get("/stac/collections", params={"entry": "listed", "limit": 100})
        # The hand entries of the checkout stand in the database too: they have no block and are named only here.
        assert {*SHOWN, *HIDDEN} <= set(_ids(response))
        assert (await http.get("/stac/collections/no-block")).status_code == 200
