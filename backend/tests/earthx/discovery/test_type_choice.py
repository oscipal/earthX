"""T-A: the type of a feature service chosen by the keys of its entry (A24, docs/plans/anzeige/a24-typwahl-wfs.md §6.1;
F1, F2): identifier in ``MetadataURL``, title of the resource, title of the entry, keyword, each only for exactly one
type.

Synthetic capabilities under ``tests/fixtures/display/features`` (README one folder up); the identifiers are invented.
Nothing here reaches a network.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_tiles import split_query, unquote_value
from earthx.discovery.display_fetch import Answer
from earthx.discovery.display_probe import PROBES, Draft, Note
from earthx.discovery.feature_capabilities import (
    ENTRY_IDENTIFIER,
    ENTRY_KEYWORDS,
    ENTRY_LINKS,
    ENTRY_TITLE,
    MAX_KEY_CHARS,
    TYPE_RULES,
    FeatureService,
    TypeKeys,
    entry_resource,
    read_oapif,
    read_wfs,
    type_keys,
)
from earthx.discovery.map_capabilities import Refusal

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "display" / "features"
KEYS_WFS = (FIXTURES / "wfs-2.0.0-keys.xml").read_bytes()
WFS_11 = (FIXTURES / "wfs-1.1.0.xml").read_text(encoding="utf-8")
HREF = "https://example.org/wfs?SERVICE=WFS"
OAPIF = "https://example.org/ogc/collections"
UUID_A = "00000000-0000-4000-8000-00000000a241"
UUID_TWICE = "00000000-0000-4000-8000-00000000a242"
#: What the capabilities hold and what a note or a report may never show.
NAMES = ("bebauung", "flurstuecke", "gewaesser", "Bebauungspläne", "Flurstücke", "Gewässer", "a241", "a242", "FLUR")


def _type(result: FeatureService | Refusal) -> tuple[str, str]:
    assert isinstance(result, FeatureService), result
    return {key.upper(): unquote_value(value) for key, value in split_query(result.pages)[1]}["TYPENAMES"], result.type_by


def _wfs(**keys: object) -> FeatureService | Refusal:
    return read_wfs(KEYS_WFS, HREF, TypeKeys(**keys))  # type: ignore[arg-type]


@pytest.mark.parametrize(("keys", "expected"), [
    ({"identifier": UUID_A}, ("bsp:bebauung", "uuid")),
    ({"identifier": UUID_A.upper().replace("-", "")}, ("bsp:bebauung", "uuid")),
    ({"identifier": f"https://catalogue.example.org/dataset/{UUID_A}"}, ("bsp:bebauung", "uuid")),
    ({"identifier": "de-ex-flur-0815"}, ("bsp:flurstuecke", "identifier")),
    ({"resource_title": "  flurstücke "}, ("bsp:flurstuecke", "resource_title")),
    ({"resource_title": "WFS", "entry_title": "Gewässer bis 2020"}, ("bsp:gewaesser_alt", "entry_title")),
    ({"entry_title": "Bauleitplanung", "keywords": ("Planung", "Bebauungspläne")}, ("bsp:bebauung", "keyword")),
    ({"keywords": ("gewaesser",)}, ("bsp:gewaesser", "keyword")),
])
def test_each_key_of_the_entry_names_one_type(keys: dict[str, object], expected: tuple[str, str]) -> None:
    assert _type(_wfs(**keys)) == expected


def test_the_identifier_comes_before_the_titles_and_the_titles_before_the_keywords() -> None:
    assert _type(_wfs(identifier=UUID_A, resource_title="Flurstücke", entry_title="Gewässer")) == (
        "bsp:bebauung", "uuid")
    assert _type(_wfs(resource_title="Flurstücke", entry_title="Gewässer")) == ("bsp:flurstuecke", "resource_title")
    assert _type(_wfs(entry_title="Gewässer", keywords=("Flurstücke",))) == ("bsp:gewaesser", "entry_title")


def test_a_rule_that_names_two_types_hands_on_to_the_next() -> None:
    # The same UUID stands at two types (with and without hyphens); the title of the entry decides.
    assert _type(_wfs(identifier=UUID_TWICE, entry_title="Gewässer")) == ("bsp:gewaesser", "entry_title")
    refused = _wfs(identifier=UUID_TWICE)
    assert isinstance(refused, Refusal) and refused.detail == ("many", "keys:id", "types_le_10", "whole:shared")
    # Two keywords that each name a type name two types.
    refused = _wfs(keywords=("Gewässer", "Flurstücke"))
    assert isinstance(refused, Refusal) and refused.detail == ("many", "keys:keywords", "types_le_10", "whole:shared")


@pytest.mark.parametrize("keys", [
    {"entry_title": "Gewässer in Beispielstadt"},  # a part is no match (F1)
    {"entry_title": "Gewässer"[:4]},
    {"keywords": ("Bauleit",)},
    {"identifier": "0815"},  # an identifier without a UUID needs at least eight letters and digits
    {"identifier": "00000000-0000-4000-8000-00000000ffff"},
    {"resource_title": "Download-Dienst", "identifier": "DE-EX-ANDERS-0001"},
])
def test_what_no_rule_names_stays_ambiguous_as_today(keys: dict[str, object]) -> None:
    refused = _wfs(**keys)
    assert refused == "type_ambiguous" and isinstance(refused, Refusal)
    assert refused.detail[0] == "no_match" and refused.detail[-2] == "types_le_10"


def test_the_note_names_the_keys_the_entry_offered_but_never_a_value() -> None:
    refused = _wfs(identifier="DE-EX-ANDERS-0001", resource_title="WFS", entry_title="Anderes", keywords=("x", "y"))
    assert isinstance(refused, Refusal)
    assert refused.detail == ("no_match", "keys:id+resource+title+keywords", "types_le_10", "whole:shared")
    nothing = _wfs()
    assert isinstance(nothing, Refusal) and nothing.detail == ("no_match", "keys:none", "types_le_10", "whole:shared")
    text = " ".join(refused.detail + nothing.detail)
    assert not any(name.lower() in text.lower() for name in (*NAMES, "ANDERS", "Anderes"))


def test_the_address_and_a_single_type_still_come_first() -> None:
    assert _type(read_wfs(KEYS_WFS, f"{HREF}&TYPENAMES=bsp:flurstuecke", TypeKeys(identifier=UUID_A))) == (
        "bsp:flurstuecke", "address")
    single = read_wfs(WFS_11.encode("utf-8"), "https://example.org/geo/wfs", TypeKeys(identifier=UUID_A))
    assert isinstance(single, FeatureService) and single.type_by == "only"


def test_a_wfs_1_1_names_its_metadata_as_text() -> None:
    second = """<wfs:FeatureType>
      <wfs:Name>pfade</wfs:Name>
      <wfs:Title>Pfade</wfs:Title>
      <wfs:DefaultSRS>EPSG:31468</wfs:DefaultSRS>
      <wfs:MetadataURL type="TC211" format="text/xml">https://example.org/csw?id=%s</wfs:MetadataURL>
    </wfs:FeatureType>
  </wfs:FeatureTypeList>""" % UUID_A
    body = WFS_11.replace("</wfs:FeatureTypeList>", second).encode("utf-8")
    found = read_wfs(body, "https://example.org/geo/wfs", TypeKeys(identifier=UUID_A))
    assert isinstance(found, FeatureService) and "TYPENAME=pfade" in found.pages and found.type_by == "uuid"


def test_ogc_api_features_takes_the_metadata_links_of_a_collection() -> None:
    listed = {"collections": [
        {"id": "a", "title": "A", "links": [{"rel": "describedby", "href": f"https://example.org/md/{UUID_A}"}]},
        {"id": "b", "title": "B", "links": [{"rel": "items", "href": f"https://example.org/x/{UUID_A}"}]},
    ]}
    found = read_oapif(json.dumps(listed).encode(), OAPIF, "list", TypeKeys(identifier=UUID_A))
    assert isinstance(found, FeatureService) and "/collections/a/items" in found.pages and found.type_by == "uuid"
    by_keyword = read_oapif(json.dumps(listed).encode(), OAPIF, "list", TypeKeys(keywords=("b",)))
    assert isinstance(by_keyword, FeatureService) and by_keyword.type_by == "keyword"
    assert read_oapif(json.dumps(listed).encode(), OAPIF, "list", TypeKeys(entry_title="C")) == "type_ambiguous"


def test_every_rule_a_draft_can_name_is_one_the_report_knows() -> None:
    found = {_wfs(identifier=UUID_A).type_by, _wfs(identifier="DE-EX-FLUR-0815").type_by}  # type: ignore[union-attr]
    assert found <= set(TYPE_RULES) and len(TYPE_RULES) == len(set(TYPE_RULES))


# --- The keys as the queue hands them on -----------------------------------------------------------------------------


def test_the_keys_come_from_the_resource_the_queue_hands_on() -> None:
    resource = entry_resource({"href": HREF, "title": " WFS "}, "Gewässer", ["Wasser", 3, None], UUID_A)
    assert type_keys(resource) == TypeKeys("WFS", "Gewässer", ("Wasser",), UUID_A)
    assert entry_resource({"href": HREF}, None, "kein Feld", None)[ENTRY_KEYWORDS] == []


@pytest.mark.parametrize(("value", "kept"), [
    ("", False), ("   ", False), ("x" * (MAX_KEY_CHARS + 1), False), ("a\nb", True), ("a\x00b", False),
    (["Gewässer"], False), (7, False), (None, False), ("x" * MAX_KEY_CHARS, True), ("Gewässer", True),
])
def test_a_key_that_is_no_short_printable_text_counts_as_none(value: object, kept: bool) -> None:
    keys = type_keys({"title": value, ENTRY_TITLE: value, ENTRY_IDENTIFIER: value, ENTRY_KEYWORDS: [value]})
    assert (keys.resource_title is not None, keys.entry_title is not None, keys.identifier is not None,
            bool(keys.keywords)) == (kept, kept, kept, kept)


def test_a_long_list_of_keywords_is_cut_and_one_that_is_no_list_is_none() -> None:
    assert len(type_keys({ENTRY_KEYWORDS: [f"w{i}" for i in range(500)]}).keywords) == 100
    assert type_keys({ENTRY_KEYWORDS: "Gewässer"}).keywords == ()
    assert type_keys({ENTRY_KEYWORDS: {"Gewässer": 1}}).keywords == ()


def test_a_title_broken_over_lines_is_folded_and_still_names_its_type() -> None:
    keys = type_keys({ENTRY_TITLE: "Gewässer\n  bis\t2020"})
    assert keys.entry_title == "Gewässer bis 2020" and _type(read_wfs(KEYS_WFS, HREF, keys))[0] == "bsp:gewaesser_alt"


def test_a_long_title_of_the_entry_names_no_type_even_where_its_start_would() -> None:
    assert type_keys({ENTRY_TITLE: "Gewässer " + "x" * MAX_KEY_CHARS}).entry_title is None


def _with_links(*links: str) -> bytes:
    """Two types whose ``MetadataURL`` are ``links``, in this order."""
    types = "".join(
        f"<wfs:FeatureType><wfs:Name>t{i}</wfs:Name><wfs:DefaultCRS>urn:ogc:def:crs:EPSG::4326</wfs:DefaultCRS>"
        f'<wfs:MetadataURL xlink:href="{link}"/></wfs:FeatureType>' for i, link in enumerate(links))
    start, _, rest = KEYS_WFS.decode("utf-8").partition("<wfs:FeatureTypeList>")
    return (start + "<wfs:FeatureTypeList>" + types + rest[rest.index("</wfs:FeatureTypeList>"):]).encode("utf-8")


@pytest.mark.parametrize(("identifier", "links", "expected"), [
    # A shorter identifier never names a type by the start of a longer one (review of PR 2).
    ("DE-EX-FLUR-0815", ("https://example.org/md/DE-EX-FLUR-08150", "https://example.org/md/X"), None),
    ("DE-EX-FLUR-0815", ("https://example.org/md/DE-EX-FLUR-08150", "https://example.org/md/de_ex_flur_0815"), "t1"),
    ("strassen-0001", ("https://example.org/id/strassen-0001b", "https://example.org/id/astrassen-0001"), None),
    ("DEEXFLUR0815", ("https://example.org/md/DE-EX-FLUR-0815", "https://example.org/md/X"), None),
])
def test_an_identifier_without_a_uuid_names_a_type_only_as_a_whole(
        identifier: str, links: tuple[str, str], expected: str | None) -> None:
    found = read_wfs(_with_links(*links), HREF, TypeKeys(identifier=identifier))
    if expected is None:
        assert found == "type_ambiguous"
    else:
        assert _type(found) == (expected, "identifier")


def test_a_uuid_is_never_a_piece_of_a_longer_run_of_hex_digits() -> None:
    hashed = "https://example.org/md/cafe" + UUID_A.replace("-", "")
    found = read_wfs(_with_links(hashed, f"https://example.org/md/{UUID_A}"), HREF, TypeKeys(identifier=UUID_A))
    assert _type(found) == ("t1", "uuid")
    # Half the hyphens is no UUID: such an identifier is compared as a whole.
    half = "00000000-0000-4000800000000000a241"
    assert _wfs(identifier=half) == "type_ambiguous"


# --- The probe -------------------------------------------------------------------------------------------------------


def test_the_probe_chooses_with_the_keys_of_the_resource_and_hands_on_the_rule() -> None:
    profile = read_display_profiles()["vector-service"]
    answers = {"GetCapabilities": Answer(200, "text/xml", KEYS_WFS),
               "GetFeaturehits": Answer(200, "text/xml", b'<FeatureCollection numberMatched="12"/>'),
               "GetFeature": Answer(200, "application/json", b'{"type": "FeatureCollection", "features": []}')}

    async def fetch(url: str, *, head: bool = False, first: int | None = None, accept: str | None = None) -> Answer:
        query = {key.upper(): unquote_value(value) for key, value in split_query(url)[1]}
        return answers[query.get("REQUEST", "") + query.get("RESULTTYPE", "")]

    resource = entry_resource({"href": HREF, "format": "WFS", "title": "WFS"}, "Anderes", ["Flurstücke"], None)
    found = asyncio.run(PROBES["vector-service"](resource, profile, fetch))
    assert isinstance(found, Draft) and found.type_by == "keyword" and "TYPENAMES=bsp:flurstuecke" in found.address.endpoint
    bare = asyncio.run(PROBES["vector-service"]({"href": HREF, "format": "WFS"}, profile, fetch))
    assert isinstance(bare, Note) and bare.detail == ("no_match", "keys:none", "types_le_10", "whole:shared")


# --- F8 = 2: the UUIDs of the landing page and the source page count as the identifier --------------------------------


@pytest.mark.parametrize("links", [
    (f"https://geocat.example.org/geonetwork/srv/ger/catalog.search#/metadata/{UUID_A}",),
    (None, f"https://catalogue.example.org/record/{UUID_A.replace('-', '').upper()}"),
])
def test_a_uuid_of_the_landing_page_or_the_source_page_names_the_type(links: tuple[str | None, ...]) -> None:
    resource = entry_resource({"href": HREF}, "Anderes", [], "DE-EX-ANDERS-0001", list(links))
    assert _type(read_wfs(KEYS_WFS, HREF, type_keys(resource))) == ("bsp:bebauung", "uuid")


def test_a_link_and_the_identifier_that_name_two_types_hand_on_to_the_next_rule() -> None:
    keys = TypeKeys(entry_title="Flurstücke", identifier=UUID_A,
                    links=("https://example.org/md/0000000000004000800000000000a242",))
    assert _type(read_wfs(KEYS_WFS, HREF, keys)) == ("bsp:flurstuecke", "entry_title")
    refused = read_wfs(KEYS_WFS, HREF, TypeKeys(identifier=UUID_A, links=(f"https://example.org/md/{UUID_TWICE}",)))
    assert isinstance(refused, Refusal) and refused.detail == ("many", "keys:id+links", "types_le_10", "whole:shared")


def test_links_without_a_uuid_name_no_type_and_are_no_key_of_the_note() -> None:
    keys = TypeKeys(links=("https://example.org/metadata/DE-EX-FLUR-0815", "https://opendata.example.org/dataset/x"))
    refused = read_wfs(KEYS_WFS, HREF, keys)
    assert isinstance(refused, Refusal) and refused.detail == ("no_match", "keys:none", "types_le_10", "whole:shared")


def test_a_uuid_in_a_link_is_never_a_piece_of_a_longer_run_of_hex_digits() -> None:
    keys = TypeKeys(links=("https://example.org/md/" + UUID_A.replace("-", "") + "beef",))
    assert read_wfs(KEYS_WFS, HREF, keys) == "type_ambiguous"


def test_a_uuid_of_a_link_in_the_name_title_or_keyword_of_a_type_names_no_type() -> None:
    hex_a = UUID_A.replace("-", "")
    types = (f"<wfs:FeatureType><wfs:Name>bsp:p{hex_a}</wfs:Name><wfs:Title>{UUID_A}</wfs:Title>"
             f"<ows:Keywords><ows:Keyword>{UUID_A}</ows:Keyword></ows:Keywords>"
             "<wfs:DefaultCRS>urn:ogc:def:crs:EPSG::4326</wfs:DefaultCRS></wfs:FeatureType>"
             "<wfs:FeatureType><wfs:Name>bsp:q</wfs:Name>"
             "<wfs:DefaultCRS>urn:ogc:def:crs:EPSG::4326</wfs:DefaultCRS></wfs:FeatureType>")
    start, _, rest = KEYS_WFS.decode("utf-8").partition("<wfs:FeatureTypeList>")
    body = (start + "<wfs:FeatureTypeList>" + types + rest[rest.index("</wfs:FeatureTypeList>"):]).encode("utf-8")
    refused = read_wfs(body, HREF, TypeKeys(links=(f"https://example.org/md/{UUID_A}",)))
    assert isinstance(refused, Refusal) and refused.detail == ("no_match", "keys:links", "types_le_10", "whole:shared")


def test_the_links_are_two_short_printable_texts_at_most() -> None:
    long = "https://example.org/" + "x" * 2000 + UUID_A
    keys = type_keys({ENTRY_LINKS: ["https://example.org/a", "https://example.org/b", f"https://example.org/{UUID_A}"]})
    assert keys.links == ("https://example.org/a", "https://example.org/b")
    assert type_keys({ENTRY_LINKS: [long, 7, None, "a\x00b"]}).links == ()
    assert type_keys({ENTRY_LINKS: "https://example.org/x"}).links == ()
    assert entry_resource({}, None, None, None, ["https://example.org/a", 3, None])[ENTRY_LINKS] == [
        "https://example.org/a"]
