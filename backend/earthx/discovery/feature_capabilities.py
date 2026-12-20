"""A feature service (WFS 2.0/1.1, OGC API Features) as the plan of a vector import, or the note why it shows nothing
(adr/0039 §5.4, §8.5; A4b, docs/plans/anzeige/a4b-a12c-vektoren.md §4.2, §4.6, §4.7).

Pure: the probe (``discovery.display_probe``) fetches, this module reads. A service gets a block only with one feature
type the rules make unambiguous (F3, A24 §6.1: the type the address names, else the only one, else the one the keys of
the entry name, :func:`_chosen`), its ``GetFeature`` on the host of the resource over ``https`` without user, password
or key, and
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
from collections.abc import Iterable, Mapping, Sequence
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
    "TYPE_RULES",
    "FeatureService",
    "TypeKeys",
    "entry_resource",
    "estimated_pages",
    "first_page_kind",
    "loose",
    "oapif_start",
    "read_hits",
    "read_oapif",
    "read_oapif_matched",
    "read_wfs",
    "service_kind",
    "service_version",
    "type_keys",
    "uuids",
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
    #: The rule of :data:`TYPE_RULES` that chose the type.
    type_by: str = "address"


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


#: The rules that choose a type, in the order :func:`_chosen` tries them (A24 §6.1); what the report counts per rule.
TYPE_RULES = ("address", "only", "uuid", "identifier", "resource_title", "entry_title", "keyword")
#: Where the queue hands the title, keywords, identifier and links (landing page, source page) of the entry to the probe,
#: with its resource; never logged.
ENTRY_TITLE = "earthx:entry_title"
ENTRY_KEYWORDS = "earthx:entry_keywords"
ENTRY_IDENTIFIER = "earthx:entry_identifier"
ENTRY_LINKS = "earthx:entry_links"
#: A longer key is taken for none; an entry offers at most this many keywords. A link may be longer, and there are two.
MAX_KEY_CHARS = 500
MAX_KEYWORDS = 100
MAX_LINK_CHARS = 2000
MAX_LINKS = 2
#: An identifier without a UUID names a type only with at least this many letters and digits (A24 §3.3).
MIN_IDENTIFIER = 8
#: A UUID with all its hyphens or none, not a piece of a longer run of hex digits (a hash).
_UUID = re.compile(r"(?<![0-9a-f])(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{32})"
                   r"(?![0-9a-f])", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class TypeKeys:
    """What names the type of a service whose address names none (A24 F1, F2, F8): the title of the resource, the title,
    keywords and identifier (DCAT ``identifier`` of the find) of the entry, and its links (landing page and source page)
    whose UUIDs count as its identifier too. Never logged, never in a note."""

    resource_title: str | None = None
    entry_title: str | None = None
    keywords: tuple[str, ...] = ()
    identifier: str | None = None
    links: tuple[str, ...] = ()


NO_KEYS = TypeKeys()


@dataclass(frozen=True, slots=True)
class _Type:
    name: str
    title: str | None
    metadata: tuple[str, ...] = ()


def _short(value: object, most: int = MAX_KEY_CHARS) -> str | None:
    text = " ".join(value.split()) if isinstance(value, str) else ""
    return text if 0 < len(text) <= most and text.isprintable() else None


def type_keys(resource: Mapping[str, Any]) -> TypeKeys:
    """The keys of a resource as the queue hands it on (:func:`entry_resource`), white space folded; a value that is no
    text, empty, longer than :data:`MAX_KEY_CHARS` or not printable counts as none."""
    words = resource.get(ENTRY_KEYWORDS)
    keywords = tuple(word for item in words[:MAX_KEYWORDS] if (word := _short(item))) if isinstance(words, (list, tuple)) else ()
    found = resource.get(ENTRY_LINKS)
    links = tuple(link for item in found[:MAX_LINKS] if (link := _short(item, MAX_LINK_CHARS))) if isinstance(
        found, (list, tuple)) else ()
    return TypeKeys(_short(resource.get("title")), _short(resource.get(ENTRY_TITLE)), keywords,
                    _short(resource.get(ENTRY_IDENTIFIER)), links)


def _list(value: object) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


def entry_resource(
    resource: Mapping[str, Any], title: object, keywords: object, identifier: object, links: object = ()
) -> dict[str, Any]:
    """``resource`` with the title, keywords, identifier and links (landing page, source page) of its entry, for the
    probe (A24 §6.1, F8)."""
    return {**resource, ENTRY_TITLE: title, ENTRY_KEYWORDS: _list(keywords), ENTRY_IDENTIFIER: identifier,
            ENTRY_LINKS: [link for link in _list(links) if isinstance(link, str)]}


def loose(text: str | None) -> str:
    """Only the letters and digits of ``text``, case folded."""
    return re.sub(r"[\W_]+", "", (text or "").casefold())


def uuids(texts: Iterable[str | None]) -> set[str]:
    """The UUIDs in ``texts``, with or without hyphens, as 32 lower hex digits."""
    return {found.group(0).replace("-", "").lower() for text in texts if text for found in _UUID.finditer(text)}


def _by_uuid(keys: TypeKeys, types: Sequence[_Type]) -> list[int]:
    """The types whose ``MetadataURL`` holds a UUID of the identifier, the landing page or the source page of the entry
    (F8 = 2, the way of the count ``a24-typen``, but only in ``MetadataURL``)."""
    wanted = uuids([keys.identifier, *keys.links])
    return [i for i, item in enumerate(types) if wanted & uuids(item.metadata)] if wanted else []


def _by_identifier(identifier: str | None, types: Sequence[_Type]) -> list[int]:
    """The types whose ``MetadataURL`` holds an identifier without a UUID as a whole, separators aside."""
    if uuids([identifier]) or len(loose(identifier)) < MIN_IDENTIFIER:
        return []
    # Its letters and digits in order, any separators between them, and no letter or digit before or after: a shorter
    # identifier never names a type by the start of a longer one.
    parts = re.findall(r"[^\W_]+", identifier or "")
    whole = re.compile(r"(?<![^\W_])" + r"[\W_]*".join(map(re.escape, parts)) + r"(?![^\W_])", re.IGNORECASE)
    return [i for i, item in enumerate(types) if any(whole.search(link) for link in item.metadata)]


def _by_name(texts: Iterable[str | None], types: Sequence[_Type]) -> list[int]:
    """The types whose title or local name equals one of ``texts`` (case and white space folded, never a part)."""
    keys = {key for text in texts if (key := _key(text))}
    return [i for i, item in enumerate(types) if keys & {_key(item.name.split(":")[-1]), _key(item.title)}]


def _chosen(types: Sequence[_Type], wanted: str | None, keys: TypeKeys) -> tuple[int, str] | Refusal:
    """The index of the type and the rule of :data:`TYPE_RULES` that chose it: the one the address names (with or
    without its prefix), else the only one, else the one whose ``MetadataURL`` holds a UUID of the identifier, landing
    page or source page of the entry, or its identifier without a UUID, whose title or name is the title of the
    resource, the title of the entry or one of its keywords, in this order; a rule counts only where it names exactly
    one type. Else ``type_missing`` or ``type_ambiguous`` with what the entry offered
    (``keys:id+links+resource+title+keywords`` or ``keys:none``; ``links`` where a link holds a UUID), ``many`` where a
    rule named more than one type and else ``no_match``, and the number of types; never a name."""
    if wanted:
        if "," in wanted:
            return Refusal("type_ambiguous", ("address_many", _size(len(types))))
        exact = [i for i, item in enumerate(types) if item.name == wanted]
        local = [i for i, item in enumerate(types) if item.name.split(":")[-1] == wanted.split(":")[-1]]
        found = exact or local
        if len(found) > 1:
            return Refusal("type_ambiguous", ("address_many", _size(len(types))))
        return (found[0], "address") if found else Refusal("type_missing")
    if len(types) == 1:
        return 0, "only"
    tries = [("uuid", _by_uuid(keys, types)), ("identifier", _by_identifier(keys.identifier, types)),
             ("resource_title", _by_name([keys.resource_title], types)),
             ("entry_title", _by_name([keys.entry_title], types)), ("keyword", _by_name(keys.keywords, types))]
    for name, hits in tries:
        if len(hits) == 1:
            return hits[0], name
    offered = [name for name, value in (("id", keys.identifier), ("links", uuids(keys.links)),
                                        ("resource", _key(keys.resource_title)), ("title", _key(keys.entry_title)),
                                        ("keywords", keys.keywords)) if value]
    many = any(len(hits) > 1 for _, hits in tries)
    return Refusal("type_ambiguous", ("many" if many else "no_match", f"keys:{'+'.join(offered) or 'none'}",
                                      _size(len(types))))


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


def _metadata(element: Element) -> tuple[str, ...]:
    """The ``MetadataURL`` of a feature type: ``xlink:href`` (WFS 2.0) or its text (WFS 1.1)."""
    return tuple(link for item in _kids(element, "MetadataURL") if (link := _href(item) or _text(item)))


def read_wfs(body: bytes, href: str, keys: TypeKeys = NO_KEYS) -> FeatureService | Refusal:
    """The plan of a WFS 2.0 or 1.1 from its capabilities, or the note: ``capabilities_invalid``, ``wfs_version`` (1.0
    or another, abort rule 16), ``type_missing``, ``type_ambiguous`` (F3, :func:`_chosen` with ``keys``), ``crs_unknown``
    (rule 11), ``endpoint_offhost`` and the codes of rule 2. Whether a service without pages fits one page the probe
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
    chosen = _chosen([_Type(name, title, _metadata(item)) for (name, title), item in zip(names, types, strict=True)],
                     wanted, keys)
    if isinstance(chosen, Refusal):
        return chosen
    index, type_by = chosen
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
                          _wgs84(_kid(feature, "WGS84BoundingBox")), description, type_by)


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


def _described_by(links: object) -> tuple[str, ...]:
    """The links of a collection to its metadata (``describedby``, ``metadata``), its ``MetadataURL``."""
    return tuple(str(link["href"]) for link in links if isinstance(link, dict) and isinstance(link.get("href"), str)
                 and link.get("rel") in ("describedby", "metadata")) if isinstance(links, list) else ()


def read_oapif(body: bytes, href: str, form: str, keys: TypeKeys = NO_KEYS) -> FeatureService | Refusal:
    """The plan of OGC API Features from a collection (``form`` ``collection``) or the list of collections (``list``),
    the type chosen as for a WFS (F3, :func:`_chosen`); a collection whose ``itemType`` is not ``feature`` counts as no
    type."""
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
    chosen = _chosen([_Type(name, title, _described_by(c.get("links"))) for (name, title), c in
                      zip(names, collections, strict=True)], None, keys)
    if isinstance(chosen, Refusal):
        return chosen
    index, type_by = chosen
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
                          json.dumps(described, sort_keys=True, default=str), type_by)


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
