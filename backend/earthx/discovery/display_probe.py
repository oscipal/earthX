"""The probe of a display profile: from one resource of a listed entry to a display block or a note (adr/0039 §8.2,
§8.5; A2 plan §2, §6.2).

:data:`PROBES` holds per display profile how its resource is probed through ``gateway`` (capabilities, header, size):
``map-wms`` and ``map-wmts`` read the capabilities of the service (A3, ``discovery.map_capabilities``); ``vector-file``
asks the file for its size and version with a ``HEAD`` (A4, :func:`probe_vector_file`); ``raster-file`` asks the same and
reads the first 16 KB (A14, :func:`probe_raster_file`; the recheck is :func:`head_raster_file`); ``vector-service`` reads
the capabilities of a WFS or the collection of OGC API Features, the number of features and the first page (A4b,
:func:`probe_vector_service`); ``table-file`` asks a table of a statistics office with a ``HEAD`` (A21c,
:func:`probe_table_file`); A9 adds ``map-ogcapi``. A profile without a probe only recognises and counts (abort rule
16, A2 plan F5).

A probe returns a :class:`Draft` (the block, in ``display_review`` until the check and the approval) or a :class:`Note`
with the code of an abort rule (``no_3857``, ``layer_ambiguous``, ``format``, ``too_large`` …). It never writes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_profiles import DisplayProfile, format_token
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.listed_raster import raster_file_version
from earthx.discovery.display_fetch import Fetch
from earthx.discovery.feature_capabilities import (
    JSON_ACCEPT,
    MAX_FEATURES,
    FeatureService,
    estimated_pages,
    first_page_kind,
    oapif_start,
    read_hits,
    read_oapif,
    read_oapif_matched,
    read_wfs,
    service_kind,
    service_version,
    type_keys,
    wfs_capabilities_url,
)
from earthx.discovery.map_capabilities import Found, InfoOffer, capabilities_url, read_wms, read_wmts
from earthx.discovery.probe import HEAD_BYTES, sniff

__all__ = [
    "MAX_SOURCE_BYTES",
    "PROBES",
    "Draft",
    "Note",
    "Probe",
    "RasterDraft",
    "head_raster_file",
    "judge_table_head",
    "probe_raster_file",
    "probe_table_file",
    "probe_vector_file",
    "probe_vector_service",
    "table_version",
    "vector_version",
]


@dataclass(frozen=True, slots=True)
class RasterDraft:
    """What the probe of a raster file found (A14 §5.2): ``direct`` (read where it lies) or ``convert`` (copied as a COG
    by the worker), the format by its first bytes (``cog``, ``geotiff``, ``tiff``, ``jpeg2000``, ``asciigrid``, ``img``)
    and the size the source named, ``None`` where it named none."""

    mode: str
    format: str
    size: int | None


@dataclass(frozen=True, slots=True)
class Draft:
    """A block a probe made: its address, the attribution of the source (capabilities or licence) and the extent the
    source names for it (``address.bounds``); ``crs_alias`` where a map service names EPSG:3857 by an alias (A3 F2),
    counted apart."""

    address: BlockAddress
    attribution: str | None = None
    crs_alias: bool = False
    #: The service as a whole, its topmost named layers together (F13), or all types of a WFS (A24b); counted apart.
    whole: bool = False
    #: The service has a time axis; only counted (A12a, T-b).
    time_axis: bool = False
    #: What the capabilities say of ``GetFeatureInfo`` for the block (A13); the block already carries its fields.
    info: InfoOffer = InfoOffer()
    #: The way and format of a raster block (A14); ``None`` for every other kind.
    raster: RasterDraft | None = None
    #: The pages the import of a feature service reckons with, for the budget per host (A4b F4); ``None`` for a file.
    pages: int | None = None
    #: The rule that chose the type of a feature service (A24 §6.1, ``TYPE_RULES``); ``None`` for every other kind.
    type_by: str | None = None
    #: A block of all types of a WFS (A24b): each type's name with its label for ``earthx_type``, handed to the import.
    types: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Note:
    """Why the resource shows nothing (an abort rule of adr/0039 §8.5), as a code; ``detail`` what the run counts of it
    (the CRS a service names without EPSG:3857, how an ambiguous WMS is made; A3 plan §13), never an address."""

    reason: str
    detail: tuple[str, ...] = ()


#: Probes one resource (a distribution: ``format``, ``media_type``, ``href``) with the profile that recognised it; the
#: probe of a raster file also takes the rules of the run as the keyword ``rules`` (``None``: those of the checkout).
Probe = Callable[..., Awaitable[Draft | Note]]


def _map_probe(service: str, read: Callable[[bytes, str, str | None], Found | str]) -> Probe:
    """One request for the capabilities of the service (abort rule 3: ``200``, at most ``probe.max_bytes``), read into
    a block or a note."""

    async def probe(resource: Mapping[str, Any], profile: DisplayProfile, fetch: Fetch) -> Draft | Note:
        href = str(resource.get("href") or "").strip()
        answer = await fetch(capabilities_url(href, service))
        if answer.status != 200:
            return Note("capabilities_http")
        if len(answer.body) > profile.max_bytes:
            return Note("too_large")
        title = resource.get("title")
        found = read(answer.body, href, title if isinstance(title, str) else None)
        if isinstance(found, str):
            return Note(str(found), getattr(found, "detail", ()))
        return Draft(found.address, found.attribution, found.alias, found.whole, found.time_axis, found.info)

    return probe


#: A file above this stays listed (adr/0039 §5.4, abort rule 8): 1 GB, the limit of the import as well.
MAX_SOURCE_BYTES = 1024**3
#: Answers that say the server takes no ``HEAD``; the file is then versioned by its address alone.
_NO_HEAD = frozenset({405, 501})
#: What a page of a portal says it is, where a file was promised; the import would only find HTML.
_PAGE_TYPES = ("text/html", "application/xhtml+xml")


def vector_version(href: str, headers: Mapping[str, str]) -> str:
    """The version of a vector file (adr/0039 §5.2): a short hash of its address, ``ETag``, ``Last-Modified`` and size,
    16 hex digits; a file without any of them is versioned by its address alone."""
    parts = [href, *(str(headers.get(name, "")).strip() for name in ("etag", "last-modified", "content-length"))]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]


async def probe_vector_file(resource: Mapping[str, Any], profile: DisplayProfile, fetch: Fetch) -> Draft | Note:
    """One ``HEAD`` of the file (A4): a block of kind ``vector`` with the version of :func:`vector_version`, waiting for
    its import; a note for a page instead of a file (``landing_page``), a size over :data:`MAX_SOURCE_BYTES`
    (``too_large``) or an answer that is no ``200`` (``http_<status>``). The file itself is read only by the import."""
    href = str(resource.get("href") or "").strip()
    answer = await fetch(href, head=True)
    headers = {name.lower(): value for name, value in answer.headers.items()}
    if answer.status in _NO_HEAD:
        headers = {}
    elif answer.status != 200:
        return Note(f"http_{answer.status}")
    content_type = (answer.content_type or headers.get("content-type") or "").split(";")[0].strip().lower()
    if content_type in _PAGE_TYPES:
        return Note("landing_page")
    size = headers.get("content-length", "")
    if size.isascii() and size.isdigit() and int(size) > MAX_SOURCE_BYTES:
        return Note("too_large")
    return Draft(BlockAddress(DisplayKind.VECTOR, href, vector_version(href, headers), legend="style"))


#: What a ``HEAD`` may say of a table that is surely none, with the detail counted (A21 plan §8.2).
_NOT_TABLE_TYPES = {"text/html": "html", "application/xhtml+xml": "html", "application/pdf": "pdf"}


#: The headers that tell one version of a table from another (F32): with one of them a recheck imports only on a change.
_TABLE_MARKS = ("etag", "last-modified", "content-length")


def table_version(href: str, headers: Mapping[str, str], month: str) -> str:
    """The version of a table (A21c, F32, F35): that of :func:`vector_version` where the ``HEAD`` names an ``ETag``, a
    ``Last-Modified`` or a size; else a short hash of the address and ``month`` (``YYYY-MM``), so that a table without
    such marks, or from a server without ``HEAD``, is imported anew about every 30 days and no more often."""
    if any(str(headers.get(name, "")).strip() for name in _TABLE_MARKS):
        return vector_version(href, headers)
    return hashlib.sha256(f"{href}\nmonth:{month}".encode()).hexdigest()[:16]


def judge_table_head(href: str, status: int, headers: Mapping[str, str], content_type: str | None,
                     max_bytes: int, month: str | None = None) -> Draft | Note:
    """The verdict on the ``HEAD`` of a table (A21c, F32): a block of kind ``table`` with the version of
    :func:`table_version`, waiting for its import, or a note: ``http_<status>``, a page or a document instead of a table
    (``not_a_table`` with ``html`` or ``pdf``), a size over ``max_bytes`` (``too_large``). A server that takes no
    ``HEAD`` (``405``, ``501``) versions the table by its address and ``month`` (the current one in UTC by default), as
    one that names no ``ETag``, ``Last-Modified`` or size (F35; no ``GET`` with a range)."""
    lowered = {name.lower(): value for name, value in headers.items()}
    if status in _NO_HEAD:
        lowered = {}
    elif status != 200:
        return Note(f"http_{status}")
    media = _media_type(content_type or lowered.get("content-type"))
    if media in _NOT_TABLE_TYPES:
        return Note("not_a_table", (_NOT_TABLE_TYPES[media],))
    size = _total(lowered, 200) if lowered else None
    if size is not None and size > max_bytes:
        return Note("too_large")
    month = month or datetime.now(UTC).strftime("%Y-%m")
    return Draft(BlockAddress(DisplayKind.TABLE, href, table_version(href, lowered, month), legend="style"))


async def probe_table_file(resource: Mapping[str, Any], profile: DisplayProfile, fetch: Fetch) -> Draft | Note:
    """One ``HEAD`` of a table (A21c, F32 = 1): :func:`judge_table_head` with ``probe.max_bytes`` of the profile (50 MB,
    plan §5.5). The table itself is read only by its import, once."""
    href = str(resource.get("href") or "").strip()
    answer = await fetch(href, head=True)
    return judge_table_head(href, answer.status, answer.headers, answer.content_type, profile.max_bytes)


#: What a ``HEAD`` may say of a raster file that is surely none (A14 §5.2, Otto 03.12.2026), with the detail counted.
_NOT_RASTER_TYPES = {"application/pdf": "pdf", "application/xml": "xml", "text/xml": "xml", "text/csv": "csv",
                     "application/json": "json"}
#: The first bytes of a raster file the worker converts, by format (A14 §3.1).
_CONVERTED = ((b"\x00\x00\x00\x0cjP  \r\n\x87\n", "jpeg2000"), (b"\xffO\xffQ", "jpeg2000"),
              (b"EHFA_HEADER_TAG", "img"))
#: The first bytes of what is no raster of this profile, by the detail counted.
_OTHER_SIGNATURES = ((b"%PDF", "pdf"), (b"-----BEGIN PGP", "signature"), (b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpeg"),
                     (b"\x1f\x8b", "gzip"), (b"{", "json"))


def _media_type(value: str | None) -> str:
    return (value or "").split(";", 1)[0].strip().lower()


def _not_raster(content_type: str) -> Note | None:
    """A note for a type that is a page or surely no raster; ``None`` for a raster, a ZIP, a neutral or another type,
    whose first bytes decide. The extension and the format of the source never count here."""
    if content_type in _PAGE_TYPES:
        return Note("landing_page")
    if content_type in _NOT_RASTER_TYPES:
        return Note("not_raster", (_NOT_RASTER_TYPES[content_type],))
    if content_type.endswith(("+xml", "+json")):
        return Note("not_raster", (content_type.rsplit("+", 1)[1],))
    return None


def _total(headers: Mapping[str, str], status: int) -> int | None:
    """The size of the whole file: ``Content-Range`` of a ``206``, ``Content-Length`` of a ``200`` or a ``HEAD``;
    ``None`` where a server named none, ``0`` (a script that knows no size) or the size of an encoded body."""
    if headers.get("content-encoding", "identity").strip().lower() != "identity":
        return None
    if status == 206:
        total = headers.get("content-range", "").rpartition("/")[2].strip()
    else:
        total = headers.get("content-length", "").strip()
    return int(total) or None if total.isascii() and total.isdigit() else None


def _signature(body: bytes, partial: bool, size: int | None, *, large: bool = False) -> RasterDraft | Note:
    """The way of a file by its first bytes (A14 §3.1, §5.2 steps 3–5); ``partial``: the server answered ``Range``
    for an address GDAL may read in place; ``large``: the file is over ``max_raster_bytes`` and is read in place only
    with internal overviews (F4, Otto 05.12.2026)."""
    text = body.lstrip()
    if not body:
        return Note("not_raster", ("empty",))
    if body[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        found = sniff(body[:HEAD_BYTES])
        header = found.tiff
        if found.format == "tiff":
            return Note("no_georef")
        # Abort rule 11 only where the GeoKeys were read; values beyond the bytes (a long strip index before them in a
        # large GeoTIFF) leave the CRS to the worker, which reads the whole file.
        if found.format in ("cog", "geotiff") and header is not None and header.geo_keys_read and header.epsg is None:
            return Note("crs_unknown")
        overviews = header is not None and (header.overviews or 0) >= 1
        tiled_with_overviews = overviews and header is not None and bool(header.tiled)
        direct = partial and (found.format == "cog" or (found.format == "geotiff" and tiled_with_overviews))
        direct = direct and (overviews or not large)
        # A first directory beyond the bytes (``tiff_unread``) is converted: the worker reads the whole file anyway.
        return RasterDraft("direct" if direct else "convert", found.format, size)
    for magic, name in _CONVERTED:
        if body.startswith(magic):
            return RasterDraft("convert", name, size)
    if text[:5].lower() in (b"ncols", b"nrows"):
        return RasterDraft("convert", "asciigrid", size)
    if body[:4] == b"PK\x03\x04":
        # A ZIP comes with A14g (F11): until then counted.
        return Note("raster_zip")
    format_ = sniff(body[:HEAD_BYTES]).format
    if format_ in ("netcdf", "hdf5", "hdf4"):
        # A cube behind a raster-file resource: its probe comes with A14c.
        return Note("raster_cube", (format_,))
    if text[:1] == b"<":
        start = text[:512].lower()
        return Note("landing_page") if b"<html" in start or b"<!doctype html" in start else Note("not_raster", ("xml",))
    for magic, name in _OTHER_SIGNATURES:
        if text.startswith(magic):
            return Note("not_raster", (name,))
    return Note("not_raster", ("unknown",))


async def _head_of(href: str, fetch: Fetch, limit: int) -> tuple[dict[str, str], int | None] | Note:
    """The ``HEAD`` of a raster file, as both :func:`probe_raster_file` and :func:`head_raster_file` read it: its headers
    in lower case (none from a server without ``HEAD``) and the size it named, or the note it already decides."""
    head = await fetch(href, head=True)
    headers = {name.lower(): value for name, value in head.headers.items()}
    if head.status in _NO_HEAD:
        headers = {}
    elif head.status != 200:
        return Note(f"http_{head.status}")
    if headers and (note := _not_raster(_media_type(head.content_type or headers.get("content-type")))):
        return note
    size = _total(headers, 200)
    if size is not None and size > limit and not _readable(href):
        return Note("too_large")
    return headers, size


def _readable(href: str) -> bool:
    """Whether GDAL may read the file in place: only addresses ending in `.tif`/`.tiff`
    (`gateway.gdal.ALLOWED_EXTENSIONS`); a COG behind `.php` is copied."""
    return href.split("#", 1)[0].split("?", 1)[0].lower().endswith((".tif", ".tiff"))


def _raster_version(href: str, headers: Mapping[str, str], size: int | None) -> str:
    """The version of a raster file: as :func:`vector_version`, with the size the whole file has; computed in
    ``catalog.listed_raster``, where the check at a click of the download (A27) computes it too."""
    return raster_file_version(href, headers, size)


async def _probe_raster(
    href: str, fetch: Fetch, limit: int, last: RasterDraft | None = None, last_version: str | None = None
) -> Draft | Note:
    """The probe of a raster file; with ``last`` (the way and format of an earlier job) and the version of that job, a
    ``HEAD`` that named a size and the same version is all it asks. Another version is another file: probed whole."""
    head = await _head_of(href, fetch, limit)
    if isinstance(head, Note):
        return head
    headers, size = head
    if last is not None and headers and size is not None and size <= limit:
        version = _raster_version(href, headers, size)
        if version == last_version:
            # The same file: the way and format of its job hold, and the version is all that is wanted here. A file
            # over the limit is probed whole: it stays only if it is still read in place with overviews (F4).
            return Draft(BlockAddress(DisplayKind.RASTER, href, version, legend="style"),
                         raster=RasterDraft(last.mode, last.format, size))
    answer = await fetch(href, first=HEAD_BYTES)
    if answer.status not in (200, 206):
        return Note(f"http_{answer.status}")
    got = {name.lower(): value for name, value in answer.headers.items()}
    if not headers and (note := _not_raster(_media_type(answer.content_type or got.get("content-type")))):
        return note
    # Without a size in the ``HEAD``: the total of a ``206``, or the length of a whole ``200`` (a server without
    # ``HEAD`` and ``Range``), so that the limit, the order (F13) and the version see the same size on every road.
    size = size if size is not None else _total(got, answer.status)
    large = size is not None and size > limit
    found = _signature(answer.body[:HEAD_BYTES], answer.status == 206 and _readable(href), size, large=large)
    if large and not (isinstance(found, RasterDraft) and found.mode == "direct"):
        return Note("too_large")
    if isinstance(found, Note):
        return found
    return Draft(BlockAddress(DisplayKind.RASTER, href, _raster_version(href, headers or got, size), legend="style"),
                 raster=found)


async def probe_raster_file(
    resource: Mapping[str, Any], profile: DisplayProfile, fetch: Fetch, *, rules: DisplayRules | None = None
) -> Draft | Note:
    """A ``HEAD`` and the first 16 KB of a raster file (A14 §5.2): a block of kind ``raster`` with the version of
    :func:`vector_version` and its way (:class:`RasterDraft`), waiting for its job; or a note: ``http_<status>``, a page
    (``landing_page``) or no raster (``not_raster``) by the type of the ``HEAD`` before anything is read, a size over
    ``max_raster_bytes`` (``too_large``), and by the first bytes ``no_georef``, ``crs_unknown``, ``raster_zip`` (A14g),
    ``raster_cube`` (A14c) or ``not_raster``. Read directly only a COG or a tiled GeoTIFF with overviews from a server
    that answered ``206``, at an address ending in ``.tif`` or ``.tiff``; everything else is converted (F2). The limit
    holds for copies: a file over it is read directly if it may be and has internal overviews, else it is
    ``too_large`` (F4)."""
    limit = (rules or DisplayRules(paid_offer=False)).max_raster_bytes
    return await _probe_raster(str(resource.get("href") or "").strip(), fetch, limit)


async def head_raster_file(
    resource: Mapping[str, Any], fetch: Fetch, *, rules: DisplayRules | None = None, last: RasterDraft | None = None,
    last_version: str | None = None,
) -> Draft | Note:
    """The recheck of a raster file (A14 §5.4): one ``HEAD``, and the version :func:`probe_raster_file` would compute
    from it, with the way and format of ``last`` (the last job of the block) and the size the ``HEAD`` named, where that
    version is ``last_version``; or the note the ``HEAD`` decides (``http_<status>``, ``landing_page``, ``not_raster``,
    ``too_large``). A file of another version may have another way and format (a COG that became strips): the whole
    probe runs, as without ``last``, from a server that takes no ``HEAD`` and from one whose ``HEAD`` names no size, where
    a ``HEAD`` alone cannot give the same version, and for a file over the limit, which must show its overviews (F4)."""
    limit = (rules or DisplayRules(paid_offer=False)).max_raster_bytes
    return await _probe_raster(str(resource.get("href") or "").strip(), fetch, limit, last, last_version)


#: Any media type of an answer of a WFS; GeoJSON or GML comes by ``OUTPUTFORMAT``.
_ANY = "*/*"


async def probe_vector_service(resource: Mapping[str, Any], profile: DisplayProfile, fetch: Fetch) -> Draft | Note:
    """The probe of a feature service (A4b §4.2): the capabilities of a WFS or the collection (or list) of OGC API
    Features, at most ``probe.max_bytes``; for a WFS its number (``RESULTTYPE=hits``); then the first page of
    :data:`~earthx.discovery.feature_capabilities.VERSION_PAGE` features for the version (F6), of OGC API Features with
    ``numberMatched``. A block of kind ``vector`` whose ``endpoint`` is the address the import pages through, waiting for
    its import; or a note: ``capabilities_http``, ``too_large``, the codes of the reader, ``too_many`` above
    :data:`~earthx.discovery.feature_capabilities.MAX_FEATURES` (F5), ``paging_missing`` for a service without pages
    whose features may not fit one, ``http_<status>`` for a first page that is no ``200``, ``format_error`` for one
    that is no collection of features. 2 or 3 requests. The type is chosen with the keys the queue hands on with the
    resource (:func:`~earthx.discovery.feature_capabilities.type_keys`). A block of all types of a WFS (A24b §10.3) asks
    for no number and is never ``paging_missing`` here: its import asks each type; its first page is that of its first
    type."""
    href = str(resource.get("href") or "").strip()
    keys = type_keys(resource)
    oapif = service_kind(href, format_token(resource.get("format"))) == "oapif"
    form, start = oapif_start(href) if oapif else ("", wfs_capabilities_url(href))
    answer = await fetch(start, accept=JSON_ACCEPT if oapif else _ANY)
    if answer.status != 200:
        return Note("capabilities_http")
    if len(answer.body) > profile.max_bytes:
        return Note("too_large")
    found = read_oapif(answer.body, href, form, keys) if oapif else read_wfs(answer.body, href, keys)
    if not isinstance(found, FeatureService):
        return Note(str(found), found.detail)
    matched: int | None = None
    if found.hits is not None:
        hits = await fetch(found.hits, accept=_ANY)
        matched = read_hits(hits.body) if hits.status == 200 else None
        if (note := _beyond(found, matched)) is not None:
            return note
    first = await fetch(found.first, first=profile.max_bytes, accept=JSON_ACCEPT if oapif else _ANY)
    if first.status != 200:
        return Note(f"http_{first.status}")
    if (kind := first_page_kind(first.body)) is not None:
        # An exception with 200, or HTML for JSON: every import would end as this (A4b review).
        return Note("format_error", (kind,))
    if oapif:
        matched = read_oapif_matched(first.body)
        if (note := _beyond(found, matched)) is not None:
            return note
    address = BlockAddress(DisplayKind.VECTOR, found.pages, service_version(found, matched, first.body), legend="style",
                           bounds=found.bounds)
    return Draft(address, whole=bool(found.types), pages=estimated_pages(found, matched), type_by=found.type_by,
                 types=found.types)


def _beyond(found: FeatureService, matched: int | None) -> Note | None:
    """``too_many`` above the limit of a service (F5); ``paging_missing`` for a service without pages that is not known
    to fit one (§4.2 step 4)."""
    if matched is not None and matched > MAX_FEATURES:
        return Note("too_many")
    if not found.paged and (matched is None or matched > found.page_size):
        return Note("paging_missing")
    return None


#: Per display profile, its probe.
PROBES: dict[str, Probe] = {
    "map-wms": _map_probe("WMS", read_wms),
    "map-wmts": _map_probe("WMTS", read_wmts),
    "vector-file": probe_vector_file,
    "vector-service": probe_vector_service,
    "raster-file": probe_raster_file,
    "table-file": probe_table_file,
}
