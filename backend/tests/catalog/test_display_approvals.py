"""The approval files of the display way and the choice of the sample and the rules of a stack (adr/0039 §8.4; A2
plan §6.4, F3, F4, F7)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from earthx.catalog.approvals import load_approvals
from earthx.catalog.display import DisplayRules
from earthx.catalog.display_approvals import (
    DISPLAY_APPROVALS_DIR,
    dump_display_approval,
    next_stem,
    read_display_approvals,
    stack_fingerprint,
)
from earthx.catalog.display_checks import StackRow
from earthx.catalog.entry_files import EntryFileError
from earthx.discovery.display_check import Verdict
from earthx.discovery.display_run import choose_sample, decide_stack, deferred_by_sample

RULES = DisplayRules(paid_offer=False)
SAMPLE = [{"dataset_id": "src.a", "profile": "map-wms", "why": "new_host",
           "check": {"outcome": "passed", "reason": "ok"}}]


def _document(**changes: object) -> dict:
    return {"created_on": date(2026, 12, 1), "run": 1, "entries": 3, "sources": {"src": 2, "other": 1},
            "fingerprint": "a" * 64, "decision": "approved", "decided_on": date(2026, 12, 1), "decided_by": "rules",
            "revoked_on": None, "reasons": [], "sample": SAMPLE, **changes}


def _write(folder: Path, name: str = "2026-12-01-1", **changes: object) -> Path:
    path = folder / f"{name}.yaml"
    path.write_text(dump_display_approval(_document(**changes)), encoding="utf-8")
    return path


def test_a_file_written_by_a_run_reads_back(tmp_path: Path) -> None:
    _write(tmp_path)
    _write(tmp_path, "2026-12-01-2", run=2, decision="pending", decided_on=None, decided_by=None,
           reasons=["Probelauf"])
    (tmp_path / "README.md").write_text("x", encoding="utf-8")
    first, second = read_display_approvals(tmp_path)
    assert (first.stem, first.in_force, first.sources) == ("2026-12-01-1", True, {"src": 2, "other": 1})
    assert (second.decision, second.in_force) == ("pending", False)
    assert next_stem(tmp_path, date(2026, 12, 1)) == "2026-12-01-3"
    assert next_stem(tmp_path, date(2026, 12, 2)) == "2026-12-02-1"
    assert next_stem(tmp_path, date(2026, 12, 1), {"2026-12-01-5", "2026-11-30-9"}) == "2026-12-01-6"


def test_the_files_of_the_checkout_load() -> None:
    # Every file a harvest run commits must load here too, whatever is there (no count: the runs add files).
    assert all(a.stem for a in read_display_approvals(DISPLAY_APPROVALS_DIR))


@pytest.mark.parametrize(
    ("name", "changes", "match"),
    [
        ("2026-12-01", {}, "<day>-<n>.yaml"),
        ("desktop", {}, "only <day>-<n>.yaml"),
        ("2026-12-01-1", {"run": True}, "<created_on>-<run>"),
        ("2026-12-01-1", {"sources": {"src": True, "other": 2}, "entries": 3}, "sources counts"),
        ("2026-12-01-1", {"revoked_on": date(2026, 11, 30)}, "revoked_on lies on or after"),
        ("2026-12-02-1", {}, "<created_on>-<run>"),
        ("2026-12-01-1", {"entries": 4}, "sources counts"),
        ("2026-12-01-1", {"fingerprint": "A" * 64}, "fingerprint"),
        ("2026-12-01-1", {"decision": "maybe"}, "decision is"),
        ("2026-12-01-1", {"decided_on": None}, "decided_on and decided_by"),
        ("2026-12-01-1", {"decided_by": "someone"}, "decided_by is one of"),
        ("2026-12-01-1", {"decision": "pending", "decided_on": None, "decided_by": None,
                          "revoked_on": date(2026, 12, 2)}, "only an approved file"),
        ("2026-12-01-1", {"reasons": ["Probelauf"]}, "the rules approve only"),
        ("2026-12-01-1", {"sample": []}, "the rules approve only"),
        ("2026-12-01-1", {"sample": [{**SAMPLE[0], "why": "luck"}]}, "why"),
        ("2026-12-01-1", {"sample": [{**SAMPLE[0], "check": {"outcome": "ok", "reason": "ok"}}]}, "check of a sample"),
        ("2026-12-01-1", {"created_on": "first of december"}, "created_on is a day"),
        ("2026-12-01-1", {"extra": 1}, "holds exactly"),
    ],
)
def test_a_wrong_file_is_refused(tmp_path: Path, name: str, changes: dict, match: str) -> None:
    _write(tmp_path, name, **changes)
    with pytest.raises(EntryFileError, match=match):
        read_display_approvals(tmp_path)


def test_otto_may_approve_a_pending_stack_by_hand(tmp_path: Path) -> None:
    _write(tmp_path, decided_by="otto", reasons=["Probelauf"])
    assert read_display_approvals(tmp_path)[0].in_force


def test_the_files_of_the_listed_way_skip_the_display_folder(tmp_path: Path) -> None:
    (tmp_path / "display").mkdir()
    _write(tmp_path / "display")
    assert load_approvals(tmp_path) == ()
    (tmp_path / "other").mkdir()
    with pytest.raises(EntryFileError):
        load_approvals(tmp_path)


def test_the_fingerprint_ignores_the_order() -> None:
    assert stack_fingerprint([("b", "2"), ("a", "1")]) == stack_fingerprint([("a", "1"), ("b", "2")])
    assert stack_fingerprint([("a", "1")]) != stack_fingerprint([("a", "2")])


def _row(i: int, *, host: str = "known.example.org", profile: str = "map-wms", margin: float = 1.0,
         source: str = "src") -> StackRow:
    return StackRow(f"src.e{i:03}", "v1", source, profile, host, margin)


def test_the_sample_aims_at_new_hosts_new_profiles_and_narrow_passes_then_draws() -> None:
    stack = [_row(i) for i in range(100)]
    stack[50] = _row(50, host="new.example.org")
    stack[60] = _row(60, profile="map-wmts")
    stack[70] = _row(70, margin=0.01)
    sample = choose_sample(stack, RULES, known_hosts=frozenset({"known.example.org"}),
                           known_profiles=frozenset({"map-wms"}), seed=1)
    assert len(sample) == 30 and len({row.dataset_id for row, _ in sample}) == 30
    assert sample[:3] == [(stack[50], "new_host"), (stack[60], "new_profile"), (stack[70], "narrow")]
    assert [why for _, why in sample].count("random") == 15
    assert sample == choose_sample(stack, RULES, known_hosts=frozenset({"known.example.org"}),
                                   known_profiles=frozenset({"map-wms"}), seed=1)


def test_a_small_stack_is_its_own_sample() -> None:
    stack = [_row(i) for i in range(4)]
    sample = choose_sample(stack, RULES, known_hosts=frozenset(), known_profiles=frozenset(), seed=1)
    assert sorted(row.dataset_id for row, _ in sample) == [row.dataset_id for row in stack]


PASS, FAIL, EMPTY = Verdict("passed", "ok"), Verdict("failed", "monochrome"), Verdict("failed", "empty")


def test_the_rules_approve_a_stack_with_at_most_one_failure_in_the_sample() -> None:
    stack = [_row(i) for i in range(30)]
    deep = {row.dataset_id: PASS for row in stack}
    assert decide_stack(stack, deep, RULES, trial=False) == []
    deep["src.e000"] = FAIL
    assert decide_stack(stack, deep, RULES, trial=False) == []
    deep["src.e001"] = Verdict("failed", "http_404")
    assert decide_stack(stack, deep, RULES, trial=False) == ["2 von 30 der Stichprobe nicht bestanden, erlaubt 1"]


@pytest.mark.parametrize("hard", [Verdict("failed", reason) for reason in (
    "not_image", "outside_not_empty", "monochrome", "identical", "undecodable", "http_404")])
def test_only_hard_failures_of_the_sample_count(hard: Verdict) -> None:
    # A3b F15 (Otto, 01.12.2026): empty, crawl_delay and no answer only leave the stack; three empty of thirty, as in
    # the run of 30.11., no longer tip it.
    stack = [_row(i) for i in range(30)]
    soft = [EMPTY, Verdict("failed", "crawl_delay"), Verdict("unchecked", "http_503"), Verdict("unchecked", "robots"),
            Verdict("unchecked", "not_checked"), Verdict("failed", "bad_signature")]
    deep = {row.dataset_id: PASS for row in stack} | {f"src.e00{i}": verdict for i, verdict in enumerate(soft)}
    assert all(deferred_by_sample(verdict) for verdict in soft)
    assert decide_stack(stack, deep, RULES, trial=False) == []
    deep |= {"src.e010": hard, "src.e011": hard}
    assert decide_stack(stack, deep, RULES, trial=False) == ["2 von 24 der Stichprobe nicht bestanden, erlaubt 1"]
    assert deferred_by_sample(EMPTY) and not deferred_by_sample(hard) and not deferred_by_sample(PASS)


def test_a_source_with_too_many_new_blocks_waits() -> None:
    stack = [_row(i) for i in range(3)] + [_row(9, source="other")]
    reasons = decide_stack(stack, {}, replace(RULES, max_new_per_source=2), trial=False)
    assert reasons == ["3 neue Blöcke von src, mehr als 2"]


def test_the_trial_says_what_the_rules_would_have_done() -> None:
    assert decide_stack([_row(1)], {"src.e001": PASS}, RULES, trial=True) == [
        "Probelauf: die erste Datei der Anzeige wird nie freigegeben (die Regeln hätten freigegeben)"
    ]
