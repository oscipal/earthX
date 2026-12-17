"""A feature service (WFS 2.0/1.1, OGC API Features) as the plan of a vector import, or the note why it shows nothing
(adr/0039 §5.4, §8.5; A4b, docs/plans/anzeige/a4b-a12c-vektoren.md §4.2, §4.6, §4.7).

Pure: the probe (``discovery.display_probe``) fetches, this module reads. A service gets a block only with one feature
type the rules make unambiguous (F3: the type the address names, else the only one, else the one whose title is the
title of the resource), its ``GetFeature`` on the host of the resource over ``https`` without user, password or key, and
a way through its features: pages (WFS 2.0 with ``ImplementsResultPaging``, OGC API Features by its ``next`` links) or,
without them, a number of features that fits one page. GeoJSON where the service offers it, else GML (the default of
every WFS). Above :data:`MAX_FEATURES` the service stays listed (``too_many``, F5).

What it hands on is the address the import pages through (:attr:`FeatureService.pages`): ``GetFeature`` with the type,
the format and, for pages, ``COUNT``; the worker adds ``STARTINDEX`` (:mod:`earthx.processing.vector_import`). The
version of a service (F6) is a short hash of the description of its type, the number of features and the first page
(:func:`service_version`); a page is never parsed here, only hashed without its time stamp.

XML is read only with ``defusedxml`` and by local names, JSON within the size the probe read. The address of the
resource is only read; it never leaves the block, and no type name goes into a note.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from xml.etree.ElementTree import Element, tostring

from earthx.catalog.display_tiles import Bounds, split_query, unquote_value, with_query
from earthx.discovery.map_capabilities import (
    Refusal,
    _bounds,
    _crs,
    _float,
    _href,
    _key,
    _kid,
    _kids,
    _local,
    _parse,
    _text,
    _unsafe,
    _version,
)
from earthx.gateway import GatewayError, host_of

__all__ = [
    "MAX_FEATURES",
    "PAGE_DEFAULT",
    "PAGE_MAX",
    "UNKNOWN_PAGES",
    "VERSION_PAGE",
    "FeatureService",
    "estimated_pages",
    "first_page_kind",
    "oapif_start",
    "read_hits",
    "read_oapif",
    "read_oapif_matched",
    "read_wfs",
    "service_kind",
    "service_version",
    "wfs_capabilities_url",
]

#: A service above this many features stays listed (adr/0039 §5.4, F5): ``too_many``.
MAX_FEATURES = 500_000
#: The largest page asked for, and the page of a service that names no ``CountDefault`` (GDAL's page for OAPIF), §4.3.
PAGE_MAX = 5_000
PAGE_DEFAULT = 1_000
#: The features of the first page that go into the version (F6).
VERSION_PAGE = 100
#: The pages a service of unknown size is reckoned with in the budget per host (F4).
UNKNOWN_PAGES = 50
#: What a probe asks a JSON service for (OGC API Features answers HTML to a browser).
JSON_ACCEPT = "application/geo+json, application/json;q=0.9"

#: The parameters of a WFS request that a probe or the import sets itself; every other parameter of an address stays.
_WFS_KEYS = frozenset({
    "service", "request", "version", "acceptversions", "acceptformats", "sections", "updatesequence", "typename",
    "typenames", "outputformat", "count", "maxfeatures", "startindex", "resulttype", "sortby", "srsname", "propertyname",
    "bbox", "filter", "featureid", "resourceid", "namespace", "namespaces", "storedquery_id",
})
#: Output formats of GetFeature that are GeoJSON, by their start (``application/json; subtype=geojson`` too).
_JSON_FORMATS = ("application/json", "application/geo+json", "json", "geojson")
_CRS84 = re.compile(r"CRS:?84\b", re.IGNORECASE)
#: What changes with every answer of a page and so stays out of its hash: the time stamp WFS 2.0 and GeoServer write.
_STAMP = re.compile(rb"""\btimeStamp\s*=\s*["'][^"']*["']|"timeStamp"\s*:\s*"[^"]*\"""")


@dataclass(frozen=True, slots=True)
class FeatureService:
    """The plan of a vector import from a feature service: the address to page through (``pages``: GetFeature with type,
    format and, where the service pages, ``COUNT``; OGC API Features: ``items`` with ``limit``), the address of its
    number (``hits``, WFS only) and of the first page of the version (``first``); the size of a page, whether the service
    pages, GeoJSON or GML, the extent it names (EPSG:4326) and the description of the type for the version."""

    service: str
    pages: str
    first: str
    hits: str | None
    page_size: int
    paged: bool
    output: str
    bounds: Bounds | None
    description: str


def service_kind(href: str, format_token: str = "") -> str:
    """``oapif`` for OGC API Features (its format, or a path with ``/collections`` and no ``SERVICE=WFS``), else ``wfs``:
    a bare address of a WFS is common in catalogues."""
    base, pairs = split_query(href.strip())
    if any(key.lower() == "service" and value.strip().lower() == "wfs" for key, value in pairs):
        return "wfs"
    return "oapif" if format_token == "OGCAPIFEATURES" or "/collections" in base.lower() else "wfs"


def _param(href: str, *keys: str) -> str | None:
    for name, value in split_query(href)[1]:
        if name.lower() in keys:
            return value.strip() or None
    return None


def _base(href: str) -> tuple[str, list[tuple[str, str]]]:
    base, pairs = split_query(href.strip())
    return base, [(key, value) for key, value in pairs if key.lower() not in _WFS_KEYS]


def wfs_capabilities_url(href: str) -> str:
    """The capabilities of a WFS: the address without the parameters of a request, ``VERSION`` where it names one, else
    ``ACCEPTVERSIONS=2.0.0,1.1.0`` (§4.2 step 1)."""
    base, keep = _base(href)
    version = _param(href, "version")
    asked = {"VERSION": version} if version and re.fullmatch(r"[0-9.]{1,8}", version) else {
        "ACCEPTVERSIONS": "2.0.0,1.1.0"}
    return with_query(base, keep, {"SERVICE": "WFS", "REQUEST": "GetCapabilities", **asked})


def _same_host(url: str, href: str) -> bool:
    try:
        return host_of(url) == host_of(href)
    except (GatewayError, ValueError):
        return False


def _endpoint(url: str, href: str) -> str | None:
    """Why ``url`` may not be read for the block (abort rule 2, §8.6): ``endpoint_offhost`` for another host than the
    resource's, else the code of :func:`~earthx.discovery.map_capabilities._unsafe`; ``None`` where it may."""
    if (why := _unsafe(url)) is not None:
        return why
    return None if _same_host(url, href) else "endpoint_offhost"


