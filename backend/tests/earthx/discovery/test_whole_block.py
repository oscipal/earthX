"""A24b: all types of a WFS as one block (docs/plans/anzeige/a24-typwahl-wfs.md §10.1, §10.7; F4, F10–F12).

The capabilities are built here, with invented names under ``example.org``; nothing reaches a network.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_tiles import split_query, unquote_value
from earthx.discovery.display_fetch import Answer
from earthx.discovery.display_probe import PROBES, Draft, Note
from earthx.discovery.feature_capabilities import (
    ENTRY_COUNT,
    MAX_LABEL_CHARS,
    MAX_TYPES_BYTES,
    MAX_WHOLE_PAGES,
    MAX_WHOLE_TYPES,
    PAGE_MAX,
    UNKNOWN_PAGES,
    FeatureService,
    TypeKeys,
    entry_resource,
    estimated_pages,
    read_oapif,
    read_wfs,
)
from earthx.discovery.map_capabilities import Refusal
from earthx.processing.vector_import import ONE_ANSWER_MAX, ImportLimits

HREF = "https://example.org/wfs?SERVICE=WFS"
GML = "http://www.opengis.net/gml/3.2"


def _capabilities(count: int, *, links: list[str | None] | None = None, paged: bool = True, version: str = "2.0.0",
                  titles: list[str | None] | None = None, last_crs: str = "urn:ogc:def:crs:EPSG::25832") -> bytes:
    types = []
    for i in range(count):
        link = (links or [None] * count)[i]
        title = (titles or [f"Thema {i}"] * count)[i]
        types.append(
            f"<FeatureType><Name>bsp:t{i}</Name>{f'<Title>{title}</Title>' if title is not None else ''}"
            f"<DefaultCRS>{last_crs if i == count - 1 else 'urn:ogc:def:crs:EPSG::25832'}</DefaultCRS>"
            f"{f'<MetadataURL xlink:href=\"{link}\"/>' if link else ''}"
            f"<ows:WGS84BoundingBox><ows:LowerCorner>{6 + i / 100} 47</ows:LowerCorner>"
            f"<ows:UpperCorner>{7 + i / 100} 48</ows:UpperCorner></ows:WGS84BoundingBox></FeatureType>")
    paging = ('<ows:Constraint name="ImplementsResultPaging"><ows:NoValues/><ows:DefaultValue>TRUE</ows:DefaultValue>'
              "</ows:Constraint>") if paged else ""
    return (f'<wfs:WFS_Capabilities version="{version}" xmlns="http://www.opengis.net/wfs/2.0" '
            'xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:ows="http://www.opengis.net/ows/1.1" '
            'xmlns:xlink="http://www.w3.org/1999/xlink"><ows:OperationsMetadata>'
            '<ows:Operation name="GetFeature"><ows:DCP><ows:HTTP><ows:Get xlink:href="https://example.org/wfs?"/>'
            "</ows:HTTP></ows:DCP></ows:Operation>"
            f"{paging}</ows:OperationsMetadata><FeatureTypeList>{''.join(types)}</FeatureTypeList>"
            "</wfs:WFS_Capabilities>").encode()


def _query(url: str) -> dict[str, str]:
    return {key.upper(): unquote_value(value) for key, value in split_query(url)[1]}


def _block(result: FeatureService | Refusal) -> FeatureService:
    assert isinstance(result, FeatureService), result
    return result


# --- The rule (§10.1) ------------------------------------------------------------------------------------------------


def test_a_service_with_one_entry_and_no_rule_to_choose_is_one_block_of_all_its_types() -> None:
    found = _block(read_wfs(_capabilities(3), HREF, TypeKeys(entries=1)))
    assert found.type_by == "whole"
    assert _query(found.pages)["TYPENAMES"] == "bsp:t0,bsp:t1,bsp:t2"
    assert _query(found.first)["TYPENAMES"] == "bsp:t0", "the first page of the version is that of the first type"
    assert found.hits is None, "a block asks for no number in the probe (§10.3)"
    assert found.types == (("bsp:t0", "Thema 0"), ("bsp:t1", "Thema 1"), ("bsp:t2", "Thema 2"))
    assert found.bounds == (6.0, 47.0, 7.02, 48.0)
    assert all(f"bsp:t{i}" in found.description for i in range(3))
    assert estimated_pages(found, None) == 3 * UNKNOWN_PAGES


def test_a_rule_that_names_one_type_comes_before_the_block() -> None:
    found = _block(read_wfs(_capabilities(3), HREF, TypeKeys(entry_title="Thema 1", entries=1)))
    assert (found.type_by, found.types, _query(found.pages)["TYPENAMES"]) == ("entry_title", (), "bsp:t1")


@pytest.mark.parametrize(("count", "expected"), [(MAX_WHOLE_TYPES, None), (MAX_WHOLE_TYPES + 1, "whole:types_gt_25")])
def test_at_most_25_types_make_a_block(count: int, expected: str | None) -> None:
    found = read_wfs(_capabilities(count), HREF, TypeKeys(entries=1))
    if expected is None:
        assert _block(found).type_by == "whole" and len(_block(found).types) == 25
        assert estimated_pages(_block(found), None) == MAX_WHOLE_PAGES, "25 × 50 pages, at most 500"
    else:
        assert isinstance(found, Refusal) and found == "type_ambiguous"
        assert found.detail == ("no_match", "keys:none", "types_le_50", expected)


@pytest.mark.parametrize(("links", "entries", "whole"), [
    (["https://md.example.org/a"] * 3, 2, True),  # several entries, one link shared by all types
    (["https://md.example.org/a"] * 3, None, True),
    (["https://md.example.org/a", "https://md.example.org/a ", "https://md.example.org/a"], 4, True),
    (["https://md.example.org/a", "https://md.example.org/b", "https://md.example.org/a"], 2, False),
    (["https://md.example.org/a", None, "https://md.example.org/a"], 2, False),
    ([None, None, None], 2, False),
    ([None, None, None], None, False),
])
def test_two_entries_need_one_metadata_link_shared_by_all_types(
    links: list[str | None], entries: int | None, whole: bool
) -> None:
    found = read_wfs(_capabilities(3, links=links), HREF, TypeKeys(entries=entries))
    if whole:
        assert _block(found).type_by == "whole"
    else:
        assert isinstance(found, Refusal) and found.detail[-1] == "whole:shared"


def test_the_label_is_the_title_else_the_local_name_and_never_a_long_or_unprintable_title() -> None:
    found = _block(read_wfs(_capabilities(3, titles=[None, "x" * 201, "Gewässer"]), HREF, TypeKeys(entries=1)))
    assert found.types == (("bsp:t0", "t0"), ("bsp:t1", "t1"), ("bsp:t2", "Gewässer"))


@pytest.mark.parametrize("last_crs", ["Lokal", "urn:ogc:def:crs:EPSG::25833", "urn:ogc:def:crs:OGC:1.3:CRS84"])
def test_types_of_another_or_no_known_crs_are_no_block(last_crs: str) -> None:
    # Each type answers in its own default CRS, and the import puts all pages into one layer (review B1).
    found = read_wfs(_capabilities(2, last_crs=last_crs), HREF, TypeKeys(entries=1))
    assert isinstance(found, Refusal) and found == "type_ambiguous" and found.detail[-1] == "whole:crs"


def test_one_crs_in_two_spellings_is_one_crs() -> None:
    assert _block(read_wfs(_capabilities(2, last_crs="EPSG:25832"), HREF, TypeKeys(entries=1)))


def test_labels_beyond_the_column_of_the_request_are_no_block() -> None:
    # The labels go to earthx_display_import.types, at most 32 KB (migration 062, review H1). Titles are cut to 200
    # characters, so 25 types of four-byte titles fit; type names have no limit of their own.
    from earthx.discovery.feature_capabilities import _as_block, _Type

    one = TypeKeys(entries=1)
    titled = [_Type(f"bsp:t{i}", "\U0001F30D" * (MAX_LABEL_CHARS + 50)) for i in range(MAX_WHOLE_TYPES)]
    assert _as_block(titled, one, True) is None
    named = [_Type(f"bsp:{'n' * 700}{i}", None) for i in range(MAX_WHOLE_TYPES)]
    assert _as_block(named, one, True) == "whole:labels"
    assert _as_block(named[:20], one, True) is None


def test_the_limit_of_the_labels_is_the_check_of_migration_062() -> None:
    sql = (Path(__file__).parents[3] / "earthx/catalog/migrations/062_display_import_types.sql").read_text()
    assert f"octet_length(types::text) <= {MAX_TYPES_BYTES}" in sql


def test_a_block_without_pages_reckons_one_page_a_type() -> None:
    found = _block(read_wfs(_capabilities(4, paged=False), HREF, TypeKeys(entries=1)))
    assert not found.paged and "COUNT" not in _query(found.pages) and estimated_pages(found, None) == 4


def test_a_block_of_wfs_1_1_names_its_types_in_typename() -> None:
    found = _block(read_wfs(_capabilities(2, version="1.1.0"), HREF, TypeKeys(entries=1)))
    assert _query(found.pages)["TYPENAME"] == "bsp:t0,bsp:t1" and not found.paged


def test_ogc_api_features_stays_ambiguous_and_names_why() -> None:
    body = (b'{"collections": [{"id": "a", "itemType": "feature"}, {"id": "b"}, {"id": "c"}]}')
    found = read_oapif(body, "https://example.org/ogc/collections", "list", TypeKeys(entries=1))
    assert isinstance(found, Refusal) and found.detail[-1] == "whole:oapif"


# --- An address with several types (F10 = 1) ------------------------------------------------------------------------


def test_an_address_with_several_types_is_a_block_of_those_under_the_same_rule() -> None:
    href = HREF + "&TYPENAMES=bsp:t2,t0"
    found = _block(read_wfs(_capabilities(3), href, TypeKeys(entries=1)))
    assert (found.type_by, _query(found.pages)["TYPENAMES"]) == ("whole", "bsp:t2,bsp:t0")
    refused = read_wfs(_capabilities(3), href, TypeKeys(entries=2))
    assert isinstance(refused, Refusal) and refused.detail == ("address_many", "types_le_10", "whole:shared")
    shared = read_wfs(_capabilities(3, links=["https://md.example.org/a"] * 3), href, TypeKeys(entries=2))
    assert _block(shared).type_by == "whole"


@pytest.mark.parametrize(("names", "expected"), [
    ("bsp:t0,bsp:t9", "type_missing"),
    ("bsp:t0,t0", "type_ambiguous"),
    ("bsp:t0,", "type_ambiguous"),
])
def test_an_address_with_a_missing_repeated_or_empty_type_is_no_block(names: str, expected: str) -> None:
    assert read_wfs(_capabilities(3), f"{HREF}&TYPENAMES={names}", TypeKeys(entries=1)) == expected


def test_the_note_names_no_type_and_no_title() -> None:
    found = read_wfs(_capabilities(30), HREF, TypeKeys(entries=1))
    assert isinstance(found, Refusal) and not any("t1" in part or "Thema" in part for part in found.detail)


# --- The probe and its recheck ---------------------------------------------------------------------------------------


def _fetcher(body: bytes, asked: list[str]):
    async def fetch(url: str, *, head: bool = False, first: int | None = None, accept: str | None = None) -> Answer:
        asked.append(url)
        query = _query(url)
        if query.get("REQUEST") == "GetCapabilities":
            return Answer(200, "text/xml", body)
        return Answer(200, "application/gml+xml", f'<wfs:FeatureCollection xmlns:wfs="{GML}"/>'.encode())

    return fetch


def test_the_probe_of_a_block_asks_twice_and_its_recheck_finds_the_same_block() -> None:
    profile = read_display_profiles()["vector-service"]
    asked: list[str] = []
    fetch = _fetcher(_capabilities(3), asked)
    resource = entry_resource({"href": HREF, "format": "WFS"}, None, [], None, (), 1)
    found = asyncio.run(PROBES["vector-service"](resource, profile, fetch))
    assert isinstance(found, Draft) and found.whole and found.type_by == "whole" and len(found.types) == 3
    assert len(asked) == 2 and not any("RESULTTYPE" in url.upper() for url in asked), "capabilities and a first page"
    assert found.pages == 150
    again = asyncio.run(PROBES["vector-service"]({"href": found.address.endpoint, ENTRY_COUNT: 1}, profile, fetch))
    assert isinstance(again, Draft) and again.address == found.address and again.types == found.types
    # A second entry at the service since the probe: without a shared link the block is no longer allowed.
    shared = asyncio.run(PROBES["vector-service"]({"href": found.address.endpoint, ENTRY_COUNT: 2}, profile, fetch))
    assert isinstance(shared, Note) and shared.reason == "type_ambiguous" and shared.detail[-1] == "whole:shared"
    pages = [_query(url) for url in asked if _query(url).get("REQUEST") == "GetFeature"]
    assert len(pages) == 2 and not any("," in page.get("TYPENAMES", "") for page in pages), \
        "the list of a block is only its key: in WFS 2.0 it would be a join (F10)"


def test_the_probe_of_a_block_without_pages_is_no_paging_missing() -> None:
    profile = read_display_profiles()["vector-service"]
    resource = entry_resource({"href": HREF, "format": "WFS"}, None, [], None, (), 1)
    found = asyncio.run(PROBES["vector-service"](resource, profile, _fetcher(_capabilities(2, paged=False), [])))
    assert isinstance(found, Draft) and found.pages == 2


def test_the_limits_of_discovery_and_of_the_import_are_the_same() -> None:
    assert MAX_WHOLE_PAGES == ImportLimits().max_pages
    assert ONE_ANSWER_MAX == PAGE_MAX
