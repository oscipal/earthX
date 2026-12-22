"""M5-47: the CDSE dialect of the STAC API adapter (plan §3.2, §9a; Otto's measurements S1-S5 of 20.12.2026).

The source is synthetic: ``tests/fixtures/cdse/search_page.json`` is written by hand in the shape Otto measured (the
marker as ``token`` in the body of the ``next`` link, ``s3://eodata/`` addresses, ``alternate`` links behind OIDC, a
``_private`` block, only ``numberReturned``). No product, id or address in it is real.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from earthx.adapters import SearchParams, stac_api
from earthx.adapters.stac_api import (
    CDSE,
    CDSE_ARRAY_PROPERTIES,
    StacDialect,
    cql2_json,
    dialect_of,
    get_item,
    search_items,
)
from earthx.catalog.registry import AdapterKind
from earthx.catalog.search_filters import RangeCondition, ValuesCondition
from earthx.gateway import Policy, UpstreamError
from earthx.gateway.client import Gateway
from tests.catalog.entries import REGISTRY

pytestmark = pytest.mark.anyio

ENTRY = REGISTRY.get("sentinel-1-grd-cdse")
CATALOGUE = "stac.dataspace.copernicus.eu"
STORE = "https://eodata.dataspace.copernicus.eu/eodata/"
PAGE = json.loads((Path(__file__).resolve().parents[2] / "fixtures" / "cdse" / "search_page.json").read_text("utf-8"))


@pytest.fixture(autouse=True)
def no_pause_left_over(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stac_api, "_PAUSED_UNTIL", {})


class Source:
    """The catalogue: answers each request with the next of ``answers`` and keeps what it was asked."""

    def __init__(self, *answers: httpx.Response) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def gateway(self) -> Gateway:
        async def sleep(seconds: float) -> None:
            return None

        return Gateway(
            Policy(allowed_hosts=frozenset({CATALOGUE})),
            transport=httpx.MockTransport(self.handler),
            resolve=lambda host, port: ("93.184.216.34",),
            sleep=sleep,
        )

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(request.content) for request in self.requests]


def _ok(payload: Any = PAGE) -> httpx.Response:
    return httpx.Response(200, json=payload)


class TestTheDialect:
    def test_the_entry_finds_it(self) -> None:
        assert dialect_of(ENTRY) is CDSE and CDSE.kind is AdapterKind.CDSE_STAC_V1

    @pytest.mark.parametrize("pause", [0.0, -1.0, 301.0])
    def test_a_pause_out_of_range_is_refused(self, pause: float) -> None:
        with pytest.raises(ValueError, match="pause after a 429"):
            StacDialect(
                kind=AdapterKind.CDSE_STAC_V1,
                marker_field="token",
                filters=CDSE.filters,
                write_conditions=CDSE.write_conditions,
                normalize_item=CDSE.normalize_item,
                rate_limit_pause_s=pause,
            )


class TestTheItems:
    async def test_only_the_files_in_the_store_stay_under_https_and_without_alternate(self) -> None:
        source = Source(_ok())
        async with source.gateway() as gateway:
            page = await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)
        (item,) = page.items
        assert set(item["assets"]) == {
            "vv", "vh", "safe_manifest", "schema-calibration-vv", "schema-noise-vv", "schema-product-vv"
        }
        assert all(asset["href"].startswith(STORE) for asset in item["assets"].values())
        assert all("alternate" not in asset for asset in item["assets"].values())

    async def test_the_private_block_of_the_provider_never_comes_through(self) -> None:
        source = Source(_ok())
        async with source.gateway() as gateway:
            page = await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)
        assert "_private" not in page.items[0]["properties"]
        assert "00000000-0000-4000-8000-000000000000" not in json.dumps(page.items)
        assert page.items[0]["properties"]["product:timeliness_category"] == "NRT-3h"

    async def test_one_item_is_fetched_and_kept_the_same_way(self) -> None:
        source = Source(_ok(PAGE["features"][0]))
        async with source.gateway() as gateway:
            item = await get_item(ENTRY, PAGE["features"][0]["id"], gateway=gateway)
        assert "_private" not in item["properties"] and "Product" not in item["assets"]
        assert source.requests[0].url.path.endswith(f"/collections/sentinel-1-grd/items/{item['id']}")

    def test_an_item_without_assets_or_properties_only_gets_the_version(self) -> None:
        assert CDSE.normalize_item({"id": "x", "stac_version": "1.1.0"}) == {"id": "x", "stac_version": "1.0.0"}

    async def test_the_item_is_stac_1_0_with_the_band_fields_in_raster_bands(self) -> None:
        source = Source(_ok())
        async with source.gateway() as gateway:
            (item,) = (await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)).items
        vv = item["assets"]["vv"]
        assert item["stac_version"] == "1.0.0"
        assert vv["raster:bands"] == [{"nodata": 0, "data_type": "uint16"}]
        assert "nodata" not in vv and "data_type" not in vv
        # Located by GCPs only: no code in 1.1, no EPSG in 1.0.
        assert vv["proj:epsg"] is None and "proj:code" not in vv

    def test_the_extensions_of_1_1_are_named_as_their_1_0_releases_and_others_stay(self) -> None:
        item = {
            "stac_extensions": [
                "https://stac-extensions.github.io/projection/v2.0.0/schema.json",
                "https://stac-extensions.github.io/sar/v1.2.0/schema.json",
            ]
        }
        assert CDSE.normalize_item(item)["stac_extensions"] == [
            "https://stac-extensions.github.io/projection/v1.1.0/schema.json",
            "https://stac-extensions.github.io/sar/v1.2.0/schema.json",
        ]

    @pytest.mark.parametrize(
        ("code", "expected"),
        [("EPSG:32633", {"proj:epsg": 32633}), (None, {"proj:epsg": None}), ("IAU:30100", {"proj:code": "IAU:30100"})],
    )
    def test_a_code_becomes_an_epsg_number_only_where_it_is_one(self, code: object, expected: dict) -> None:
        assert CDSE.normalize_item({"properties": {"proj:code": code}})["properties"] == expected

    def test_raster_bands_the_source_gives_are_not_overwritten(self) -> None:
        asset = {"href": "s3://eodata/a.tif", "nodata": 0, "raster:bands": [{"nodata": 1}]}
        assert CDSE.normalize_item({"assets": {"a": asset}})["assets"]["a"]["raster:bands"] == [{"nodata": 1}]


class TestThePages:
    async def test_the_marker_is_the_token_of_the_next_link_and_goes_back_as_token(self) -> None:
        source = Source(_ok(), _ok({**PAGE, "links": []}))
        async with source.gateway() as gateway:
            first = await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)
            second = await search_items(ENTRY, SearchParams(limit=1, page_token=first.next_page_token), gateway=gateway)
        assert source.bodies[1] == {**source.bodies[0], "token": PAGE["links"][0]["body"]["token"]}
        assert second.next_page_token is None

    async def test_only_number_returned_is_no_count(self) -> None:
        source = Source(_ok())
        async with source.gateway() as gateway:
            page = await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)
        assert page.matched is None

    async def test_conditions_go_as_cql2_json_and_never_in_the_query_extension(self) -> None:
        """The query extension answered 400 to a condition on ``sat:orbit_state`` (run 3, 21.12.2026)."""
        source = Source(_ok())
        conditions = {"sat:orbit_state": ValuesCondition(("ascending",))}
        async with source.gateway() as gateway:
            await search_items(ENTRY, SearchParams(limit=1, conditions=conditions), gateway=gateway)
        body = source.bodies[0]
        assert "query" not in body and body["filter-lang"] == "cql2-json"
        assert body["filter"] == {"op": "=", "args": [{"property": "sat:orbit_state"}, "ascending"]}

    async def test_the_next_page_keeps_the_filter(self) -> None:
        source = Source(_ok(), _ok({**PAGE, "links": []}))
        conditions = {"sat:orbit_state": ValuesCondition(("ascending",))}
        async with source.gateway() as gateway:
            first = await search_items(ENTRY, SearchParams(limit=1, conditions=conditions), gateway=gateway)
            await search_items(
                ENTRY, SearchParams(limit=1, conditions=conditions, page_token=first.next_page_token), gateway=gateway
            )
        assert source.bodies[1]["filter"] == source.bodies[0]["filter"]


class TestTheCql2Filter:
    def test_several_values_are_an_or_of_equals(self) -> None:
        written = cql2_json({"sar:instrument_mode": ValuesCondition(("EW", "IW"))})
        assert written["filter"] == {
            "op": "or",
            "args": [
                {"op": "=", "args": [{"property": "sar:instrument_mode"}, "EW"]},
                {"op": "=", "args": [{"property": "sar:instrument_mode"}, "IW"]},
            ],
        }

    def test_a_range_names_only_its_bounds(self) -> None:
        assert cql2_json({"sat:relative_orbit": RangeCondition(10, None)})["filter"] == {
            "op": ">=", "args": [{"property": "sat:relative_orbit"}, 10],
        }
        both = cql2_json({"sat:relative_orbit": RangeCondition(10, 20)})["filter"]
        assert both["op"] == "and" and [part["op"] for part in both["args"]] == [">=", "<="]

    def test_a_list_property_overlaps_the_chosen_values(self) -> None:
        written = cql2_json({"sar:polarizations": ValuesCondition(("HH", "HV"))}, arrays=CDSE_ARRAY_PROPERTIES)
        assert written["filter"] == {"op": "a_overlaps", "args": [{"property": "sar:polarizations"}, ["HH", "HV"]]}

    def test_conditions_on_several_properties_must_all_hold(self) -> None:
        written = cql2_json(
            {"sat:orbit_state": ValuesCondition(("descending",)), "sat:relative_orbit": RangeCondition(None, 44)}
        )
        assert written["filter"]["op"] == "and" and len(written["filter"]["args"]) == 2

    def test_no_condition_writes_nothing(self) -> None:
        assert cql2_json({}) == {} and cql2_json({"sat:relative_orbit": RangeCondition(None, None)}) == {}

    def test_every_filter_of_the_entry_can_be_written(self) -> None:
        for search_filter in ENTRY.search_filters:
            if search_filter.values:
                condition = ValuesCondition((search_filter.values[0].value,))
            else:
                condition = RangeCondition(search_filter.minimum, search_filter.maximum)
            written = CDSE.write_conditions({search_filter.property: condition})
            assert set(written) == {"filter-lang", "filter"}


class TestTheRateLimit:
    """S5: a burst is answered 429 without Retry-After; one attempt, then the source rests for the dialect's pause."""

    async def test_a_429_is_not_asked_again_and_the_next_search_is_not_sent(self) -> None:
        source = Source(httpx.Response(429, json={"error": "WAF", "message": "Rate limit exceeded"}))
        async with source.gateway() as gateway:
            with pytest.raises(UpstreamError) as first:
                await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)
            with pytest.raises(UpstreamError) as second:
                await get_item(ENTRY, "SYNTH", gateway=gateway)
        assert first.value.status_code == second.value.status_code == 429
        assert len(source.requests) == 1

    async def test_after_the_pause_the_source_is_asked_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        clock = [1000.0]
        monkeypatch.setattr(stac_api.time, "monotonic", lambda: clock[0])
        source = Source(httpx.Response(429), _ok())
        async with source.gateway() as gateway:
            with pytest.raises(UpstreamError):
                await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)
            clock[0] += CDSE.rate_limit_pause_s or 0.0
            page = await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)
        assert len(page.items) == 1 and len(source.requests) == 2

    async def test_a_503_is_not_tried_again_at_once_either(self) -> None:
        source = Source(httpx.Response(503), _ok())
        async with source.gateway() as gateway:
            with pytest.raises(UpstreamError):
                await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)
        assert len(source.requests) == 1

    async def test_a_503_does_not_pause_the_source(self) -> None:
        source = Source(httpx.Response(503), _ok())
        async with source.gateway() as gateway:
            with pytest.raises(UpstreamError):
                await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)
            page = await search_items(ENTRY, SearchParams(limit=1), gateway=gateway)
        assert len(page.items) == 1