def _chosen(names: Sequence[tuple[str, str | None]], wanted: str | None, title: str | None) -> int | Refusal:
    """The index of the type by F3: the one the address names (with or without its prefix), else the only one, else the
    one whose title (or name) is the title of the resource; ``type_missing`` or ``type_ambiguous`` with the number of
    types and whether the title matched, never a name."""
    if wanted:
        if "," in wanted:
            return Refusal("type_ambiguous", ("address_many", _size(len(names))))
        exact = [i for i, (name, _) in enumerate(names) if name == wanted]
        local = [i for i, (name, _) in enumerate(names) if name.split(":")[-1] == wanted.split(":")[-1]]
        found = exact or local
        if len(found) > 1:
            return Refusal("type_ambiguous", ("address_many", _size(len(names))))
        return found[0] if found else Refusal("type_missing")
    if len(names) == 1:
        return 0
    key = _key(title)
    hits = [i for i, (name, type_title) in enumerate(names) if key and key in (_key(name.split(":")[-1]), _key(type_title))]
    if len(hits) == 1:
        return hits[0]
    return Refusal("type_ambiguous", ("no_title_match", _size(len(names))))


def _size(count: int) -> str:
    return "types_le_10" if count <= 10 else "types_le_50" if count <= 50 else "types_gt_50"


