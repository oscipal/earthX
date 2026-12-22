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


def _hosted(host: str, n: int) -> DueBlock:
    address = BlockAddress(DisplayKind.TABLE, f"https://{host}/t{n}.csv", "v1", legend="style")
    return DueBlock(f"src.{host}.{n}", "src", "table-file", address, BOX, "display_review")


def _heads(blocks, delays, *, deadline: float = float("inf"), parallel: int = 1, read_with_first: bool = False):
    import asyncio
    import time

    from earthx.catalog.display_profiles import read_display_profiles
    from earthx.discovery.display_fetch import Answer
    from earthx.discovery.display_table import TableTurns, head_tables

    asked: list[tuple[str, float]] = []
    start = time.monotonic()

    known = {} if read_with_first else delays

    async def fetch(href: str, **_: object) -> Answer:
        asked.append((href.split("/")[2], time.monotonic() - start))
        known.update(delays)  # the gateway reads robots.txt with the first request of a host
        return Answer(200, "text/csv", b"", {"etag": '"1"', "content-length": "100"})

    turns = TableTurns(time.monotonic, lambda host: known.get(host, 0.0))
    found = asyncio.run(head_tables(blocks, read_display_profiles()["table-file"], fetch,
                                    deadline=start + deadline, clock=time.monotonic,
                                    crawl_delay=lambda host: known.get(host, 0.0), max_crawl_delay=30.0,
                                    parallel=parallel, turns=turns))
    return found, asked, turns


def test_a_host_that_waits_out_its_crawl_delay_holds_no_place_of_the_other_hosts() -> None:
    # F44: one parallel place; the slow host's second table waits its 0.4 s outside it, the fast host goes meanwhile.
    blocks = [_hosted("slow.example.org", 1), _hosted("slow.example.org", 2), _hosted("fast.example.org", 1)]
    found, asked, turns = _heads(blocks, {"slow.example.org": 0.4})
    assert all(isinstance(answer, Draft) for answer in found.values()) and len(found) == 3
    order = [host for host, _ in asked]
    assert order.index("fast.example.org") < 2, "the fast host waited for the slow one"
    slow = [t for host, t in asked if host == "slow.example.org"]
    assert slow[1] - slow[0] >= 0.4, "never sooner than robots.txt asks"
    assert turns.left == 0


def test_a_table_whose_turn_comes_after_the_budget_is_left_for_the_next_run_without_a_note() -> None:
    blocks = [_hosted("slow.example.org", 1), _hosted("slow.example.org", 2)]
    found, asked, turns = _heads(blocks, {"slow.example.org": 5.0}, deadline=1.0)
    assert len(asked) == 1 and len(found) == 1, "the second is not asked and gets no note"
    assert turns.left == 1


def test_above_the_bound_a_host_is_put_off_after_its_first_table_without_waiting() -> None:
    blocks = [_hosted("far.example.org", n) for n in (1, 2, 3)]
    found, asked, _ = _heads(blocks, {"far.example.org": 45.0}, read_with_first=True)
    assert len(asked) == 1, "only the first request, which read the robots.txt"
    assert {a.reason for a in found.values()} == {"crawl_delay"}
    assert all(a.detail == ("delay:45",) for a in found.values())
