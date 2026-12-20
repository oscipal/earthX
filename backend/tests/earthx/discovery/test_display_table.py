"""The step's side of a table block (A21c PR 2; plan §8.4, F32, F41): the verdict from the import and from the ``HEAD``,
and what the step does with the import."""

from __future__ import annotations

import pytest

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.table_imports import TableRow
from earthx.discovery.display_probe import Draft, Note
from earthx.discovery.display_table import PENDING, needs_head, table_verdict

HREF = "https://stat.example.org/t.csv"
BOX = (11.0, 48.0, 12.0, 49.0)
BUILT = frozenset({("de-municipality", "2025-12-31")})


def _block(bounds=BOX, extent=None) -> DueBlock:
    address = BlockAddress(DisplayKind.TABLE, HREF, "v1", legend="style", bounds=extent)
    return DueBlock("src.t", "src", "table-file", address, bounds, "display_review")


FOUND = Draft(BlockAddress(DisplayKind.TABLE, HREF, "v1", legend="style"))


def _row(**values: object) -> TableRow:
    base = {"version": "v1", "status": "done", "reason": None, "outcome": "passed", "check_reason": "ok",
            "bounds": (11.2, 48.2, 11.8, 48.8), "boundary_set": "de-municipality", "boundary_stand": "2025-12-31"}
    return TableRow(**{**base, **values})  # type: ignore[arg-type]


def test_a_passed_import_inside_the_extent_with_a_built_set_is_taken() -> None:
    verdict, action = table_verdict(_block(), FOUND, _row(), BUILT)
    assert (verdict.outcome, verdict.reason, action) == ("passed", "ok", "take")


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        (None, (PENDING, "request")),
        (_row(version="v0"), (PENDING, "request")),
        (_row(status="expired"), (PENDING, "request")),
        (_row(status="queued"), (PENDING, "none")),
        (_row(status="running"), (PENDING, "none")),
    ],
)
def test_without_a_done_import_of_the_version_the_block_waits(row, expected) -> None:
    assert table_verdict(_block(), FOUND, row, BUILT) == expected


def test_a_failure_of_the_run_is_asked_again_and_one_of_the_table_is_a_finding() -> None:
    verdict, action = table_verdict(_block(), FOUND, _row(status="failed", reason="host_resting"), BUILT)
    assert (verdict.outcome, action) == ("unchecked", "request")
    verdict, action = table_verdict(_block(), FOUND, _row(status="failed", reason="not_a_table"), BUILT)
    assert (verdict.outcome, verdict.reason, action) == ("failed", "not_a_table", "none")


@pytest.mark.parametrize("reason", ["keys_unmatched", "key_breakdown", "values_sparse", "sample_differs"])
def test_a_failed_check_of_the_import_is_a_failure_without_a_file_to_keep(reason: str) -> None:
    row = _row(outcome="failed", check_reason=reason, bounds=None, boundary_set=None, boundary_stand=None)
    verdict, action = table_verdict(_block(), FOUND, row, BUILT)
    assert (verdict.outcome, verdict.reason, action) == ("failed", reason, "none")


def test_a_set_that_is_no_longer_built_fails_and_keeps_the_file() -> None:
    verdict, action = table_verdict(_block(), FOUND, _row(boundary_stand="2024-12-31"), BUILT)
    assert (verdict.outcome, verdict.reason, action) == ("failed", "boundary_gone", "confirm")


def test_areas_outside_the_extent_of_the_entry_fail() -> None:
    verdict, action = table_verdict(_block(), FOUND, _row(bounds=(6.0, 53.0, 7.0, 54.0)), BUILT)
    assert (verdict.outcome, verdict.reason, action) == ("failed", "outside_extent", "confirm")


def test_without_an_extent_the_block_first_learns_its_own() -> None:
    assert table_verdict(_block(bounds=None), FOUND, _row(), BUILT)[1] == "take"
    assert table_verdict(_block(bounds=None), FOUND, _row(), BUILT)[0].reason == "extent_pending"
    verdict, action = table_verdict(_block(bounds=None, extent=BOX), FOUND, _row(), BUILT)
    assert (verdict.outcome, verdict.reason, action) == ("noted", "no_extent", "none")


def test_a_note_of_the_head_is_a_failure_unless_it_is_no_answer() -> None:
    assert table_verdict(_block(), Note("http_404"), _row(), BUILT) == (table_verdict(
        _block(), Note("http_404"), None, BUILT))
    verdict, action = table_verdict(_block(), Note("http_404"), _row(), BUILT)
    assert (verdict.outcome, verdict.reason, action) == ("failed", "http_404", "none")
    verdict, _ = table_verdict(_block(), Note("timeout"), _row(), BUILT)
    assert verdict.outcome == "unchecked"


def test_a_waiting_import_of_the_version_needs_no_head() -> None:
    assert not needs_head(_block(), _row(status="queued"))
    assert needs_head(_block(), _row(status="queued", version="v0"))
    assert needs_head(_block(), _row()) and needs_head(_block(), None)
