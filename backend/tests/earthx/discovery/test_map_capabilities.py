"""T-A: the capabilities of a WMS or WMTS as a display block or a note (adr/0039 §4, §8.5; A3 plan §2, §3).

Synthetic capabilities under ``tests/fixtures/display`` (README there); the error cases change one place by text.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_tiles import TILE_REQUESTS, Tile, split_query, unquote_value
from earthx.discovery.display_fetch import Answer
from earthx.discovery.display_probe import PROBES, Draft, Note
from earthx.discovery.map_capabilities import Found, capabilities_url, read_wms, read_wmts

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "display"
WMS_130 = (FIXTURES / "wms-1.3.0.xml").read_text(encoding="utf-8")
WMS_111 = (FIXTURES / "wms-1.1.1.xml").read_text(encoding="utf-8")
WMTS = (FIXTURES / "wmts.xml").read_text(encoding="utf-8")
HREF = "https://maps.example.org/ows?map=/srv/water.map&SERVICE=WMS"
WMTS_HREF = "https://tiles.example.org/wmts/1.0.0/WMTSCapabilities.xml"


def _wms(text: str = WMS_130, href: str = HREF, title: str | None = None) -> Found | str:
    return read_wms(text.encode("utf-8"), href, title)


def _wmts(text: str = WMTS, href: str = WMTS_HREF) -> Found | str:
    return read_wmts(text.encode("utf-8"), href)


def _found(result: Found | str) -> Found:
    assert isinstance(result, Found), result
    return result


def _query(url: str) -> dict[str, str]:
    return {key: unquote_value(value) for key, value in split_query(url)[1]}


# --- The address of the capabilities ---------------------------------------------------------------------------------


def test_the_capabilities_keep_the_vendor_parameters_and_drop_the_ogc_ones() -> None:
    url = capabilities_url("https://maps.example.org/ows?map=/srv/a.map&SERVICE=WMS&request=GetMap&LAYERS=x&bbox=1,2"
                           "&VERSION=1.1.1#frag", "WMS")
    assert url == "https://maps.example.org/ows?map=/srv/a.map&SERVICE=WMS&REQUEST=GetCapabilities"


def test_a_wmts_document_is_asked_for_as_it_is() -> None:
    assert capabilities_url(WMTS_HREF, "WMTS") == WMTS_HREF
    assert capabilities_url("https://tiles.example.org/wmts?layer=roads", "WMTS") == (
        "https://tiles.example.org/wmts?SERVICE=WMTS&REQUEST=GetCapabilities")


# --- WMS ---------------------------------------------------------------------------------------------------------------


def test_a_wms_130_gives_its_named_top_layer_with_what_it_inherits() -> None:
    found = _found(_wms())
    block = found.address
    assert block.kind is DisplayKind.MAP_WMS and block.layer == "water" and block.style is None
    assert block.endpoint == ("https://maps.example.org/ows?map=/srv/water.map&SERVICE=WMS&VERSION=1.3.0"
                              "&REQUEST=GetMap&CRS=EPSG:3857")
    assert block.format == "image/png" and block.bounds == (11.2, 48.2, 11.6, 48.4)
    assert block.legend == "https://maps.example.org/legend/water.png"
    assert (block.min_zoom, block.max_zoom) == (None, None)
    assert found.attribution == "Synthetic Survey Office"


def test_a_wms_111_names_srs_and_takes_its_only_named_layer() -> None:
    block = _found(_wms(WMS_111, "https://land.example.org/cgi/wms")).address
    assert block.layer == "parcels" and block.bounds == (9.5, 47.3, 10.5, 47.9)
    assert _query(block.endpoint) == {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap", "SRS": "EPSG:3857"}
    assert block.legend is None


def test_the_layer_of_the_address_wins_with_its_own_extent_scales_and_style() -> None:
    block = _found(_wms(href=HREF + "&LAYERS=lakes&STYLES=blue")).address
    assert block.layer == "lakes" and block.style == "blue" and block.bounds == (11.3, 48.25, 11.5, 48.35)
    # MaxScaleDenominator 500 000 -> from zoom 11 (scale 272 989); MinScaleDenominator 1 000 -> up to zoom 19.
    assert (block.min_zoom, block.max_zoom) == (11, 19)
    assert block.legend is None  # only over http


def test_several_layers_of_the_address_are_asked_together_without_a_legend() -> None:
    block = _found(_wms(href=HREF + "&layers=rivers,lakes")).address
    assert block.layer == "rivers,lakes" and block.legend is None and block.bounds == (11.2, 48.2, 11.6, 48.4)


@pytest.mark.parametrize(
    ("change", "href", "note"),
    [
        ((), HREF + "&LAYERS=roads", "layer_missing"),
        (("<CRS>EPSG:3857</CRS>", "<CRS>EPSG:31467</CRS>"), HREF, "no_3857"),
        (("<CRS>EPSG:3857</CRS>", "<CRS>EPSG:3395</CRS>"), HREF, "no_3857"),
        (("<Format>image/png</Format>", "<Format>image/gif</Format>"), HREF, "format_jpeg_left"),
        (("https://maps.example.org/ows?map", "http://maps.example.org/ows?map"), HREF, "http_only"),
        (("https://maps.example.org/ows?map", "https://user:pw@maps.example.org/ows?map"), HREF, "credentials"),
        (("ows?map=/srv/water.map&amp;", "ows?apikey=s3cret&amp;"), HREF, "credentials"),
        (("<MaxWidth>4096</MaxWidth>", "<MaxWidth>200</MaxWidth>"), HREF, "max_size"),
        (("<Layer>\n      <Name>water</Name>", "<Layer>\n      <Name>water</Name><MinScaleDenominator>1e12"
          "</MinScaleDenominator>"), HREF, "scale_range"),
        (("<WMS_Capabilities", "<ServiceExceptionReport"), HREF, "capabilities_invalid"),
    ],
)
def test_a_wms_without_a_block_is_a_note(change: tuple[str, ...], href: str, note: str) -> None:
    text = WMS_130.replace(*change) if change else WMS_130
    if note == "format_jpeg_left":
        assert _found(_wms(text, href)).address.format == "image/jpeg"
        text = text.replace("<Format>image/jpeg</Format>", "<Format>image/tiff</Format>")
        note = "format"
    assert _wms(text, href) == note


@pytest.mark.parametrize(
    ("offered", "asked"),
    [
        ("EPSG:900913", "EPSG:900913"),
        ("EPSG:3785", "EPSG:3785"),
        ("ESRI:102100", "ESRI:102100"),
        ("ESRI:102113", "ESRI:102113"),
        ("EPSG:102100", "EPSG:102100"),
        ("urn:ogc:def:crs:EPSG::900913", "EPSG:900913"),
        ("http://www.opengis.net/def/crs/EPSG/0/3785", "EPSG:3785"),
    ],
)
def test_a_code_of_the_same_projection_counts_as_3857_and_is_asked_for_as_offered(offered: str, asked: str) -> None:
    found = _found(_wms(WMS_130.replace("<CRS>EPSG:3857</CRS>", f"<CRS>{offered}</CRS>")))
    assert found.alias and _query(found.address.endpoint)["CRS"] == asked
    old = _found(_wms(WMS_111.replace("EPSG:3857", offered), "https://land.example.org/cgi/wms"))
    assert old.alias and _query(old.address.endpoint)["SRS"] == asked


def test_3857_itself_goes_before_an_alias_and_is_no_alias() -> None:
    both = _found(_wms(WMS_130.replace("<CRS>EPSG:4326</CRS>", "<CRS>EPSG:900913</CRS>")))
    assert not both.alias and _query(both.address.endpoint)["CRS"] == "EPSG:3857"
    assert not _found(_wms()).alias and not _found(_wmts()).alias


def test_a_wmts_set_named_by_an_alias_counts_as_3857() -> None:
    found = _found(_wmts(WMTS.replace("urn:ogc:def:crs:EPSG::3857", "urn:ogc:def:crs:EPSG::900913")))
    assert found.alias and found.address.tile_matrix_set == "webmercator"


def test_one_child_without_3857_is_no_3857_where_the_address_names_it() -> None:
    text = WMS_130.replace("<Name>lakes</Name>", "<Name>lakes</Name><CRS>EPSG:31467</CRS>")
    assert isinstance(_wms(text, HREF + "&LAYERS=lakes"), Found)  # it inherits 3857 from its parent
    lonely = WMS_111.replace("<SRS>EPSG:4326 EPSG:3857 EPSG:31468</SRS>", "<SRS>EPSG:4326</SRS>").replace(
        "<Title>Parcels</Title>", "<Title>Parcels</Title><SRS>EPSG:3857</SRS>").replace(
        "</Layer>\n    </Layer>", "</Layer><Layer><Name>roads</Name><Title>Roads</Title></Layer>\n    </Layer>")
    assert isinstance(_wms(lonely, "https://land.example.org/cgi/wms?LAYERS=parcels"), Found)
    assert _wms(lonely, "https://land.example.org/cgi/wms?LAYERS=roads") == "no_3857"


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html><body>Service unavailable</body></html>",
        b"<WMS_Capabilities version='1.3.0'><Capability/></WMS_Capabilities>",
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><WMS_Capabilities>&a;</WMS_Capabilities>',
        WMS_130.encode("utf-8")[:500],
    ],
)
def test_a_document_that_is_no_wms_is_invalid(body: bytes) -> None:
    assert read_wms(body, HREF) == "capabilities_invalid"


def test_the_version_follows_what_would_be_shown() -> None:
    first = _found(_wms()).address.version
    assert _found(_wms(WMS_130.replace("<Title>Water</Title>", "<Title>Wasser</Title>"))).address.version == first
    assert _found(_wms(href=HREF + "&LAYERS=rivers")).address.version != first


def test_the_tile_of_a_wms_block_goes_to_get_map_of_the_capabilities() -> None:
    block = _found(_wms()).address
    url = TILE_REQUESTS[DisplayKind.MAP_WMS].tile(block, Tile(8, 135, 88), 256)
    assert url.startswith("https://maps.example.org/ows?map=/srv/water.map&SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap")
    assert _query(url)["LAYERS"] == "water"


# --- WMTS --------------------------------------------------------------------------------------------------------------


def test_a_wmts_gives_its_web_mercator_set_and_rest_template() -> None:
    block = _found(_wmts()).address
    assert block.kind is DisplayKind.MAP_WMTS and block.layer == "roads" and block.style == "standard"
    assert block.tile_matrix_set == "webmercator" and block.format == "image/png"
    assert block.endpoint == "https://tiles.example.org/wmts/1.0.0/roads/standard/2026/webmercator/{zz}/{y}/{x}.png"
    assert (block.min_zoom, block.max_zoom) == (0, 3) and block.bounds == (5.9, 45.8, 10.5, 47.8)
    assert block.legend == "https://tiles.example.org/legend/roads.png"
    assert TILE_REQUESTS[DisplayKind.MAP_WMTS].tile(block, Tile(3, 4, 2), 256).endswith("/webmercator/03/2/4.png")


def test_a_wmts_without_a_template_asks_in_key_value_pairs() -> None:
    text = WMTS.replace('resourceType="tile"', 'resourceType="FeatureInfo"')
    block = _found(_wmts(text)).address
    url = TILE_REQUESTS[DisplayKind.MAP_WMTS].tile(block, Tile(2, 1, 3), 256)
    query = _query(url)
    assert url.startswith("https://tiles.example.org/wmts/kvp?Time=2026&SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0")
    assert (query["LAYER"], query["STYLE"], query["TILEMATRIXSET"], query["Time"]) == (
        "roads", "standard", "webmercator", "2026")
    assert (query["TILEMATRIX"], query["TILEROW"], query["TILECOL"]) == ("02", "3", "1")


def test_matrices_named_by_a_prefix_and_limits_of_the_layer_are_kept() -> None:
    text = WMTS
    for z in range(4):
        text = text.replace(f"<ows:Identifier>0{z}</ows:Identifier>", f"<ows:Identifier>EPSG:3857:{z}</ows:Identifier>")
    text = text.replace("<TileMatrixSet>webmercator</TileMatrixSet>", "<TileMatrixSet>webmercator</TileMatrixSet>"
                        "<TileMatrixSetLimits><TileMatrixLimits><TileMatrix>EPSG:3857:1</TileMatrix></TileMatrixLimits>"
                        "<TileMatrixLimits><TileMatrix>EPSG:3857:2</TileMatrix></TileMatrixLimits></TileMatrixSetLimits>")
    block = _found(_wmts(text)).address
    assert block.endpoint.endswith("/webmercator/EPSG:3857:{z}/{y}/{x}.png")
    assert (block.min_zoom, block.max_zoom) == (1, 2)


@pytest.mark.parametrize(
    ("changes", "href", "note"),
    [
        ((("urn:ogc:def:crs:EPSG::3857", "urn:ogc:def:crs:EPSG::3035"),), WMTS_HREF, "no_3857"),
        ((("urn:ogc:def:crs:EPSG::3857", "urn:ogc:def:crs:EPSG::3395"),), WMTS_HREF, "no_3857"),
        ((("<TileMatrixSet>webmercator</TileMatrixSet>", "<TileMatrixSet>utm32</TileMatrixSet>"),), WMTS_HREF,
         "no_3857"),
        ((("<TileWidth>256</TileWidth><TileHeight>256</TileHeight>\n        <MatrixWidth>2</MatrixWidth>",
           "<TileWidth>512</TileWidth><TileHeight>512</TileHeight>\n        <MatrixWidth>2</MatrixWidth>"),),
         WMTS_HREF, "tile_size"),
        ((("279541132.0143589", "250000000"),), WMTS_HREF, "tile_grid"),
        ((("<ows:Identifier>02</ows:Identifier>\n        <ScaleDenominator>139770566.0071794</ScaleDenominator>",
           "<ows:Identifier>02</ows:Identifier>\n        <ScaleDenominator>69885283.00358972</ScaleDenominator>"),),
         WMTS_HREF, "tile_grid"),
        ((("<ows:Identifier>01</ows:Identifier>", "<ows:Identifier>one</ows:Identifier>"),), WMTS_HREF, "matrix_ids"),
        ((("{Time}", "{Elevation}"),), WMTS_HREF, "tile_template"),
        ((("<Format>image/png</Format>", "<Format>image/tiff</Format>"),
          ("<Format>image/jpeg</Format>", "<Format>image/gif</Format>")), WMTS_HREF, "format"),
        ((("template=\"https://tiles.example.org", "template=\"http://tiles.example.org"),), WMTS_HREF, "http_only"),
        ((), "https://tiles.example.org/wmts?layer=rails", "layer_missing"),
        ((("<Capabilities", "<WMS_Capabilities"), ("</Capabilities>", "</WMS_Capabilities>")), WMTS_HREF,
         "capabilities_invalid"),
    ],
)
def test_a_wmts_without_a_block_is_a_note(changes: tuple[tuple[str, str], ...], href: str, note: str) -> None:
    text = WMTS
    for old, new in changes:
        assert old in text
        text = text.replace(old, new)
    assert _wmts(text, href) == note


@pytest.mark.parametrize("host", ["203.0.113.5", "[2001:db8::1]", "a_b.example.org"])
def test_an_address_the_gateway_would_refuse_is_a_note_not_a_block(host: str) -> None:
    online = WMS_130.replace("https://maps.example.org/ows?map", f"https://{host}/ows?map")
    assert _wms(online) == "address"
    legend = WMS_130.replace("https://maps.example.org/legend/water.png", f"https://{host}/legend.png")
    assert _found(_wms(legend)).address.legend is None
    template = WMTS.replace('template="https://tiles.example.org', f'template="https://{host}')
    assert _wmts(template) == "address"


@pytest.mark.parametrize("query", ["&STYLES=%00", "&LAYERS=wa%0Ater", "&styles=a%1Fb"])
def test_a_control_character_in_the_address_of_the_resource_is_a_note(query: str) -> None:
    assert _wms(href=HREF + query) == "address"
    assert _wmts(href="https://tiles.example.org/wmts?SERVICE=WMTS" + query.replace("LAYERS", "LAYER").replace(
        "STYLES", "STYLE").replace("styles", "style")) == "address"


def test_an_extent_across_the_antimeridian_is_left_to_the_entry() -> None:
    text = WMS_130.replace("<westBoundLongitude>11.2</westBoundLongitude>", "<westBoundLongitude>170</westBoundLongitude>")
    text = text.replace("<eastBoundLongitude>11.6</eastBoundLongitude>", "<eastBoundLongitude>-170</eastBoundLongitude>")
    assert _found(_wms(text)).address.bounds is None


def test_scales_are_inherited_one_by_one_and_tiny_ones_mean_nothing() -> None:
    parent = WMS_130.replace("<Name>water</Name>", "<Name>water</Name><MaxScaleDenominator>500000</MaxScaleDenominator>")
    child = parent.replace("<MinScaleDenominator>1000</MinScaleDenominator>\n        <MaxScaleDenominator>500000"
                           "</MaxScaleDenominator>", "<MinScaleDenominator>1000</MinScaleDenominator>")
    lakes = _found(_wms(child, HREF + "&LAYERS=lakes")).address
    assert (lakes.min_zoom, lakes.max_zoom) == (11, 19)  # 500 000 from its parent, 1 000 of its own
    tiny = _found(_wms(WMS_130.replace("<Name>water</Name>", "<Name>water</Name><MaxScaleDenominator>1e-310"
                                       "</MaxScaleDenominator>"))).address
    assert (tiny.min_zoom, tiny.max_zoom) == (None, None)


def test_a_matrix_set_without_identifier_and_a_template_without_the_tile_are_notes() -> None:
    nameless = WMTS.replace("<ows:Identifier>webmercator</ows:Identifier>", "").replace(
        "<TileMatrixSet>webmercator</TileMatrixSet>", "<TileMatrixSet></TileMatrixSet>")
    assert _wmts(nameless) == "no_3857"
    assert _wmts(WMTS.replace("/{TileRow}/{TileCol}.png", ".png")) == "tile_template"
    assert _wmts(WMTS.replace("/{TileMatrix}/", "/")) == "tile_template"


def test_dimension_names_of_key_value_pairs_are_encoded() -> None:
    text = WMTS.replace('resourceType="tile"', 'resourceType="FeatureInfo"').replace(
        "<ows:Identifier>Time</ows:Identifier>", "<ows:Identifier>Ti#me</ows:Identifier>")
    url = TILE_REQUESTS[DisplayKind.MAP_WMTS].tile(_found(_wmts(text)).address, Tile(1, 0, 1), 256)
    assert "Ti%23me=2026" in url and url.endswith("TILEMATRIX=01&TILEROW=1&TILECOL=0")


def test_a_wmts_with_two_layers_needs_the_layer_of_the_address() -> None:
    second = WMTS.replace("<Layer>", "<Layer><ows:Identifier>rails</ows:Identifier></Layer><Layer>", 1)
    assert _wmts(second) == "layer_ambiguous"
    assert _found(_wmts(second, "https://tiles.example.org/wmts?SERVICE=WMTS&LAYER=roads")).address.layer == "roads"


def test_a_corner_with_its_axes_swapped_is_still_web_mercator() -> None:
    swapped = WMTS.replace("-20037508.3427892 20037508.3427892", "20037508.3427892 -20037508.3427892")
    assert isinstance(_wmts(swapped), Found)
    wrong = WMTS.replace("-20037508.3427892 20037508.3427892", "-20037508.3427892 -20037508.3427892")
    assert _wmts(wrong) == "tile_grid"


# --- The probe in PROBES -----------------------------------------------------------------------------------------------

PROFILES = read_display_profiles()


def _probe(profile: str, href: str, answer: Answer) -> tuple[Draft | Note, list[str]]:
    asked: list[str] = []

    async def fetch(url: str) -> Answer:
        asked.append(url)
        return answer

    resource = {"href": href, "format": "WMS"}
    return asyncio.run(PROBES[profile](resource, PROFILES[profile], fetch)), asked


def test_the_probes_of_a3_are_hooked_in() -> None:
    assert {"map-wms", "map-wmts"} <= set(PROBES)


def test_the_wms_probe_asks_once_and_makes_a_draft() -> None:
    found, asked = _probe("map-wms", HREF, Answer(200, "text/xml", WMS_130.encode("utf-8")))
    assert isinstance(found, Draft) and found.address.layer == "water"
    assert found.attribution == "Synthetic Survey Office"
    assert asked == ["https://maps.example.org/ows?map=/srv/water.map&SERVICE=WMS&REQUEST=GetCapabilities"]


def test_the_wmts_probe_makes_a_draft() -> None:
    found, asked = _probe("map-wmts", WMTS_HREF, Answer(200, "application/xml", WMTS.encode("utf-8")))
    assert isinstance(found, Draft) and found.address.kind is DisplayKind.MAP_WMTS and asked == [WMTS_HREF]


@pytest.mark.parametrize(
    ("answer", "note"),
    [
        (Answer(404, None, b""), "capabilities_http"),
        (Answer(200, "text/xml", b"<x/>" + b" " * (2 * 1024 * 1024)), "too_large"),
        (Answer(200, "text/xml", b"<ServiceExceptionReport/>"), "capabilities_invalid"),
    ],
)
def test_a_probe_without_capabilities_is_a_note(answer: Answer, note: str) -> None:
    found, _ = _probe("map-wms", HREF, answer)
    assert found == Note(note)


# --- After Otto's trial run (A3 plan §13) ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "supported",
    [
        "urn:ogc:def:crs:EPSG::3857",
        "urn:ogc:def:crs:EPSG:6.18.3:3857",
        "urn:ogc:def:crs:EPSG:6.18:3:3857",
        "urn:x-ogc:def:crs:EPSG:3857",
        "EPSG:3857",
        "http://www.opengis.net/def/crs/EPSG/0/3857",
        " urn:ogc:def:crs:EPSG::3857\n",
    ],
)
def test_every_form_of_3857_in_a_matrix_set_is_recognised(supported: str) -> None:
    found = _found(_wmts(WMTS.replace("urn:ogc:def:crs:EPSG::3857", supported)))
    assert not found.alias and found.address.tile_matrix_set == "webmercator"


def test_the_well_known_scale_set_is_recognised_whatever_the_crs_says() -> None:
    text = WMTS.replace("<ows:SupportedCRS>urn:ogc:def:crs:EPSG::3857</ows:SupportedCRS>",
                        "<ows:SupportedCRS>urn:ogc:def:crs:OGC:1.3:CRS84</ows:SupportedCRS>"
                        "<WellKnownScaleSet>urn:ogc:def:wkss:OGC:1.0:GoogleMapsCompatible</WellKnownScaleSet>")
    assert isinstance(_wmts(text), Found)


def test_a_note_without_3857_names_the_crs_the_service_offers() -> None:
    swiss = _wmts(WMTS.replace("urn:ogc:def:crs:EPSG::3857", "urn:ogc:def:crs:EPSG::2056"))
    assert swiss == "no_3857" and swiss.detail == ("EPSG:2056", "EPSG:25832")
    plain = _wms(WMS_130.replace("<CRS>EPSG:3857</CRS>", "<CRS>CRS:84</CRS>"))
    assert plain == "no_3857" and plain.detail == ("EPSG:25832", "EPSG:4326")


NAMELESS = WMS_130.replace("<Name>water</Name>\n      <Title>Water</Title>", "<Title>Water</Title>")


def _many(count: int) -> str:
    """The capabilities with an unnamed root and ``count`` named layers under it (lakes, rivers and parks 1 …)."""
    parks = "".join(f"<Layer><Name>park{n}</Name><Title>Park {n}</Title></Layer>" for n in range(1, count - 1))
    return NAMELESS.replace("</Layer>\n  </Capability>", f"{parks}</Layer>\n  </Capability>")


def test_an_unnamed_root_with_up_to_ten_named_layers_is_shown_as_a_whole() -> None:
    found = _found(_wms(NAMELESS))
    assert found.whole and found.address.layer == "rivers,lakes" and found.address.legend is None
    assert found.address.bounds == (11.2, 48.2, 11.6, 48.4)  # the union of their extents
    assert found.attribution == "Synthetic Survey Office"
    ten = _found(_wms(_many(10)))
    assert ten.whole and ten.address.layer.split(",") == ["rivers", "lakes"] + [f"park{n}" for n in range(1, 9)]
    assert not _found(_wms(NAMELESS, HREF + "&LAYERS=rivers,lakes")).whole
    assert not _found(_wms()).whole


def test_a_named_layer_inside_a_named_layer_is_not_asked_for_twice() -> None:
    group = NAMELESS.replace("<Layer queryable=\"1\">\n        <Name>rivers</Name>\n        <Title>Rivers</Title>\n      </Layer>",
                             "<Layer><Name>rivers</Name><Title>Rivers</Title><Layer><Name>brooks</Name>"
                             "<Title>Brooks</Title></Layer></Layer>")
    assert "brooks" in group
    assert _found(_wms(group)).address.layer == "rivers,lakes"


def test_an_ambiguous_wms_tells_whether_the_title_of_the_resource_names_a_layer() -> None:
    eleven = _many(11)
    match = _wms(eleven, HREF, title="  LAKES ")
    assert match == "layer_ambiguous" and match.detail == ("title_match", "named_le_50")
    assert _wms(eleven, HREF, title="Something else").detail == ("no_title_match", "named_le_50")
    assert _wms(eleven, HREF).detail == ("no_title_match", "named_le_50")


def test_scale_hints_of_wms_111_become_zoom_levels() -> None:
    # A diagonal of 0.5 m to 50 m a pixel: scales of about 1:1 263 to 1:126 269, so zoom 13 to 18.
    hinted = WMS_111.replace("<Title>Parcels</Title>", '<Title>Parcels</Title><ScaleHint min="0.5" max="50"/>')
    block = _found(_wms(hinted, "https://land.example.org/cgi/wms")).address
    assert (block.min_zoom, block.max_zoom) == (13, 18)
    broken = WMS_111.replace("<Title>Parcels</Title>", '<Title>Parcels</Title><ScaleHint min="0" max="inf"/>')
    block = _found(_wms(broken, "https://land.example.org/cgi/wms")).address
    assert (block.min_zoom, block.max_zoom) == (None, None)


def test_the_probe_hands_the_details_to_the_run() -> None:
    swiss = WMTS.replace("urn:ogc:def:crs:EPSG::3857", "urn:ogc:def:crs:EPSG::2056").encode("utf-8")
    found, _ = _probe("map-wmts", WMTS_HREF, Answer(200, "application/xml", swiss))
    assert found == Note("no_3857", ("EPSG:2056", "EPSG:25832"))


# --- A time axis is only counted (A12a, T-b) ----------------------------------------------------------------------------

_TIME_130 = '<Dimension name="time" units="ISO8601" default="current">2020-01-01/2024-01-01/P1D</Dimension>'


def test_a_wms_without_a_dimension_has_no_time_axis() -> None:
    assert _found(_wms()).time_axis is False
    assert _found(_wms(WMS_111, "https://land.example.org/cgi/wms")).time_axis is False


def test_a_time_dimension_of_the_layer_or_of_a_layer_enclosing_it_counts() -> None:
    top = _found(_wms(WMS_130.replace("<Name>water</Name>", "<Name>water</Name>" + _TIME_130, 1)))
    assert top.time_axis is True and top.address.layer == "water"
    # A child inherits the dimension of its parent, as it inherits CRS and styles.
    child = _found(_wms(WMS_130.replace("<Name>water</Name>", "<Name>water</Name>" + _TIME_130, 1), HREF + "&LAYERS=lakes"))
    assert child.time_axis is True and child.address.layer == "lakes"


def test_the_name_of_the_dimension_is_read_without_regard_to_case_and_others_do_not_count() -> None:
    upper = WMS_130.replace("<Name>water</Name>", '<Name>water</Name><Dimension name="TIME" units="ISO8601"/>', 1)
    assert _found(_wms(upper)).time_axis is True
    elevation = WMS_130.replace("<Name>water</Name>", '<Name>water</Name><Dimension name="elevation" units="m"/>', 1)
    assert _found(_wms(elevation)).time_axis is False


def test_a_sibling_with_a_time_axis_does_not_give_one_to_the_layer_asked_for() -> None:
    sibling = WMS_130.replace("<Name>rivers</Name>", "<Name>rivers</Name>" + _TIME_130, 1)
    assert _found(_wms(sibling, HREF + "&LAYERS=lakes")).time_axis is False
    assert _found(_wms(sibling, HREF + "&LAYERS=rivers")).time_axis is True


def test_a_wms_111_names_it_with_a_dimension_too() -> None:
    marked = WMS_111.replace("<Name>parcels</Name>", '<Name>parcels</Name><Dimension name="time" units="ISO8601"/>', 1)
    assert _found(_wms(marked, "https://land.example.org/cgi/wms")).time_axis is True


def test_a_wmts_dimension_named_time_counts_and_another_does_not() -> None:
    assert _found(_wmts()).time_axis is True  # the fixture has a dimension `Time`
    other = WMTS.replace("<ows:Identifier>Time</ows:Identifier>", "<ows:Identifier>Elevation</ows:Identifier>", 1)
    other = other.replace("{Time}", "{Elevation}")
    assert _found(_wmts(other)).time_axis is False


def test_the_probe_hands_the_time_axis_on_to_the_draft_and_asks_nothing_more_for_it() -> None:
    marked = WMS_130.replace("<Name>water</Name>", "<Name>water</Name>" + _TIME_130, 1)
    found, asked = _probe("map-wms", HREF, Answer(200, "text/xml", marked.encode("utf-8")))
    assert isinstance(found, Draft) and found.time_axis is True
    assert len(asked) == 1 and "TIME" not in found.address.endpoint.upper()
