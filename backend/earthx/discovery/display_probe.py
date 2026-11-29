"""The probe of a display profile: from one resource of a listed entry to a display block or a note (adr/0039 §8.2,
§8.5; A2 plan §2, §6.2).

:data:`PROBES` holds per display profile how its resource is probed through ``gateway`` (capabilities, header, size).
It is empty here: A3 hooks in ``map-wms`` and ``map-wmts``, A4 the vector profiles, A6 ``raster-file``, A9
``map-ogcapi``. A profile without a probe only recognises and counts (abort rule 16, A2 plan F5).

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

__all__ = ["PROBES", "Draft", "Note", "Probe"]


@dataclass(frozen=True, slots=True)
class Draft:
    """A block a probe made: its address, the attribution of the source (capabilities or licence) and the extent the
    source names for it (``address.bounds``)."""

    address: BlockAddress
    attribution: str | None = None


@dataclass(frozen=True, slots=True)
class Note:
    """Why the resource shows nothing (an abort rule of adr/0039 §8.5), as a code."""

    reason: str


#: Probes one resource (a distribution: ``format``, ``media_type``, ``href``) with the profile that recognised it.
Probe = Callable[[Mapping[str, Any], DisplayProfile, Fetch], Awaitable[Draft | Note]]

#: Per display profile, its probe. A3 adds ``map-wms`` and ``map-wmts``.
PROBES: dict[str, Probe] = {}
