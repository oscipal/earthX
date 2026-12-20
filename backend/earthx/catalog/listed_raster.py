"""What the tiler needs to draw the raster block of a listed entry (A14b; ``docs/plans/anzeige/a14-raster-dateien.md``
§7.1, §7.3): the values of its display, as the step wrote them for the version of the block (migration 050).

The file is read where it lies (``direct``) or from the copy (``convert``); the look is the standard look of the file
(adr/0041): its colour table, three or four bands ``uint8`` as they are, a few whole values as classes, else grey from
the 2nd to the 98th percentile in physical values (``scale`` and ``offset`` applied).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["RasterLook", "raster_look"]

_LOOK = """
    SELECT mode, format, bands, data_type, nodata, value_scale, value_offset, unit, look, rescale_min, rescale_max,
           colormap, classes
    FROM public.earthx_display_raster WHERE dataset_id = %s AND version = %s
"""


@dataclass(frozen=True, slots=True)
class RasterLook:
    """The display values of one raster block."""

    mode: str
    format: str
    bands: int
    data_type: str
    nodata: float | None
    scale: float | None
    offset: float | None
    unit: str | None
    look: str
    rescale: tuple[float, float] | None
    #: The colour table of the file, index to RGBA, for ``look == "colormap"``.
    colormap: dict[int, tuple[int, int, int, int]] | None
    #: The whole values of the band, ascending, for ``look == "classes"``.
    classes: tuple[int, ...] | None


def _colormap(value: Any) -> dict[int, tuple[int, int, int, int]] | None:
    if not isinstance(value, dict):
        return None
    found = {}
    for key, colour in value.items():
        if not (isinstance(colour, list) and len(colour) in (3, 4) and all(isinstance(c, int) and 0 <= c <= 255 for c in colour)):
            continue
        try:
            index = int(key)
        except ValueError:
            continue
        found[index] = (colour[0], colour[1], colour[2], colour[3] if len(colour) == 4 else 255)
    return found or None


async def raster_look(conn: Any, dataset_id: str, version: str) -> RasterLook | None:
    """The values of the block of ``dataset_id`` in ``version``, on an async connection; ``None`` where there are none."""
    async with conn.cursor() as cur:
        await cur.execute(_LOOK, (dataset_id, version))
        row = await cur.fetchone()
    if row is None:
        return None
    rescale = None if row[9] is None or row[10] is None else (float(row[9]), float(row[10]))
    return RasterLook(
        mode=row[0], format=row[1], bands=int(row[2]), data_type=row[3], nodata=row[4], scale=row[5], offset=row[6],
        unit=row[7], look=row[8], rescale=rescale, colormap=_colormap(row[11]),
        classes=None if row[12] is None else tuple(int(v) for v in row[12]),
    )