def _wgs84(box: Element | None) -> Bounds | None:
    """``ows:WGS84BoundingBox``: two corners of longitude and latitude."""
    corners = [(_text(box, name) or "").split() for name in ("LowerCorner", "UpperCorner")]
    if any(len(corner) != 2 for corner in corners):
        return None
    (west, south), (east, north) = ([_float(value) for value in corner] for corner in corners)
    return _bounds(west, south, east, north)


def _values(element: Element | None) -> list[str]:
    """The values of an ``ows:Parameter`` or ``ows:Constraint``, OWS 1.1 (``AllowedValues``) or 1.0."""
    found = [_text(value) for value in _kids(_kid(element, "AllowedValues"), "Value") + _kids(element, "Value")]
    return [value for value in found if value]


def _named(parent: Element | None, kind: str, name: str) -> Element | None:
    return next((item for item in _kids(parent, kind) if (item.get("name") or "").lower() == name.lower()), None)


def _constraint(metadata: Element | None, operation: Element | None, name: str) -> str | None:
    """A constraint of the service or of ``GetFeature`` (WFS 2.0 §8.3.5.3 names them in ``OperationsMetadata``)."""
    for parent in (operation, metadata):
        found = _named(parent, "Constraint", name)
        if found is not None:
            return _text(found, "DefaultValue") or next(iter(_values(found)), None)
    return None


def _json_format(offered: Sequence[str]) -> str | None:
    return next((value for value in offered if value.strip().lower().startswith(_JSON_FORMATS)), None)


def _whole(text: str | None) -> int | None:
    value = (text or "").strip()
    return int(value) if value.isascii() and value.isdigit() and len(value) <= 12 else None


def read_wfs(body: bytes, href: str, title: str | None = None) -> FeatureService | Refusal:
    """The plan of a WFS 2.0 or 1.1 from its capabilities, or the note: ``capabilities_invalid``, ``wfs_version`` (1.0
    or another, abort rule 16), ``type_missing``, ``type_ambiguous`` (F3), ``crs_unknown`` (rule 11), ``endpoint_offhost``
    and the codes of rule 2. ``title`` is that of the resource. Whether a service without pages fits one page the probe
    decides with the number (``paging_missing``)."""
    root = _parse(body)
    if root is None or _local(root.tag) != "WFS_Capabilities":
        return Refusal("capabilities_invalid")
    version = (root.get("version") or "").strip()
    if not version.startswith(("2.0", "1.1")):
        return Refusal("wfs_version")
    types = _kids(_kid(root, "FeatureTypeList"), "FeatureType")
    names = [(_text(element, "Name") or "", _text(element, "Title")) for element in types]
    if not types or not all(name for name, _ in names) or any(not name.isprintable() for name, _ in names):
        return Refusal("capabilities_invalid")
    asked = _param(href, "typenames", "typename")
    wanted = unquote_value(asked).strip() if asked is not None else None
    if wanted is not None and not wanted.isprintable():
        return Refusal("address")
    index = _chosen(names, wanted, title)
    if isinstance(index, Refusal):
        return index
    feature, type_name = types[index], names[index][0]
    crs_text = _text(feature, "DefaultCRS") or _text(feature, "DefaultSRS") or ""
    if not (_crs(crs_text) or _CRS84.search(crs_text)):
        return Refusal("crs_unknown")
    metadata = _kid(root, "OperationsMetadata")
    operation = _named(metadata, "Operation", "GetFeature")
    online = _href(_kid(operation, "DCP", "HTTP", "Get")) or href
    if (why := _endpoint(online.strip(), href)) is not None:
        return Refusal(why)
    two = version.startswith("2.0")
    paged = two and (_constraint(metadata, operation, "ImplementsResultPaging") or "").strip().upper() == "TRUE"
    default = _whole(_constraint(metadata, operation, "CountDefault"))
    page = min(default, PAGE_MAX) if default else PAGE_DEFAULT
    offered = _values(_named(operation, "Parameter", "outputFormat"))
    offered += [_text(item) or "" for item in _kids(_kid(feature, "OutputFormats"), "Format")]
    json_format = _json_format(offered)
    base, keep = _base(online)
    request = {"SERVICE": "WFS", "VERSION": version, "REQUEST": "GetFeature",
               ("TYPENAMES" if two else "TYPENAME"): type_name}
    output = {"OUTPUTFORMAT": json_format} if json_format else {}
    pages = with_query(base, keep, {**request, **output, **({"COUNT": str(page)} if paged else {})})
    first = with_query(base, keep, {**request, **output, ("COUNT" if two else "MAXFEATURES"): str(VERSION_PAGE)})
    hits = with_query(base, keep, {**request, "RESULTTYPE": "hits"})
    if any(_unsafe(url) is not None for url in (pages, first, hits)):
        return Refusal("address")
    description = tostring(feature, encoding="unicode")
    return FeatureService("wfs", pages, first, hits, page, paged, "json" if json_format else "gml",
                          _wgs84(_kid(feature, "WGS84BoundingBox")), description)


