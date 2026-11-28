"""The STAC Index as a register (M5-21 plan §3.1): its listing and its entries. Synthetic entries only, in the form
the index is said to have [S]; nothing here reaches the index."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

from earthx.catalog.harvest_store import ListValidators
from earthx.catalog.registry import Maturity
from earthx.catalog.sources import SourceConfig, SourceProtocol, StacFilter, StacIndexFilter
from earthx.discovery.extract import Invalid, ShapeError, extracted_sha256, extractor_version
from earthx.discovery.stac import StacListing
from earthx.discovery.stac_index import catalog_key, catalog_url, extract_catalog, index_pages
from earthx.gateway import GatewayResponse

SOURCE = SourceConfig(
    source_id="stac-index",
    protocol=SourceProtocol.STAC_INDEX,
    endpoint="https://index.example.org",
    catalog_page=None,
    filter=StacIndexFilter(),
    max_requests_per_run=5,
    max_pages_per_run=None,
    rows_per_page=None,
    full_every_days=1,
    robots_exception=None,
    maturity=Maturity.EXPERIMENTAL,
    enabled=True,
    country=None,
    dedupe_rank=9,
)

ENTRY: dict[str, Any] = {
    "id": 17,
    "slug": "example-stac-api",
    "url": "https://stac.example.org/api/v1/",
    "title": "Example STAC API",
    "summary": "Satellite data of an example agency.",
    "access": "public",
    "isApi": True,
    "created": "2021-01-01T00:00:00.000Z",
    "updated": "2026-05-01T00:00:00.000Z",
    # The two further fields of Otto's capture (28.11.2026): never kept; accessInfo is free text of the index.
    "accessInfo": None,
    "isPrivate": False,
    "email": "jane@example.org",
}


def _entry(**changes: Any) -> dict[str, Any]:
    return {**ENTRY, **changes}


class TestEntries:
    def test_an_api_entry(self) -> None:
        found = extract_catalog("example-stac-api", ENTRY, SOURCE)
        assert found.to_document() == {
            "source_key": "example-stac-api",
            "title": "Example STAC API",
            "summary": "Satellite data of an example agency.",
            "url": "https://stac.example.org/api/v1",
            "kind": "api",
            "access": "public",
            "updated": "2026-05-01T00:00:00.000Z",
        }
        # What the harvest's bookkeeping reads of every intermediate form.
        assert found.extent_known and found.link_candidates == () and found.source_rank == 3
        assert len(extracted_sha256(found)) == 64  # type: ignore[arg-type]

    def test_no_person_reaches_the_intermediate_form(self) -> None:
        entry = _entry(accessInfo="Ask jane@example.org for a key", isPrivate=True, access="protected")
        assert "jane" not in json.dumps(extract_catalog("x", entry, SOURCE).to_document())

    def test_a_static_catalogue_at_the_root_of_its_host(self) -> None:
        found = extract_catalog("s", _entry(isApi=False, url="https://data.example.org/"), SOURCE)
        assert (found.kind, found.url) == ("static", "https://data.example.org")

    @pytest.mark.parametrize("access", ["private", "protected"])
    def test_access_as_the_index_says(self, access: str) -> None:
        assert extract_catalog("x", _entry(access=access), SOURCE).access == access

    @pytest.mark.parametrize("access", [None, "PUBLIC", 1, "open"])
    def test_an_unknown_access_is_never_taken_as_public(self, access: object) -> None:
        assert extract_catalog("x", _entry(access=access), SOURCE).access == "unknown"

    @pytest.mark.parametrize(
        ("changes", "reason"),
        [
            ({"title": None}, "no_title"),
            ({"title": "   "}, "no_title"),
            ({"title": ["Example"]}, "no_title"),
            ({"url": None}, "no_link"),
            ({"url": "http://stac.example.org/api"}, "no_link"),
            ({"url": "ftp://stac.example.org/api"}, "no_link"),
            ({"url": "https://stac.example.org:8443/api"}, "no_link"),
            ({"url": "https://stac.example.org/api?token=1"}, "no_link"),
            ({"url": "https://stac.example.org/api#x"}, "no_link"),
            ({"url": "https://stac.example.org/a\nb"}, "no_link"),
            ({"url": "https://10.0.0.1/api"}, "no_link"),
            ({"url": "https://" + "a" * 3000 + ".org"}, "no_link"),
            ({"isApi": "yes"}, "shape"),
            ({"isApi": None}, "shape"),
        ],
    )
    def test_an_entry_that_cannot_be_a_find(self, changes: dict[str, Any], reason: str) -> None:
        with pytest.raises(Invalid) as raised:
            extract_catalog("x", _entry(**changes), SOURCE)
        assert raised.value.reason == reason

    def test_huge_texts_are_cut_and_odd_dates_dropped(self) -> None:
        found = extract_catalog("x", _entry(title="T" * 5000, summary="S" * 5000, updated="1" * 100), SOURCE)
        assert len(found.title) == 300 and len(found.summary) == 1000 and found.updated is None

    @pytest.mark.parametrize(
        ("entry", "key"),
        [
            ({"slug": "abc-1"}, "abc-1"),
            ({"slug": "Bad Slug", "id": 4}, "4"),
            ({"slug": None, "id": 12}, "12"),
            ({"id": True}, None),
            ({"id": -1}, None),
            ({"slug": "../etc"}, None),
            ({"slug": "a" * 200}, None),
            ([], None),
        ],
    )
    def test_the_key_of_an_entry(self, entry: object, key: str | None) -> None:
        assert catalog_key(entry) == key

    def test_the_address_of_a_catalogue(self) -> None:
        assert catalog_url("https://Stac.example.org/v1/") == "https://Stac.example.org/v1"
        assert catalog_url(42) is None

    def test_the_extractor_version_differs_from_the_stac_extractor(self) -> None:
        stac = replace(SOURCE, protocol=SourceProtocol.STAC_API, filter=StacFilter(()))
        assert extractor_version(SOURCE) != extractor_version(stac)


def _response(status: int, body: object = None, headers: dict[str, str] | None = None) -> GatewayResponse:
    content = b"" if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    return GatewayResponse(status, headers or {}, content)


async def _pages(answer: GatewayResponse, known: ListValidators | None = None) -> tuple[list[Any], StacListing, list]:
    asked: list[tuple[str, Any]] = []

    async def fetch(url: str, *, headers: Any = None, params: Any = None) -> GatewayResponse:
        asked.append((url, headers))
        return answer

    listing = StacListing()
    pages = [page async for page in index_pages(fetch, SOURCE, known, listing)]
    return pages, listing, asked


class TestListing:
    @pytest.mark.anyio
    async def test_one_page_with_its_validators(self) -> None:
        pages, listing, asked = await _pages(_response(200, [ENTRY, {"slug": None}], {"etag": 'W/"1"'}))
        assert asked == [("https://index.example.org/api/catalogs", None)]
        assert pages == [[("example-stac-api", ENTRY), (None, {"slug": None})]]
        assert listing.complete and listing.validators == ListValidators('W/"1"', None)

    @pytest.mark.anyio
    async def test_a_304_on_the_stored_etag_leaves_every_find(self) -> None:
        pages, listing, asked = await _pages(_response(304), ListValidators('W/"1"', None))
        assert pages == [] and listing.not_modified and not listing.complete
        assert asked[0][1] == {"if-none-match": 'W/"1"'}

    @pytest.mark.anyio
    async def test_the_date_is_asked_where_there_is_no_etag(self) -> None:
        _, _, asked = await _pages(_response(200, []), ListValidators(None, "Sat, 01 Nov 2026 00:00:00 GMT"))
        assert asked[0][1] == {"if-modified-since": "Sat, 01 Nov 2026 00:00:00 GMT"}

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "answer",
        [
            _response(304),  # a 304 without having asked for one
            _response(500, {"error": "x"}),
            _response(200, b"<html>"),
            _response(200, {"catalogs": [ENTRY]}),
            _response(200, "a list"),
        ],
    )
    async def test_an_index_of_another_shape_ends_the_run(self, answer: GatewayResponse) -> None:
        with pytest.raises(ShapeError):
            await _pages(answer)
