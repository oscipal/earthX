"""A27: what Otto's local check reads of the download of listed raster blocks (plan ``a27-download-gelisteter-raster.md``
§8, block ``a27-download``; F9, Otto 23.12.2026).

    python -m earthx.api.listed_raster_download_check [--sample 2]

Run by hand in the image of the tiler (``docker compose run --rm --no-deps tiler …``), never in CI: a crop of a file read
in place reads its source, through the same routes, policy, crop pool and places as the tiler. It prints numbers only:

* the raster blocks a tile can be drawn of, by way (copy, in place) and whether their licence allows an export;
* a sample of up to ``--sample`` entries of each way that allow one: for a file in place, whether the version of the
  ``HEAD`` at a click is the version of the block (and the seconds it took, first asked and then kept), the size class of
  the file and whether its host asks for a Crawl-delay; the angle of the grid in whole degrees and what the offer
  (``download.json``) holds, with the code of why it holds no crop; then crops of about 1024², 4096² pixels and the largest under the
  limit of the way, each with status, MB raw, MB of the ZIP, MB read from the source, the requests GDAL made (for the size
  and for ranges) and seconds;
* per host: the addresses its name resolves to, the places of the tiles and whether it asks for a Crawl-delay.

**No id, address, extent, hash or URL** is printed; an entry of the sample is ``sample <n>``, an error names its class
only. Nothing here sets ``CPL_CURL_VERBOSE``: libcurl would write the headers, cookies and signed URLs of every request raw
to standard error. The requests are counted from GDAL's debug lines, which go to a counter and nowhere else.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import numpy
import rasterio
from rasterio.warp import transform_bounds
from shapely.geometry import box, mapping

from earthx.access.listed_raster_download import MAX_COPY_CROP_BYTES, MAX_DIRECT_CROP_BYTES, rotation_degrees
from earthx.api.dependencies import cache_pool
from earthx.api.listed_raster_download import (
    CropRequest,
    ListedDownloads,
    copy_path,
    downloads_from_env,
    listed_raster_crop,
    listed_raster_offer,
)
from earthx.api.listed_raster_route import ListedRasters, open_listed_rasters
from earthx.catalog.datasets import registry as dataset_registry
from earthx.catalog.display_checks import servable_sql
from earthx.catalog.display_store import grant_of_ref
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.listed_raster import RasterLook, listed_file
from earthx.gateway import CachingResolver, host_of
from earthx.gateway.gdal import counting_gdal_lines, crop_gdal_options, listed_crop_gdal_options
from earthx.objectstore.errors import StoreConfigError
from earthx.objectstore.results import Store
from earthx.readers.cog import asset_path, listed_raster_policy, open_file

__all__ = ["Crop", "crop_sides", "main", "refusal_code", "size_class", "window_around"]

_MB = 1_000_000
#: The sides of the crops asked of each sample, before the largest under the limit.
SIDES = (1024, 4096)
#: Of the largest side under the limit: the box in WGS84 is a little larger than the window it comes from.
_MARGIN = 0.9

_DRAWABLE = """
    SELECT d.dataset_id, r.mode, e.license_ref
    FROM public.earthx_listed_display d
    JOIN public.earthx_listed_entry e ON e.dataset_id = d.dataset_id
    JOIN public.earthx_display_raster r ON r.dataset_id = d.dataset_id AND r.version = d.version
    WHERE d.kind = 'raster' AND {condition}
    ORDER BY random()
