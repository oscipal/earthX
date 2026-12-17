"""The address and ``Crawl-delay`` of a copy of the display way, kept by its supervisor (M6-26 §2.5).

:class:`TurnKeeper` against a stand-in that answers per key, and the functions of migration 022 with an address's key
in a real Postgres. The child's side (the key it names, how it reports an end) is in ``readers/test_vector_source.py``
and ``processing/test_raster_convert.py``.
"""

from __future__ import annotations

import logging
import multiprocessing
import threading
import uuid
from collections import defaultdict, deque

import psycopg
import pytest

from earthx.gateway import ADDRESS_KEY_PREFIX, address_key
from earthx.gateway import client as gateway_client
from earthx.jobs import display_import
from earthx.jobs import source_hosts as jobs_hosts
from earthx.jobs.config import WorkerConfig
from earthx.jobs.source_hosts import (
    HostTurns,
    SourceHosts,
    TurnKeeper,
    is_address_key,
    keeps_address_turn,
    take_turn_message,
)
from tests.earthx.jobs.test_source_turns import Clock, FakeHosts

HOST = "gemeinde.example.org"
ADDRESS = "addr:192.0.2.7"
LIMIT = HostTurns(1, 1.0)


class KeyedHosts(FakeHosts):
    """:class:`FakeHosts` whose turns, places and pauses answer per key: queued waits, then 0."""

    def __init__(self) -> None:
        super().__init__()
        self.waits: defaultdict[str, deque[float]] = defaultdict(deque)
        self.pauses: dict[str, float] = {}
        self.taken: set[str] = set()

    def reserve(self, host: str, interval_s: float, max_wait_s: float) -> float:
        self.calls.append(("reserve", host, interval_s, max_wait_s))
        return self.waits[host].popleft() if self.waits[host] else 0.0

    def pause_left(self, host: str) -> float:
        self.calls.append(("pause_left", host))
        return self.pauses.get(host, 0.0)

    def acquire(self, host: str, cap: int, holder: uuid.UUID) -> int | None:
        self.calls.append(("acquire", host, cap))
        return None if host in self.taken else 1

    def reserved(self) -> list[str]:
        return [call[1] for call in self.calls if call[0] == "reserve"]


def grouping(hosts: FakeHosts, clock: Clock, *, group: bool = True) -> TurnKeeper:
    return TurnKeeper(  # type: ignore[arg-type]
        hosts, {HOST: LIMIT}, clock=clock, draw=lambda low, high: 0.5, group_addresses=group
    )


def given(hosts: KeyedHosts, turns: TurnKeeper, *, address: str | None = ADDRESS) -> None:
    turns.ask(HOST, address=address)
    while not turns.step():
        pass
    hosts.calls.clear()


