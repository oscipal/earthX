"""A feature service (WFS 2.0/1.1, OGC API Features) as the plan of a vector import, or the note why it shows nothing
(adr/0039 §5.4, §8.5; A4b, docs/plans/anzeige/a4b-a12c-vektoren.md §4.2, §4.6, §4.7).

Pure: the probe (``discovery.display_probe``) fetches, this module reads. A service gets a block only with one feature
type the rules make unambiguous (F3, A24 §6.1: the type the address names, else the only one, else the one the keys of
the entry name, :func:`_chosen`) or, failing that, with all its types (A24b §10.1: at most :data:`MAX_WHOLE_TYPES`, one
entry at the service or one ``MetadataURL`` shared by all; WFS only, F11), its ``GetFeature`` on the host of the
resource over ``https`` without user, password or key, and a way through its features: pages (WFS 2.0 with ``ImplementsResultPaging``, OGC API Features by its ``next`` links) or,
without them, a number of features that fits one page. GeoJSON where the service offers it, else GML (the default of
every WFS). Above :data:`MAX_FEATURES` the service stays listed (``too_many``, F5).

What it hands on is the address the import pages through (:attr:`FeatureService.pages`): ``GetFeature`` with the type,
the format and, for pages, ``COUNT``; the worker adds ``STARTINDEX`` (:mod:`earthx.processing.vector_import`). A block
of several types names them all in ``TYPENAMES``, separated by commas: that address only identifies the block (F10), the
import asks for each type alone, since a list there would be a join in WFS 2.0. The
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
    "ENTRY_COUNT",
    "MAX_FEATURES",
    "MAX_WHOLE_PAGES",
    "MAX_WHOLE_TYPES",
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
    "service_key",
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
#: A block of all types of a service has at most this many (A24b §10.1, F4) and is reckoned with at most this many pages
#: (``ImportLimits.max_pages`` of the import, which `discovery` may not import; a test holds the two together).
MAX_WHOLE_TYPES = 25
MAX_WHOLE_PAGES = 500
#: The label of a type in the column ``earthx_type`` is its title up to this many characters, else its local name.
MAX_LABEL_CHARS = 200
#: The labels of a block, as JSON, fit the column ``types`` of ``earthx_display_import`` (migration 062).
MAX_TYPES_BYTES = 32768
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
    #: A block of several types (A24b): each name in ``TYPENAMES`` of ``pages`` with its label for ``earthx_type``; empty
    #: for one type.
    types: tuple[tuple[str, str], ...] = ()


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


def service_key(href: str, oapif: bool) -> str:
    """Which service an address belongs to, to count the entries at it (A24b §10.1): the host in lower case, without
    the scheme and a user, the path without a closing ``/`` (for OGC API Features up to ``/collections``), the parameters that are
    no part of a request sorted. Two addresses of one service seldom differ beyond that; where they do, they count
    apart."""
    base, keep = _base(href)
    if oapif:
        start = oapif_start(href)[1]
        base = start[: start.lower().rfind("/collections")]
    host, _, path = base.rstrip("/").partition("://")[2].partition("/")
    query = "&".join(sorted(f"{key.lower()}={value}" for key, value in keep))
    return f"{host.rpartition('@')[2].lower()}/{path}" + (f"?{query}" if query else "")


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
TYPE_RULES = ("address", "only", "uuid", "identifier", "resource_title", "entry_title", "keyword", "whole")
#: Where the queue hands the title, keywords, identifier and links (landing page, source page) of the entry to the probe,
#: with its resource; never logged.
ENTRY_TITLE = "earthx:entry_title"
ENTRY_KEYWORDS = "earthx:entry_keywords"
ENTRY_IDENTIFIER = "earthx:entry_identifier"
ENTRY_LINKS = "earthx:entry_links"
#: The number of published entries whose first feature service has the same capabilities (A24b §10.1); never logged.
ENTRY_COUNT = "earthx:entries"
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
    #: The entries at the service (A24b §10.1); ``None`` where the queue did not count them.
    entries: int | None = None


NO_KEYS = TypeKeys()


@dataclass(frozen=True, slots=True)
class _Type:
    name: str
    title: str | None
    metadata: tuple[str, ...] = ()
    #: The default CRS of a type of a WFS, as ``AUTHORITY:CODE`` or ``CRS84``; ``None`` where unknown (and for OAPIF).
    crs: str | None = None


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
    entries = resource.get(ENTRY_COUNT)
    return TypeKeys(_short(resource.get("title")), _short(resource.get(ENTRY_TITLE)), keywords,
                    _short(resource.get(ENTRY_IDENTIFIER)), links,
                    entries if isinstance(entries, int) and not isinstance(entries, bool) and entries > 0 else None)


def _list(value: object) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


def entry_resource(
    resource: Mapping[str, Any], title: object, keywords: object, identifier: object, links: object = (),
    entries: int | None = None,
) -> dict[str, Any]:
    """``resource`` with the title, keywords, identifier and links (landing page, source page) of its entry and the
    number of entries at its service, for the probe (A24 §6.1, F8; A24b §10.1)."""
    return {**resource, ENTRY_TITLE: title, ENTRY_KEYWORDS: _list(keywords), ENTRY_IDENTIFIER: identifier,
            ENTRY_LINKS: [link for link in _list(links) if isinstance(link, str)], ENTRY_COUNT: entries}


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


def _shared_link(types: Sequence[_Type]) -> bool:
    """Whether every type has a ``MetadataURL`` and one of them is the same for all."""
    links = [{link.strip() for link in item.metadata if link.strip()} for item in types]
    return bool(links) and all(links) and bool(set.intersection(*links))


def _default_crs(feature: Element) -> str | None:
    """The default CRS of a feature type of a WFS: ``AUTHORITY:CODE``, ``CRS84``, or ``None`` for one not known."""
    text = _text(feature, "DefaultCRS") or _text(feature, "DefaultSRS") or ""
    return _crs(text) or ("CRS84" if _CRS84.search(text) else None)


def _as_block(types: Sequence[_Type], keys: TypeKeys, allowed: bool) -> str | None:
    """Why ``types`` may not be one block (A24b §10.1): ``whole:types_gt_25`` above :data:`MAX_WHOLE_TYPES`,
    ``whole:shared`` where the service has not exactly one entry and the types share no ``MetadataURL``, ``whole:oapif``
    for OGC API Features (F11), ``whole:crs`` for types of different default CRS, ``whole:labels`` for labels beyond
    :data:`MAX_TYPES_BYTES`; ``None`` where they may."""
    if len(types) > MAX_WHOLE_TYPES:
        return "whole:types_gt_25"
    if keys.entries != 1 and not _shared_link(types):
        return "whole:shared"
    if not allowed:
        return "whole:oapif"
    # Each type answers in its own default CRS and the pages of all go into one layer: one CRS, or no block.
    if len({item.crs for item in types}) > 1:
        return "whole:crs"
    return "whole:labels" if len(json.dumps(dict(_labels(types)), ensure_ascii=False).encode()) > MAX_TYPES_BYTES \
        else None


def _labels(types: Sequence[_Type]) -> tuple[tuple[str, str], ...]:
    """Name and label of each type of a block: its title up to :data:`MAX_LABEL_CHARS`, else its local name."""
    return tuple((item.name, _short(item.title, MAX_LABEL_CHARS) or item.name.split(":")[-1]) for item in types)


def _named_types(types: Sequence[_Type], wanted: str, keys: TypeKeys, allowed: bool) -> tuple[tuple[int, ...], str] | Refusal:
    """The types the address names (with or without their prefix): one is ``address``; several, each found once, are
    ``whole`` under the rule of a block (F10 = 1: the same for an address of the catalog and for the address of a block on
    its recheck). A name not found is ``type_missing``; an empty, repeated or ambiguous one ``address_many``."""
    found: list[int] = []
    for name in (part.strip() for part in wanted.split(",")):
        exact = [i for i, item in enumerate(types) if item.name == name]
        local = [i for i, item in enumerate(types) if item.name.split(":")[-1] == name.split(":")[-1]]
        hits = exact or local
        if not name or len(hits) > 1 or (hits and hits[0] in found):
            return Refusal("type_ambiguous", ("address_many", _size(len(types))))
        if not hits:
            return Refusal("type_missing")
        found.append(hits[0])
    if len(found) == 1:
        return (found[0],), "address"
    if (why := _as_block([types[i] for i in found], keys, allowed)) is not None:
        return Refusal("type_ambiguous", ("address_many", _size(len(types)), why))
    return tuple(found), "whole"


def _chosen(
    types: Sequence[_Type], wanted: str | None, keys: TypeKeys, *, whole: bool = True
) -> tuple[tuple[int, ...], str] | Refusal:
    """The indices of the types and the rule of :data:`TYPE_RULES` that chose them: the ones the address names
    (:func:`_named_types`), else the only one, else the one whose ``MetadataURL`` holds a UUID of the identifier, landing
    page or source page of the entry, or its identifier without a UUID, whose title or name is the title of the
    resource, the title of the entry or one of its keywords, in this order; a rule counts only where it names exactly
    one type. Else all of them as one block (``whole``, A24b §10.1; ``whole`` false for OGC API Features). Else
    ``type_ambiguous`` with what the entry offered (``keys:id+links+resource+title+keywords`` or ``keys:none``; ``links``
    where a link holds a UUID), ``many`` where a rule named more than one type and else ``no_match``, the number of types
    and why they are no block (``whole:…``); never a name."""
    if wanted:
        return _named_types(types, wanted, keys, whole)
    if len(types) == 1:
        return (0,), "only"
    tries = [("uuid", _by_uuid(keys, types)), ("identifier", _by_identifier(keys.identifier, types)),
             ("resource_title", _by_name([keys.resource_title], types)),
             ("entry_title", _by_name([keys.entry_title], types)), ("keyword", _by_name(keys.keywords, types))]
    for name, hits in tries:
        if len(hits) == 1:
            return (hits[0],), name
    if (why := _as_block(types, keys, whole)) is None:
        return tuple(range(len(types))), "whole"
    offered = [name for name, value in (("id", keys.identifier), ("links", uuids(keys.links)),
                                        ("resource", _key(keys.resource_title)), ("title", _key(keys.entry_title)),
                                        ("keywords", keys.keywords)) if value]
    many = any(len(hits) > 1 for _, hits in tries)
    return Refusal("type_ambiguous", ("many" if many else "no_match", f"keys:{'+'.join(offered) or 'none'}",
                                      _size(len(types)), why))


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
    typed = [_Type(name, title, _metadata(item), _default_crs(item))
             for (name, title), item in zip(names, types, strict=True)]
    chosen = _chosen(typed, wanted, keys)
    if isinstance(chosen, Refusal):
        return chosen
    indices, type_by = chosen
    features, type_names = [types[i] for i in indices], [names[i][0] for i in indices]
    if any(_default_crs(feature) is None for feature in features):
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
    own = [[_text(item) or "" for item in _kids(_kid(feature, "OutputFormats"), "Format")] for feature in features]
    # A format of a type (WFS 1.1) counts for a block only where every type of it offers it.
    json_format = _json_format(_values(_named(operation, "Parameter", "outputFormat"))
                               + [value for value in own[0] if all(value in other for other in own[1:])])
    base, keep = _base(online)
    name_key = "TYPENAMES" if two else "TYPENAME"
    request = {"SERVICE": "WFS", "VERSION": version, "REQUEST": "GetFeature", name_key: type_names[0]}
    output = {"OUTPUTFORMAT": json_format} if json_format else {}
    pages = with_query(base, keep, {**request, name_key: ",".join(type_names), **output,
                                    **({"COUNT": str(page)} if paged else {})})
    first = with_query(base, keep, {**request, **output, ("COUNT" if two else "MAXFEATURES"): str(VERSION_PAGE)})
    # A block asks for no number in the probe (A24b §10.3): one per type would not fit the requests of a probe.
    hits = with_query(base, keep, {**request, "RESULTTYPE": "hits"}) if len(features) == 1 else None
    if any(_unsafe(url) is not None for url in (pages, first, hits) if url is not None):
        return Refusal("address")
    description = "".join(tostring(feature, encoding="unicode") for feature in features)
    labels = _labels([typed[i] for i in indices]) if len(features) > 1 else ()
    return FeatureService("wfs", pages, first, hits, page, paged, "json" if json_format else "gml",
                          _union([_wgs84(_kid(feature, "WGS84BoundingBox")) for feature in features]), description,
                          type_by, labels)


def _union(boxes: Sequence[Bounds | None]) -> Bounds | None:
    """The extent of all ``boxes`` a type names; ``None`` where none names one."""
    found = [box for box in boxes if box is not None]
    if not found:
        return None
    return (min(b[0] for b in found), min(b[1] for b in found), max(b[2] for b in found), max(b[3] for b in found))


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
    if service.types:
        # A block: no number per type in the probe (A24b §10.3), each type one page or the pages of an unknown size.
        return min(len(service.types) * (UNKNOWN_PAGES if service.paged else 1), MAX_WHOLE_PAGES)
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
                      zip(names, collections, strict=True)], None, keys, whole=False)
    if isinstance(chosen, Refusal):
        return chosen
    (index,), type_by = chosen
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