"""


def size_class(size: int | None) -> str:
    """The size of a file in a class, never its bytes (a number of bytes could tell the file)."""
    if size is None:
        return "unbekannt"
    for limit, name in ((10 * _MB, "unter 10 MB"), (100 * _MB, "10–100 MB"), (1000 * _MB, "100 MB–1 GB")):
        if size < limit:
            return name
    return "ab 1 GB"


def crop_sides(width: int, height: int, bytes_per_pixel: int, limit: int) -> list[int]:
    """The sides of the square crops of a file: those of :data:`SIDES` it holds, then the largest under ``limit``."""
    largest = int(_MARGIN * math.sqrt(limit / bytes_per_pixel))
    largest = min(largest, width, height)
    sides = [side for side in SIDES if side < largest]
    return [*sides, largest] if largest > 0 else sides


def window_around(width: int, height: int, side: int) -> tuple[int, int, int, int]:
    """A square of ``side`` pixels at the middle of the file: column, row, width, height."""
    side = min(side, width, height)
    return (width - side) // 2, (height - side) // 2, side, side


@dataclass(frozen=True, slots=True)
class Crop:
    side: int
    status: int
    raw_mb: float
    zip_mb: float
    read_mb: float
    requests: int
    size_requests: int
    seconds: float
    reason: str | None = None

    @property
    def text(self) -> str:
        why = f" ({self.reason})" if self.reason else ""
        return (f"{self.side}² Pixel: Status {self.status}{why}, {self.raw_mb:.1f} MB roh, ZIP {self.zip_mb:.1f} MB, von der"
                f" Quelle {self.read_mb:.1f} MB, {self.requests} Anfragen ({self.size_requests} Größe,"
                f" {self.requests - self.size_requests} Bereiche), {self.seconds:.2f} s")


async def _rows(service: ListedRasters, sql: str, params: dict | None = None) -> list[tuple]:
    async with service.pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(sql, params)
        return list(await cur.fetchall())


async def _drawable(service: ListedRasters) -> list[tuple[str, str, bool]]:
    condition, params = servable_sql(service.terms, service.rules, service.blocked_hosts)
    rows = await _rows(service, _DRAWABLE.format(condition=condition), dict(params))
    return [(dataset_id, mode, grant_of_ref(ref, service.terms, service.rules).export) for dataset_id, mode, ref in rows]


def _counts(drawable: Sequence[tuple[str, str, bool]]) -> list[str]:
    lines = ["Raster-Blöcke mit Kacheln, je Weg und Export:"]
    for mode, way in (("convert", "Kopie"), ("direct", "direkt")):
        allowed = sum(1 for _, m, export in drawable if m == mode and export)
        others = sum(1 for _, m, export in drawable if m == mode and not export)
        lines.append(f"  {way}: {allowed} mit Export (K1/K2), {others} ohne")
    return lines


def _grid(service: ListedDownloads, dataset_id: str, block: BlockAddress, look: RasterLook,
          policy: Any) -> tuple[int, int, int, Any, Any]:
    """Width, height, bytes per pixel (data and mask), CRS and transform of the file, read once before counting."""
    if look.mode == "convert":
        path, options = copy_path(service, dataset_id, block.version), crop_gdal_options(listed_raster_policy(frozenset()))
        options = {**options, "CPL_VSIL_CURL_USE_HEAD": "NO"}
    else:
        path = asset_path(block.endpoint, policy, dataset_id="listed", item_id="", asset="data",
                          resolve=service.rasters.resolve)
        options = listed_crop_gdal_options(policy)
    with rasterio.Env(**options), open_file(path, driver="GTiff") as dataset:
        item = numpy.dtype(dataset.dtypes[0]).itemsize
        return dataset.width, dataset.height, item * dataset.count + 1, dataset.crs, dataset.transform


def _aoi(crs: Any, transform: Any, window: tuple[int, int, int, int]) -> dict[str, Any]:
    column, row, width, height = window
    left, top = transform @ (column, row)
    right, bottom = transform @ (column + width, row + height)
    west, south, east, north = transform_bounds(crs, "EPSG:4326", min(left, right), min(top, bottom),
                                                max(left, right), max(top, bottom))
    return mapping(box(west, south, east, north))


async def _crop(request: Any, dataset_id: str, side: int, aoi: dict[str, Any], bytes_per_pixel: int) -> Crop:
    with counting_gdal_lines() as counter:
        started = time.perf_counter()
        try:
            response = await listed_raster_crop(request, dataset_id, CropRequest(aoi=aoi, style="none"))
            status, size = response.status_code, len(response.body)
            reason = refusal_code(response.body) if status >= 400 else None
        except Exception as error:  # noqa: BLE001 — the class only, never the text: it may name the address
            print(f"  Fehler: {type(error).__name__}", file=sys.stderr)
            status, size, reason = 0, 0, type(error).__name__
        seconds = time.perf_counter() - started
    return Crop(side, status, side * side * bytes_per_pixel / _MB, size / _MB, counter.bytes / _MB, counter.requests,
                counter.size_requests, seconds, reason)


_CODE = re.compile(r"[a-z][a-z_]{0,31}")


def refusal_code(body: bytes) -> str | None:
    """The code of a refusal of the route (``code``, else a ``detail`` that is a code), never its free text."""
    try:
        answer = json.loads(body)
    except ValueError:
        return None
    if not isinstance(answer, dict):
        return None
    for key in ("code", "detail"):
        value = answer.get(key)
        if isinstance(value, str) and _CODE.fullmatch(value):
            return value
    return None


async def _offer(request: Any, dataset_id: str) -> str:
    """What ``download.json`` offers: the whole file by its way, the crop or the code of why not (A27 E2)."""
    try:
        response = await listed_raster_offer(request, dataset_id)
    except Exception as error:  # noqa: BLE001 — the class only
        return f"  Angebot: Fehler {type(error).__name__}"
    if response.status_code != 200:
        return f"  Angebot: Status {response.status_code}"
    offer = json.loads(response.body)
    whole = {"source": "beim Herausgeber", "copy": "Kopie als ZIP"}.get(offer.get("whole"), "keine")
    reason = offer.get("reason")
    crop = "ja" if offer.get("crop") else (f"nein ({reason})" if isinstance(reason, str) and _CODE.fullmatch(reason)
                                            else "nein")
    return f"  Angebot: ganze Datei {whole}, Zuschnitt {crop}"


async def _head(service: ListedDownloads, dataset_id: str, block: BlockAddress) -> str:
    texts = []
    for asked in ("erste Frage", "gemerkt"):
        started = time.perf_counter()
        try:
            same = "ja" if await service.same_version(dataset_id, block) else "nein"
        except Exception as error:  # noqa: BLE001 — the class only
            same = f"Fehler {type(error).__name__}"
        texts.append(f"{asked} {same} ({time.perf_counter() - started:.2f} s)")
    return "  Fassung beim Klick gleich der des Blocks: " + ", ".join(texts)


async def _measure(downloads: ListedDownloads, picked: Sequence[str]) -> list[str]:
    service = downloads.rasters
    request: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(earthx_listed_rasters=service,
                                                                             earthx_listed_downloads=downloads)))
    lines: list[str] = []
    hosts: set[str] = set()
    for number, dataset_id in enumerate(picked, start=1):
        found = await service.block(dataset_id)
        if not isinstance(found, tuple):
            lines.append(f"sample {number}: nicht mehr zu zeigen")
            continue
        block, look = found
        direct = look.mode != "convert"
        lines.append(f"sample {number}: {'direkt' if direct else 'Kopie'}, {look.format}, {look.bands} Band(e),"
                     f" {look.data_type}")
        policy = None
        if direct:
            host = host_of(block.endpoint)
            hosts.add(host)
            async with service.pool.connection() as conn:
                entry = await listed_file(conn, dataset_id, block.version)
            lines.append(f"  Größe der Datei: {size_class(None if entry is None else entry.source_bytes)}")
            lines.append(await _head(downloads, dataset_id, block))
            delay = await downloads.crawl_delay(host)
            lines.append(f"  Crawl-delay: {'ja' if delay > 0 else 'nein'}")
            lines.append(await _offer(request, dataset_id))
            reads = await service.reads(host)
            if delay > 0 or reads is None:
                continue
            policy = reads.policy
        else:
            lines.append(await _offer(request, dataset_id))
        try:
            width, height, per_pixel, crs, transform = await asyncio.to_thread(
                _grid, downloads, dataset_id, block, look, policy)
        except Exception as error:  # noqa: BLE001 — the class only
            lines.append(f"  Datei nicht lesbar: {type(error).__name__}")
            continue
        lines.append(f"  Drehwinkel: {rotation_degrees(transform)} Grad")
        limit = MAX_DIRECT_CROP_BYTES if direct else MAX_COPY_CROP_BYTES
        for side in crop_sides(width, height, per_pixel, limit):
            aoi = _aoi(crs, transform, window_around(width, height, side))
            lines.append("  " + (await _crop(request, dataset_id, side, aoi, per_pixel)).text)
    lines.append("Je Host (direkt):")
    for number, host in enumerate(sorted(hosts), start=1):
        lines.append(f"  host {number}: {_places(service, host)}, Crawl-delay"
                     f" {'ja' if await downloads.crawl_delay(host) > 0 else 'nein'}")
    return lines


def _places(service: ListedRasters, host: str) -> str:
    try:
        addresses = len(set(service.resolve(host, 443)))
    except OSError as error:
        return f"Adressen: {type(error).__name__}"
    reads = service._reads  # noqa: SLF001 - the policy the tiles use, read only
    places = reads.policy.connections_for(host) if reads is not None else 0
    return f"{addresses} Adresse(n), {places} Plätze der Kacheln, 1 Platz für Zuschnitte"


def _pick(drawable: Sequence[tuple[str, str, bool]], per_way: int) -> list[str]:
    picked: list[str] = []
    for mode in ("convert", "direct"):
        picked += [dataset_id for dataset_id, m, export in drawable if m == mode and export][:per_way]
    return picked


def _store() -> Store | None:
    try:
        return Store.from_environ()
    except StoreConfigError:
        return None


async def run(per_way: int) -> list[str]:
    registry = dataset_registry()
    async with cache_pool() as pool:
        service = open_listed_rasters(pool, _store(), registry.host_limits, resolve=CachingResolver())
        downloads = downloads_from_env(service)
        try:
            drawable = await _drawable(service)
            lines = _counts(drawable)
            lines.append(f"Zuschnitte zugleich in diesem Prozess: {downloads.crops}")
            if service.store is None:
                lines.append("Kopien: dieser Prozess hat keinen Schlüssel für den Objektspeicher (503)")
            lines += await _measure(downloads, _pick(drawable, per_way))
        finally:
            await downloads.aclose()
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m earthx.api.listed_raster_download_check",
                                     description=__doc__.split("\n")[0])
    parser.add_argument("--sample", type=int, default=2, choices=range(0, 6), metavar="0-5",
                        help="entries per way (copy, in place) whose licence allows an export")
    args = parser.parse_args(argv)
    # GDAL writes its requests as debug lines; the counter reads them and keeps only the numbers.
    os.environ["CPL_DEBUG"] = "ON"
    for line in asyncio.run(run(args.sample)):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
