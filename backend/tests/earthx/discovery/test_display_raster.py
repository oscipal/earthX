"""The step's side of a raster block (A14 §4.5, §5.3, §5.4): the order of the jobs, the size classes, the verdict from the
job and from the ``HEAD``, and what the step does with the job."""

from __future__ import annotations

import pytest

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_converts import ConvertRow
from earthx.catalog.display_tiles import BlockAddress
from earthx.discovery.display_probe import Draft, Note, RasterDraft
from earthx.discovery.display_raster import by_size, needs_head, raster_verdict, size_class
from earthx.discovery.display_vector import MIN_SHARE_INSIDE

HREF = "https://x.example.org/d.tif"
BOX = (11.0, 48.0, 12.0, 49.0)


def _block(bounds=BOX, version: str = "v1", extent=None) -> DueBlock:
    address = BlockAddress(DisplayKind.RASTER, HREF, version, legend="style", bounds=extent)
    return DueBlock("src.dem", "src", "raster-file", address, bounds, "display_review")


BLOCK = _block()
FOUND = Draft(BlockAddress(DisplayKind.RASTER, HREF, "v1", legend="style"), raster=RasterDraft("convert", "geotiff", 5))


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


def _row(status: str = "done", **values) -> ConvertRow:
    row = dict(version="v1", mode="convert", status=status, reason=None, outcome="passed", check_reason="ok",
               bounds=(11.2, 48.2, 11.8, 48.8), min_zoom=0, max_zoom=12, look={"look": "grey"}, format="geotiff")
    if status in ("queued", "running", "failed", "expired"):
        row.update(outcome=None, check_reason=None, bounds=None, min_zoom=None, max_zoom=None, look=None)
    return ConvertRow(**{**row, **values})


@pytest.mark.parametrize(
    ("found", "row", "outcome", "reason", "action"),
    [
        (Note("host_resting"), None, "unchecked", "host_resting", "none"),
        (Note("http_503"), None, "unchecked", "http_503", "none"),
        (Note("http_404"), _row(), "failed", "http_404", "none"),
        (Note("landing_page"), _row(), "failed", "landing_page", "none"),
        (Note("not_raster", ("pdf",)), _row(), "failed", "not_raster", "none"),
        (Note("too_large"), _row(), "failed", "too_large", "none"),
        (Note("crawl_delay"), _row(), "failed", "crawl_delay", "none"),
        (FOUND, None, "unchecked", "convert_pending", "request"),
        (FOUND, _row(version="v0"), "unchecked", "convert_pending", "request"),
        (FOUND, _row("expired"), "unchecked", "convert_pending", "request"),
        (FOUND, _row("queued"), "unchecked", "convert_pending", "none"),
        (FOUND, _row("running"), "unchecked", "convert_pending", "none"),
        (FOUND, _row("failed", reason="crs_unknown"), "failed", "crs_unknown", "none"),
        (FOUND, _row("failed", reason="store_full"), "failed", "store_full", "none"),
        (FOUND, _row("failed", reason="memory_limit"), "unchecked", "memory_limit", "request"),
        (FOUND, _row("failed", reason="http_5xx"), "unchecked", "http_5xx", "request"),
        (FOUND, _row("failed", reason="lease_lost"), "unchecked", "lease_lost", "request"),
        (FOUND, _row(outcome="failed", check_reason="empty"), "failed", "empty", "none"),
        (FOUND, _row(bounds=(30.0, 10.0, 31.0, 11.0)), "failed", "outside_extent", "confirm"),
        (FOUND, _row(), "passed", "ok", "take"),
        (FOUND, _row(mode="direct"), "passed", "ok", "take"),
    ],
)
def test_the_verdict_and_what_the_step_does_with_the_job(found, row, outcome, reason, action) -> None:
    verdict, done = raster_verdict(BLOCK, found, row)
    assert (verdict.outcome, verdict.reason, done) == (outcome, reason, action)


def test_a_pass_keeps_its_margin_and_a_block_without_extent_takes_the_data_first() -> None:
    verdict, _ = raster_verdict(BLOCK, FOUND, _row())
    assert verdict.margin == pytest.approx(1.0 - MIN_SHARE_INSIDE)
    verdict, action = raster_verdict(_block(bounds=None), FOUND, _row())
    assert (verdict.outcome, verdict.reason, action) == ("unchecked", "extent_pending", "take")


def test_a_block_that_knows_its_data_but_the_entry_no_extent_is_a_note() -> None:
    verdict, action = raster_verdict(_block(bounds=None, extent=BOX), FOUND, _row())
    assert (verdict.outcome, verdict.reason, action) == ("noted", "no_extent", "none")


def test_a_waiting_job_of_the_blocks_version_needs_no_head() -> None:
    assert not needs_head(BLOCK, _row("queued")) and not needs_head(BLOCK, _row("running"))
    assert needs_head(BLOCK, _row("queued", version="v0")), "a job of another version does not wait for this block"
    assert needs_head(BLOCK, None) and needs_head(BLOCK, _row()) and needs_head(BLOCK, _row("failed"))
