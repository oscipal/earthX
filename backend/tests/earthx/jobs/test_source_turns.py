"""The turns per host of a pyramid build, kept by its supervisor in Postgres (M5-37 PR 2, plan §5.4).

Two layers here: :class:`TurnKeeper` against a recording stand-in and a clock of its own; :class:`SourceHosts` against
the functions of migrations 022 and 023 in a real Postgres, next to its twin in `catalog`. The supervisor with spawned
children that ask for turns as the real child does is in `test_overview_builder.py`.
"""

from __future__ import annotations

import logging
import uuid

import psycopg
import pytest

from earthx.catalog import source_hosts as catalog_hosts
from earthx.gateway import guard
from earthx.jobs import source_hosts as jobs_hosts
from earthx.jobs.source_hosts import (
    HEARTBEAT_S,
    FailedConnects,
    HostTurns,
    SourceHosts,
    TurnKeeper,
    display_turns,
    take_turn_message,
)

HOST = "bucket.example.org"


class FakeHosts:
    """Answers like the database, from what the test sets; records every call."""

    def __init__(self) -> None:
        self.wait = 0.0
        self.paused = 0.0
        self.free = True
        self.renewed = True
        self.reported: tuple[bool, bool, float] = (False, False, 0.0)
        self.broken = False
        self.counted: tuple[int, bool] = (1, False)
        self.calls: list[tuple] = []

    def reserve(self, host: str, interval_s: float, max_wait_s: float) -> float:
        self.calls.append(("reserve", host, interval_s, max_wait_s))
        return self.wait

    def pause_left(self, host: str) -> float:
        self.calls.append(("pause_left", host))
        return self.paused

    def acquire(self, host: str, cap: int, holder: uuid.UUID) -> int | None:
        self.calls.append(("acquire", host, cap))
        return 1 if self.free else None

    def renew(self, host: str, slot: int, holder: uuid.UUID) -> bool:
        self.calls.append(("renew", host, slot))
        return self.renewed

    def release(self, host: str, slot: int, holder: uuid.UUID) -> None:
        self.calls.append(("release", host, slot))
        if self.broken:
            raise psycopg.OperationalError("the database is gone")

    def account(self, host: str, interval_s: float, requests: int) -> None:
        self.calls.append(("account", host, interval_s, requests))

    def report(self, host: str, *, failed: bool, retry_after_s: float | None = None) -> tuple[bool, bool, float]:
        self.calls.append(("report", host, failed, retry_after_s))
        return self.reported

    def count_failed(self, limits: FailedConnects) -> tuple[int, bool]:
        self.calls.append(("count_failed", limits.max, limits.window_s, limits.pause_s))
        return self.counted

    def names(self) -> list[str]:
        return [call[0] for call in self.calls]


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def keeper(hosts: FakeHosts, clock: Clock) -> TurnKeeper:
    return TurnKeeper(hosts, {HOST: HostTurns(4, 0.25)}, clock=clock, draw=lambda low, high: 0.5)  # type: ignore[arg-type]


