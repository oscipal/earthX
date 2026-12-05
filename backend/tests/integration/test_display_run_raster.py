"""Raster files through the display step (A14 §5.2, §5.3, §4.5 F13).

The step probes a file with a ``HEAD`` and the first 16 KB, writes the block and the request of its job in the order of
the size, and waits for the job's verdict without asking the source for tiles. The gateway is faked; addresses lie under
``example.org``; the TIFF is written by GDAL in memory (adr/0002).
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from types import MappingProxyType

import numpy as np
import psycopg
import pytest
from rasterio.crs import CRS
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_converts import request_convert
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.discovery.cycle import display_file
from earthx.discovery.display_run import run_display, run_numbers, summary_text
from earthx.discovery.steering import Steering
from earthx.gateway import GatewayResponse
from tests.integration.listed_rows import insert_row

RULES = DisplayRules(paid_offer=False)
DAY = date(2026, 12, 3)
BOX = (7.4, 46.9, 7.5, 47.0)
PROFILES = read_display_profiles()


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({f"lic-{c.lower()}": _term(f"lic-{c.lower()}", c) for c in ("K1", "K5")})


def _strips() -> bytes:
    with MemoryFile() as memory:
        with memory.open(driver="GTiff", width=64, height=64, count=1, dtype="uint8", crs=CRS.from_epsg(2056),
                         transform=from_origin(2_600_000, 1_200_000, 10, 10)) as dst:
            dst.write(np.ones((64, 64), dtype="uint8"), 1)
        return memory.read()


TIFF = _strips()


@dataclass
class _Files:
    """Per file name: its size in the ``HEAD`` (``None``: none) and its type; every request asked."""

    sizes: dict[str, int | None]
    types: dict[str, str] = field(default_factory=dict)
    asked: list[tuple[str, str]] = field(default_factory=list)

    def _name(self, url: str) -> str:
        return url.rsplit("/", 1)[1]

    def head(self, url: str) -> GatewayResponse:
        self.asked.append(("HEAD", self._name(url)))
        size = self.sizes[self._name(url)]
        headers = {"etag": '"e1"', "content-type": self.types.get(self._name(url), "image/tiff")}
        if size is not None:
            headers["content-length"] = str(size)
        return GatewayResponse(200, headers, b"")

    def get(self, url: str, headers: dict, first_bytes: int | None) -> GatewayResponse:
        self.asked.append(("GET", self._name(url)))
        assert headers == {"Range": "bytes=0-16383", "Accept-Encoding": "identity"} and first_bytes == 16384
        return GatewayResponse(206, {"content-type": "image/tiff",
                                     "content-range": f"bytes 0-16383/{self.sizes[self._name(url)] or '*'}"},
                               TIFF[:16384])


def _open(files: _Files) -> Callable:
    @asynccontextmanager
    async def open_gateway(policy) -> AsyncIterator:
        class _Gateway:
            async def head(self, url: str, **_: object) -> GatewayResponse:
                assert url.split("/")[2] in policy.allowed_hosts
                return files.head(url)

            async def get(self, url: str, *, headers: dict | None = None, first_bytes: int | None = None,
                          **_: object) -> GatewayResponse:
                assert url.split("/")[2] in policy.allowed_hosts
                return files.get(url, headers or {}, first_bytes)

            def crawl_delay(self, host: str) -> None:
                return None

        yield _Gateway()

    return open_gateway


def _entry(conn: psycopg.Connection, dataset_id: str, *names: str, licence: str = "lic-k1") -> None:
    insert_row(conn, dataset_id, bbox=BOX)
    resources = [{"format": "GeoTIFF", "href": f"https://data.example.org/{dataset_id}/{name}"} for name in names]
    conn.execute(
        "UPDATE public.earthx_listed_entry SET license_ref = %s,"
        " content = content || jsonb_build_object('earthx:distributions', %s::jsonb) WHERE dataset_id = %s",
        (licence, json.dumps(resources), dataset_id),
    )


def _run(conn: psycopg.Connection, tmp_path: Path, files: _Files):
    return run_display(conn, rules=RULES, profiles=PROFILES, terms=TERMS, blocked=(), steering=Steering(), hosts={},
                       approvals=tmp_path, day=DAY, dry_run=False, open_gateway=_open(files))


def _jobs(conn: psycopg.Connection) -> list[tuple]:
    return conn.execute(
        "SELECT dataset_id, mode, format, source_bytes, status, profile, host FROM public.earthx_display_convert"
        " ORDER BY source_bytes NULLS LAST, requested_at"
    ).fetchall()


def _check(conn: psycopg.Connection, dataset_id: str) -> tuple[str, str] | None:
    return conn.execute("SELECT outcome, reason FROM public.earthx_display_check WHERE dataset_id = %s",
                        (dataset_id,)).fetchone()


def test_raster_files_are_probed_and_requested_smallest_first(conn: psycopg.Connection, tmp_path: Path) -> None:
    for name in ("big", "small", "unknown", "middle"):
        _entry(conn, name, f"{name}.tif")
    files = _Files({"big.tif": 900_000_000, "small.tif": 2_000_000, "unknown.tif": None, "middle.tif": 40_000_000})
    run = _run(conn, tmp_path, files)
    jobs = _jobs(conn)
    assert [row[0] for row in jobs] == ["small", "middle", "big", "unknown"], \
        "F13: the order of the worker's claim, by the size the probe found"
    assert {row[1:3] for row in jobs} == {("convert", "geotiff")}
    assert jobs[-1][3] is None, "a source that names no size anywhere comes last"
    assert {row[4:] for row in jobs} == {("queued", "raster-file", "data.example.org")}
    block = conn.execute("SELECT kind, legend, state, artifact FROM public.earthx_listed_display"
                         " WHERE dataset_id = 'small'").fetchone()
    assert block == ("raster", "style", "display_review", None)
    assert _check(conn, "small") == ("unchecked", "convert_pending")
    assert sorted(method for method, _ in files.asked) == ["GET"] * 4 + ["HEAD"] * 4

    numbers = run_numbers(run)
    assert numbers["converts"] == [["convert", "requested", 4]]
    assert numbers["raster_sizes"] == [["convert", "a <10 MB", 1], ["convert", "b 10-100 MB", 1],
                                       ["convert", "c 100 MB-1 GB", 1], ["convert", "unknown", 1]]
    assert ["raster-file", "K1", "convert", 4] in numbers["probed"]
    assert "Raster-Aufträge je Weg: convert requested 4" in summary_text(run)
    assert "## Raster: Aufträge je Weg" in display_file(numbers)


def test_a_waiting_raster_block_asks_the_source_nothing(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "dem", "dem.tif")
    files = _Files({"dem.tif": 1_000_000})
    _run(conn, tmp_path, files)
    files.asked.clear()
    run = _run(conn, tmp_path, files)
    assert files.asked == [] and _check(conn, "dem") == ("unchecked", "convert_pending")
    assert run.checked[("raster-file", "unchecked", "convert_pending")] == 1
    assert not run.missed, "a waiting job is our backlog, no finding about the host"


def test_a_failed_job_is_its_code(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "dem", "dem.tif")
    _entry(conn, "dsm", "dsm.tif")
    files = _Files({"dem.tif": 1_000_000, "dsm.tif": 1_000_000})
    _run(conn, tmp_path, files)
    conn.execute("UPDATE public.earthx_display_convert SET status = 'failed', reason = 'empty' WHERE dataset_id = 'dem'")
    conn.execute("UPDATE public.earthx_display_convert SET status = 'failed', reason = 'time_limit'"
                 " WHERE dataset_id = 'dsm'")
    _run(conn, tmp_path, files)
    assert _check(conn, "dem") == ("failed", "empty")
    assert _check(conn, "dsm") == ("unchecked", "time_limit"), "a failure of the run says nothing of the file"


def test_sham_links_are_counted_per_host_and_write_no_job(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "page", "download.php")
    _entry(conn, "doc", "dem.tif")
    files = _Files({"download.php": 3000, "dem.tif": 3000},
                   types={"download.php": "text/html", "dem.tif": "application/pdf"})
    run = _run(conn, tmp_path, files)
    assert _jobs(conn) == [] and sorted(files.asked) == [("HEAD", "dem.tif"), ("HEAD", "download.php")]
    assert _check(conn, "page") == ("noted", "landing_page") and _check(conn, "doc") == ("noted", "not_raster")
    assert run_numbers(run)["sham_links"] == [["raster-file", "landing_page", "data.example.org", 1],
                                              ["raster-file", "not_raster", "data.example.org", 1]]


def test_an_entry_of_several_raster_files_is_not_probed(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "tiles", "a.tif", "b.tif")
    files = _Files({"a.tif": 1000, "b.tif": 1000})
    run = _run(conn, tmp_path, files)
    assert files.asked == [] and _jobs(conn) == []
    assert ["many_files", "raster-file", 1] in run.queue["stops"]


def test_a_new_version_asks_again_and_forgets_the_last_result(conn: psycopg.Connection) -> None:
    _entry(conn, "dem", "dem.tif")
    asked = {"profile": "raster-file", "source": "https://data.example.org/dem/dem.tif", "host": "data.example.org",
             "mode": "convert", "format_": "geotiff", "size": 1000}
    assert request_convert(conn, "dem", version="v0000001", **asked) == "requested"
    conn.execute(
        "UPDATE public.earthx_display_convert SET status = 'done', outcome = 'passed', check_reason = 'ok', west = 7,"
        " south = 46, east = 8, north = 47, min_zoom = 0, max_zoom = 12, look = '{\"look\": \"grey\"}',"
        " checked_at = now() - interval '30 days'"
    )
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute("UPDATE public.earthx_display_convert SET look = NULL")
    assert request_convert(conn, "dem", version="v0000001", **asked) == "kept"
    assert request_convert(conn, "dem", version="v0000002", **asked) == "requested"
    assert conn.execute("SELECT status, outcome, look FROM public.earthx_display_convert").fetchone() == (
        "queued", None, None)
