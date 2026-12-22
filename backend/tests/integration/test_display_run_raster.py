"""Raster files through the display step (A14 §5.2, §5.3, §5.4, §4.5 F13).

The step probes a file with a ``HEAD`` and the first 16 KB, writes the block and the request of its job in the order of
the size, and later takes the job's result as the verdict with one ``HEAD`` of the file and no tile. The worker is played
by the test, which writes the row of the job as the worker would. The gateway is faked; addresses lie under
``example.org``; the TIFF is written by GDAL in memory (adr/0002).
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from types import MappingProxyType

import numpy as np
import psycopg
import pytest
import rasterio
from rasterio.crs import CRS
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_converts import ConvertRow, note_newer, read_converts, request_convert, take_convert
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_store import RASTER_READY
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.discovery.cycle import display_file
from earthx.discovery.display_raster import take_passed
from earthx.discovery.display_run import run_display, run_numbers, summary_text
from earthx.discovery.steering import Steering
from earthx.gateway import GatewayResponse
from earthx.processing.raster_convert import run_convert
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


def _cog() -> bytes:
    """A COG with overviews that a server answering ranges makes the probe read in place (``direct``)."""
    with MemoryFile() as memory:
        with memory.open(driver="COG", width=1024, height=1024, count=1, dtype="uint8", crs=CRS.from_epsg(2056),
                         transform=from_origin(2_600_000, 1_200_000, 10, 10), blocksize=256, compress="deflate") as dst:
            dst.write(np.ones((1, 1024, 1024), dtype="uint8"))
        return memory.read()


TIFF = _strips()
COG = _cog()


@dataclass
class _Files:
    """Per file name: its size in the ``HEAD`` (``None``: none) and its type, one ``ETag`` for all; every request asked."""

    sizes: dict[str, int | None]
    types: dict[str, str] = field(default_factory=dict)
    etag: str = '"e1"'
    asked: list[tuple[str, str]] = field(default_factory=list)
    #: The first bytes it serves: strips (the probe converts) or a COG (the probe reads in place).
    body: bytes = TIFF

    def _name(self, url: str) -> str:
        return url.rsplit("/", 1)[1]

    def head(self, url: str) -> GatewayResponse:
        self.asked.append(("HEAD", self._name(url)))
        size = self.sizes[self._name(url)]
        headers = {"etag": self.etag, "content-type": self.types.get(self._name(url), "image/tiff")}
        if size is not None:
            headers["content-length"] = str(size)
        return GatewayResponse(200, headers, b"")

    def get(self, url: str, headers: dict, first_bytes: int | None) -> GatewayResponse:
        self.asked.append(("GET", self._name(url)))
        assert headers == {"Range": "bytes=0-16383", "Accept-Encoding": "identity"} and first_bytes == 16384
        return GatewayResponse(206, {"content-type": "image/tiff",
                                     "content-range": f"bytes 0-16383/{self.sizes[self._name(url)] or '*'}"},
                               self.body[:16384])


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


def _run(conn: psycopg.Connection, tmp_path: Path, files: _Files, **options: object):
    return run_display(conn, rules=RULES, profiles=PROFILES, terms=TERMS, blocked=(), steering=Steering(), hosts={},
                       approvals=tmp_path, day=DAY, dry_run=False, open_gateway=_open(files), **options)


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
    _entry(conn, "dtm", "dtm.tif")
    files = _Files({"dem.tif": 1_000_000, "dsm.tif": 1_000_000, "dtm.tif": 1_000_000})
    _run(conn, tmp_path, files)
    conn.execute("UPDATE public.earthx_display_convert SET status = 'failed', reason = 'empty',"
                 " detail = ARRAY['head:binary'] WHERE dataset_id = 'dem'")
    conn.execute("UPDATE public.earthx_display_convert SET status = 'failed', reason = 'time_limit'"
                 " WHERE dataset_id = 'dsm'")
    conn.execute("UPDATE public.earthx_display_convert SET status = 'failed', reason = 'http_5xx'"
                 " WHERE dataset_id = 'dtm'")
    run = _run(conn, tmp_path, files)
    assert _check(conn, "dem") == ("failed", "empty")
    assert _check(conn, "dsm") == ("unchecked", "time_limit"), "a failure of the run says nothing of the file"
    assert _check(conn, "dtm") == ("unchecked", "http_5xx")
    assert run.note_details[("raster-file", "empty", "head:binary")] == 1, "counted as the details of a note"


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
    assert request_convert(conn, "dem", version="v0000001", **asked) == "confirmed"
    assert request_convert(conn, "dem", version="v0000002", **asked) == "requested"
    assert conn.execute("SELECT status, outcome, look FROM public.earthx_display_convert").fetchone() == (
        "queued", None, None)


# --- the worker's result and the step: HEAD, confirm, take (A14a PR 2) ----------------------------------------------

LOOK = {"mode": "convert", "format": "geotiff", "bands": 1, "data_type": "uint16", "nodata": 0.0, "value_scale": None,
        "value_offset": None, "unit": "m", "look": "grey", "rescale_min": 3.0, "rescale_max": 800.0, "colormap": None,
        "classes": None}


def _worker_done(conn: psycopg.Connection, dataset_id: str, *, outcome: str = "passed", check_reason: str = "ok",
                 bounds: tuple[float, float, float, float] = (7.41, 46.91, 7.49, 46.99), mode: str | None = None,
                 look: dict | None = None, deep: tuple[str, str] | None = ("passed", "ok")) -> None:
    conn.execute(
        "UPDATE public.earthx_display_convert SET status = 'done', outcome = %s, check_reason = %s, deep_outcome = %s,"
        " deep_reason = %s, west = %s, south = %s, east = %s, north = %s, min_zoom = 0, max_zoom = 13, look = %s,"
        " seconds = 4.5, peak_mb = 120, checked_at = now(), mode = coalesce(%s, mode) WHERE dataset_id = %s",
        (outcome, check_reason, *(deep or (None, None)), *bounds, json.dumps(look or LOOK) if outcome == "passed"
         else None, mode, dataset_id),
    )


def _job(conn: psycopg.Connection, dataset_id: str) -> dict:
    cursor = conn.execute("SELECT * FROM public.earthx_display_convert WHERE dataset_id = %s", (dataset_id,))
    return dict(zip([c.name for c in cursor.description], cursor.fetchone(), strict=True))


def _block(conn: psycopg.Connection, dataset_id: str) -> dict:
    cursor = conn.execute(
        "SELECT version, artifact, legend, state, min_zoom, max_zoom, ST_XMin(bounds) AS west, ST_YMax(bounds) AS north"
        " FROM public.earthx_listed_display WHERE dataset_id = %s", (dataset_id,))
    return dict(zip([c.name for c in cursor.description], cursor.fetchone(), strict=True))


def _values(conn: psycopg.Connection, dataset_id: str) -> list[dict]:
    cursor = conn.execute("SELECT * FROM public.earthx_display_raster WHERE dataset_id = %s", (dataset_id,))
    return [dict(zip([c.name for c in cursor.description], row, strict=True)) for row in cursor.fetchall()]


def _probed(conn: psycopg.Connection, tmp_path: Path, files: _Files, name: str = "dem") -> str:
    _entry(conn, name, f"{name}.tif")
    _run(conn, tmp_path, files)
    return _block(conn, name)["version"]


def test_the_block_names_the_format_the_worker_found_not_the_guess_of_the_probe(
    conn: psycopg.Connection, tmp_path: Path
) -> None:
    """P3 (Otto 05.12.2026): a TIFF whose first directory lay beyond the 16 KB of the probe is `tiff_unread` in the job;
    the block carries the format of the opened file, which the badge of the search shows (F9)."""
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    conn.execute("UPDATE public.earthx_display_convert SET format = 'tiff_unread' WHERE dataset_id = 'dem'")
    _worker_done(conn, "dem", look={**LOOK, "format": "geotiff"})
    _run(conn, tmp_path, files)
    (values,) = _values(conn, "dem")
    assert values["format"] == "geotiff"
    assert _job(conn, "dem")["format"] == "tiff_unread", "the job keeps what the probe saw"


def test_a_passed_copy_is_taken_with_its_files_and_its_values(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    version = _probed(conn, tmp_path, files)
    assert _block(conn, "dem")["artifact"] is None and _values(conn, "dem") == []
    _worker_done(conn, "dem")
    files.asked.clear()
    run = _run(conn, tmp_path, files)
    assert files.asked == [("HEAD", "dem.tif")], "one HEAD: the job knows the way, nothing is read"
    block = _block(conn, "dem")
    assert (block["version"], block["artifact"], block["legend"], block["state"]) == (
        version, f"display/dem/{version}/", "style", "display_review")
    assert (block["min_zoom"], block["max_zoom"], block["west"], block["north"]) == (0, 13, 7.41, 46.99)
    (values,) = _values(conn, "dem")
    assert (values["version"], values["mode"], values["format"], values["bands"], values["data_type"]) == (
        version, "convert", "geotiff", 1, "uint16")
    assert (values["look"], values["rescale_min"], values["rescale_max"], values["unit"], values["nodata"]) == (
        "grey", 3.0, 800.0, "m", 0.0)
    assert (values["colormap"], values["classes"]) == (None, None)
    assert _job(conn, "dem")["confirmed_at"] is not None, "the worker may extend the copy"
    assert _check(conn, "dem") == ("passed", "ok")
    assert (run.converts[("convert", "confirmed")], run.converts[("convert", "taken")]) == (1, 1)
    assert run.deep[("raster-file", "passed", "ok")] == 1, "the sample takes the deep verdict of the job"
    assert run.decision == "pending" and run.file, "the first stack is the trial"
    assert run_numbers(run)["converts"] == [["convert", "confirmed", 1], ["convert", "taken", 1]]


def test_the_seconds_and_mb_of_a_job_are_counted_at_its_first_take_only(conn: psycopg.Connection, tmp_path: Path) -> None:
    """F7 of A14a: the run counts what a job cost when it takes its version, not again at the checks after."""
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    _worker_done(conn, "dem")
    run = _run(conn, tmp_path, files)
    assert run.convert_costs == {("raster-file", "convert"): [(4.5, 120.0)]}
    assert run_numbers(run)["convert_costs"] == [["raster-file", "convert", 1, [4.5, 4.5], [120.0, 120.0]]]
    assert "raster-file convert: 1; 4.5/4.5 s; 120/120 MB" in summary_text(run)
    conn.execute("UPDATE public.earthx_display_convert SET checked_at = now() - interval '31 days', confirmed_at = NULL")
    again = _run(conn, tmp_path, files)
    assert again.convert_costs == {}, "the same version is not counted twice"


def test_a_job_without_measures_is_counted_without_numbers(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    _worker_done(conn, "dem")
    conn.execute("UPDATE public.earthx_display_convert SET seconds = NULL, peak_mb = NULL")
    run = _run(conn, tmp_path, files)
    assert run_numbers(run)["convert_costs"] == [["raster-file", "convert", 1, None, None]]
    assert "raster-file convert: 1; – s; – MB" in summary_text(run)


def test_a_passed_direct_block_has_no_files(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    version = _probed(conn, tmp_path, files)
    _worker_done(conn, "dem", mode="direct", look={**LOOK, "mode": "direct"})
    run = _run(conn, tmp_path, files)
    assert (_block(conn, "dem")["version"], _block(conn, "dem")["artifact"]) == (version, None)
    assert _values(conn, "dem")[0]["mode"] == "direct"
    assert run.converts[("direct", "taken")] == 1 and _check(conn, "dem") == ("passed", "ok")


def test_a_colour_table_and_classes_are_kept(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000, "soil.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    _probed(conn, tmp_path, files, "soil")
    table = {"0": [0, 0, 0, 0], "1": [255, 0, 0, 255]}
    _worker_done(conn, "dem", look={**LOOK, "look": "colormap", "rescale_min": None, "rescale_max": None,
                                    "colormap": table})
    _worker_done(conn, "soil", look={**LOOK, "look": "classes", "rescale_min": None, "rescale_max": None,
                                     "classes": [1, 2, 7]})
    _run(conn, tmp_path, files)
    assert (_values(conn, "dem")[0]["look"], _values(conn, "dem")[0]["colormap"]) == ("colormap", table)
    assert (_values(conn, "soil")[0]["look"], _values(conn, "soil")[0]["classes"]) == ("classes", [1, 2, 7])


def test_the_deeper_verdict_of_the_job_is_the_one_of_the_sample(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    _worker_done(conn, "dem", deep=("failed", "empty"))
    run = _run(conn, tmp_path, files)
    assert _check(conn, "dem") == ("passed", "ok")
    assert run.deep[("raster-file", "failed", "empty")] == 1
    assert run.deferred["raster-file"] == 1, "an empty one deeper leaves the stack for the next run (A3b F15)"


def test_a_new_version_is_probed_whole_and_the_block_keeps_the_old_one(conn: psycopg.Connection,
                                                                      tmp_path: Path) -> None:
    """The last job read a COG in place; the file of the new version is in strips: its way and format are found again."""
    files = _Files({"dem.tif": 1_000_000})
    old = _probed(conn, tmp_path, files)
    _worker_done(conn, "dem", mode="direct", look={**LOOK, "mode": "direct"})
    conn.execute("UPDATE public.earthx_display_convert SET format = 'cog'")
    _run(conn, tmp_path, files)
    files.etag = '"e2"'
    files.sizes["dem.tif"] = 2_000_000
    files.asked.clear()
    # A new version replaces a job at most once a week (a file that dates itself now would ask at every run).
    assert _run(conn, tmp_path, files).converts[("convert", "requested")] == 0
    conn.execute("UPDATE public.earthx_display_convert SET checked_at = checked_at - interval '8 days'")
    run = _run(conn, tmp_path, files)
    assert files.asked.count(("HEAD", "dem.tif")) == 2 and files.asked.count(("GET", "dem.tif")) == 2, \
        "a new version is asked for its first 16 KB, in each run"
    assert run.converts[("convert", "requested")] == 1 and run.converts[("direct", "requested")] == 0
    job = _job(conn, "dem")
    assert (job["status"], job["version"], job["mode"], job["format"], job["source_bytes"]) == (
        "queued", job["version"], "convert", "geotiff", 2_000_000)
    assert job["version"] != old and job["outcome"] is None and job["look"] is None
    assert _block(conn, "dem")["version"] == old, "the old version serves until the new job passed"
    assert _check(conn, "dem") == ("unchecked", "convert_pending")
    assert [row["version"] for row in _values(conn, "dem")] == [old]


def test_the_values_of_a_block_follow_its_version(conn: psycopg.Connection, tmp_path: Path) -> None:
    """Review of PR 1: the row of `earthx_display_raster` is replaced with the version of the block, never beside it."""
    files = _Files({"dem.tif": 1_000_000})
    old = _probed(conn, tmp_path, files)
    _worker_done(conn, "dem")
    _run(conn, tmp_path, files)
    files.etag = '"e2"'
    conn.execute("UPDATE public.earthx_display_convert SET checked_at = checked_at - interval '8 days'")
    _run(conn, tmp_path, files)
    new = _job(conn, "dem")["version"]
    _worker_done(conn, "dem", look={**LOOK, "bands": 3, "data_type": "uint8", "look": "rgb", "rescale_min": None,
                                    "rescale_max": None})
    _run(conn, tmp_path, files)
    assert new != old and _block(conn, "dem")["version"] == new and _block(conn, "dem")["artifact"] == f"display/dem/{new}/"
    (values,) = _values(conn, "dem")
    assert (values["version"], values["look"], values["bands"]) == (new, "rgb", 3)
    assert conn.execute("SELECT version FROM public.earthx_display_check WHERE dataset_id = 'dem'").fetchone()[0] == new


@pytest.mark.parametrize(
    ("worker", "verdict"),
    [
        (lambda conn: _worker_done(conn, "dem", outcome="failed", check_reason="empty", deep=None), ("failed", "empty")),
        (lambda conn: _worker_done(conn, "dem", bounds=(5.0, 40.0, 6.0, 41.0)), ("failed", "outside_extent")),
    ],
)
def test_what_the_job_found_is_the_verdict_and_nothing_is_taken(conn: psycopg.Connection, tmp_path: Path, worker,
                                                                 verdict) -> None:
    files = _Files({"dem.tif": 1_000_000})
    version = _probed(conn, tmp_path, files)
    worker(conn)
    run = _run(conn, tmp_path, files)
    assert _check(conn, "dem") == verdict and run.decision is None, "nothing that failed is stacked"
    assert (_block(conn, "dem")["artifact"], _block(conn, "dem")["version"]) == (None, version)
    assert _values(conn, "dem") == [] and run.converts[("convert", "taken")] == 0


def test_a_guarded_result_is_not_taken(conn: psycopg.Connection, tmp_path: Path) -> None:
    """Rule 2: where the guard holds the results of a host, nothing of them goes into a block."""
    files = _Files({"dem.tif": 1_000_000, "dsm.tif": 1_000_000, "dtm.tif": 1_000_000})
    for name in ("dem", "dsm", "dtm"):
        _probed(conn, tmp_path, files, name)
    _worker_done(conn, "dem")
    _worker_done(conn, "dsm", outcome="failed", check_reason="empty", deep=None)
    _worker_done(conn, "dtm", outcome="failed", check_reason="empty", deep=None)
    rules = replace(RULES, guard_min_checked=2)
    run = run_display(conn, rules=rules, profiles=PROFILES, terms=TERMS, blocked=(), steering=Steering(), hosts={},
                      approvals=tmp_path, day=DAY, dry_run=False, open_gateway=_open(files))
    assert [group.key for group in run.groups if group.guarded]
    assert _check(conn, "dem") == ("passed", "ok"), "the result stays, it is only held back"
    assert _block(conn, "dem")["artifact"] is None and _values(conn, "dem") == []
    assert run.converts[("convert", "taken")] == 0


def test_take_passed_takes_only_what_the_guard_left_open(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    _worker_done(conn, "dem")
    _run(conn, tmp_path, files)
    row = read_converts(conn, ["dem"])["dem"]
    conn.execute("UPDATE public.earthx_listed_display SET artifact = NULL")
    conn.execute("UPDATE public.earthx_display_check SET guarded = true")
    now = datetime.now(UTC)
    assert not take_passed(conn, {"dem": row}, now) and _block(conn, "dem")["artifact"] is None
    conn.execute("UPDATE public.earthx_display_check SET guarded = false")
    assert dict(take_passed(conn, {"dem": row}, now)) == {("convert", "taken"): 1} and _block(conn, "dem")["artifact"] is not None
    conn.execute("UPDATE public.earthx_display_convert SET status = 'expired'")
    assert not take_passed(conn, {"dem": row}, now), "the job moved on meanwhile"


def test_a_job_the_table_of_the_values_refuses_is_not_taken_and_ends_no_run(conn: psycopg.Connection,
                                                                             tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    _worker_done(conn, "dem", look={**LOOK, "rescale_min": None, "rescale_max": None})  # grey needs a stretch (050)
    row = read_converts(conn, ["dem"])["dem"]
    assert take_convert(conn, "dem", row, datetime.now(UTC)) is False
    assert _block(conn, "dem")["artifact"] is None and _values(conn, "dem") == []
    conn.execute("UPDATE public.earthx_display_convert SET look = %s", (json.dumps({"look": "grey"}),))
    assert take_convert(conn, "dem", read_converts(conn, ["dem"])["dem"], datetime.now(UTC)) is False, "keys missing"
    with pytest.raises(ValueError):
        take_convert(conn, "dem", ConvertRow("v1", "convert", "queued", None, None, None), datetime.now(UTC))
    assert dict(take_passed(conn, {"dem": read_converts(conn, ["dem"])["dem"]}, datetime.now(UTC))) == {
        ("convert", "refused"): 1}, "a take the table refuses is counted, not lost"
    run = _run(conn, tmp_path, files)
    assert run.converts[("convert", "taken")] == 0 and run.converts[("convert", "refused")] == 1
    assert ["convert", "refused", 1] in run_numbers(run)["converts"]
    assert "convert refused 1" in summary_text(run)


def test_jobs_held_back_for_room_are_counted(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000, "dsm.tif": 900_000_000})
    _probed(conn, tmp_path, files)
    _probed(conn, tmp_path, files, "dsm")
    conn.execute("UPDATE public.earthx_display_convert SET reason = 'store_full' WHERE dataset_id = 'dsm'")
    run = _run(conn, tmp_path, files)
    assert run.converts[("all", "store_full")] == 1 and ["all", "store_full", 1] in run_numbers(run)["converts"]
    assert _check(conn, "dsm") == ("unchecked", "convert_pending"), "waiting for room is our backlog"
    assert not run.missed


def test_a_waiting_job_is_not_asked_again_and_a_missing_job_is_probed_whole(conn: psycopg.Connection,
                                                                           tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    version = _probed(conn, tmp_path, files)
    files.asked.clear()
    _run(conn, tmp_path, files)
    assert files.asked == [], "no HEAD while the job of the block's version waits"
    conn.execute("DELETE FROM public.earthx_display_convert")
    run = _run(conn, tmp_path, files)
    assert files.asked == [("HEAD", "dem.tif"), ("GET", "dem.tif")], "no job to take the way from: the whole probe"
    assert _job(conn, "dem")["version"] == version and run.converts[("convert", "requested")] == 1


def test_an_expired_copy_is_asked_for_again_with_its_last_way(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    version = _probed(conn, tmp_path, files)
    _worker_done(conn, "dem")
    _run(conn, tmp_path, files)
    conn.execute("UPDATE public.earthx_display_convert SET status = 'expired'")
    run = _run(conn, tmp_path, files)
    assert run.converts[("convert", "requested")] == 1
    assert (_job(conn, "dem")["status"], _job(conn, "dem")["version"]) == ("queued", version)
    assert _check(conn, "dem") == ("unchecked", "convert_pending")


@pytest.mark.parametrize("status", [404, 503])
def test_a_head_that_shows_no_file_is_the_verdict(conn: psycopg.Connection, tmp_path: Path, status: int) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    _worker_done(conn, "dem")

    original = files.head

    def head(url: str):
        files.asked.append(("HEAD", "dem.tif"))
        return GatewayResponse(status, {}, b"")

    files.head = head  # type: ignore[method-assign]
    _run(conn, tmp_path, files)
    assert _check(conn, "dem") == (("failed", "http_404") if status == 404 else ("unchecked", "http_503"))
    files.head = original  # type: ignore[method-assign]


def test_a_visible_copy_is_confirmed_before_its_files_run_out(conn: psycopg.Connection, tmp_path: Path) -> None:
    """Files live 30 days; the rotation of 30 days would always come too late (as for a vector block, review of A4)."""
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    _worker_done(conn, "dem")
    _run(conn, tmp_path, files)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()")
    conn.execute("UPDATE public.earthx_display_convert SET checked_at = now() - interval '21 days', confirmed_at = NULL")
    before = len(files.asked)
    run = _run(conn, tmp_path, files)
    assert len(files.asked) == before + 1 and run.converts[("convert", "confirmed")] == 1
    assert _job(conn, "dem")["confirmed_at"] is not None
    conn.execute("UPDATE public.earthx_display_convert SET checked_at = now() - interval '5 days', confirmed_at = NULL")
    before = len(files.asked)
    _run(conn, tmp_path, files)
    assert len(files.asked) == before, "a copy checked 5 days ago is not due"


def _ready(conn: psycopg.Connection, dataset_id: str) -> bool:
    """Whether a tile can be drawn of the raster block (the rule of the route, the allowlist, the search and A22)."""
    return conn.execute(
        f"SELECT {RASTER_READY.format(d='d')} FROM public.earthx_listed_display d WHERE d.dataset_id = %s AND d.kind = 'raster'",
        (dataset_id,),
    ).fetchone()[0]


def _direct_block(conn: psycopg.Connection, tmp_path: Path, files: _Files) -> str:
    """A block of a file read in place with its job done and taken (version 1 of the source). The state of the block is the
    one the run left (``display_review``): the rule that hides it is ``RASTER_READY``, which does not ask for it."""
    version = _probed(conn, tmp_path, files)
    _worker_done(conn, "dem", mode="direct", look={**LOOK, "mode": "direct"})
    _run(conn, tmp_path, files)
    assert _ready(conn, "dem") and _job(conn, "dem")["newer_version"] is None
    return version


def test_a_newer_version_within_the_week_hides_a_block_read_in_place_until_its_job_passed(
    conn: psycopg.Connection, tmp_path: Path,
) -> None:
    """F-A14b-3 (Otto, 20.12.2026; F4 = 1): the run may not replace the job yet, but GDAL reads the new file."""
    files = _Files({"dem.tif": 1_000_000})
    old = _direct_block(conn, tmp_path, files)
    files.etag = '"e2"'
    run = _run(conn, tmp_path, files)
    job = _job(conn, "dem")
    # ``kept`` counts by the way the probe of the new version found (a file in strips: ``convert``), ``held_newer`` by the
    # way of the job whose block it hides.
    assert run.converts[("direct", "held_newer")] == 1 and run.converts[("convert", "kept")] == 1
    assert job["version"] == old and job["newer_version"] not in (None, old) and job["newer_seen_at"] is not None
    assert job["status"] == "done", "the job and its result stay as they were"
    assert _block(conn, "dem")["version"] == old and not _ready(conn, "dem"), "hidden: GDAL would read an unchecked file"
    assert run_numbers(run)["converts"] == [["convert", "kept", 1], ["direct", "held_newer", 1]]
    # The next run sees it again and keeps the note (a note per run is no second block of work).
    newer = job["newer_version"]
    assert _run(conn, tmp_path, files).converts[("direct", "held_newer")] == 1
    assert (_job(conn, "dem")["newer_version"], _ready(conn, "dem")) == (newer, False)
    # A week after the last job it is asked for: the note goes, the block stays hidden until that version passed (F4).
    conn.execute("UPDATE public.earthx_display_convert SET checked_at = checked_at - interval '8 days'")
    run = _run(conn, tmp_path, files)
    job = _job(conn, "dem")
    assert run.converts[("convert", "requested")] == 1 and ("direct", "held_newer") not in run.converts
    assert (job["version"], job["status"], job["newer_version"], job["newer_seen_at"]) == (newer, "queued", None, None)
    assert _block(conn, "dem")["version"] == old and not _ready(conn, "dem")
    _worker_done(conn, "dem")
    _run(conn, tmp_path, files)
    assert _block(conn, "dem")["version"] == newer and _ready(conn, "dem"), "shown again once the new version passed"


def test_a_source_that_names_the_version_of_the_job_again_ends_the_hold(conn: psycopg.Connection,
                                                                        tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _direct_block(conn, tmp_path, files)
    files.etag = '"e2"'
    _run(conn, tmp_path, files)
    assert not _ready(conn, "dem")
    files.etag = '"e1"'
    run = _run(conn, tmp_path, files)
    assert run.converts[("direct", "confirmed")] == 1 and ("direct", "held_newer") not in run.converts
    assert _job(conn, "dem")["newer_version"] is None and _ready(conn, "dem")


def test_the_hold_follows_the_newest_version_seen(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _direct_block(conn, tmp_path, files)
    files.etag = '"e2"'
    _run(conn, tmp_path, files)
    first = _job(conn, "dem")["newer_version"]
    files.etag = '"e3"'
    _run(conn, tmp_path, files)
    assert _job(conn, "dem")["newer_version"] not in (None, first), "the version the job will ask for is the latest"


def test_a_copy_is_never_hidden_for_a_newer_version(conn: psycopg.Connection, tmp_path: Path) -> None:
    """Not for the copies of ``display/`` (Otto, 20.12.2026): they are ours and stay until the new job passed."""
    files = _Files({"dem.tif": 1_000_000})
    old = _probed(conn, tmp_path, files)
    _worker_done(conn, "dem")
    _run(conn, tmp_path, files)
    assert _ready(conn, "dem")
    files.etag = '"e2"'
    run = _run(conn, tmp_path, files)
    assert run.converts[("convert", "kept")] == 1 and not any(way == "held_newer" for _, way in run.converts)
    assert _job(conn, "dem")["newer_version"] is None and _ready(conn, "dem")
    assert _block(conn, "dem")["version"] == old


def _visible(conn: psycopg.Connection) -> None:
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()")


def _age_check(conn: psycopg.Connection, days: int) -> None:
    conn.execute("UPDATE public.earthx_display_check SET checked_at = checked_at - make_interval(days => %s)", (days,))


def test_a_visible_block_read_in_place_is_asked_once_in_seven_days(conn: psycopg.Connection, tmp_path: Path) -> None:
    """QS-6, F-A14b-3 (Otto, 22.12.2026): not only at the rotation of a month; only a HEAD, at most once a week."""
    files = _Files({"dem.tif": 1_000_000})
    _direct_block(conn, tmp_path, files)
    _visible(conn)
    files.asked.clear()
    assert ("all", "head_visible") not in _run(conn, tmp_path, files).converts and files.asked == []
    _age_check(conn, 6)
    assert _run(conn, tmp_path, files).converts[("all", "head_visible")] == 0 and files.asked == []
    _age_check(conn, 2)
    run = _run(conn, tmp_path, files)
    assert files.asked == [("HEAD", "dem.tif")], "one HEAD, no read of the file: the version is the same"
    assert run.converts[("all", "head_visible")] == 1 and ("all", "head_left") not in run.converts
    assert _job(conn, "dem")["newer_version"] is None and _ready(conn, "dem") and _check(conn, "dem") == ("passed", "ok")
    files.asked.clear()
    _run(conn, tmp_path, files)
    assert files.asked == [], "the check is as new as the HEAD: the next week"


def test_a_visible_copy_is_not_asked_before_the_rotation(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    _worker_done(conn, "dem")
    _run(conn, tmp_path, files)
    _visible(conn)
    _age_check(conn, 8)
    files.asked.clear()
    run = _run(conn, tmp_path, files)
    assert files.asked == [] and ("all", "head_visible") not in run.converts


def test_the_heads_of_visible_blocks_have_the_budget_of_the_run(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _direct_block(conn, tmp_path, files)
    _visible(conn)
    _age_check(conn, 8)
    files.asked.clear()
    run = _run(conn, tmp_path, files, minutes=0)
    assert files.asked == [] and run.converts[("all", "head_left")] == 1 and ("all", "head_visible") not in run.converts
    assert _check(conn, "dem") == ("passed", "ok"), "nothing was recorded: the block stays due for the next run"
    run = _run(conn, tmp_path, files)
    assert run.converts[("all", "head_visible")] == 1 and files.asked == [("HEAD", "dem.tif")]
    assert run_numbers(run)["converts"] == [["all", "head_visible", 1], ["direct", "confirmed", 1], ["direct", "taken", 1]]


def test_a_visible_direct_block_whose_file_changed_is_hidden_at_the_next_head(conn: psycopg.Connection,
                                                                             tmp_path: Path) -> None:
    """Direct to direct: the file of the new version is a COG again, the job keeps its way, and the old version is not
    shown meanwhile; a week after the last job it is asked for and the block comes back once that version passed."""
    files = _Files({"dem.tif": 1_000_000}, body=COG)
    old = _probed(conn, tmp_path, files)
    assert _jobs(conn)[0][1] == "direct", "the probe reads this file in place"
    _worker_done(conn, "dem", mode="direct", look={**LOOK, "mode": "direct"})
    _run(conn, tmp_path, files)
    _visible(conn)
    assert _ready(conn, "dem")
    files.etag = '"e2"'
    _age_check(conn, 8)
    run = _run(conn, tmp_path, files)
    job = _job(conn, "dem")
    assert run.converts[("all", "head_visible")] == 1
    assert (run.converts[("direct", "kept")], run.converts[("direct", "held_newer")]) == (1, 1)
    assert job["newer_version"] not in (None, old) and job["version"] == old and job["status"] == "done"
    assert _block(conn, "dem")["state"] == "display_visible" and not _ready(conn, "dem")
    newer = job["newer_version"]
    conn.execute("UPDATE public.earthx_display_convert SET checked_at = checked_at - interval '8 days'")
    run = _run(conn, tmp_path, files)
    job = _job(conn, "dem")
    assert run.converts[("direct", "requested")] == 1
    assert (job["version"], job["mode"], job["status"], job["newer_version"]) == (newer, "direct", "queued", None)
    assert not _ready(conn, "dem")
    _worker_done(conn, "dem", mode="direct", look={**LOOK, "mode": "direct"})
    _run(conn, tmp_path, files)
    assert _block(conn, "dem")["version"] == newer and _ready(conn, "dem")


def test_a_failed_job_of_the_same_version_notes_nothing(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _direct_block(conn, tmp_path, files)
    conn.execute("UPDATE public.earthx_display_convert SET status = 'failed', reason = 'convert_timeout'")
    run = _run(conn, tmp_path, files)
    assert not any(way == "held_newer" for _, way in run.converts)
    assert _job(conn, "dem")["newer_version"] is None


def test_note_newer_takes_only_a_direct_job_and_only_another_version(conn: psycopg.Connection) -> None:
    _entry(conn, "dem", "dem.tif")
    assert note_newer(conn, "dem", "v0000002") is False, "no job"
    asked = {"profile": "raster-file", "source": "https://data.example.org/dem/dem.tif", "host": "data.example.org",
             "mode": "direct", "format_": "cog", "size": 1000}
    request_convert(conn, "dem", version="v0000001", **asked)
    assert note_newer(conn, "dem", "v0000001") is False, "the version of the job itself"
    assert note_newer(conn, "dem", "v0000002") is True
    assert note_newer(conn, "dem", "v0000003") is True
    assert conn.execute("SELECT newer_version FROM public.earthx_display_convert").fetchone() == ("v0000003",)
    conn.execute("UPDATE public.earthx_display_convert SET newer_version = NULL, newer_seen_at = NULL, mode = 'convert'")
    assert note_newer(conn, "dem", "v0000002") is False, "a copy of ours"
    assert conn.execute("SELECT newer_version FROM public.earthx_display_convert").fetchone() == (None,)


def test_note_newer_never_touches_a_job_the_worker_runs(conn: psycopg.Connection) -> None:
    """The step runs in one long transaction: a statement on a running row would hold the worker's heartbeat until it ends."""
    _entry(conn, "dem", "dem.tif")
    request_convert(conn, "dem", version="v0000001", profile="raster-file", source="https://data.example.org/dem/dem.tif",
                    host="data.example.org", mode="direct", format_="cog", size=1000)
    assert note_newer(conn, "dem", "v0000002") is True, "a queued job may take the note: the block is hidden anyway"
    conn.execute("UPDATE public.earthx_display_convert SET newer_version = NULL, newer_seen_at = NULL,"
                 " status = 'running', worker = 'w', claim = gen_random_uuid(), lease_until = now() + interval '1 min'")
    assert note_newer(conn, "dem", "v0000003") is False
    assert conn.execute("SELECT newer_version FROM public.earthx_display_convert").fetchone() == (None,)