class TestTheKeeper:
    def test_a_turn_is_taken_with_the_hosts_spacing_and_a_build_waits_out_any_pause(self) -> None:
        hosts = FakeHosts()
        keeper(hosts, Clock()).ask(HOST)
        assert hosts.calls == [("reserve", HOST, 0.25, jobs_hosts.BUILD_MAX_WAIT_S)]
        assert jobs_hosts.BUILD_MAX_WAIT_S >= jobs_hosts.MAX_PAUSE_S

    def test_a_host_the_build_does_not_read_is_refused_without_a_turn(self) -> None:
        hosts = FakeHosts()
        with pytest.raises(ValueError):
            keeper(hosts, Clock()).ask("elsewhere.example.org")
        assert hosts.calls == []

    def test_the_child_goes_once_the_turn_is_due_and_a_place_is_held(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        hosts.wait = 2.0
        turns = keeper(hosts, clock)
        turns.ask(HOST)
        assert turns.due_in() == 2.0
        assert turns.step() is False
        clock.now += 2.0
        assert turns.step() is True
        assert hosts.names() == ["reserve", "pause_left", "acquire"]
        assert not turns.waiting, "reading now: a hang is a stall again (review of PR 2, finding 1)"

    def test_a_pause_found_when_the_turn_is_due_takes_a_turn_after_it(self) -> None:
        """Review finding 7: a turn from before the pause does not go along with the probe; a new one is taken."""
        hosts, clock = FakeHosts(), Clock()
        hosts.paused = 30.0
        turns = keeper(hosts, clock)
        turns.ask(HOST)
        assert turns.waiting
        hosts.wait = 30.0  # the pause moved the turn
        assert turns.step() is False
        assert turns.due_in() == 30.0
        assert hosts.names() == ["reserve", "pause_left", "reserve"]
        hosts.paused = 0.0
        clock.now += 30.0
        assert turns.step() is True

    def test_a_turn_further_off_than_a_build_waits_is_asked_for_again(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        hosts.wait = jobs_hosts.BUILD_MAX_WAIT_S + 60
        turns = keeper(hosts, clock)
        turns.ask(HOST)
        assert turns.due_in() == jobs_hosts.BUILD_MAX_WAIT_S
        hosts.wait = 0.0
        clock.now += jobs_hosts.BUILD_MAX_WAIT_S
        assert turns.step() is False, "not taken: a turn of its own first"
        assert hosts.names() == ["reserve", "reserve"]
        assert turns.step() is True

    def test_a_subdomain_of_a_host_takes_the_limits_of_its_parent(self) -> None:
        hosts = FakeHosts()
        keeper(hosts, Clock()).ask(f"eu.{HOST}")
        assert hosts.calls == [("reserve", f"eu.{HOST}", 0.25, jobs_hosts.BUILD_MAX_WAIT_S)]

    def test_a_second_turn_while_one_is_under_way_is_refused(self) -> None:
        hosts = FakeHosts()
        turns = keeper(hosts, Clock())
        turns.ask(HOST)
        with pytest.raises(ValueError):
            turns.ask(HOST)
        turns.step()
        with pytest.raises(ValueError):
            turns.ask(HOST)

    def test_while_every_place_is_held_it_asks_again_after_a_while(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        hosts.free = False
        turns = keeper(hosts, clock)
        turns.ask(HOST)
        assert turns.step() is False
        assert turns.due_in() == 0.5
        hosts.free = True
        clock.now += 0.5
        assert turns.step() is True

    def test_a_held_place_is_renewed_and_a_lost_one_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        hosts, clock = FakeHosts(), Clock()
        turns = keeper(hosts, clock)
        turns.ask(HOST)
        turns.step()
        assert turns.due_in() == HEARTBEAT_S
        clock.now += HEARTBEAT_S
        hosts.renewed = False
        caplog.set_level(logging.WARNING, logger="earthx.jobs")
        assert turns.step() is False
        assert hosts.names()[-1] == "renew"
        assert turns.due_in() is None, "a lost place is not renewed again"
        clock.now += HEARTBEAT_S
        turns.step()
        assert hosts.names().count("renew") == 1
        assert [record.getMessage() for record in caplog.records] == ["source place lost"]

    def test_an_account_charges_the_requests_reports_and_gives_the_place_back(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        turns = keeper(hosts, clock)
        turns.ask(HOST)
        turns.step()
        turns.account(HOST, 5, True, 7.0)
        assert hosts.calls[-3:] == [("account", HOST, 0.25, 5), ("report", HOST, True, 7.0), ("release", HOST, 1)]
        assert not turns.waiting
        assert turns.due_in() is None

    def test_a_read_from_the_cache_tells_the_breaker_nothing(self) -> None:
        """Review finding 2: the host was not asked; a success would end a pause another instance opened."""
        hosts = FakeHosts()
        turns = keeper(hosts, Clock())
        turns.ask(HOST)
        turns.step()
        turns.account(HOST, 0, False, None)
        assert "report" not in hosts.names()
        assert hosts.names()[-2:] == ["account", "release"]

    def test_a_place_the_database_cannot_take_back_is_logged_and_runs_out(self, caplog: pytest.LogCaptureFixture) -> None:
        hosts = FakeHosts()
        turns = keeper(hosts, Clock())
        turns.ask(HOST)
        turns.step()
        hosts.broken = True
        caplog.set_level(logging.WARNING, logger="earthx.jobs")
        turns.close()
        assert [record.getMessage() for record in caplog.records] == ["source place not given back"]
        assert turns.due_in() is None

    @pytest.mark.parametrize("held", [False, True])
    def test_an_account_for_a_turn_not_given_is_refused(self, held: bool) -> None:
        hosts = FakeHosts()
        turns = keeper(hosts, Clock())
        if held:
            turns.ask(HOST)
            turns.step()
            with pytest.raises(ValueError):
                turns.account("elsewhere.example.org", 1, False, None)
        else:
            with pytest.raises(ValueError):
                turns.account(HOST, 1, False, None)

    def test_a_pause_it_opened_and_a_host_that_answers_again_are_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="earthx.jobs")
        hosts = FakeHosts()
        turns = keeper(hosts, Clock())
        for reported in ((True, False, 300.0), (False, True, 0.0)):
            hosts.reported = reported
            turns.ask(HOST)
            turns.step()
            turns.account(HOST, 1, reported[0], None)
        assert [record.getMessage() for record in caplog.records] == ["source host paused", "source host answers again"]

    def test_close_gives_back_a_held_place_and_nothing_else(self) -> None:
        hosts = FakeHosts()
        turns = keeper(hosts, Clock())
        turns.close()
        turns.ask(HOST)
        turns.close()
        assert "release" not in hosts.names()
        turns.ask(HOST)
        turns.step()
        turns.close()
        assert hosts.names()[-1] == "release"

    @pytest.mark.parametrize(
        ("connections", "interval"), [(0, 0.25), (True, 0.25), (4, -1.0), (4, float("nan")), (4, 301.0)]
    )
    def test_wrong_limits_are_refused(self, connections: int, interval: float) -> None:
        with pytest.raises(ValueError):
            HostTurns(connections, interval)


GUARD = FailedConnects(max=20, window_s=60.0, pause_s=600.0)


def held(hosts: FakeHosts, turns: TurnKeeper, *, until: float | None = None) -> None:
    turns.ask(HOST, until=until)
    assert turns.step() is True
    hosts.calls.clear()


class TestTheTurnsOfARun:
    """M6-26: a run's turns end where its time ends; its failed connections count for the guard of the harvest."""

    def test_a_turn_within_the_time_of_the_run_waits_only_as_long_as_the_run_has(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        hosts.wait = 3.0
        turns = keeper(hosts, clock)
        turns.ask(HOST, until=clock.now + 10.0)
        assert hosts.calls == [("reserve", HOST, 0.25, 10.0)]
        assert turns.waiting and not turns.missed and turns.due_in() == 3.0

    def test_a_turn_beyond_the_time_of_the_run_is_missed_and_never_given(self) -> None:
        """F2: a host that rests longer than the run has ends the run, the supervisor writes ``source_timeout``."""
        hosts, clock = FakeHosts(), Clock()
        hosts.wait = 600.0
        turns = keeper(hosts, clock)
        turns.ask(HOST, until=clock.now + 10.0)
        assert turns.missed and turns.due_in() == 10.0
        clock.now += 10.0
        assert turns.step() is False and turns.missed
        assert "acquire" not in hosts.names()

    def test_a_turn_given_is_not_missed(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        turns = keeper(hosts, clock)
        held(hosts, turns, until=clock.now + 1.0)
        assert not turns.missed and not turns.waiting

    @pytest.mark.parametrize("kind", sorted(guard.FAILED_CONNECTION_KINDS))
    def test_a_failed_connection_counts_for_the_guard_and_holds_nothing_back(self, kind: str) -> None:
        hosts, clock = FakeHosts(), Clock()
        turns = TurnKeeper(hosts, {HOST: HostTurns(4, 0.25)}, clock=clock, failed_connects=GUARD)  # type: ignore[arg-type]
        held(hosts, turns)
        turns.account(HOST, 1, True, None, kind)
        assert ("count_failed", 20, 60.0, 600.0) in hosts.calls
        assert not any(name.startswith(("admit", "ask")) for name in hosts.names()), "M6-30 F5: a job is never held back"

    @pytest.mark.parametrize("kind", [None, "read_timeout", "tls", "dns"])
    def test_other_endings_count_for_nothing(self, kind: str | None) -> None:
        hosts, clock = FakeHosts(), Clock()
        turns = TurnKeeper(hosts, {HOST: HostTurns(4, 0.25)}, clock=clock, failed_connects=GUARD)  # type: ignore[arg-type]
        held(hosts, turns)
        turns.account(HOST, 1, True, None, kind)
        assert "count_failed" not in hosts.names()

    def test_without_the_guards_limits_nothing_is_counted(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        turns = keeper(hosts, clock)
        held(hosts, turns)
        turns.account(HOST, 1, True, None, "refused")
        assert "count_failed" not in hosts.names()

    def test_the_guard_tripped_by_a_job_is_logged_without_an_address(self, caplog: pytest.LogCaptureFixture) -> None:
        hosts, clock = FakeHosts(), Clock()
        hosts.counted = (20, True)
        turns = TurnKeeper(hosts, {HOST: HostTurns(4, 0.25)}, clock=clock, failed_connects=GUARD)  # type: ignore[arg-type]
        held(hosts, turns)
        with caplog.at_level(logging.WARNING, logger="earthx.jobs"):
            turns.account(HOST, 1, True, None, "connect_timeout")
        (record,) = [record for record in caplog.records if record.getMessage() == "source guard tripped"]
        assert (record.guard_failed, record.guard_window_s, record.guard_pause_s) == (20, 60.0, 600.0)
        assert not hasattr(record, "address") and HOST not in str(record.__dict__)


class TestTheMessages:
    def test_a_pace_asks_with_the_end_of_the_runs_time(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        turns = keeper(hosts, clock)
        assert take_turn_message(turns, ("pace", HOST), max_requests=10, until=clock.now + 5.0) is True
        assert hosts.calls == [("reserve", HOST, 0.25, 5.0)]

    @pytest.mark.parametrize("kind", [None, "refused"])
    def test_an_account_with_or_without_a_kind_is_taken(self, kind: str | None) -> None:
        hosts, clock = FakeHosts(), Clock()
        turns = TurnKeeper(hosts, {HOST: HostTurns(4, 0.25)}, clock=clock, failed_connects=GUARD)  # type: ignore[arg-type]
        held(hosts, turns)
        message = ("account", HOST, 2, kind is not None, None) + ((kind,) if kind else ())
        assert take_turn_message(turns, message, max_requests=10) is True
        assert ("account", HOST, 0.25, 2) in hosts.calls

    def test_another_message_is_none_of_its_business(self) -> None:
        assert take_turn_message(keeper(FakeHosts(), Clock()), ("progress", 1, 2, 3.0), max_requests=10) is False

    @pytest.mark.parametrize(
        "message",
        [
            ("pace",),
            ("pace", 7),
            ("pace", HOST, "addr"),
            ("account", HOST, 2, False, None, "gateway_error"),
            ("account", HOST, 2, False, None, "addr:192.0.2.1"),
            ("account", HOST, -1, False, None),
            ("account", HOST, 11, False, None),
            ("account", HOST, True, False, None),
            ("account", HOST, 1, "no", None),
            ("account", HOST, 1, False, float("nan")),
            ("account", HOST, 1, False, None, None, None),
        ],
    )
    def test_a_message_of_the_wrong_shape_is_refused(self, message: tuple) -> None:
        hosts, clock = FakeHosts(), Clock()
        turns = keeper(hosts, clock)
        held(hosts, turns)
        with pytest.raises(ValueError):
            take_turn_message(turns, message, max_requests=10)
        assert "account" not in hosts.names()

    def test_the_run_and_the_gateway_count_the_same_kinds_under_the_same_key(self) -> None:
        """`jobs` imports no `gateway`; its copy of the guard's names must not drift."""
        assert jobs_hosts.FAILED_CONNECTION_KINDS == guard.FAILED_CONNECTION_KINDS
        assert jobs_hosts.FAILED_CONNECTS_KEY == guard.FAILED_CONNECTS_KEY


class TestTheTurnsOfACopy:
    """M6-26 F5: a copy of the display way takes one place and the longer of its spacing and the host's line."""

    LIMITS = {"slow.example.org": HostTurns(1, 16.0), "fast.example.org": HostTurns(6, 0.25)}

    @pytest.mark.parametrize(
        ("host", "expected"),
        [
            ("slow.example.org", HostTurns(1, 16.0)),
            ("tiles.slow.example.org", HostTurns(1, 16.0)),
            ("fast.example.org", HostTurns(1, 1.0)),
            ("other.example.net", HostTurns(1, 1.0)),
        ],
    )
    def test_the_stricter_of_both(self, host: str, expected: HostTurns) -> None:
        assert display_turns(self.LIMITS, host, 1.0) == expected


class TestTheDatabaseCalls:
    def test_the_supervisor_calls_the_same_functions_with_the_same_numbers_as_catalog(self) -> None:
        """One set of rules for `materialize` and the pyramid build; `jobs` may not import `catalog`."""
        for name in ("BREAKER_THRESHOLD", "PAUSE_S", "MAX_PAUSE_S", "MAX_RETRY_AFTER_S", "LEASE_TERM_S", "HEARTBEAT_S"):
            assert getattr(jobs_hosts, name) == getattr(catalog_hosts, name), name
        for name in ("_RESERVE", "_PAUSE_LEFT", "_REPORT", "_ACQUIRE", "_RENEW", "_RELEASE"):
            assert getattr(jobs_hosts, name) == getattr(catalog_hosts, name), name
        # The guard's count without an address: a job counts its failed connections under the key alone (M6-30 F5).
        assert jobs_hosts._COUNT == catalog_hosts._COUNT.replace("(%s, %s,", "(%s, NULL,", 1)

    def test_a_failed_connection_of_a_job_counts_in_the_guards_window(self, db: psycopg.Connection) -> None:
        db.execute("DELETE FROM public.earthx_source_event WHERE key = %s", (jobs_hosts.FAILED_CONNECTS_KEY,))
        hosts = SourceHosts(db)
        limits = FailedConnects(max=2, window_s=60.0, pause_s=600.0)
        assert [hosts.count_failed(limits) for _ in range(3)] == [(1, False), (2, False), (3, True)]
        assert 599 < hosts.pause_left(jobs_hosts.FAILED_CONNECTS_KEY) <= 600

    def test_a_connection_inside_a_transaction_is_refused(self, db: psycopg.Connection) -> None:
        with psycopg.connect(autocommit=False) as conn, pytest.raises(ValueError, match="autocommit"):
            SourceHosts(conn)

    @pytest.mark.parametrize(("requests", "moved"), [(0, 0.0), (1, 0.0), (3, 1.0)])
    def test_the_requests_of_a_file_move_the_turn_on_but_none_gives_nothing_back(
        self, db: psycopg.Connection, requests: int, moved: float
    ) -> None:
        hosts = SourceHosts(db)
        hosts.reserve(HOST, 0.5, 60.0)
        before = self._next(db)
        hosts.account(HOST, 0.5, requests)
        assert abs(self._next(db) - before - moved) < 0.01

    def test_turns_breaker_and_places_round_trip(self, db: psycopg.Connection) -> None:
        hosts = SourceHosts(db)
        assert hosts.reserve(HOST, 1.0, 60.0) < 0.1
        assert 0.9 < hosts.reserve(HOST, 1.0, 60.0) <= 1.0
        assert [hosts.report(HOST, failed=True)[0] for _ in range(3)] == [False, False, True]
        assert 299 < hosts.pause_left(HOST) <= 300
        assert hosts.report(HOST, failed=False) == (False, True, 0.0)
        holder = uuid.uuid4()
        slot = hosts.acquire(HOST, 1, holder)
        assert slot == 1 and hosts.acquire(HOST, 1, uuid.uuid4()) is None
        assert hosts.renew(HOST, 1, holder) and not hosts.renew(HOST, 1, uuid.uuid4())
        hosts.release(HOST, 1, holder)
        assert hosts.acquire(HOST, 1, uuid.uuid4()) == 1

    @staticmethod
    def _next(db: psycopg.Connection) -> float:
        row = db.execute(
            "SELECT extract(epoch FROM next_start)::float8 FROM public.earthx_source_host WHERE host = %s", (HOST,)
        ).fetchone()
        assert row is not None
        return row[0]


class TestWhatHoldsATurnBack:
    """B4: the code a supervisor gives up with names what kept the turn, as far as the keeper knows it."""

    def test_no_turn_asked_for_holds_nothing(self) -> None:
        assert keeper(FakeHosts(), Clock()).holdup() is None

    def test_a_pause_of_the_host_is_named_before_anything_else(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        hosts.wait, hosts.paused = 300.0, 300.0
        turns = keeper(hosts, clock)
        turns.ask(HOST)
        assert turns.waiting and turns.holdup() == "pause"

    def test_a_turn_further_off_than_a_build_waits_is_the_spacing(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        hosts.wait = 3 * jobs_hosts.MAX_PAUSE_S
        turns = keeper(hosts, clock)
        turns.ask(HOST)
        assert turns.holdup() == "turn"

    def test_places_all_held_by_others_are_named_once_the_turn_came(self) -> None:
        hosts, clock = FakeHosts(), Clock()
        hosts.free = False
        turns = keeper(hosts, clock)
        turns.ask(HOST)
        assert turns.step() is False and turns.waiting
        assert turns.holdup() == "place"
