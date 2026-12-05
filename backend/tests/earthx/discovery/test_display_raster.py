"""The step's side of a raster block (A14 §4.5, §5.3): the order of the jobs, the size classes and the verdict."""

from __future__ import annotations

import pytest

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_converts import ConvertRow
from earthx.catalog.display_tiles import BlockAddress
from earthx.discovery.display_check import Verdict
from earthx.discovery.display_probe import RasterDraft
from earthx.discovery.display_raster import PENDING, by_size, check_rasters, raster_verdict, size_class

BLOCK = DueBlock("src.dem", "src", "raster-file", BlockAddress(DisplayKind.RASTER, "https://x.example.org/d.tif", "v1"),
                 None, "display_review")


def _draft(size: int | None) -> RasterDraft:
    return RasterDraft("convert", "geotiff", size)


def test_the_jobs_of_a_run_go_smallest_first_and_without_a_size_last() -> None:
    """F13 (Otto, 03.12.2026); equal sizes keep the order of the queue."""
    drafts = [("big", _draft(10**9)), ("none", _draft(None)), ("small", _draft(5)), ("tie", _draft(5)),
              ("zero", _draft(0))]
    assert [name for name, _ in by_size(drafts)] == ["zero", "small", "tie", "big", "none"]
    assert by_size([]) == []


@pytest.mark.parametrize(
    ("size", "name"),
    [(None, "unknown"), (0, "a <10 MB"), (9_999_999, "a <10 MB"), (10**7, "b 10-100 MB"), (10**9, "d 1-2 GB"),
     (2 * 10**9, "e >2 GB")],
)
def test_size_classes_are_those_of_a14_bestand(size: int | None, name: str) -> None:
    assert size_class(size) == name


def _row(status: str, reason: str | None = None, version: str = "v1") -> ConvertRow:
    return ConvertRow(version, "convert", status, reason, None, None)


@pytest.mark.parametrize(
    ("row", "verdict"),
    [
        (None, PENDING),
        (_row("queued"), PENDING),
        (_row("running"), PENDING),
        (_row("done"), PENDING),
        (_row("expired"), PENDING),
        (_row("failed", "empty", version="v0"), PENDING),
        (_row("failed", "empty"), Verdict("failed", "empty")),
        (_row("failed", "crs_unknown"), Verdict("failed", "crs_unknown")),
        (_row("failed", "memory_limit"), Verdict("unchecked", "memory_limit")),
        (_row("failed", "http_503"), Verdict("unchecked", "http_503")),
    ],
)
def test_the_verdict_comes_from_the_job_of_the_blocks_version(row: ConvertRow | None, verdict: Verdict) -> None:
    assert raster_verdict(BLOCK, row) == verdict


def test_every_due_raster_block_gets_a_check() -> None:
    checks = check_rasters([BLOCK], {})
    assert checks["src.dem"].verdict == PENDING
