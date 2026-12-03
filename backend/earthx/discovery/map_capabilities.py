"""The capabilities of a WMS or WMTS as a display block, or the note why the service shows nothing (adr/0039 §4, §8.2,
§8.5; A3 plan §2, §3).

Pure: the probe (``discovery.display_probe``) fetches, this module reads. A service gets a block only in EPSG:3857 (WMS
``CRS``/``SRS``; WMTS a matrix set whose matrices are the grid of Web Mercator), with a layer the rules make
unambiguous, an image format the map takes and an address over ``https`` without user, password or key. Nothing is
reprojected (Otto, 30.11.2026): a service without EPSG:3857 is the note ``no_3857``. A code of the very same projection
(``EPSG:900913``, ``EPSG:3785``, ``ESRI:102100``, ``ESRI:102113``) counts as EPSG:3857 and is asked for by the code
the service names; such a block is marked, so that the run counts it apart (``3857_alias``; Otto, F2, 30.11.2026).
A WMS whose root has no name and that has at most :data:`MAX_WHOLE_LAYERS` topmost named layers is asked for as a
whole, those layers together in the order of the capabilities, without a legend (``whole_service``; F13).

XML is read only with ``defusedxml`` and by local names, whatever namespace a server writes. The address of the
resource is only read; it never leaves the block.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from xml.etree.ElementTree import Element

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_info import choose_format, format_class
from earthx.catalog.display_tiles import BlockAddress, Bounds, quote_value, split_query, unquote_value, with_query
from earthx.gateway import GatewayError, host_of

__all__ = [
    "IMAGE_FORMATS",
    "Found",
    "InfoOffer",
    "Refusal",
    "capabilities_url",
    "read_wms",
    "read_wms_info",
    "read_wmts",
]

#: The formats a map image may have, in the order a block takes them (transparency first).
IMAGE_FORMATS = ("image/png", "image/webp", "image/jpeg")
WEB_MERCATOR = "EPSG:3857"
#: A WMS with an unnamed root and at most this many topmost named layers is shown as a whole (Otto, F13, 30.11.2026).
MAX_WHOLE_LAYERS = 10
#: The codes of the same projection that are not EPSG:3857 itself, in the order a block takes them (Otto, F2). ArcGIS
#: servers write the codes of Esri as ``EPSG:102100``/``EPSG:102113``; they name the same projection.
ALIASES = ("EPSG:900913", "EPSG:3785", "ESRI:102100", "ESRI:102113", "EPSG:102100", "EPSG:102113")
#: The scale denominator of zoom 0 of Web Mercator at 256 px tiles and 0.28 mm pixels (OGC 17-083r4).
SCALE_Z0 = 559082264.0287178
#: Half the width of Web Mercator in metres, the corner of its grid.
CORNER = 20037508.342789244
TILE_SIZE = 256
MAX_ZOOM = 24
#: The parameters of OGC services that a probe or a tile sets itself; every other parameter of an address stays.
_OGC_KEYS = frozenset({
    "service", "request", "version", "acceptversions", "layers", "layer", "styles", "style", "format", "bbox", "width",
    "height", "crs", "srs", "transparent", "bgcolor", "exceptions", "tilematrixset", "tilematrix", "tilerow", "tilecol",
    "sections", "updatesequence",
})
#: As the display queue (abort rule 2): an address with such a key in its query is behind a key.
_SECRET_KEYS = frozenset({"token", "access_token", "apikey", "api_key", "key", "auth", "password", "sig", "signature"})
#: As migration 042 asks of an address: https, a host, nothing secret before the path.
_ADDRESS = re.compile(r"https://[^/?#\s@]+([/?#]|$)")
_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
_TOKENS = frozenset({"{z}", "{zz}", "{x}", "{y}"})
_XLINK = "{http://www.w3.org/1999/xlink}href"
_MAX_ATTRIBUTION = 300


@dataclass(frozen=True, slots=True)
class InfoOffer:
    """What the capabilities of a WMS say of ``GetFeatureInfo`` for the layers of a block (A13 §2.1): the address, the
    ``QUERY_LAYERS`` and the ``INFO_FORMAT`` to ask with (all three or none) and the class of that format; else the code
    why there is no query (``info_none``, ``info_address``, ``info_other_host``, ``info_not_queryable``,
    ``info_no_format``). ``offered`` is every class of format the source lists, for the count of the run. Never shown."""

    endpoint: str | None = None
    layers: str | None = None
    format: str | None = None
    kind: str | None = None
    reason: str | None = None
    offered: tuple[str, ...] = ()
    #: How many of the block's layers are queryable: ``all``, ``some`` or ``none`` (``None`` where the rules stopped
    #: before the layers); counted by the run.
    share: str | None = None


@dataclass(frozen=True, slots=True)
class Found:
    """A block read from the capabilities, the attribution of the source, whether the service named EPSG:3857 by one
    of its :data:`ALIASES`, and whether the block is the service as a whole (F13)."""

    address: BlockAddress
    attribution: str | None = None
    alias: bool = False
    whole: bool = False
    #: Whether a layer of the block has a time axis (``Dimension`` named ``time``). Only counted, never used (A12a, T-b,
    #: Otto 02.12.2026): the tile is asked for without ``TIME``, as the service answers it by default.
    time_axis: bool = False
    #: ``GetFeatureInfo`` of the block (A13); a service without it still has its image.
    info: InfoOffer = InfoOffer(reason="info_none")


class Refusal(str):
    """The code of a note, with what the run may count of it (``detail``): the CRS a service names without EPSG:3857,
    or how a WMS without a unique layer is made (A3 plan §13). Equal to its code; never an address or a name."""

    detail: tuple[str, ...]

    def __new__(cls, reason: str, detail: tuple[str, ...] = ()) -> Refusal:
        made = super().__new__(cls, reason)
        made.detail = detail
        return made


# --- Addresses ------------------------------------------------------------------------------------------------------


def _param(href: str, key: str) -> str | None:
    for name, value in split_query(href)[1]:
        if name.lower() == key:
            return unquote_value(value).strip() or None
    return None


def capabilities_url(href: str, service: str) -> str:
    """The address of the capabilities: a WMTS document named ``….xml`` as it is, else the address without the OGC
    parameters and with ``SERVICE`` and ``REQUEST=GetCapabilities``."""
    base, pairs = split_query(href.strip())
    if service == "WMTS" and base.lower().endswith(".xml"):
        return with_query(base, pairs)
    keep = [(key, value) for key, value in pairs if key.lower() not in _OGC_KEYS]
    return with_query(base, keep, {"SERVICE": service, "REQUEST": "GetCapabilities"})


def _unsafe(url: str) -> str | None:
    """Why an address may not go into a block (abort rule 2): ``http_only``, ``credentials``, or ``address`` for a host
    the gateway would never ask (an IP literal, a name it rejects) or a control character; ``None`` where it may."""
    if not url.lower().startswith("https://"):
        return "http_only"
    if not _ADDRESS.match(url) or any(ch.isspace() for ch in url):
        return "credentials" if "@" in url.split("/", 3)[2] else "http_only"
    if {key.lower() for key, _ in split_query(url)[1]} & _SECRET_KEYS:
        return "credentials"
    if not url.isprintable():
        return "address"
    try:
        host_of(url)
    except (GatewayError, ValueError):
        return "address"
    return None


def _printable(value: str | None) -> bool:
    return value is None or value.isprintable()


def _service_base(url: str) -> tuple[str, list[tuple[str, str]]]:
    base, pairs = split_query(url.strip())
    return base, [(key, value) for key, value in pairs if key.lower() not in _OGC_KEYS]


# --- XML ------------------------------------------------------------------------------------------------------------


def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _kids(element: Element | None, name: str) -> list[Element]:
    return [] if element is None else [child for child in element if _local(child.tag) == name]


def _kid(element: Element | None, *path: str) -> Element | None:
    for name in path:
        if element is None:
            return None
        element = next(iter(_kids(element, name)), None)
    return element


def _text(element: Element | None, *path: str) -> str | None:
    found = _kid(element, *path) if path else element
    text = (found.text or "").strip() if found is not None else ""
    return text or None


def _href(element: Element | None) -> str | None:
    if element is None:
        return None
    value = (element.get(_XLINK) or element.get("href") or "").strip()
    return value or None


def _parse(body: bytes) -> Element | None:
    try:
        return DefusedET.fromstring(body)
    except (DefusedET.ParseError, DefusedXmlException, ValueError):
        return None


def _float(text: str | None) -> float | None:
    try:
        value = float(text) if text is not None else None
    except ValueError:
        return None
    return value if value is not None and math.isfinite(value) else None


def _bounds(west: float | None, south: float | None, east: float | None, north: float | None) -> Bounds | None:
    if None in (west, south, east, north):
        return None
    assert west is not None and south is not None and east is not None and north is not None
    # An extent across the antimeridian (west > east) is not kept: Postgres stores a box with its corners sorted. The
    # entry's own footprint is checked against instead, or the block waits (no_extent).
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        return None
    return west, south, east, north


def _union(boxes: Sequence[Bounds | None]) -> Bounds | None:
    found = [box for box in boxes if box is not None]
    if len(found) != len(boxes) or not found:
        return None
    if len(found) == 1:
        return found[0]
    if any(box[0] > box[2] for box in found):
        return None
    return (min(b[0] for b in found), min(b[1] for b in found), max(b[2] for b in found), max(b[3] for b in found))


def _attribution(text: str | None) -> str | None:
    words = " ".join((text or "").split())
    return words[:_MAX_ATTRIBUTION] or None


def _crs(text: str) -> str | None:
    """A CRS of EPSG or Esri as ``AUTHORITY:CODE``, in whatever form a server writes it: ``EPSG:3857``,
    ``urn:ogc:def:crs:EPSG::3857``, ``urn:ogc:def:crs:EPSG:6.18.3:3857``, ``urn:x-ogc:def:crs:EPSG:3857``,
    ``…/def/crs/EPSG/0/3857``. ``None`` for any other (``CRS:84``)."""
    found = re.search(r"\b(EPSG|ESRI)\b.*?(\d+)\s*$", text.strip().upper())
    return f"{found.group(1)}:{found.group(2)}" if found else None


def _codes(codes: Iterable[str]) -> tuple[str, ...]:
    """The CRS a service names, as the run counts them: sorted, at most 12."""
    return tuple(sorted(set(codes)))[:12]


def _mercator(codes: frozenset[str] | set[str]) -> str | None:
    """The code by which the service names Web Mercator: EPSG:3857 itself, else the first of its aliases."""
    if WEB_MERCATOR in codes:
        return WEB_MERCATOR
    return next((code for code in ALIASES if code in codes), None)


def _version(*fields: Any) -> str:
    """The version of a block: a hash over what it would show, so that a new ``UpdateSequence`` alone is none."""
    return hashlib.sha256(json.dumps(fields, default=str).encode("utf-8")).hexdigest()[:16]


def _format(offered: Sequence[str]) -> str | None:
    names = {name.strip().lower() for name in offered}
    return next((name for name in IMAGE_FORMATS if name in names), None)


def _legend(url: str | None) -> str | None:
    return url if url is not None and _unsafe(url) is None else None


# --- WMS ------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Layer:
    name: str | None
    depth: int
    codes: frozenset[str]
    bounds: Bounds | None
    styles: tuple[tuple[str, str | None], ...]
    attribution: str | None
    zooms: tuple[int | None, int | None]
    title: str | None = None
    #: Whether a named layer encloses it: the service draws it with that layer already.
    inside_named: bool = False
    #: Whether it or a layer enclosing it names a time dimension (a WMS layer inherits its parents' dimensions).
    time_axis: bool = False
    #: ``queryable`` as the layer has it itself or inherits it from the layer enclosing it; absent everywhere it is 0
    #: (WMS 1.3.0 7.2.4.7.1 and Table 7, 1.1.1 7.1.4.6 and Table 7).
    queryable: bool = False


@dataclass(frozen=True, slots=True)
class _Inherited:
    codes: frozenset[str] = frozenset()
    bounds: Bounds | None = None
    styles: tuple[tuple[str, str | None], ...] = ()
    attribution: str | None = None
    zooms: tuple[int | None, int | None] = (None, None)
    time_axis: bool = False
    queryable: bool = False


def _queryable(layer: Element, inherited: bool) -> bool:
    """The ``queryable`` of a layer: ``1`` or ``true`` (WMS 1.3.0 Table 6 allows both spellings, 1.1.1 only ``1``) is yes,
    ``0`` or ``false`` no, an absent attribute is what the layer encloses it with, any other value is no."""
    value = layer.get("queryable")
    if value is None:
        return inherited
    return value.strip().lower() in ("1", "true")


def _is_time(name: str | None) -> bool:
    return (name or "").strip().casefold() == "time"


def _wms_bounds(layer: Element) -> Bounds | None:
    box = _kid(layer, "EX_GeographicBoundingBox")
    if box is not None:
        return _bounds(*(_float(_text(box, name)) for name in (
            "westBoundLongitude", "southBoundLatitude", "eastBoundLongitude", "northBoundLatitude")))
    box = _kid(layer, "LatLonBoundingBox")
    if box is not None:
        return _bounds(*(_float(box.get(name)) for name in ("minx", "miny", "maxx", "maxy")))
    return None


def _wms_zooms(layer: Element, inherited: tuple[int | None, int | None]) -> tuple[int | None, int | None]:
    """``MaxScaleDenominator`` gives the least zoom, ``MinScaleDenominator`` the greatest (WMS 1.3.0); ``ScaleHint``
    (WMS 1.1.1) the same as the diagonal of a pixel on the ground in metres, turned into a scale at 0.28 mm a pixel."""
    largest, smallest = _float(_text(layer, "MaxScaleDenominator")), _float(_text(layer, "MinScaleDenominator"))
    hint = _kid(layer, "ScaleHint")
    if hint is not None and largest is None and smallest is None:
        low_hint, high_hint = _float(hint.get("min")), _float(hint.get("max"))
        smallest = low_hint / math.sqrt(2) / 0.00028 if low_hint and low_hint > 0 else None
        largest = high_hint / math.sqrt(2) / 0.00028 if high_hint and high_hint > 0 and math.isfinite(high_hint) else None
    # A scale under 1:1 means nothing on a map; the one a layer does not name it inherits.
    # Shown where the scale of the zoom, SCALE_Z0 / 2^z, lies between the two.
    low = (min(MAX_ZOOM, max(0, math.ceil(math.log2(SCALE_Z0 / largest) - 1e-6)))
           if largest is not None and largest >= 1 else inherited[0])
    high = (max(-1, min(MAX_ZOOM, math.floor(math.log2(SCALE_Z0 / smallest) + 1e-6)))
            if smallest is not None and smallest >= 1 else inherited[1])
    return low, high


def _wms_layers(element: Element, inherited: _Inherited, depth: int, inside_named: bool = False) -> Iterator[_Layer]:
    codes = set(inherited.codes)
    for name in ("CRS", "SRS"):
        for child in _kids(element, name):
            codes.update(code for part in (child.text or "").split() if (code := _crs(part)))
    styles = list(inherited.styles)
    for style in _kids(element, "Style"):
        style_name = _text(style, "Name")
        if style_name and all(style_name != known for known, _ in styles):
            styles.append((style_name, _href(_kid(style, "LegendURL", "OnlineResource"))))
    own = _Inherited(
        frozenset(codes), _wms_bounds(element) or inherited.bounds, tuple(styles),
        _attribution(_text(element, "Attribution", "Title")) or inherited.attribution,
        _wms_zooms(element, inherited.zooms),
        inherited.time_axis or any(_is_time(d.get("name")) for d in _kids(element, "Dimension")),
        _queryable(element, inherited.queryable),
    )
    name = _text(element, "Name")
    yield _Layer(name, depth, own.codes, own.bounds, own.styles, own.attribution, own.zooms, _text(element, "Title"),
                 inside_named, own.time_axis, own.queryable)
    for child in _kids(element, "Layer"):
        yield from _wms_layers(child, own, depth + 1, inside_named or name is not None)


def _key(text: str | None) -> str:
    return " ".join((text or "").casefold().split())


def _ambiguous(names: Sequence[tuple[str | None, str | None]], title: str | None) -> Refusal:
    """``layer_ambiguous`` with what tells how such services could be made unique (A3 plan §13, F9): whether the title of
    the resource names exactly one layer (by its title or name), and how many named layers there are."""
    wanted = _key(title)
    hits = {name for name, layer_title in names if wanted and wanted in (_key(name), _key(layer_title))}
    count = len(names)
    size = "named_le_10" if count <= 10 else "named_le_50" if count <= 50 else "named_gt_50"
    return Refusal("layer_ambiguous", ("title_match" if len(hits) == 1 else "no_title_match", size))


def _choose_wms(layers: Sequence[_Layer], wanted: str | None, title: str | None = None) -> list[_Layer] | str:
    """The layers of the block by abort rule 5: those the address names, else the one named layer, else the named
    topmost one, else the topmost named layers together where there are at most :data:`MAX_WHOLE_LAYERS` (F13)."""
    named = {layer.name: layer for layer in layers if layer.name}
    if wanted:
        names = [name.strip() for name in wanted.split(",") if name.strip()]
        if not names or any(name not in named for name in names):
            return "layer_missing"
        return [named[name] for name in names]
    if not named:
        return "layer_missing"
    if len(named) == 1:
        return list(named.values())
    top = [layer for layer in layers if layer.depth == 0 and layer.name]
    if len(top) == 1:
        return top
    outer = [layer for layer in layers if layer.name and not layer.inside_named]
    if 1 < len(outer) <= MAX_WHOLE_LAYERS:
        return outer
    return _ambiguous([(layer.name, layer.title) for layer in layers if layer.name], title)


def _wms_size_ok(root: Element) -> bool:
    service = _kid(root, "Service")
    for name in ("MaxWidth", "MaxHeight"):
        value = _float(_text(service, name))
        if value is not None and 0 < value < TILE_SIZE:
            return False
    return True


def _get_map_endpoint(capability: Element | None, href: str, version: str, crs: str) -> tuple[str | None, str | None]:
    """The address of ``GetMap`` of a block and ``None``, or ``None`` and the code why it may not go into one
    (:func:`_unsafe`)."""
    online = _href(_kid(capability, "Request", "GetMap", "DCPType", "HTTP", "Get", "OnlineResource")) or href
    if (why := _unsafe(online.strip())) is not None:
        return None, why
    base, pairs = _service_base(online)
    axis = "CRS" if version.startswith("1.3") else "SRS"
    # The box of a tile is the same in every alias: metres east and north of Web Mercator.
    endpoint = with_query(base, pairs, {"SERVICE": "WMS", "VERSION": version, "REQUEST": "GetMap", axis: crs})
    return (None, why) if (why := _unsafe(endpoint)) is not None else (endpoint, None)


def _info_offer(capability: Element | None, endpoint: str, chosen: Sequence[_Layer], version: str, crs: str) -> InfoOffer:
    """``GetFeatureInfo`` of the layers of a block (A13 §2.1), in this order of the rules: the operation is listed; its
    address (that of ``GetMap`` where it names none) is as safe as that of ``GetMap`` and on the same host (F8 = 1); at
    least one layer of the block is queryable; one of its formats is one we read. Nothing here asks the service."""
    operation = _kid(capability, "Request", "GetFeatureInfo")
    if operation is None:
        return InfoOffer(reason="info_none")
    offered = [_text(f) or "" for f in _kids(operation, "Format")]
    classes = tuple(sorted({kind for mime in offered if (kind := format_class(mime)) is not None}))
    online = _href(_kid(operation, "DCPType", "HTTP", "Get", "OnlineResource"))
    base, pairs = _service_base(online) if online else _service_base(endpoint)
    axis = "CRS" if version.startswith("1.3") else "SRS"
    address = with_query(base, pairs, {"SERVICE": "WMS", "VERSION": version, "REQUEST": "GetFeatureInfo", axis: crs})
    if _unsafe(address) is not None:
        return InfoOffer(reason="info_address", offered=classes)
    try:
        if host_of(address) != host_of(endpoint):
            return InfoOffer(reason="info_other_host", offered=classes)
    except (GatewayError, ValueError):
        return InfoOffer(reason="info_address", offered=classes)
    queryable = [layer.name for layer in chosen if layer.queryable and layer.name]
    share = "all" if len(queryable) == len(chosen) else "some" if queryable else "none"
    if not queryable:
        return InfoOffer(reason="info_not_queryable", offered=classes, share=share)
    taken = choose_format(offered)
    if taken is None:
        return InfoOffer(reason="info_no_format", offered=classes, share=share)
    return InfoOffer(address, ",".join(queryable), taken[0], taken[1], offered=classes, share=share)


def read_wms(body: bytes, href: str, title: str | None = None) -> Found | str:
    """The block ``map_wms`` of a WMS 1.1.1 or 1.3.0 from its capabilities, or the code of the note; ``title`` is that
    of the resource, only counted (:func:`_ambiguous`)."""
    root = _parse(body)
    if root is None or _local(root.tag) not in ("WMS_Capabilities", "WMT_MS_Capabilities"):
        return "capabilities_invalid"
    version = (root.get("version") or "").strip() or ("1.3.0" if _local(root.tag) == "WMS_Capabilities" else "1.1.1")
    capability = _kid(root, "Capability")
    layers = [layer for element in _kids(capability, "Layer") for layer in _wms_layers(element, _Inherited(), 0)]
    if not layers:
        return "capabilities_invalid"
    if not any(_mercator(layer.codes) for layer in layers):
        return Refusal("no_3857", _codes(code for layer in layers for code in layer.codes))
    if not (_printable(_param(href, "layers")) and _printable(_param(href, "styles"))):
        return "address"
    chosen = _choose_wms(layers, _param(href, "layers"), title)
    if isinstance(chosen, str):
        return chosen
    common = set.intersection(*(set(layer.codes) for layer in chosen))
    crs = _mercator(common)
    if crs is None:
        return Refusal("no_3857", _codes(common))
    get_map = _kid(capability, "Request", "GetMap")
    image = _format([_text(f) or "" for f in _kids(get_map, "Format")])
    if image is None:
        return "format"
    if not _wms_size_ok(root):
        return "max_size"
    endpoint, why = _get_map_endpoint(capability, href, version, crs)
    if endpoint is None:
        return why or "address"
    style = _param(href, "styles")
    legend = None
    if len(chosen) == 1 and chosen[0].styles and (style is None or "," not in style):
        legends = dict(chosen[0].styles)
        legend = _legend(legends.get(style) if style else chosen[0].styles[0][1])
    lows = [layer.zooms[0] for layer in chosen]
    highs = [layer.zooms[1] for layer in chosen]
    low = None if None in lows else min(z for z in lows if z is not None)
    high = None if None in highs else max(z for z in highs if z is not None)
    if (low is not None and high is not None and low > high) or (high is not None and high < 0):
        return "scale_range"
    names = ",".join(layer.name or "" for layer in chosen)
    bounds = _union([layer.bounds for layer in chosen])
    attribution = chosen[0].attribution
    info = _info_offer(capability, endpoint, chosen, version, crs)
    # The query is no part of the version: the version describes the image (A13 §2.3, F7).
    address = BlockAddress(
        DisplayKind.MAP_WMS, endpoint, _version(endpoint, names, style, image, legend, bounds, low, high, attribution),
        layer=names, style=style, format=image, legend=legend, bounds=bounds, min_zoom=low, max_zoom=high,
        info_endpoint=info.endpoint, info_layers=info.layers, info_format=info.format,
    )
    return Found(address, attribution, alias=crs != WEB_MERCATOR, whole=_param(href, "layers") is None and len(chosen) > 1,
                 time_axis=any(layer.time_axis for layer in chosen), info=info)


def read_wms_info(body: bytes, block: BlockAddress) -> InfoOffer | str:
    """``GetFeatureInfo`` of a block that exists already, from the capabilities of its service now (A13 §2.4, F9): the
    layers and the code of the projection are those of the block, and the answer is the code why nothing may be written
    where the service no longer matches it: ``capabilities_invalid``, ``layer_changed`` (a layer is not named any more),
    ``format_changed`` (the image format is not offered) or ``address_changed`` (``GetMap`` is elsewhere). The block
    itself stays as it is."""
    root = _parse(body)
    if root is None or _local(root.tag) not in ("WMS_Capabilities", "WMT_MS_Capabilities"):
        return "capabilities_invalid"
    version = (root.get("version") or "").strip() or ("1.3.0" if _local(root.tag) == "WMS_Capabilities" else "1.1.1")
    capability = _kid(root, "Capability")
    named = {layer.name: layer for element in _kids(capability, "Layer")
             for layer in _wms_layers(element, _Inherited(), 0) if layer.name}
    names = [name for name in (block.layer or "").split(",") if name]
    if not names or any(name not in named for name in names):
        return "layer_changed"
    axis = "CRS" if version.startswith("1.3") else "SRS"
    crs = next((unquote_value(value) for key, value in split_query(block.endpoint)[1] if key.upper() == axis), "")
    if block.format not in {name.strip().lower() for name in (
            _text(f) or "" for f in _kids(_kid(capability, "Request", "GetMap"), "Format"))}:
        return "format_changed"
    if _get_map_endpoint(capability, block.endpoint, version, crs)[0] != block.endpoint:
        return "address_changed"
    return _info_offer(capability, block.endpoint, [named[name] for name in names], version, crs)


# --- WMTS -----------------------------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Grid:
    """A matrix set read against the grid of Web Mercator: the matrix of each zoom, or why it is not that grid."""

    identifier: str
    #: How the set names Web Mercator (:func:`_mercator`); ``None`` for any other projection.
    crs: str | None
    #: What its ``SupportedCRS`` names, for the count of a note ``no_3857``.
    code: str | None = None
    matrices: dict[int, str] = field(default_factory=dict)
    problem: str | None = None


def _matrix_zoom(matrix: Element) -> int | str:
    scale = _float(_text(matrix, "ScaleDenominator"))
    corner = [_float(part) for part in (_text(matrix, "TopLeftCorner") or "").split()]
    sizes = [_float(_text(matrix, name)) for name in ("TileWidth", "TileHeight")]
    width = _float(_text(matrix, "MatrixWidth"))
    if scale is None or scale <= 0 or len(corner) != 2 or None in corner or None in sizes or width is None:
        return "tile_grid"
    z = round(math.log2(SCALE_Z0 / scale))
    if not 0 <= z <= MAX_ZOOM or abs(SCALE_Z0 / 2**z - scale) > 1e-4 * scale:
        return "tile_grid"
    # The corner of the world, west and north, in either order of the axes.
    first, second = corner
    assert first is not None and second is not None
    if not (abs(abs(first) - CORNER) < 1.0 and abs(abs(second) - CORNER) < 1.0 and first * second < 0):
        return "tile_grid"
    if sizes != [TILE_SIZE, TILE_SIZE]:
        return "tile_size"
    if width > 2**z:
        return "tile_grid"
    return z


def _grid(element: Element) -> _Grid:
    identifier = _text(element, "Identifier") or ""
    known = f"{_text(element, 'WellKnownScaleSet') or ''} {identifier}".lower()
    code = _crs(_text(element, "SupportedCRS") or "")
    named = "googlemapscompatible" in known or "webmercatorquad" in known
    grid = _Grid(identifier, WEB_MERCATOR if named else _mercator({code} if code else set()), code or "unknown")
    if grid.crs is None:
        return grid
    for matrix in _kids(element, "TileMatrix"):
        z = _matrix_zoom(matrix)
        name = _text(matrix, "Identifier")
        if isinstance(z, str) or name is None or z in grid.matrices:
            grid.problem = z if isinstance(z, str) else "tile_grid"
            return grid
        grid.matrices[z] = name
    if not grid.matrices:
        grid.problem = "tile_grid"
    return grid


def _matrix_token(matrices: Mapping[int, str]) -> tuple[str, str] | None:
    """The prefix and token of the matrix names: prefix + zoom (``{z}``) or prefix + two digits (``{zz}``)."""
    first = min(matrices)
    for token, form in (("{zz}", "{:02d}"), ("{z}", "{}")):
        tail = form.format(first)
        name = matrices[first]
        if name.endswith(tail):
            prefix = name[: len(name) - len(tail)]
            if all(name == prefix + form.format(z) for z, name in matrices.items()):
                return prefix, token
    return None


def _fill(template: str, values: Mapping[str, str]) -> str | None:
    """The template with ``values`` (by name, any case) and the tokens of the tile; ``None`` where a placeholder is left."""
    lowered = {key.lower(): value for key, value in values.items()}

    def one(match: re.Match[str]) -> str:
        whole = match.group(0)
        if whole in _TOKENS:
            return whole
        value = lowered.get(match.group(1).lower())
        return whole if value is None else value

    filled = _PLACEHOLDER.sub(one, template)
    names = set(_PLACEHOLDER.findall(filled))
    # Every tile its own address: zoom, column and row each once in the template, nothing else left open.
    if names - {"z", "zz", "x", "y"} or not {"x", "y"} <= names or not names & {"z", "zz"}:
        return None
    return filled


def _kvp(root: Element) -> str | None:
    """The address of ``GetTile`` in key-value pairs, where the service offers them."""
    for operation in _kids(_kid(root, "OperationsMetadata"), "Operation"):
        if operation.get("name") != "GetTile":
            continue
        for get in _kids(_kid(operation, "DCP", "HTTP"), "Get"):
            encodings = [_text(value) for constraint in _kids(get, "Constraint")
                         for value in _kids(_kid(constraint, "AllowedValues"), "Value")]
            if not encodings or "KVP" in encodings:
                return _href(get)
    return None


def read_wmts(body: bytes, href: str, title: str | None = None) -> Found | str:
    """The block ``map_wmts`` of a WMTS 1.0.0 from its capabilities, or the code of the note; ``title`` is that of the
    resource, only counted."""
    root = _parse(body)
    if root is None or _local(root.tag) != "Capabilities":
        return "capabilities_invalid"
    contents = _kid(root, "Contents")
    if contents is None:
        return "capabilities_invalid"
    grids = {grid.identifier: grid for grid in map(_grid, _kids(contents, "TileMatrixSet")) if grid.identifier}
    layers = {_text(layer, "Identifier") or "": layer for layer in _kids(contents, "Layer")}
    layers.pop("", None)
    if not grids:
        return "capabilities_invalid"
    if not layers:
        return "layer_missing"
    if all(grid.crs is None for grid in grids.values()):
        return Refusal("no_3857", _codes(grid.code or "unknown" for grid in grids.values()))
    wanted = _param(href, "layer")
    if not (_printable(wanted) and _printable(_param(href, "style"))):
        return "address"
    if wanted is not None and wanted not in layers:
        return "layer_missing"
    if wanted is None and len(layers) != 1:
        return _ambiguous([(key, _text(element, "Title")) for key, element in layers.items()], title)
    name = wanted or next(iter(layers))
    layer = layers[name]
    linked = [(grids.get(_text(link, "TileMatrixSet") or ""), link) for link in _kids(layer, "TileMatrixSetLink")]
    usable = [(grid, link) for grid, link in linked if grid is not None and grid.crs is not None]
    if not usable:
        return Refusal("no_3857", _codes(grid.code or "unknown" for grid, _ in linked if grid is not None))
    # A set that names EPSG:3857 itself before one that names an alias; its matrices decide either way.
    good = sorted(((grid, link) for grid, link in usable if grid.problem is None), key=lambda gl: gl[0].crs != WEB_MERCATOR)
    if not good:
        return usable[0][0].problem or "tile_grid"
    grid, link = good[0]
    matrices = dict(grid.matrices)
    limits = {_text(limit, "TileMatrix") for limit in _kids(_kid(link, "TileMatrixSetLimits"), "TileMatrixLimits")}
    if limits - {None}:
        matrices = {z: id_ for z, id_ in matrices.items() if id_ in limits}
    if not matrices or sorted(matrices) != list(range(min(matrices), max(matrices) + 1)):
        return "tile_grid"
    token = _matrix_token(matrices)
    if token is None:
        return "matrix_ids"
    image = _format([_text(f) or "" for f in _kids(layer, "Format")])
    if image is None:
        return "format"
    styles = _kids(layer, "Style")
    style_name = _param(href, "style")
    style = next((s for s in styles if _text(s, "Identifier") == style_name), None) if style_name else None
    style = style or next((s for s in styles if (s.get("isDefault") or "").lower() == "true"), None) or next(
        iter(styles), None)
    style_id = _text(style, "Identifier") if style is not None else None
    style_id = style_id or style_name or "default"
    legend = _legend(_href(_kid(style, "LegendURL")) if style is not None else None)
    prefix, matrix = token
    dimensions = {(_text(d, "Identifier") or ""): (_text(d, "Default") or "") for d in _kids(layer, "Dimension")}
    dimensions = {key: value for key, value in dimensions.items() if key and value}
    template = next((r.get("template") for r in _kids(layer, "ResourceURL")
                     if r.get("resourceType") == "tile" and (r.get("format") or "").strip().lower() == image), None)
    endpoint: str | None = None
    if template:
        values = {key: quote_value(value) for key, value in dimensions.items()}
        values.update({"TileMatrixSet": quote_value(grid.identifier), "Style": quote_value(style_id),
                       "Layer": quote_value(name), "TileMatrix": quote_value(prefix) + matrix, "TileRow": "{y}",
                       "TileCol": "{x}"})
        endpoint = _fill(template.strip(), values)
    elif (kvp := _kvp(root)) is not None:
        base, pairs = _service_base(kvp)
        pairs += [(quote_value(key), quote_value(value)) for key, value in dimensions.items()]
        fixed = with_query(base, pairs, {"SERVICE": "WMTS", "REQUEST": "GetTile", "VERSION": "1.0.0", "LAYER": name,
                                         "STYLE": style_id, "FORMAT": image, "TILEMATRIXSET": grid.identifier})
        endpoint = f"{fixed}&TILEMATRIX={quote_value(prefix)}{matrix}&TILEROW={{y}}&TILECOL={{x}}"
    if endpoint is None:
        return "tile_template"
    if (why := _unsafe(endpoint)) is not None:
        return why
    wgs = _kid(layer, "WGS84BoundingBox")
    lower = [_float(v) for v in (_text(wgs, "LowerCorner") or "").split()] if wgs is not None else []
    upper = [_float(v) for v in (_text(wgs, "UpperCorner") or "").split()] if wgs is not None else []
    bounds = _bounds(lower[0], lower[1], upper[0], upper[1]) if len(lower) == 2 and len(upper) == 2 else None
    low, high = min(matrices), max(matrices)
    address = BlockAddress(
        DisplayKind.MAP_WMTS, endpoint, _version(endpoint, name, style_id, image, legend, bounds, low, high),
        layer=name, style=style_id, format=image, tile_matrix_set=grid.identifier, legend=legend, bounds=bounds,
        min_zoom=low, max_zoom=high,
    )
    return Found(address, alias=grid.crs != WEB_MERCATOR,
                 time_axis=any(_is_time(_text(d, "Identifier")) for d in _kids(layer, "Dimension")))
