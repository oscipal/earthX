"""T-A: what the capabilities of a WMS say of ``GetFeatureInfo`` (A13 plan §2.1, §2.4).

The synthetic capabilities of ``tests/fixtures/display`` have no ``GetFeatureInfo``; each test puts the operation in by
text. Nothing is asked of a service.
"""

from __future__ import annotations

import asyncio
from xml.sax.saxutils import escape

import pytest

from earthx.catalog.display_tiles import BlockAddress
from earthx.discovery.display_fetch import Answer
from earthx.discovery.display_probe import PROBES, Draft
from earthx.discovery.map_capabilities import Found, InfoOffer, read_wms, read_wms_info
from tests.earthx.discovery.test_map_capabilities import HREF, PROFILES, WMS_111, WMS_130, _found, _query, _wms

LAYERS = HREF + "&LAYERS=rivers"
ONLINE = '<DCPType><HTTP><Get><OnlineResource xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="{href}"/></Get></HTTP></DCPType>'


def _operation(*formats: str, href: str | None = None) -> str:
    inner = "".join(f"<Format>{f}</Format>" for f in formats) + (ONLINE.format(href=escape(href, {'"': "&quot;"})) if href else "")
    return f"<GetFeatureInfo>{inner}</GetFeatureInfo>"


def _with_info(text: str, *formats: str, href: str | None = None) -> str:
    """``text`` with ``GetFeatureInfo`` offered after ``GetMap``."""
    return text.replace("</GetMap>", "</GetMap>" + _operation(*formats, href=href), 1)


def _info(text: str, *formats: str, href: str = LAYERS, offered_at: str | None = None) -> InfoOffer:
    return _found(_wms(_with_info(text, *formats, href=offered_at), href)).info


def test_a_service_without_the_operation_has_no_query_and_keeps_its_block() -> None:
    found = _found(_wms())
    assert found.info == InfoOffer(reason="info_none")
    assert (found.address.info_endpoint, found.address.info_layers, found.address.info_format) == (None, None, None)


def test_a_queryable_layer_with_a_format_we_read_gives_the_query_of_the_block() -> None:
    found = _found(_wms(_with_info(WMS_130, "text/plain", "application/json"), LAYERS))
    assert found.info.kind == "json" and found.info.share == "all"
    address = found.address
    assert address.info_layers == "rivers" and address.info_format == "application/json"
    assert _query(address.info_endpoint or "") == {
        "map": "/srv/water.map", "SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetFeatureInfo", "CRS": "EPSG:3857"}


def test_the_query_leaves_the_version_of_the_image_alone() -> None:
    """The version describes the image; a service that adds the operation later must not need a new check (F7)."""
    without = _found(_wms(WMS_130, LAYERS)).address.version
    assert _found(_wms(_with_info(WMS_130, "application/json"), LAYERS)).address.version == without


def test_a_layer_that_sets_nothing_is_not_queryable_unless_its_parent_is() -> None:
    """06-042 §7.2.4.7.1, Table 7: the default is ``0``, and ``queryable`` of a child replaces what it inherits."""
    top = _with_info(WMS_130, "application/json")
    assert _found(_wms(top)).info.reason == "info_not_queryable"  # the named top layer sets nothing
    inherited = top.replace("<Layer>\n      <Name>water", '<Layer queryable="1">\n      <Name>water', 1)
    assert _found(_wms(inherited, LAYERS)).address.info_layers == "rivers"
    both = inherited.replace('<Layer queryable="1">\n        <Name>rivers', '<Layer>\n        <Name>rivers', 1)
    assert _found(_wms(both, LAYERS)).address.info_layers == "rivers"  # sets nothing: inherits from the parent
    replaced = inherited.replace('<Layer queryable="1">\n        <Name>rivers', '<Layer queryable="0">\n        <Name>rivers', 1)
    assert _found(_wms(replaced, LAYERS)).info.reason == "info_not_queryable"


@pytest.mark.parametrize(("value", "queryable"), [("true", True), ("1", True), ("false", False), ("0", False),
                                                  ("yes", False), ("", False)])
def test_queryable_is_read_as_the_standard_writes_it(value: str, queryable: bool) -> None:
    text = _with_info(WMS_130, "application/json").replace('<Layer queryable="1">\n        <Name>rivers',
                                                           f'<Layer queryable="{value}">\n        <Name>rivers', 1)
    assert (_found(_wms(text, LAYERS)).info.endpoint is not None) is queryable


def test_of_several_layers_only_the_queryable_ones_are_asked() -> None:
    text = _with_info(WMS_130, "application/json").replace('<Layer queryable="1">\n        <Name>lakes',
                                                           '<Layer queryable="0">\n        <Name>lakes', 1)
    found = _found(_wms(text, HREF + "&LAYERS=rivers,lakes"))
    assert found.address.info_layers == "rivers" and found.info.share == "some"


def test_a_group_of_layers_none_of_which_is_queryable_counts_as_none() -> None:
    text = _with_info(WMS_130, "application/json").replace('queryable="1"', "")
    found = _found(_wms(text, HREF + "&LAYERS=rivers,lakes"))
    assert found.info.reason == "info_not_queryable" and found.info.share == "none"


@pytest.mark.parametrize(
    ("formats", "kind"),
    [
        (("text/plain", "text/html", "application/json"), "json"),
        (("text/html", "text/plain"), "plain"),
        (("TEXT/HTML; charset=utf-8",), "html"),
        (("application/vnd.ogc.gml", "text/xml"), "gml"),
    ],
)
def test_the_format_is_the_first_of_our_order_the_service_offers(formats: tuple[str, ...], kind: str) -> None:
    assert _info(WMS_130, *formats).kind == kind