class TestTheTurnsOfAnAddress:
    def test_both_turns_free_take_the_address_first_then_both_places_host_first(self) -> None:
        hosts, clock = KeyedHosts(), Clock()
        turns = grouping(hosts, clock)
        turns.ask(HOST, address=ADDRESS)
        assert hosts.reserved() == [ADDRESS, HOST]
        assert [call[2] for call in hosts.calls if call[0] == "reserve"] == [1.0, 1.0], "the host's spacing for both"
        assert turns.step() is True
        assert [call[1] for call in hosts.calls if call[0] == "acquire"] == [HOST, ADDRESS]
        assert not turns.waiting

    def test_turns_are_taken_in_turn_until_one_is_free_at_once_after_the_other(self) -> None:
        """As ``gateway.Gateway._space``: a turn waited for is good only when it comes, so the other is taken then."""
        hosts, clock = KeyedHosts(), Clock()
        hosts.waits[ADDRESS].extend([2.0])
        hosts.waits[HOST].extend([1.0])
        turns = grouping(hosts, clock)
        turns.ask(HOST, address=ADDRESS)
        assert hosts.reserved() == [ADDRESS] and turns.due_in() == 2.0
        clock.now += 2.0
        assert turns.step() is False and hosts.reserved() == [ADDRESS, HOST] and turns.due_in() == 1.0
        clock.now += 1.0
        assert turns.step() is False and hosts.reserved() == [ADDRESS, HOST, ADDRESS]
        assert turns.step() is True
        assert "acquire" in hosts.names()

    def test_a_keeper_that_does_not_group_uses_no_address(self) -> None:
        """A host with a line of its own keeps its turn alone (Takt je Adresse §3.3)."""
        hosts, clock = KeyedHosts(), Clock()
        turns = grouping(hosts, clock, group=False)
        turns.ask(HOST, address=ADDRESS)
        assert turns.step() is True
        assert ADDRESS not in {call[1] for call in hosts.calls}

    @pytest.mark.parametrize("address", ["addr", "addr:not-an-ip", "addr:192.0.2.07", "192.0.2.7", "addr:::ffff:192.0.2.7x"])
    def test_a_key_that_is_no_addresses_is_refused_before_anything_is_asked(self, address: str) -> None:
        hosts = KeyedHosts()
        with pytest.raises(ValueError):
            grouping(hosts, Clock()).ask(HOST, address=address)
        assert hosts.calls == []

    def test_while_the_address_s_place_is_taken_the_host_s_is_given_back_and_both_asked_for_again(self) -> None:
        """Both places or neither: a host's place held while the address is waited for would not be renewed and could
        run out to another holder, which then reads on the same host beside this one."""
        hosts, clock = KeyedHosts(), Clock()
        hosts.taken.add(ADDRESS)
        turns = grouping(hosts, clock)
        turns.ask(HOST, address=ADDRESS)
        assert turns.step() is False and turns.waiting and turns.due_in() == 0.5
        assert [call[:2] for call in hosts.calls if call[0] in ("acquire", "release")] == [
            ("acquire", HOST), ("acquire", ADDRESS), ("release", HOST)
        ]
        hosts.taken.clear()
        clock.now += 0.5
        assert turns.step() is True
        assert [call[1] for call in hosts.calls if call[0] == "acquire"] == [HOST, ADDRESS, HOST, ADDRESS]
        hosts.calls.clear()
        turns.close()
        assert [call[1] for call in hosts.calls if call[0] == "release"] == [ADDRESS, HOST]

    def test_a_pause_that_begins_while_the_address_is_waited_for_holds_no_place_and_takes_the_turns_again(self) -> None:
        hosts, clock = KeyedHosts(), Clock()
        hosts.taken.add(ADDRESS)
        turns = grouping(hosts, clock)
        turns.ask(HOST, address=ADDRESS)
        assert turns.step() is False
        hosts.calls.clear()
        hosts.pauses[HOST] = 60.0
        clock.now += 0.5
        assert turns.step() is False
        assert "acquire" not in hosts.names() and hosts.reserved() == [ADDRESS, HOST]
        hosts.pauses.clear()
        hosts.taken.clear()
        hosts.calls.clear()
        turns.close()
        assert [call for call in hosts.calls if call[0] == "release"] == [], "nothing held, nothing given back"

    def test_a_pause_of_the_address_found_when_the_turn_is_due_takes_the_turns_again(self) -> None:
        hosts, clock = KeyedHosts(), Clock()
        hosts.pauses[ADDRESS] = 60.0
        turns = grouping(hosts, clock)
        turns.ask(HOST, address=ADDRESS)
        assert turns.step() is False and "acquire" not in hosts.names()
        assert hosts.reserved() == [ADDRESS, HOST, ADDRESS, HOST]

    def test_both_places_are_renewed_and_given_back_the_address_s_first(self) -> None:
        hosts, clock = KeyedHosts(), Clock()
        turns = grouping(hosts, clock)
        given(hosts, turns)
        clock.now += jobs_hosts.HEARTBEAT_S
        turns.step()
        assert [call[1] for call in hosts.calls if call[0] == "renew"] == [HOST, ADDRESS]
        hosts.calls.clear()
        turns.close()
        assert [call[1] for call in hosts.calls if call[0] == "release"] == [ADDRESS, HOST]


