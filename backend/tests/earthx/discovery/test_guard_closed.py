"""The guard of the run closed to new addresses (M6-30 V2, ``guard_closed``): no answer of the host and none of the
source. Every step books it like an address that was busy (``unchecked``, nothing kept, comes again next run), the
registers let the catalogue rest; the policies of the harvest's checks of foreign hosts ask for the guard."""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from typing import Any

import pytest

from earthx.catalog.display_checks import NOT_UNANSWERED
from earthx.catalog.hosts import HostLimit
from earthx.catalog.link_checks import Applied
from earthx.discovery import display_run, linkcheck, propose, registers
from earthx.discovery.display_fetch import TRANSIENT
from earthx.discovery.display_vector import UNANSWERED
from earthx.gateway import GuardClosed
from tests.earthx.discovery.test_linkcheck import RULES as LINK_RULES
from tests.earthx.discovery.test_sources_stopped import Failing, _due, _opened

HOST = "portal.example.org"
OWN = "stac.example.org"
HOSTS = {OWN: HostLimit(connections=2, interval_s=0.5, reason="test")}
CLOSED = lambda: GuardClosed(host=HOST)  # noqa: E731


def test_each_step_names_it_and_none_lets_the_host_rest() -> None:
    assert linkcheck._error(CLOSED()) == ("unchecked", "guard_closed", None)
    assert display_run._reason(CLOSED()) == "guard_closed"
    check = propose._failed(f"https://{HOST}/a.tif", CLOSED())
    assert (check.outcome, check.reason) == ("unchecked", "guard_closed")
    assert "guard_closed" in TRANSIENT and "guard_closed" in NOT_UNANSWERED and "guard_closed" in UNANSWERED


def test_a_catalogue_of_the_registers_rests_for_the_run() -> None:
    check = asyncio.run(registers._read_root(Failing(CLOSED), f"https://{HOST}/api/3/action/status_show", "ckan"))  # type: ignore[arg-type]
    assert check.result == "resting"


def test_the_link_check_keeps_no_result_of_it_and_counts_it_apart(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[list[linkcheck.LinkResult]] = []
    monkeypatch.setattr(linkcheck, "due_links", lambda conn, **_: [_due("a", HOST), _due("b", HOST)])
    monkeypatch.setattr(linkcheck, "record_results", lambda conn, results, at: recorded.append(list(results)))
    monkeypatch.setattr(linkcheck, "guard_results", lambda conn, *_, **__: [])
    monkeypatch.setattr(linkcheck, "apply_results", lambda conn, **_: Applied(0, 0, 0))

    class Conn:
        def transaction(self) -> Any:
            return nullcontext()

    run = linkcheck.run_linkcheck(Conn(), rules=LINK_RULES, hosts={}, dry_run=False, open_gateway=_opened(Failing(CLOSED)))  # type: ignore[arg-type]
    assert (run.closed, run.busy, run.results) == (2, 0, [])
    assert recorded in ([], [[]])
    assert "2 nach dem Schutz des Laufs (guard_closed)" in linkcheck.summary_text(run, {})
    assert linkcheck.run_numbers(run, {})["guard_closed"] == 2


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