def read_hits(body: bytes) -> int | None:
    """The number of features of a ``RESULTTYPE=hits``: ``numberMatched`` (2.0) or ``numberOfFeatures`` (1.1); ``None``
    where the server names none or ``unknown`` (WFS 2.0 §7.7.4.2), and for any answer that is no collection."""
    root = _parse(body)
    if root is None or _local(root.tag) != "FeatureCollection":
        return None
    return _whole(root.get("numberMatched") or root.get("numberOfFeatures"))


def estimated_pages(service: FeatureService, matched: int | None) -> int:
    """The pages an import of ``service`` reckons with in the budget per host (F4): from the number, else
    :data:`UNKNOWN_PAGES`; one without pages is one."""
    if not service.paged:
        return 1
    if matched is None:
        return UNKNOWN_PAGES
    return max(1, -(-matched // service.page_size))


def service_version(service: FeatureService, matched: int | None, first_page: bytes) -> str:
    """The version of a service (F6): the description of its type, its number and the first page without its time
    stamp; 16 hex digits."""
    page = hashlib.sha256(_STAMP.sub(b"", first_page)).hexdigest()
    return _version(service.service, service.pages, service.description, matched, page)


# --- OGC API Features ------------------------------------------------------------------------------------------------


def oapif_start(href: str) -> tuple[str, str]:
    """What the address of OGC API Features is (``collection`` for ``/collections/{id}`` or its ``/items``, ``list`` for
    ``/collections`` or a landing page) and the address the probe reads first: the collection, or the list."""
    base = split_query(href.strip())[0].rstrip("/")
    steps = base.split("/")
    lower = [step.lower() for step in steps]
    if "collections" in lower[3:]:
        at = len(lower) - 1 - lower[::-1].index("collections")
        rest = steps[at + 1:]
        if rest:
            return "collection", "/".join(steps[: at + 2])
        return "list", base
    return "list", f"{base}/collections"


def _link(links: object, rel: str) -> str | None:
    """The address of the link ``rel``, GeoJSON first; ``None`` without one."""
    if not isinstance(links, list):
        return None
    found = [link for link in links if isinstance(link, dict) and link.get("rel") == rel
             and isinstance(link.get("href"), str)]
    found.sort(key=lambda link: str(link.get("type") or "") not in ("application/geo+json", "application/json"))
    return next((str(link["href"]).strip() for link in found), None)


def _collection_bounds(collection: Mapping[str, Any]) -> Bounds | None:
    """The first box of ``extent.spatial`` where its CRS is CRS84 (the default of OGC 17-069r4 §7.14.4)."""
    spatial = (collection.get("extent") or {}).get("spatial") if isinstance(collection.get("extent"), dict) else None
    if not isinstance(spatial, dict) or not _CRS84.search(str(spatial.get("crs") or "CRS84")):
        return None
    boxes = spatial.get("bbox")
    box = boxes[0] if isinstance(boxes, list) and boxes and isinstance(boxes[0], list) else None
    if box is None or len(box) not in (4, 6) or not all(isinstance(v, (int, float)) for v in box):
        return None
    west, south, east, north = (box[0], box[1], box[3], box[4]) if len(box) == 6 else box
    return _bounds(*(_float(str(value)) for value in (west, south, east, north)))


def read_oapif(body: bytes, href: str, form: str, title: str | None = None) -> FeatureService | Refusal:
    """The plan of OGC API Features from a collection (``form`` ``collection``) or the list of collections (``list``),
    the type chosen as for a WFS (F3); a collection whose ``itemType`` is not ``feature`` counts as no type."""
    try:
        document = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return Refusal("capabilities_invalid")
    if not isinstance(document, dict):
        return Refusal("capabilities_invalid")
    if form == "collection":
        collections: list[Any] = [document]
    else:
        listed = document.get("collections")
        if not isinstance(listed, list):
            return Refusal("capabilities_invalid")
        collections = [c for c in listed if isinstance(c, dict) and str(c.get("itemType") or "feature") == "feature"]
    names = [(str(c.get("id") or ""), c.get("title") if isinstance(c.get("title"), str) else None) for c in collections]
    if not collections or not all(name and name.isprintable() for name, _ in names):
        return Refusal("type_missing" if form == "list" else "capabilities_invalid")
    index = _chosen(names, None, title)
    if isinstance(index, Refusal):
        return index
    collection = collections[index]
    items = _link(collection.get("links"), "items")
    if items is None:
        base = oapif_start(href)[1] if form == "collection" else f"{oapif_start(href)[1]}/{names[index][0]}"
        items = f"{base}/items"
    if (why := _endpoint(items, href)) is not None:
        return Refusal(why)
    items_base, keep = split_query(items)
    # `f` stays where it asks for JSON (some servers answer HTML without it, whatever `Accept` says), else it goes.
    keep = [(key, value) for key, value in keep if key.lower() not in ("limit", "offset")
            and (key.lower() != "f" or unquote_value(value).strip().lower() in ("json", "geojson"))]
    pages = with_query(items_base, keep, {"limit": str(PAGE_DEFAULT)})
    first = with_query(items_base, keep, {"limit": str(VERSION_PAGE)})
    if any(_unsafe(url) is not None for url in (pages, first)):
        return Refusal("address")
    described = {key: value for key, value in collection.items() if key != "links"}
    return FeatureService("oapif", pages, first, None, PAGE_DEFAULT, True, "json", _collection_bounds(collection),
                          json.dumps(described, sort_keys=True, default=str))


_ROOT = re.compile(rb"<(?![?!])(?:[A-Za-z_][\w.\-]*:)?([A-Za-z_][\w.\-]*)")


def first_page_kind(body: bytes) -> str | None:
    """``None`` for the start of a collection of features (GeoJSON ``FeatureCollection`` or a GML root of that name),
    else the detail of ``format_error`` as the import names it: ``head:exception`` for an exception of the service,
    ``head:html``, ``head:xml`` or ``head:other``. ``body`` may be only the start of the page."""
    head = body[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    if head[:1] == b"{":
        return None if b'"FeatureCollection"' in body else "head:other"
    if head[:1] != b"<":
        return "head:other"
    if head[:15].lower().startswith((b"<!doctype html", b"<html")):
        return "head:html"
    root = _ROOT.search(head)
    name = root.group(1).decode("ascii", "replace") if root else ""
    if name == "FeatureCollection":
        return None
    return "head:exception" if "Exception" in name else "head:xml"


def read_oapif_matched(body: bytes) -> int | None:
    """``numberMatched`` of a page of ``items``, optional in OGC 17-069r4 (§7.15.8); ``None`` without it. Of the whole
    page where it parses; the start of a large page (the probe reads at most its bytes) only up to its features, so that
    a property of a feature of that name is never taken."""
    try:
        document = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        document = None
    if isinstance(document, dict):
        value = document.get("numberMatched")
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
    start = body.split(b'"features"', 1)[0]
    found = re.search(rb'"numberMatched"\s*:\s*(\d{1,12})\b', start)
    return int(found.group(1)) if found else None