class TestTheAccountOfAnAddress:
    def test_the_address_is_charged_with_the_hosts_spacing_and_told_how_the_read_ended(self) -> None:
        hosts, clock = KeyedHosts(), Clock()
        turns = grouping(hosts, clock)
        given(hosts, turns)
        turns.account(HOST, 2, True, 30.0, address_failed=True)
        assert ("account", HOST, 1.0, 2) in hosts.calls and ("account", ADDRESS, 1.0, 2) in hosts.calls
        assert ("report", HOST, True, 30.0) in hosts.calls and ("report", ADDRESS, True, 30.0) in hosts.calls

    def test_an_end_the_address_does_not_count_is_not_reported_to_it(self) -> None:
        """Takt je Adresse §3.4: a 500 or a failed TLS handshake is one site's, not its server's."""
        hosts, clock = KeyedHosts(), Clock()
        turns = grouping(hosts, clock)
        given(hosts, turns)
        turns.account(HOST, 2, True, None, address_failed=None)
        assert ("report", HOST, True, None) in hosts.calls
        assert not any(call[0] == "report" and call[1] == ADDRESS for call in hosts.calls)

    def test_a_pause_of_the_address_is_logged_with_the_host_and_never_the_address(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        hosts, clock = KeyedHosts(), Clock()
        hosts.reported = (True, False, 300.0)
        turns = grouping(hosts, clock)
        given(hosts, turns)
        with caplog.at_level(logging.INFO, logger="earthx.jobs"):
            turns.account(HOST, 1, True, None, address_failed=True)
        lines = [record for record in caplog.records if record.getMessage() == "source address paused"]
        assert len(lines) == 1 and lines[0].host == HOST  # type: ignore[attr-defined]
        assert "192.0.2.7" not in caplog.text and all("192.0.2.7" not in str(vars(r)) for r in caplog.records)


class TestTheCrawlDelay:
    def test_a_crawl_delay_stretches_the_hosts_turn_and_its_later_ones_but_not_the_addresses(self) -> None:
        hosts, clock = KeyedHosts(), Clock()
        turns = grouping(hosts, clock)
        given(hosts, turns)
        turns.account(HOST, 2, False, None, address_failed=False, crawl_delay=5.0)
        assert ("account", HOST, 5.0, 2) in hosts.calls and ("account", ADDRESS, 1.0, 2) in hosts.calls
        hosts.calls.clear()
        turns.ask(HOST, address=ADDRESS)
        assert [call[1:3] for call in hosts.calls if call[0] == "reserve"] == [(ADDRESS, 1.0), (HOST, 5.0)]

    def test_a_crawl_delay_shorter_than_the_line_changes_nothing_and_a_longer_than_30_s_is_cut(self) -> None:
        hosts, clock = KeyedHosts(), Clock()
        turns = grouping(hosts, clock, group=False)
        given(hosts, turns, address=None)
        turns.account(HOST, 1, False, None, crawl_delay=0.5)
        assert ("account", HOST, 1.0, 1) in hosts.calls
        given(hosts, turns, address=None)
        turns.account(HOST, 1, False, None, crawl_delay=600.0)
        assert ("account", HOST, jobs_hosts.MAX_CRAWL_DELAY_S, 1) in hosts.calls
        assert jobs_hosts.MAX_CRAWL_DELAY_S == gateway_client.MAX_CRAWL_DELAY_S


class TestTheMessagesOfACopy:
    def test_a_pace_with_an_address_and_a_full_account_are_taken(self) -> None:
        hosts, clock = KeyedHosts(), Clock()
        turns = grouping(hosts, clock)
        assert take_turn_message(turns, ("pace", HOST, ADDRESS), max_requests=10) is True
        assert hosts.reserved() == [ADDRESS, HOST]
        assert turns.step() is True
        message = ("account", HOST, 2, False, None, None, False, 2.0)
        assert take_turn_message(turns, message, max_requests=10) is True
        assert ("account", HOST, 2.0, 2) in hosts.calls and ("report", ADDRESS, False, None) in hosts.calls

    @pytest.mark.parametrize(
        "message",
        [
            ("account", HOST, 2, False, None, None, "yes", None),
            ("account", HOST, 2, False, None, None, None, -1.0),
            ("account", HOST, 2, False, None, None, None, float("nan")),
            ("account", HOST, 2, False, None, None, None, True),
            ("account", HOST, 2, False, None, None, None, None, None),
        ],
    )
    def test_an_account_of_the_wrong_shape_is_refused(self, message: tuple) -> None:
        hosts, clock = KeyedHosts(), Clock()
        turns = grouping(hosts, clock)
        given(hosts, turns)
        with pytest.raises(ValueError):
            take_turn_message(turns, message, max_requests=10)
        assert "account" not in hosts.names()


class TestWhichHostKeepsTheTurnOfItsAddress:
    LIMITS = {"data.geo.admin.ch": HostTurns(6, 0.25)}

    @pytest.mark.parametrize(
        ("host", "keeps"),
        [
            ("data.geo.admin.ch", False),
            ("files.data.geo.admin.ch", False),
            ("geodienste.example.ch", False),
            ("wfs.geodienste.example.ch", False),
            ("gemeinde.example.org", True),
        ],
    )
    def test_only_a_host_without_a_line_and_not_kept_apart(self, host: str, keeps: bool) -> None:
        assert keeps_address_turn(self.LIMITS, frozenset({"geodienste.example.ch"}), host) is keeps

    def test_the_key_of_an_address_is_spelt_as_the_gateway_spells_it(self) -> None:
        """`jobs` imports no `gateway`; its check of a key must not drift."""
        assert jobs_hosts.ADDRESS_KEY_PREFIX == ADDRESS_KEY_PREFIX
        for address in ("192.0.2.7", "2001:db8::1"):
            assert is_address_key(address_key(address))
        assert not is_address_key("addr:2001:DB8::1") and not is_address_key(None)


class TestTheDatabaseCallsOfAnAddress:
    def test_an_address_s_key_takes_turns_places_and_pauses_like_a_host(self, db: psycopg.Connection) -> None:
        """Migration 022 takes the key unchanged (M6-26 §2.5: no migration)."""
        hosts = SourceHosts(db)
        assert hosts.reserve(ADDRESS, 1.0, 60.0) < 0.1
        assert 0.9 < hosts.reserve(ADDRESS, 1.0, 60.0) <= 1.0
        assert [hosts.report(ADDRESS, failed=True)[0] for _ in range(3)] == [False, False, True]
        assert hosts.pause_left(ADDRESS) > 0 and hosts.pause_left(HOST) == 0
        holder = uuid.uuid4()
        assert hosts.acquire(ADDRESS, 1, holder) == 1 and hosts.acquire(ADDRESS, 1, uuid.uuid4()) is None
        hosts.release(ADDRESS, 1, holder)


class TestTheTurnsOfAnImport:
    """The importer builds the keeper of one copy: grouped for a host without a line, alone for one with a line."""

    @pytest.mark.parametrize(("host", "grouped"), [(HOST, True), ("data.geo.admin.ch", False), ("apart.example.org", False)])
    def test_the_keeper_groups_where_hosts_yaml_says(
        self, host: str, grouped: bool, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        hosts = KeyedHosts()
        monkeypatch.setattr(display_import, "SourceHosts", lambda conn: hosts)
        importer = display_import.DisplayImporter(
            WorkerConfig(workdir=tmp_path), object(), name="test", context=multiprocessing.get_context("spawn"),  # type: ignore[arg-type]
            stopping=threading.Event(), connect=lambda: None, database_ok=lambda: None,  # type: ignore[arg-type, return-value]
            source_limits={"data.geo.admin.ch": HostTurns(6, 0.25)}, address_separate=frozenset({"apart.example.org"}),
        )
        importer.turns(None, host).ask(host, address=ADDRESS)  # type: ignore[arg-type]
        assert (ADDRESS in hosts.reserved()) is grouped
