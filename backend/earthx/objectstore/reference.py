"""The boundaries of the statistics map in the object store (A21a; docs/plans/anzeige/a21-statistik-auf-der-karte.md §4.2).

One set and stand (``de-district``, ``2025-12-31``) leaves two files at ``reference/boundaries/{set_id}/{stand}/``:
``tiles.pmtiles`` (the areas, read by range by the tile route) and ``keys.json`` (key, name, area, extent and label
point per area). The platform needs them itself and they do not change, so they have **no term**: no ``checked-at``,
and no bucket rule covers ``reference/``. A build of the same stand again (a corrected file) deletes the old files
first; a new stand is a new prefix.
"""

from __future__ import annotations

import contextlib
import datetime
import re
from collections.abc import Callable
from pathlib import Path

from earthx.objectstore.display import put_file
from earthx.objectstore.errors import ResultNotFound
from earthx.objectstore.results import Store

__all__ = [
    "BOUNDARY_FILES",
    "BOUNDARY_PREFIX",
    "boundary_prefix",
    "delete_boundaries",
    "read_boundary_range",
    "upload_boundaries",
]

BOUNDARY_PREFIX = "reference/boundaries/"
#: The files of one set and stand and what they are served as.
BOUNDARY_FILES = {"tiles.pmtiles": "application/vnd.pmtiles", "keys.json": "application/json"}
# As the check of `earthx_boundary_set.set_id` (migration 053).
_SET_ID = re.compile(r"^[a-z]{2}-[a-z_]{2,32}$")


def boundary_prefix(set_id: str, stand: str) -> str:
    """``reference/boundaries/{set_id}/{stand}/``; a part that is not of its shape is a ``ValueError``."""
    if not _SET_ID.match(set_id):
        raise ValueError("a set is a country and a level, like 'de-district'")
    if len(stand) != 10 or datetime.date.fromisoformat(stand).isoformat() != stand:
        raise ValueError("a stand is a date, YYYY-MM-DD")
    return f"{BOUNDARY_PREFIX}{set_id}/{stand}/"


def upload_boundaries(
    store: Store, set_id: str, stand: str, folder: Path, *, beat: Callable[[], None] | None = None
) -> None:
    """Upload the two files of one set and stand from ``folder``; what was there before is deleted first."""
    prefix = boundary_prefix(set_id, stand)
    delete_boundaries(store, set_id, stand)
    for name, content_type in BOUNDARY_FILES.items():
        put_file(store, prefix + name, folder / name, content_type, beat=beat)


def read_boundary_range(store: Store, set_id: str, stand: str, offset: int, length: int) -> bytes:
    """``length`` bytes of ``tiles.pmtiles`` from ``offset``."""
    if offset < 0 or length <= 0:
        raise ValueError("a range starts at 0 or later and has at least one byte")
    stream = store.s3.get_range(boundary_prefix(set_id, stand) + "tiles.pmtiles", offset, offset + length - 1)
    try:
        chunks, left = [], length
        while left > 0 and (chunk := stream.read(min(left, 1024 * 1024))):
            chunks.append(chunk)
            left -= len(chunk)
        return b"".join(chunks)
    finally:
        stream.close()


def delete_boundaries(store: Store, set_id: str, stand: str) -> None:
    """Delete the files of one set and stand and abort its open uploads."""
    prefix = boundary_prefix(set_id, stand)
    keys = list(store.s3.list_keys(prefix))
    if keys:
        store.s3.delete_objects(keys)
    for key, upload_id in store.s3.list_multipart_uploads(prefix):
        with contextlib.suppress(ResultNotFound):
            store.s3.abort_multipart_upload(key, upload_id)
