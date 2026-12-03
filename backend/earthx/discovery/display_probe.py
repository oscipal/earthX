"""The probe of a display profile: from one resource of a listed entry to a display block or a note (adr/0039 §8.2,
§8.5; A2 plan §2, §6.2).

:data:`PROBES` holds per display profile how its resource is probed through ``gateway`` (capabilities, header, size):
``map-wms`` and ``map-wmts`` read the capabilities of the service (A3, ``discovery.map_capabilities``); ``vector-file``
asks the file for its size and version with a ``HEAD`` (A4, :func:`probe_vector_file`); A4b adds ``vector-service``, A6
``raster-file``, A9 ``map-ogcapi``. A profile without a probe only recognises and counts (abort
rule 16, A2 plan F5).

A probe returns a :class:`Draft` (the block, in ``display_review`` until the check and the approval) or a :class:`Note`
with the code of an abort rule (``no_3857``, ``layer_ambiguous``, ``format``, ``too_large`` …). It never writes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_profiles import DisplayProfile
from earthx.catalog.display_tiles import BlockAddress
from earthx.discovery.display_fetch import Fetch
from earthx.discovery.map_capabilities import Found, InfoOffer, capabilities_url, read_wms, read_wmts

__all__ = ["MAX_SOURCE_BYTES", "PROBES", "Draft", "Note", "Probe", "probe_vector_file", "vector_version"]


@dataclass(frozen=True, slots=True)
class Draft:
    """A block a probe made: its address, the attribution of the source (capabilities or licence) and the extent the
    source names for it (``address.bounds``); ``crs_alias`` where a map service names EPSG:3857 by an alias (A3 F2),
    counted apart."""

    address: BlockAddress
    attribution: str | None = None
    crs_alias: bool = False
    #: The service as a whole, its topmost named layers together (F13), counted apart.
    whole: bool = False
    #: The service has a time axis; only counted (A12a, T-b).
    time_axis: bool = False
    #: What the capabilities say of ``GetFeatureInfo`` for the block (A13); the block already carries its fields.
    info: InfoOffer = InfoOffer()


@dataclass(frozen=True, slots=True)
class Note:
    """Why the resource shows nothing (an abort rule of adr/0039 §8.5), as a code; ``detail`` what the run counts of it
    (the CRS a service names without EPSG:3857, how an ambiguous WMS is made; A3 plan §13), never an address."""

    reason: str
    detail: tuple[str, ...] = ()


#: Probes one resource (a distribution: ``format``, ``media_type``, ``href``) with the profile that recognised it.
Probe = Callable[[Mapping[str, Any], DisplayProfile, Fetch], Awaitable[Draft | Note]]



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


#: Per display profile, its probe.
PROBES: dict[str, Probe] = {
    "map-wms": _map_probe("WMS", read_wms),
    "map-wmts": _map_probe("WMTS", read_wmts),
    "vector-file": probe_vector_file,
}
