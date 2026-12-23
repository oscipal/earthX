"""What the tiler needs to draw the raster block of a listed entry (A14b; ``docs/plans/anzeige/a14-raster-dateien.md``
§7.1, §7.3): the values of its display, as the step wrote them for the version of the block (migration 050).

The file is read where it lies (``direct``) or from the copy (``convert``); the look is the standard look of the file
(adr/0041): its colour table, three or four bands ``uint8`` as they are, a few whole values as classes, else grey from
the 2nd to the 98th percentile in physical values (``scale`` and ``offset`` applied).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

__all__ = ["ListedFile", "RasterLook", "listed_file", "raster_file_size", "raster_file_version", "raster_look"]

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


def raster_file_version(href: str, headers: Mapping[str, str], size: int | None) -> str:
    """The version of a raster file from the answer of its source: a short hash of its address, ``ETag``,
    ``Last-Modified`` and the size of the whole file, 16 hex digits (A14a; the formula of the vector files, adr/0039
    §5.2). The probe of the run and the check at a click (A27) both compute it here, so that they agree."""
    lowered = {name.lower(): value for name, value in headers.items()}
    parts = [href, str(lowered.get("etag", "")).strip(), str(lowered.get("last-modified", "")).strip(),
             "" if size is None else str(size)]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]


def raster_file_size(headers: Mapping[str, str], status: int) -> int | None:
    """The size of the whole file from lower-case headers: ``Content-Range`` of a ``206``, ``Content-Length`` of a
    ``200`` or a ``HEAD``; ``None`` where a server named none, ``0`` (a script that knows no size) or the size of an
    encoded body. The probe and the check at a click (A27) both read it here."""
    if headers.get("content-encoding", "identity").strip().lower() != "identity":
        return None
    if status == 206:
        total = headers.get("content-range", "").rpartition("/")[2].strip()
    else:
        total = headers.get("content-length", "").strip()
    return int(total) or None if total.isascii() and total.isdigit() else None


_FILE = """
    SELECT e.content ->> 'title', e.publisher, e.license_ref, e.content -> 'earthx:listing' ->> 'source_url',
           c.source_bytes
    FROM public.earthx_listed_entry e
    LEFT JOIN public.earthx_display_convert c ON c.dataset_id = e.dataset_id AND c.version = %s
    WHERE e.dataset_id = %s AND e.state = 'published'
"""


@dataclass(frozen=True, slots=True)
class ListedFile:
    """What the download of a raster block names besides its pixels (A27): the title, the publisher and the licence of
    the entry, the page of the link "Source" (never the address of the file) and the size of the source file."""

    title: str
    publisher: str | None
    license_ref: str
    source_url: str | None
    source_bytes: int | None


async def listed_file(conn: Any, dataset_id: str, version: str) -> ListedFile | None:
    """The :class:`ListedFile` of ``dataset_id`` for its block in ``version``, on an async connection; ``None`` for an
    entry that is not published or has no licence."""
    async with conn.cursor() as cur:
        await cur.execute(_FILE, (version, dataset_id))
        row = await cur.fetchone()
    if row is None or not row[2]:
        return None
    source = row[3] if isinstance(row[3], str) and row[3].startswith("https://") else None
    return ListedFile(title=str(row[0] or dataset_id), publisher=row[1] or None, license_ref=row[2],
                      source_url=source, source_bytes=None if row[4] is None else int(row[4]))