@pytest.mark.parametrize("sets", [
    "newer_version = 'v0000002', newer_seen_at = NULL",
    "newer_version = NULL, newer_seen_at = now()",
    "newer_version = 'V 2', newer_seen_at = now()",
    "newer_version = 'abc', newer_seen_at = now()",
], ids=["no time", "no version", "bad characters", "too short"])
def test_the_table_refuses_a_note_that_is_not_one(conn: psycopg.Connection, sets: str) -> None:
    _entry(conn, "dem", "dem.tif")
    request_convert(conn, "dem", version="v0000001", profile="raster-file", source="https://data.example.org/dem/dem.tif",
                    host="data.example.org", mode="direct", format_="cog", size=1000)
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute(f"UPDATE public.earthx_display_convert SET {sets}")


def test_a_direct_block_is_confirmed_by_the_rotation_only(conn: psycopg.Connection, tmp_path: Path) -> None:
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    _worker_done(conn, "dem", mode="direct", look={**LOOK, "mode": "direct"})
    _run(conn, tmp_path, files)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()")
    conn.execute("UPDATE public.earthx_display_convert SET checked_at = now() - interval '21 days', confirmed_at = NULL")
    before = len(files.asked)
    _run(conn, tmp_path, files)
    assert len(files.asked) == before, "it has no files to run out"


