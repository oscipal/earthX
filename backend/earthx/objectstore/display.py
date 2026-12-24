"""The files of the display way in the object store: where they live and how long (adr/0039 §5.2, A4).

A vector import leaves three files per listed entry and version of its source, at
``display/{dataset_id}/{version}/``: ``data.fgb`` (the features, for a click, a crop and an export), ``tiles.pmtiles``
(the vector tiles the map reads by range) and ``style.json`` (the automatic style). The prefix is the block's
``artifact`` (migration 042); a new version is a new prefix and the old one is never read again. A raster copy (A14)
leaves two files at the same place instead, ``data.tif`` (a lossless COG) and ``look.json`` (:data:`RASTER_FILES`), a
table import (A21c) one, ``values.json.gz`` (:data:`TABLE_FILES`).

**How long.** Like a pyramid (``adr/0032`` §5.3, A4 F3 of ``adr/0039``): every object carries ``checked-at``, the time
its source was last confirmed, and goes 30 days after it (:data:`DISPLAY_TTL`). A confirmed version is extended by a
copy onto itself; an unconfirmed one runs out. The bucket rule ``display-31d`` is the net under that.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Callable, Iterator, Mapping
from datetime import datetime, timedelta
from pathlib import Path

from earthx.objectstore.errors import ObjectStoreError, ResultNotFound
from earthx.objectstore.overviews import CHECKED_AT
from earthx.objectstore.results import MULTIPART_THRESHOLD, PART_SIZE, SIGNED_URL_TTL, Store, is_expiry_rule

__all__ = [
    "DISPLAY_FILES",
    "DISPLAY_PREFIX",
    "DISPLAY_RULE_DAYS",
    "DISPLAY_TTL",
    "RASTER_FILES",
    "TABLE_FILES",
    "artifact_prefix",
    "delete_artifact",
    "display_bytes",
    "display_keys",
    "display_lifecycle_ok",
    "extend_artifact",
    "put_file",
    "raster_copy_chunks",
    "raster_copy_size",
    "read_key_range",
    "read_range",
    "signed_raster_read",
    "upload_artifact",
]

DISPLAY_PREFIX = "display/"
#: From the last confirmation of a version at the source (adr/0039 §5.2).
DISPLAY_TTL = timedelta(days=30)
#: The bucket rule, one day over the term, like the one for pyramids.
DISPLAY_RULE_DAYS = 31
#: The files of one version and what they are served as.
DISPLAY_FILES = {
    "data.fgb": "application/flatgeobuf",
    "tiles.pmtiles": "application/vnd.pmtiles",
    "style.json": "application/json",
}
#: The files of one raster copy and what they are served as (A14, docs/plans/anzeige/a14-raster-dateien.md §4.4).
RASTER_FILES = {
    "data.tif": "image/tiff; application=geotiff; profile=cloud-optimized",
    "look.json": "application/json",
}
#: The file of a table import (A21c): the values, classes and areas of the map, packed.
TABLE_FILES = {"values.json.gz": "application/gzip"}

# As the checks of `earthx_listed_display.artifact` (migration 042) and `earthx_listed_entry.dataset_id` (021).
_DATASET = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
_VERSION = re.compile(r"^[a-z0-9]{4,64}$")


def artifact_prefix(dataset_id: str, version: str) -> str:
    """``display/{dataset_id}/{version}/``; a part that is not of its shape is a ``ValueError``."""
    if not _DATASET.match(dataset_id) or dataset_id.startswith("proto-"):
        raise ValueError("a dataset id of a listed entry is lowercase letters, digits, '.', '_' and '-'")
    if not _VERSION.match(version):
        raise ValueError("a version of the display way is 4 to 64 lowercase letters and digits")
    return f"{DISPLAY_PREFIX}{dataset_id}/{version}/"


def display_lifecycle_ok(store: Store) -> bool:
    """Whether the bucket carries the rule for ``display/``, read only; recognised by content like the others."""
    return any(
        is_expiry_rule(rule, prefix=DISPLAY_PREFIX, days=DISPLAY_RULE_DAYS) for rule in store.s3.lifecycle_rules()
    )


def upload_artifact(
    store: Store,
    dataset_id: str,
    version: str,
    workdir: Path,
    *,
    checked_at: datetime,
    beat: Callable[[], None] | None = None,
    files: Mapping[str, str] = DISPLAY_FILES,
) -> None:
    """Upload the files of one version from ``workdir`` (``files``: name and content type; by default the three of a
    vector import, :data:`RASTER_FILES` for a raster copy), each with ``checked-at``.

    A large file goes in parts, which carry no metadata; it gets ``checked-at`` by a copy onto itself afterwards. A
    failure leaves what was uploaded to :func:`delete_artifact` of the caller and the bucket rule. ``beat`` is called
    before each file and each part; what it raises ends the upload there.
    """
    if checked_at.tzinfo is None:
        raise ValueError("checked_at must be timezone-aware")
    prefix = artifact_prefix(dataset_id, version)
    metadata = {CHECKED_AT: checked_at.isoformat()}
    for name, content_type in files.items():
        put_file(store, prefix + name, workdir / name, content_type, metadata=metadata, beat=beat)


def put_file(
    store: Store,
    key: str,
    path: Path,
    content_type: str,
    *,
    metadata: Mapping[str, str] | None = None,
    beat: Callable[[], None] | None = None,
) -> None:
    """Upload one file to ``key``, a large one in parts; ``beat`` before the file and each part.

    Parts carry no metadata, so a file in parts gets ``metadata`` by a copy onto itself afterwards. An upload in parts
    that fails is aborted; the caller deletes what else it uploaded.
    """
    if beat is not None:
        beat()
    with path.open("rb") as body:
        if path.stat().st_size <= MULTIPART_THRESHOLD:
            store.s3.put_object(key, body, content_type, metadata=dict(metadata or {}))
            return
        upload_id = store.s3.create_multipart_upload(key, content_type)
        try:
            etags = []
            while chunk := body.read(PART_SIZE):
                if beat is not None:
                    beat()
                etags.append(store.s3.upload_part(key, upload_id, len(etags) + 1, chunk))
            store.s3.complete_multipart_upload(key, upload_id, etags)
        except BaseException:
            with contextlib.suppress(ObjectStoreError):
                store.s3.abort_multipart_upload(key, upload_id)
            raise
    if metadata:
        store.s3.rewrite_object(key, content_type=content_type, cache_control=None, metadata=dict(metadata))


def read_range(store: Store, dataset_id: str, version: str, name: str, offset: int, length: int) -> bytes:
    """``length`` bytes from ``offset`` of one file of a version (the read-back of an import, later the tile route)."""
    if name not in DISPLAY_FILES and name not in RASTER_FILES and name not in TABLE_FILES:
        raise ValueError("not a file of the display way")
    return read_key_range(store, artifact_prefix(dataset_id, version) + name, offset, length)


def signed_raster_read(store: Store, dataset_id: str, version: str) -> str:
    """A GET URL of the ``data.tif`` of a raster copy, signed for the *internal* endpoint and good for 15 minutes, for the
    GDAL of the tiler (A14b; adr/0015 §14c, like :func:`~earthx.objectstore.results.signed_read`).

    It names the internal host and is not for a browser: the tiler hands it to GDAL and nothing else. Whether the copy is
    there is not asked; a missing one is a failed read.
    """
    key = artifact_prefix(dataset_id, version) + "data.tif"
    return store.s3.presign_read(key, int(SIGNED_URL_TTL.total_seconds()))


def raster_copy_size(store: Store, dataset_id: str, version: str) -> int:
    """The size of the ``data.tif`` of a raster copy, for the download of the whole copy (A27)."""
    return store.s3.head_size(artifact_prefix(dataset_id, version) + "data.tif")


def raster_copy_chunks(store: Store, dataset_id: str, version: str, size: int, chunk: int = 8 * 1024 * 1024) -> Iterator[bytes]:
    """The ``data.tif`` of a raster copy of ``size`` bytes in pieces of at most ``chunk``, one range read each (A27):
    the download of the whole copy streams it without holding it."""
    key = artifact_prefix(dataset_id, version) + "data.tif"
    for offset in range(0, size, chunk):
        yield read_key_range(store, key, offset, min(chunk, size - offset))


def read_key_range(store: Store, key: str, offset: int, length: int) -> bytes:
    """``length`` bytes from ``offset`` of the object ``key``, read in pieces of at most 1 MiB."""
    if offset < 0 or length <= 0:
        raise ValueError("a range starts at 0 or later and has at least one byte")
    stream = store.s3.get_range(key, offset, offset + length - 1)
    try:
        chunks, left = [], length
        while left > 0 and (chunk := stream.read(min(left, 1024 * 1024))):
            chunks.append(chunk)
            left -= len(chunk)
        return b"".join(chunks)
    finally:
        stream.close()


def extend_artifact(
    store: Store,
    dataset_id: str,
    version: str,
    checked_at: datetime,
    beat: Callable[[], None] | None = None,
    files: Mapping[str, str] = DISPLAY_FILES,
) -> int:
    """Give every file of a version (those named in ``files``) a new ``checked-at`` by a copy onto itself; the number
    rewritten.

    Only after the source confirmed the version (the caller's condition). A version without files returns 0; a file
    that vanishes meanwhile raises :class:`~earthx.objectstore.errors.ResultNotFound`.
    """
    if checked_at.tzinfo is None:
        raise ValueError("checked_at must be timezone-aware")
    count = 0
    for key in store.s3.list_keys(artifact_prefix(dataset_id, version)):
        name = key.rsplit("/", 1)[-1]
        if name not in files:
            continue
        if beat is not None:
            beat()
        store.s3.rewrite_object(
            key, content_type=files[name], cache_control=None, metadata={CHECKED_AT: checked_at.isoformat()}
        )
        count += 1
    return count


def display_keys(store: Store) -> Iterator[str]:
    """Every key under ``display/``."""
    return store.s3.list_keys(DISPLAY_PREFIX)


def display_bytes(store: Store) -> int:
    """The bytes of every object under ``display/``, whatever wrote it (vector imports and raster copies)."""
    return sum(size for _, size in store.s3.list_sizes(DISPLAY_PREFIX))


def delete_artifact(store: Store, dataset_id: str, version: str, files: Mapping[str, str] | None = None) -> None:
    """Delete the objects of one version and abort their open uploads: with ``files`` only those of these names (a table
    import), else every one but the file of a table, which a vector or raster block of the same entry and version may
    share the prefix with and which only the table import deletes."""

    def owned(key: str) -> bool:
        name = key.rsplit("/", 1)[-1]
        return name in files if files is not None else name not in TABLE_FILES

    prefix = artifact_prefix(dataset_id, version)
    keys = [key for key in store.s3.list_keys(prefix) if owned(key)]
    for start in range(0, len(keys), 1000):
        store.s3.delete_objects(keys[start : start + 1000])
    for key, upload_id in store.s3.list_multipart_uploads(prefix):
        if owned(key):
            with contextlib.suppress(ResultNotFound):
                store.s3.abort_multipart_upload(key, upload_id)
