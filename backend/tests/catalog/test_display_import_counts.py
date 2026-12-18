"""The imports of feature services per host as numbers (A4b F14): states, failures, pages, gaps, duplicates, dropped."""

from __future__ import annotations

from earthx.catalog.display_imports import count_service_rows


def test_the_imports_of_a_host_are_counted_by_state_and_failure_with_the_sums_of_their_numbers() -> None:
    rows = [
        ("a.example.org", "done", None, ["pages:3", "read:250", "matched:250", "dup:0", "dropped:4"]),
        ("a.example.org", "done", None, ["pages:2", "read:100", "matched:100"]),
        ("a.example.org", "failed", "truncated", ["pages:5", "read:400", "matched:500"]),
        ("a.example.org", "failed", "paging_unstable", ["pages:2", "read:200", "matched:600", "dup:3"]),
        ("a.example.org", "queued", None, None),
        ("b.example.org", "failed", None, []),
        ("", "running", None, ["pages:1"]),
    ]
    counts = count_service_rows(rows)
    assert counts["a.example.org"] == {
        "done": 2, "failed:truncated": 1, "failed:paging_unstable": 1, "queued": 1, "pages": 12, "read": 950,
        "matched": 1450, "dup": 3, "dropped": 4, "gap": 100,
    }
    assert counts["b.example.org"] == {"failed:import_failed": 1}
    assert counts["unknown"] == {"running": 1, "pages": 1}, "a row without a host is no host"


def test_a_gap_is_only_counted_where_both_numbers_were_and_never_below_zero() -> None:
    counts = count_service_rows([
        ("a.example.org", "failed", "truncated", ["matched:90"]),
        ("a.example.org", "done", None, ["read:50", "matched:40"]),
    ])
    assert counts["a.example.org"]["gap"] == 0


def test_items_that_are_no_numbers_of_the_import_are_not_counted() -> None:
    counts = count_service_rows([
        ("a.example.org", "failed", "robots", ["rule:root", "pages:x", "read:-3", "ext:.gdb", "pages:2"]),
    ])
    assert counts["a.example.org"] == {"failed:robots": 1, "pages": 2}


def test_an_import_that_stopped_at_duplicates_has_no_gap_and_a_unicode_digit_is_no_number() -> None:
    counts = count_service_rows([
        ("a.example.org", "failed", "paging_unstable", ["pages:2", "read:200", "matched:600", "dup:3"]),
        ("a.example.org", "failed", "robots", ["pages:\u00b2", "read:\u0663"]),
    ])
    assert counts["a.example.org"] == {"failed:paging_unstable": 1, "failed:robots": 1, "pages": 2, "read": 200,
                                       "matched": 600, "dup": 3}