@pytest.mark.parametrize("formats", [(), ("image/png",), ("application/pdf", "text/csv")])
def test_a_service_offering_no_format_we_read_has_no_query(formats: tuple[str, ...]) -> None:
    offer = _found(_wms(_with_info(WMS_130, *formats), LAYERS)).info
    assert offer.reason == "info_no_format" and offer.endpoint is None and offer.share == "all"


def test_every_class_offered_is_kept_for_the_count_whatever_is_taken() -> None:
    offer = _info(WMS_130, "text/plain", "text/html", "image/png", "application/json", offered_at=None, href=LAYERS)
    assert offer.offered == ("html", "json", "plain")


def test_the_operation_may_name_its_own_address_on_the_same_host() -> None:
    offer = _info(WMS_130, "application/json", href=LAYERS, offered_at="https://maps.example.org/info?map=/srv/other.map")
    assert offer.endpoint is not None and offer.endpoint.startswith("https://maps.example.org/info?map=/srv/other.map&")
    assert _query(offer.endpoint)["REQUEST"] == "GetFeatureInfo"


@pytest.mark.parametrize(
    ("online", "reason"),
    [
        ("https://other.example.org/ows?", "info_other_host"),
        ("http://maps.example.org/ows?", "info_address"),
        ("https://user:secret@maps.example.org/ows?", "info_address"),
        ("https://maps.example.org/ows?token=abc&", "info_address"),
        ("https://127.0.0.1/ows?", "info_address"),
    ],
)
def test_an_address_of_the_operation_that_is_elsewhere_or_unsafe_gives_no_query(online: str, reason: str) -> None:
    """F8 = 1: the same host as ``GetMap``, and the rules ``GetMap`` has to meet."""
    offer = _info(WMS_130, "application/json", href=LAYERS, offered_at=online)
    assert offer.endpoint is None and offer.reason == reason


def test_a_wms_111_asks_with_srs_and_its_own_version() -> None:
    text = _with_info(WMS_111, "text/plain").replace("<Layer>\n        <Name>parcels", '<Layer queryable="1">\n        <Name>parcels', 1)
    found = _found(read_wms(text.encode(), "https://land.example.org/cgi/wms?SERVICE=WMS"))
    assert found.info.kind == "plain"
    assert _query(found.address.info_endpoint or "") == {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetFeatureInfo",
                                                         "SRS": "EPSG:3857"}


def test_the_probe_hands_the_offer_on_with_its_draft() -> None:
    body = _with_info(WMS_130, "application/json").encode()
    resource = {"href": LAYERS, "format": "WMS"}

    async def fetch(_: str) -> Answer:
        return Answer(200, "text/xml", body)

    draft = asyncio.run(PROBES["map-wms"](resource, PROFILES["map-wms"], fetch))
    assert isinstance(draft, Draft) and draft.info.kind == "json"
    assert draft.address.info_endpoint == draft.info.endpoint


# --- Blocks made before A13: the same offer from the capabilities of today ----------------------------------------------


def _block(text: str = WMS_130, href: str = LAYERS) -> BlockAddress:
    found = _found(read_wms(text.encode(), href))
    return found.address


def _now(text: str, block: BlockAddress) -> InfoOffer | str:
    return read_wms_info(text.encode(), block)


def test_a_block_made_before_the_query_gets_the_offer_of_its_service_now() -> None:
    block = _block()
    assert block.info_endpoint is None
    offer = _now(_with_info(WMS_130, "application/json"), block)
    assert isinstance(offer, InfoOffer) and offer.endpoint is not None and offer.layers == "rivers"
    assert offer.kind == "json" and offer.endpoint.startswith(block.endpoint.split("?")[0])


def test_a_service_that_dropped_the_operation_gives_no_query_without_a_note() -> None:
    offer = _now(WMS_130, _block(_with_info(WMS_130, "application/json")))
    assert isinstance(offer, InfoOffer) and offer.reason == "info_none"


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (("<Name>rivers</Name>", "<Name>streams</Name>"), "layer_changed"),
        (("<Format>image/png</Format>\n        <Format>image/png; mode=8bit", "<Format>image/jpeg"), "format_changed"),
        (("https://maps.example.org/ows?map=/srv/water.map&", "https://maps.example.org/ows?map=/srv/moved.map&"),
         "address_changed"),
    ],
)
def test_a_service_that_no_longer_matches_its_block_is_left_alone(change: tuple[str, str], code: str) -> None:
    """The check judges the image, not the step of the query (A13 §2.4): a code, nothing written."""
    block = _block()
    assert _now(_with_info(WMS_130, "application/json").replace(*change), block) == code


@pytest.mark.parametrize("body", [b"", b"<html/>", b"not xml", b"<?xml version='1.0'?><Other/>"])
def test_a_document_that_is_no_wms_gives_a_code(body: bytes) -> None:
    assert read_wms_info(body, _block()) == "capabilities_invalid"


def test_the_offer_never_changes_what_the_block_is_made_of() -> None:
    found: Found = _found(_wms(_with_info(WMS_130, "application/json"), LAYERS))
    plain = _found(_wms(WMS_130, LAYERS))
    assert (found.address.endpoint, found.address.layer, found.address.format, found.address.version) == (
        plain.address.endpoint, plain.address.layer, plain.address.format, plain.address.version)
