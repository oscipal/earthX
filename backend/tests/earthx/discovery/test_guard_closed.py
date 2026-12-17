"""The guard of the run closed to new addresses (M6-30 V2, ``guard_closed``) or the network of a new address rested
(V4, ``net_resting``): no answer of the host and none of the source. Every step books it like an address that was busy
(``unchecked``, nothing kept, comes again next run), the registers let the catalogue rest; the policies of the harvest's
checks of foreign hosts ask for the guard; the reports of the link check and the display check count the guard's pauses
of the run."""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from typing import Any

import pytest

from earthx.catalog.display_checks import NOT_UNANSWERED
from earthx.catalog.hosts import HostLimit
from earthx.catalog.link_checks import Applied
from earthx.discovery import display_run, linkcheck, propose, registers, source_gateway
from earthx.discovery.display_fetch import TRANSIENT
from earthx.discovery.display_vector import UNANSWERED
from earthx.gateway import GuardClosed, NetResting
from tests.earthx.discovery.test_linkcheck import RULES as LINK_RULES
from tests.earthx.discovery.test_sources_stopped import Failing, _due, _opened

HOST = "portal.example.org"
OWN = "stac.example.org"
HOSTS = {OWN: HostLimit(connections=2, interval_s=0.5, reason="test")}
CLOSED = lambda: GuardClosed(host=HOST)  # noqa: E731
NET = lambda: NetResting(host=HOST)  # noqa: E731
BOTH = pytest.mark.parametrize(("error", "reason"), [(CLOSED, "guard_closed"), (NET, "net_resting")])


@BOTH
def test_each_step_names_it_and_none_lets_the_host_rest(error: Any, reason: str) -> None:
    assert linkcheck._error(error()) == ("unchecked", reason, None)
    assert display_run._reason(error()) == reason
    check = propose._failed(f"https://{HOST}/a.tif", error())
    assert (check.outcome, check.reason) == ("unchecked", reason)
    assert reason in TRANSIENT and reason in NOT_UNANSWERED and reason in UNANSWERED


@BOTH
def test_a_catalogue_of_the_registers_rests_for_the_run(error: Any, reason: str) -> None:
    check = asyncio.run(registers._read_root(Failing(error), f"https://{HOST}/api/3/action/status_show", "ckan"))  # type: ignore[arg-type]
    assert check.result == "resting"


@BOTH
def test_the_link_check_keeps_no_result_of_it_and_counts_it_apart(
    monkeypatch: pytest.MonkeyPatch, error: Any, reason: str
) -> None:
    recorded: list[list[linkcheck.LinkResult]] = []
    monkeypatch.setattr(linkcheck, "due_links", lambda conn, **_: [_due("a", HOST), _due("b", HOST)])
    monkeypatch.setattr(linkcheck, "record_results", lambda conn, results, at: recorded.append(list(results)))
    monkeypatch.setattr(linkcheck, "guard_results", lambda conn, *_, **__: [])
    monkeypatch.setattr(linkcheck, "apply_results", lambda conn, **_: Applied(0, 0, 0))

    class Conn:
        def transaction(self) -> Any:
            return nullcontext()

    run = linkcheck.run_linkcheck(Conn(), rules=LINK_RULES, hosts={}, dry_run=False, open_gateway=_opened(Failing(error)))  # type: ignore[arg-type]
    assert ({"guard_closed": run.closed, "net_resting": run.nets}[reason], run.busy, run.results) == (2, 0, [])
    assert run.closed + run.nets == 2
    assert recorded in ([], [[]])
    told = {"guard_closed": "nach dem Schutz des Laufs", "net_resting": "in einem ruhenden Netz"}[reason]
    assert f"übrig für den nächsten Lauf 2 (davon 2 {told} ({reason}))" in linkcheck.summary_text(run, {})
    numbers = linkcheck.run_numbers(run, {})
    assert (numbers[reason], numbers["guard_pauses"]) == (2, None)


def test_the_reports_count_the_pauses_of_the_guard_in_the_run_and_the_step() -> None:
    assert source_gateway.guard_line(None) == []
    run = linkcheck.LinkRun(dry_run=False, due=0, guard=(3, 1))
    assert "  Schutz des Laufs: Pausen 3, davon in diesem Schritt 1" in linkcheck.summary_text(run, {}).splitlines()
    assert linkcheck.run_numbers(run, {})["guard_pauses"] == {"run": 3, "step": 1}
    shown = display_run.DisplayRun(dry_run=False, trial=True, guard=(2, 0))
    assert "  Schutz des Laufs: Pausen 2, davon in diesem Schritt 0" in display_run.summary_text(shown).splitlines()
    assert display_run.run_numbers(shown)["guard_pauses"] == {"run": 2, "step": 0}
    assert "Schutz des Laufs" not in display_run.summary_text(display_run.DisplayRun(dry_run=False, trial=True))


def test_the_pauses_are_those_of_this_run(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[object, str]] = []
    monkeypatch.setattr(source_gateway, "run_pauses", lambda conn, run: asked.append((conn, run)) or 4)
    monkeypatch.setenv(source_gateway.HARVEST_RUN_ENV, "2026-12-17_0300")
    assert source_gateway.guard_pauses("conn") == 4  # type: ignore[arg-type]
    assert asked == [("conn", "harvest-2026-12-17_0300")]


def test_the_checks_of_foreign_hosts_ask_for_the_guard_and_spare_hosts_with_a_line_of_their_own() -> None:
    allowed = frozenset({HOST, OWN})
    policies = [
        linkcheck.link_policy(allowed, HOSTS, LINK_RULES),
        display_run.display_policy(allowed, HOSTS, probe=False, max_bytes=1_000_000),
        propose.file_policy(allowed, HOSTS),
        registers.root_policy(allowed, HOSTS),
    ]
    for policy in policies:
        assert policy.guards(HOST) and not policy.guards(OWN), policy
