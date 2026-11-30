"""The probe of a display profile: from one resource of a listed entry to a display block or a note (adr/0039 §8.2,
§8.5; A2 plan §2, §6.2).

:data:`PROBES` holds per display profile how its resource is probed through ``gateway`` (capabilities, header, size):
``map-wms`` and ``map-wmts`` read the capabilities of the service (A3, ``discovery.map_capabilities``); A4 adds the
vector profiles, A6 ``raster-file``, A9 ``map-ogcapi``. A profile without a probe only recognises and counts (abort
rule 16, A2 plan F5).

A probe returns a :class:`Draft` (the block, in ``display_review`` until the check and the approval) or a :class:`Note`
with the code of an abort rule (``no_3857``, ``layer_ambiguous``, ``format``, ``too_large`` …). It never writes.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from earthx.catalog.display_profiles import DisplayProfile
from earthx.catalog.display_tiles import BlockAddress
from earthx.discovery.display_fetch import Fetch
from earthx.discovery.map_capabilities import Found, capabilities_url, read_wms, read_wmts

__all__ = ["PROBES", "Draft", "Note", "Probe"]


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
        return Draft(found.address, found.attribution, found.alias, found.whole)

    return probe


#: Per display profile, its probe.
PROBES: dict[str, Probe] = {
    "map-wms": _map_probe("WMS", read_wms),
    "map-wmts": _map_probe("WMTS", read_wmts),
}