def _written(path: Path, array: np.ndarray, **options: object) -> Path:
    with rasterio.open(path, "w", driver="GTiff", height=array.shape[1], width=array.shape[2], count=array.shape[0],
                       dtype=array.dtype, crs="EPSG:4326", transform=from_origin(8, 50, 0.001, 0.001), **options) as out:
        out.write(array)
    return path


def _surface() -> np.ndarray:
    rows, cols = np.mgrid[0:400, 0:500]
    return (np.sin(cols / 50) + np.cos(rows / 40) + 2.0)[None].astype("float32")


@pytest.mark.parametrize(
    ("array", "options", "look"),
    [
        (_surface(), {}, "grey"),
        ((np.stack([_surface()[0], _surface()[0] * 2, _surface()[0] * 3]) * 40).astype("uint8"), {}, "rgb"),
        (((_surface()[0] * 2).astype("uint8") % 5)[None] + 1, {}, "classes"),
    ],
    ids=["grey", "rgb", "classes"],
)
def test_what_the_real_core_writes_is_what_the_step_takes(conn: psycopg.Connection, tmp_path: Path, array, options,
                                                         look: str) -> None:
    """The coupling of the worker and the step: the result of `run_convert`, as `finish_done` keeps it in 049, goes
    through the CHECKs of 042 and 050 untouched."""
    files = _Files({"dem.tif": 1_000_000})
    _probed(conn, tmp_path, files)
    source = _written(tmp_path / "source.tif", array, **options)
    work = tmp_path / "work"
    work.mkdir()
    (work / "job.json").write_text(json.dumps({"dataset_id": "dem", "source": "https://data.example.org/dem/dem.tif",
                                               "mode": "convert", "format": "geotiff", "max_bytes": 2 * 1024**3}))

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str]:
        target.write_bytes(source.read_bytes())
        return target.stat().st_size, "image/tiff"

    result = run_convert(work, fetch=fetch, open_remote=lambda url: pytest.fail("a copy reads nothing in place"))
    assert result["outcome"] == "passed" and result["raster"]["look"] == look
    conn.execute(
        "UPDATE public.earthx_display_convert SET status = 'done', outcome = 'passed', check_reason = 'ok',"
        " west = %s, south = %s, east = %s, north = %s, min_zoom = %s, max_zoom = %s, look = %s, checked_at = now()",
        (*result["bounds"], result["min_zoom"], result["max_zoom"],
         json.dumps({**result["raster"], **result["look_data"]})),
    )
    assert take_convert(conn, "dem", read_converts(conn, ["dem"])["dem"], datetime.now(UTC)) is True
    (values,) = _values(conn, "dem")
    assert (values["look"], values["bands"], values["data_type"]) == (look, array.shape[0], str(array.dtype))
    assert (values["colormap"] is not None, values["classes"] is not None) == (False, look == "classes")
    assert (values["rescale_min"] is not None) == (look == "grey")
