"""T-A: a feature service (WFS 2.0/1.1, OGC API Features) as the plan of a vector import or a note (A4b, plan
``docs/plans/anzeige/a4b-a12c-vektoren.md`` §4.2, §4.6, §4.7; adr/0039 §5.4, §8.5).

Synthetic answers under ``tests/fixtures/display/features`` (README one folder up); the error cases change one place by
text. Nothing here reaches a network: the probe gets a fetch that answers from a table.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_tiles import split_query, unquote_value
from earthx.discovery.display_fetch import Answer
from earthx.discovery.display_probe import PROBES, Draft, Note
from earthx.discovery.feature_capabilities import (
    MAX_FEATURES,
    UNKNOWN_PAGES,
    FeatureService,
    TypeKeys,
    estimated_pages,
    first_page_kind,
    oapif_start,
    read_hits,
    read_oapif,
    read_oapif_matched,
    read_wfs,
    service_kind,
    service_version,
    wfs_capabilities_url,
)
from earthx.discovery.map_capabilities import Refusal

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "display" / "features"
WFS_20 = (FIXTURES / "wfs-2.0.0.xml").read_text(encoding="utf-8")
WFS_11 = (FIXTURES / "wfs-1.1.0.xml").read_text(encoding="utf-8")
HITS = (FIXTURES / "hits-2.0.xml").read_bytes()
HITS_UNKNOWN = (FIXTURES / "hits-unknown.xml").read_bytes()
PAGE_GML = (FIXTURES / "page.gml").read_bytes()
COLLECTIONS = (FIXTURES / "oapif-collections.json").read_text(encoding="utf-8")
ITEMS = (FIXTURES / "oapif-items.json").read_bytes()
HREF = "https://example.org/wfs?SERVICE=WFS&TYPENAMES=bsp:schutzgebiete"
OAPIF = "https://example.org/ogc/collections"
PROFILE = read_display_profiles()["vector-service"]


def _wfs(text: str = WFS_20, href: str = HREF, title: str | None = None) -> FeatureService | Refusal:
    return read_wfs(text.encode("utf-8"), href, TypeKeys(resource_title=title))


def _found(result: FeatureService | Refusal) -> FeatureService:
    assert isinstance(result, FeatureService), result
    return result


def _query(url: str) -> dict[str, str]:
    return {key.upper(): unquote_value(value) for key, value in split_query(url)[1]}


# --- What a service is and where its capabilities are ----------------------------------------------------------------


@pytest.mark.parametrize(("href", "token", "kind"), [
    ("https://example.org/wfs?SERVICE=WFS", "", "wfs"),
    ("https://example.org/wfs", "WFS", "wfs"),
    ("https://example.org/ogc/collections/seen", "", "oapif"),
    ("https://example.org/ogc", "OGCAPIFEATURES", "oapif"),
    ("https://example.org/ogc/collections?service=wfs", "", "wfs"),
])
def test_the_kind_of_a_service_comes_from_its_parameter_its_format_or_its_path(href: str, token: str, kind: str) -> None:
    assert service_kind(href, token) == kind


def test_the_capabilities_drop_the_parameters_of_a_request_and_keep_the_rest() -> None:
    url = wfs_capabilities_url("https://example.org/wfs?map=schutz&SERVICE=WFS&request=GetFeature&TYPENAMES=x&COUNT=5"
                               "&bbox=1,2,3,4")
    assert url.startswith("https://example.org/wfs?")
    assert _query(url) == {"MAP": "schutz", "SERVICE": "WFS", "REQUEST": "GetCapabilities",
                           "ACCEPTVERSIONS": "2.0.0,1.1.0"}


def test_the_capabilities_ask_the_version_the_address_names_and_only_one_that_looks_like_a_version() -> None:
    assert _query(wfs_capabilities_url("https://example.org/wfs?VERSION=1.1.0"))["VERSION"] == "1.1.0"
    asked = _query(wfs_capabilities_url("https://example.org/wfs?VERSION=2.0.0%27%3B"))
    assert "VERSION" not in asked and asked["ACCEPTVERSIONS"] == "2.0.0,1.1.0"


# --- WFS 2.0 ---------------------------------------------------------------------------------------------------------


def test_a_wfs_2_with_pages_and_geojson_pages_through_its_getfeature_on_the_same_host() -> None:
    found = _found(_wfs())
    assert (found.service, found.paged, found.page_size, found.output) == ("wfs", True, 2000, "json")
    assert found.pages.startswith("https://example.org/wfs?")
    assert _query(found.pages) == {"MAP": "schutz", "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature",
                                   "TYPENAMES": "bsp:schutzgebiete",
                                   "OUTPUTFORMAT": "application/json; subtype=geojson", "COUNT": "2000"}
    assert _query(found.first)["COUNT"] == "100"
    assert _query(found.hits or "")["RESULTTYPE"] == "hits"
    assert "OUTPUTFORMAT" not in _query(found.hits or "")
    assert found.bounds is not None and found.bounds[0] == pytest.approx(9.5)
    assert "bsp:schutzgebiete" in found.description


def test_a_count_default_above_the_largest_page_is_cut_and_one_without_it_takes_the_default_page() -> None:
    assert _found(_wfs(WFS_20.replace(">2000<", ">20000<"))).page_size == 5000
    without = WFS_20.replace("<ows:DefaultValue>2000</ows:DefaultValue>", "")
    assert _found(_wfs(without)).page_size == 1000


def test_a_wfs_2_without_result_paging_asks_its_features_in_one_request() -> None:
    found = _found(_wfs(WFS_20.replace("<ows:DefaultValue>TRUE</ows:DefaultValue>",
                                       "<ows:DefaultValue>FALSE</ows:DefaultValue>")))
    assert not found.paged
    assert "COUNT" not in _query(found.pages)


@pytest.mark.parametrize(("href", "title", "expected"), [
    ("https://example.org/wfs?TYPENAMES=bsp:pegel", None, "bsp:pegel"),
    ("https://example.org/wfs?typeName=pegel", None, "bsp:pegel"),
    ("https://example.org/wfs", "Pegelstellen", "bsp:pegel"),
    ("https://example.org/wfs", "schutzgebiete", "bsp:schutzgebiete"),
])
def test_the_type_is_the_one_the_address_names_else_the_one_with_the_title(
        href: str, title: str | None, expected: str) -> None:
    assert _query(_found(_wfs(href=href, title=title)).pages)["TYPENAMES"] == expected


def test_several_types_without_a_rule_to_choose_are_ambiguous_and_the_note_names_no_type() -> None:
    refused = _wfs(href="https://example.org/wfs", title="Alles")
    assert refused == "type_ambiguous"
    assert isinstance(refused, Refusal) and refused.detail == ("no_match", "keys:resource", "types_le_10", "whole:shared")
    many = _wfs(href="https://example.org/wfs?TYPENAMES=bsp:pegel,bsp:schutzgebiete")
    assert isinstance(many, Refusal) and many.detail == ("address_many", "types_le_10", "whole:shared")
    assert not any("pegel" in part or "schutz" in part for part in refused.detail + many.detail)


def test_a_type_the_address_names_that_the_service_lacks_is_missing() -> None:
    assert _wfs(href="https://example.org/wfs?TYPENAMES=bsp:strassen") == "type_missing"


@pytest.mark.parametrize(("change", "code"), [
    (("version=\"2.0.0\"", "version=\"1.0.0\""), "wfs_version"),
    (("WFS_Capabilities version", "ServiceExceptionReport version"), "capabilities_invalid"),
    (("urn:ogc:def:crs:EPSG::25832", "urn:ogc:def:crs:LOCAL::1"), "crs_unknown"),
    (("https://example.org/wfs?map=schutz", "https://other.example.net/wfs"), "endpoint_offhost"),
    (("https://example.org/wfs?map=schutz", "http://example.org/wfs"), "http_only"),
    (("https://example.org/wfs?map=schutz", "https://user:pw@example.org/wfs"), "credentials"),
    (("https://example.org/wfs?map=schutz", "https://example.org/wfs?apikey=x"), "credentials"),
    (("<wfs:Name>bsp:schutzgebiete</wfs:Name>", "<wfs:Name></wfs:Name>"), "capabilities_invalid"),
])
def test_a_wfs_that_cannot_be_read_safely_is_a_note(change: tuple[str, str], code: str) -> None:
    assert _wfs(WFS_20.replace(*change)) == code


@pytest.mark.parametrize("body", [b"", b"not xml", b"<a><b></a>", b"<!DOCTYPE x [<!ENTITY e 'x'>]><x>&e;</x>"])
def test_broken_or_unsafe_capabilities_are_invalid(body: bytes) -> None:
    assert read_wfs(body, HREF) == "capabilities_invalid"


def test_a_type_name_with_a_control_character_in_the_address_is_refused() -> None:
    assert _wfs(href="https://example.org/wfs?TYPENAMES=a%0Ab") == "address"


# --- WFS 1.1 ---------------------------------------------------------------------------------------------------------


def test_a_wfs_1_1_has_no_pages_reads_gml_and_names_its_type_with_typename() -> None:
    found = _found(read_wfs(WFS_11.encode("utf-8"), "https://example.org/geo/wfs"))
    assert (found.paged, found.output) == (False, "gml")
    pages = _query(found.pages)
    assert pages["TYPENAME"] == "wege" and "OUTPUTFORMAT" not in pages and "COUNT" not in pages
    assert _query(found.first)["MAXFEATURES"] == "100"


# --- The number of features ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("body", "matched"), [
    (HITS, 4500),
    (HITS_UNKNOWN, None),
    (b'<FeatureCollection numberOfFeatures="12"/>', 12),
    (b"<ExceptionReport/>", None),
    (b"", None),
    (b'<FeatureCollection numberMatched="-3"/>', None),
    (b'<FeatureCollection numberMatched="99999999999999"/>', None),
])
def test_the_number_of_a_wfs_is_read_only_from_a_collection(body: bytes, matched: int | None) -> None:
    assert read_hits(body) == matched


def test_the_pages_in_the_budget_come_from_the_number_or_a_fixed_guess() -> None:
    found = _found(_wfs())
    assert estimated_pages(found, 4500) == 3
    assert estimated_pages(found, 0) == 1
    assert estimated_pages(found, None) == UNKNOWN_PAGES
    single = _found(read_wfs(WFS_11.encode("utf-8"), "https://example.org/geo/wfs"))
    assert estimated_pages(single, None) == 1


def test_the_version_ignores_the_time_stamp_and_follows_the_number_and_the_features() -> None:
    found = _found(_wfs())
    first = service_version(found, 2, PAGE_GML)
    assert first == service_version(found, 2, PAGE_GML.replace(b"2026-12-01T10:00:00Z", b"2026-12-02T08:00:00Z"))
    assert first != service_version(found, 3, PAGE_GML)
    assert first != service_version(found, 2, PAGE_GML.replace(b"Gebiet A", b"Gebiet C"))
    assert len(first) == 16


# --- OGC API Features ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("href", "start"), [
    ("https://example.org/ogc/collections/seen", ("collection", "https://example.org/ogc/collections/seen")),
    ("https://example.org/ogc/collections/seen/items?f=json",
     ("collection", "https://example.org/ogc/collections/seen")),
    ("https://example.org/ogc/collections/", ("list", "https://example.org/ogc/collections")),
    ("https://example.org/ogc", ("list", "https://example.org/ogc/collections")),
])
def test_the_start_of_ogc_api_features_is_the_collection_or_the_list(href: str, start: tuple[str, str]) -> None:
    assert oapif_start(href) == start


def test_the_list_keeps_only_collections_of_features_and_pages_through_the_geojson_items() -> None:
    found = read_oapif(COLLECTIONS.encode("utf-8"), OAPIF, "list")
    assert isinstance(found, FeatureService), found
    assert (found.service, found.paged, found.page_size, found.hits) == ("oapif", True, 1000, None)
    assert found.pages == "https://example.org/ogc/collections/seen/items?f=json&limit=1000"
    assert found.first == "https://example.org/ogc/collections/seen/items?f=json&limit=100"
    assert found.bounds is not None and found.bounds[3] == pytest.approx(50.6)
    assert "links" not in json.loads(found.description)


def test_a_collection_without_an_items_link_gets_the_items_of_its_path() -> None:
    collection = {"id": "seen", "title": "Seen", "links": []}
    found = read_oapif(json.dumps(collection).encode(), "https://example.org/ogc/collections/seen", "collection")
    assert isinstance(found, FeatureService), found
    assert found.pages == "https://example.org/ogc/collections/seen/items?limit=1000"


def test_items_on_another_host_are_a_note() -> None:
    moved = COLLECTIONS.replace("https://example.org/ogc/collections/seen/items?f=json",
                                "https://other.example.net/items")
    assert read_oapif(moved.encode("utf-8"), OAPIF, "list") == "endpoint_offhost"


@pytest.mark.parametrize(("body", "code"), [
    (b"[]", "capabilities_invalid"),
    (b"{", "capabilities_invalid"),
    (b'{"collections": "x"}', "capabilities_invalid"),
    (b'{"collections": []}', "type_missing"),
    (b'{"collections": [{"id": "a", "itemType": "coverage"}]}', "type_missing"),
])
def test_a_list_without_one_collection_of_features_is_a_note(body: bytes, code: str) -> None:
    assert read_oapif(body, OAPIF, "list") == code


def test_two_collections_of_features_without_a_matching_title_are_ambiguous() -> None:
    listed = {"collections": [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}]}
    assert read_oapif(json.dumps(listed).encode(), OAPIF, "list", TypeKeys(resource_title="C")) == "type_ambiguous"
    chosen = read_oapif(json.dumps(listed).encode(), OAPIF, "list", TypeKeys(resource_title="B"))
    assert isinstance(chosen, FeatureService) and "/collections/b/items" in chosen.pages


def test_the_number_of_ogc_api_features_is_read_from_the_start_of_a_page() -> None:
    assert read_oapif_matched(ITEMS) == 3
    assert read_oapif_matched(b'{"numberReturned": 2}') is None


# --- The probe -------------------------------------------------------------------------------------------------------


def _probe(href: str, answers: dict[str, Answer], *, format_: str = "WFS",
           title: str | None = None) -> tuple[Draft | Note, list[tuple[str, int | None, str | None]]]:
    asked: list[tuple[str, int | None, str | None]] = []

    async def fetch(url: str, *, head: bool = False, first: int | None = None, accept: str | None = None) -> Answer:
        assert not head
        asked.append((url, first, accept))
        query = _query(url)
        key = query.get("REQUEST", "") + query.get("RESULTTYPE", "")
        if "/items" in url:
            key = "items"
        elif "collections" in url:
            key = "collections"
        return answers.get(key, Answer(404, None, b""))

    resource = {"href": href, "format": format_, "title": title}
    return asyncio.run(PROBES["vector-service"](resource, PROFILE, fetch)), asked


WFS_ANSWERS = {
    "GetCapabilities": Answer(200, "text/xml", WFS_20.encode("utf-8")),
    "GetFeaturehits": Answer(200, "text/xml", HITS),
    "GetFeature": Answer(200, "application/json", b'{"type": "FeatureCollection", "features": []}'),
}


def test_the_probe_of_a_wfs_asks_three_times_and_hands_on_the_pages_with_their_budget() -> None:
    found, asked = _probe(HREF, WFS_ANSWERS)
    assert isinstance(found, Draft), found
    assert found.address.kind is DisplayKind.VECTOR and found.address.legend == "style"
    assert _query(found.address.endpoint)["COUNT"] == "2000"
    assert found.pages == 3
    assert [_query(url).get("REQUEST") for url, _, _ in asked] == ["GetCapabilities", "GetFeature", "GetFeature"]
    assert asked[-1][1] == PROFILE.max_bytes, "the first page is read only up to the size of the probe"


def test_the_probe_of_ogc_api_features_asks_json_and_takes_the_number_from_the_first_page() -> None:
    answers = {"collections": Answer(200, "application/json", COLLECTIONS.encode("utf-8")),
               "items": Answer(200, "application/geo+json", ITEMS)}
    found, asked = _probe(OAPIF, answers, format_="OGCAPIFEATURES")
    assert isinstance(found, Draft), found
    assert found.pages == 1
    assert all(accept and "geo+json" in accept for _, _, accept in asked)
    assert len(asked) == 2


@pytest.mark.parametrize(("answers", "code"), [
    ({}, "capabilities_http"),
    ({"GetCapabilities": Answer(200, "text/xml", b"<x/>" + b" " * (3 * 1024 * 1024))}, "too_large"),
    ({"GetCapabilities": Answer(200, "text/xml", b"<ExceptionReport/>")}, "capabilities_invalid"),
    ({**WFS_ANSWERS, "GetFeaturehits": Answer(200, "text/xml",
                                              f'<FeatureCollection numberMatched="{MAX_FEATURES + 1}"/>'.encode())},
     "too_many"),
    ({**WFS_ANSWERS, "GetFeature": Answer(503, None, b"")}, "http_503"),
])
def test_a_service_the_probe_cannot_take_is_a_note(answers: dict[str, Answer], code: str) -> None:
    found, _ = _probe(HREF, answers)
    assert isinstance(found, Note) and found.reason == code


def test_a_wfs_without_pages_is_taken_only_when_its_number_fits_one_page() -> None:
    unpaged = WFS_20.replace("<ows:DefaultValue>TRUE</ows:DefaultValue>", "<ows:DefaultValue>FALSE</ows:DefaultValue>")
    answers = {**WFS_ANSWERS, "GetCapabilities": Answer(200, "text/xml", unpaged.encode("utf-8"))}
    found, _ = _probe(HREF, answers)
    assert isinstance(found, Note) and found.reason == "paging_missing"
    small = {**answers, "GetFeaturehits": Answer(200, "text/xml", b'<FeatureCollection numberMatched="12"/>')}
    found, _ = _probe(HREF, small)
    assert isinstance(found, Draft) and found.pages == 1
    unknown = {**answers, "GetFeaturehits": Answer(200, "text/xml", HITS_UNKNOWN)}
    found, _ = _probe(HREF, unknown)
    assert isinstance(found, Note) and found.reason == "paging_missing"


def test_a_service_with_pages_and_an_unknown_number_is_reckoned_with_the_fixed_guess() -> None:
    found, _ = _probe(HREF, {**WFS_ANSWERS, "GetFeaturehits": Answer(500, None, b"")})
    assert isinstance(found, Draft) and found.pages == UNKNOWN_PAGES


def test_ogc_api_features_above_the_limit_is_too_many() -> None:
    many = ITEMS.replace(b'"numberMatched": 3', f'"numberMatched": {MAX_FEATURES + 1}'.encode())
    answers = {"collections": Answer(200, "application/json", COLLECTIONS.encode("utf-8")),
               "items": Answer(200, "application/geo+json", many)}
    found, _ = _probe(OAPIF, answers, format_="OGCAPIFEATURES")
    assert isinstance(found, Note) and found.reason == "too_many"


# --- Review of A4b PR 1 ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("body", "kind"), [
    (b'{"type": "FeatureCollection", "features": []}', None),
    (PAGE_GML, None),
    (b'\xef\xbb\xbf  <?xml version="1.0"?><!-- x --><wfs:FeatureCollection/>', None),
    ((FIXTURES / "exception.xml").read_bytes(), "head:exception"),
    (b"<!DOCTYPE html><html><body>Login</body></html>", "head:html"),
    (b"<rss/>", "head:xml"),
    (b'{"type": "Feature"}', "head:other"),
    (b"PK\x03\x04", "head:other"),
])
def test_the_first_page_is_a_collection_of_features_or_named_by_its_start(body: bytes, kind: str | None) -> None:
    assert first_page_kind(body) == kind


def test_a_first_page_that_is_no_collection_is_a_note_and_no_draft() -> None:
    exception = (FIXTURES / "exception.xml").read_bytes()
    found, _ = _probe(HREF, {**WFS_ANSWERS, "GetFeature": Answer(200, "text/xml", exception)})
    assert isinstance(found, Note) and (found.reason, found.detail) == ("format_error", ("head:exception",))


def test_one_type_name_that_fits_two_prefixes_is_ambiguous() -> None:
    twice = WFS_20.replace("<wfs:Name>bsp:pegel</wfs:Name>", "<wfs:Name>alt:schutzgebiete</wfs:Name>")
    refused = _wfs(twice, href="https://example.org/wfs?TYPENAME=schutzgebiete")
    assert isinstance(refused, Refusal) and refused == "type_ambiguous"


def test_an_f_that_asks_for_json_stays_and_any_other_goes() -> None:
    for value, kept in (("json", True), ("geojson", True), ("html", False)):
        collection = {"id": "seen", "links": [
            {"rel": "items", "href": f"https://example.org/ogc/collections/seen/items?f={value}"}]}
        found = read_oapif(json.dumps(collection).encode(), "https://example.org/ogc/collections/seen", "collection")
        assert isinstance(found, FeatureService)
        assert (f"f={value}" in found.pages) is kept


def test_a_property_named_like_the_number_is_never_the_number() -> None:
    page = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"numberMatched": 900000}}],
            "numberReturned": 1}
    assert read_oapif_matched(json.dumps(page).encode()) is None
    start = json.dumps({**page, "numberMatched": 1}).encode()[:-5]
    assert read_oapif_matched(start) is None
    assert read_oapif_matched(b'{"type": "FeatureCollection", "numberMatched": 7, "features": [') == 7
