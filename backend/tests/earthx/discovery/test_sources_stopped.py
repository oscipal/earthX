"""The immediate stop of all fetches from sources (M6-31): that it comes through every place in `discovery` that
catches errors, and that nothing is booked as the failure of a host on the way.

``SourcesStopped`` is a ``BaseException``: the ``except Exception`` and ``except GatewayError`` that keep one foreign host
from ending a step must let it pass, alone, through ``asyncio.gather`` and inside the group of an ``asyncio.TaskGroup``.
Each site is driven twice where it can be: with an ordinary error (the site books it, so the site is live) and with the
stop (it must not). Gateways are fakes or the real one over ``httpx.MockTransport``; hosts are reserved names and
nothing is asked of a source (adr/0002).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from contextlib import asynccontextmanager, nullcontext
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.hosts import HostLimit
from earthx.catalog.link_checks import DueLink
from earthx.catalog.sources import read_sources
from earthx.discovery import (
    display_check,
    display_info,
    display_raster,
    display_run,
    health,
    linkcheck,
    propose,
    registers,
    schedule,
)
from earthx.discovery import harvest as harvest_module
from earthx.discovery import main as harvester
from earthx.discovery import raster_trial_probe as trial
from earthx.discovery.display_fetch import Answer, Unanswered
from earthx.discovery.display_vector import head_vectors
from earthx.discovery.source_gateway import (
    EXIT_STOPPED,
    SOURCE_STOP_ENV,
    STOPPED_LINE,
    ends_on_stop,
    open_source_gateway,
    sources_stopped,
    stop_switch,
    stoppable,
)
from earthx.gateway import (
    Gateway,
    HostBlocked,
    HostResting,
    Policy,
    SourcesStopped,
    UpstreamError,
    UpstreamUnreachable,
)
from tests.catalog.entries import REGISTRY
from tests.earthx.discovery.test_address_run import _candidates, _Time
from tests.earthx.discovery.test_linkcheck import RULES as LINK_RULES
from tests.earthx.discovery.test_linkcheck import _govdata, govdata_due

HOST = "data.example.com"
URL = f"https://{HOST}/daten/a"
NOW = datetime(2026, 12, 16, 6, 0, tzinfo=UTC)
DAY = date(2026, 12, 16)
RULES = DisplayRules(paid_offer=False)
PROFILES = read_display_profiles()


def _public(host: str, _port: int) -> tuple[str, ...]:
    return ("93.184.216.34",)


class Switch:
    """The ``halt`` of a gateway: a stop that a test sets by hand."""

    def __init__(self, on: bool = False) -> None:
        self.on = on

    def __call__(self) -> bool:
        return self.on


class Failing:
    """A gateway whose every request raises what ``error`` makes; ``asked`` keeps the addresses."""

    def __init__(self, error: Any) -> None:
        self.error, self.asked = error, []

    async def get(self, url: str, **_: object) -> Any:
        self.asked.append(url)
        raise self.error()

    head = get


def _opened(gateway: object):  # type: ignore[no-untyped-def]
    @asynccontextmanager
    async def open_gateway(policy: Policy):  # type: ignore[no-untyped-def]
        yield gateway

    return open_gateway


def _real(switch: Switch, sent: list[httpx.Request], *, stop_on_first: bool = False):  # type: ignore[no-untyped-def]
    """The real gateway over a mock transport that answers ``404``, with the stop of ``switch``; with ``stop_on_first``
    the stop is set while the first answer is on its way."""
    clock = _Time()

    @asynccontextmanager
    async def open_gateway(policy: Policy):  # type: ignore[no-untyped-def]
        def handler(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            switch.on = switch.on or stop_on_first
            return httpx.Response(404)

        async with Gateway(policy, transport=httpx.MockTransport(handler), resolve=_public, sleep=clock.sleep,
                           clock=clock, halt=switch) as gateway:
            yield gateway

    return open_gateway


STOP = lambda: SourcesStopped()  # noqa: E731
BLOCKED = lambda: HostBlocked(host=HOST)  # noqa: E731
BROKEN = lambda: RuntimeError(f"boom at {URL}")  # noqa: E731


# --- the switch --------------------------------------------------------------------------------------------------------


def test_without_the_variable_there_is_no_stop() -> None:
    assert stop_switch({}) is None and stop_switch({SOURCE_STOP_ENV: "  "}) is None
    assert sources_stopped({}) is False


@pytest.mark.parametrize("where", ["relative/stop", "{tmp}/no-such-folder/stop"])
def test_a_stop_without_its_folder_is_refused_and_the_error_names_no_path(tmp_path: Path, where: str) -> None:
    path = where.format(tmp=tmp_path)
    for ask in (stop_switch, sources_stopped):
        with pytest.raises(RuntimeError) as raised:
            ask({SOURCE_STOP_ENV: path})
        assert path not in str(raised.value) and "no-such-folder" not in str(raised.value)
        assert SOURCE_STOP_ENV in str(raised.value)


def test_the_stop_is_any_entry_at_the_path_and_a_vanished_folder(tmp_path: Path) -> None:
    folder = tmp_path / "stop.d"
    folder.mkdir()
    switch = stop_switch({SOURCE_STOP_ENV: str(folder / "stop")})
    assert switch is not None and switch() is False
    (folder / "stop").write_text("", encoding="utf-8")
    assert switch() is True
    (folder / "stop").unlink()
    (folder / "stop").symlink_to(folder / "nowhere")  # a dangling link counts too
    assert switch() is True
    (folder / "stop").unlink()
    folder.rmdir()  # the folder cannot say otherwise any more
    assert switch() is True
    assert sources_stopped({SOURCE_STOP_ENV: str(tmp_path / "stop")}) is False


@pytest.mark.parametrize(
    "error",
    [
        SourcesStopped(),
        BaseExceptionGroup("g", [SourcesStopped()]),
        BaseExceptionGroup("outer", [ValueError("x"), BaseExceptionGroup("inner", [SourcesStopped()])]),
    ],
)
def test_the_stop_is_recognised_alone_and_inside_groups(error: BaseException) -> None:
    assert ends_on_stop(error)


@pytest.mark.parametrize(
    "error",
    [
        ValueError("x"),
        KeyboardInterrupt(),
        asyncio.CancelledError(),
        HostBlocked(host=HOST),
        UpstreamUnreachable("down"),
        ExceptionGroup("g", [ValueError("x")]),
        BaseExceptionGroup("g", [KeyboardInterrupt()]),
    ],
)
def test_anything_else_is_not_the_stop(error: BaseException) -> None:
    assert not ends_on_stop(error)


# --- the exit of a step ------------------------------------------------------------------------------------------------


async def _fail() -> None:
    raise SourcesStopped


async def _by_gather() -> None:
    await asyncio.gather(_fail(), asyncio.sleep(0))


async def _by_group() -> None:
    async with asyncio.TaskGroup() as group:
        group.create_task(_fail())
        group.create_task(asyncio.sleep(0))


def _raising(error: BaseException):  # type: ignore[no-untyped-def]
    def main() -> int:
        raise error

    return main


@pytest.mark.parametrize(
    "main",
    [
        _raising(SourcesStopped()),
        lambda: asyncio.run(_by_gather()) or 0,
        lambda: asyncio.run(_by_group()) or 0,
    ],
    ids=["direct", "gather", "task-group"],
)
def test_a_step_ended_by_the_stop_exits_with_76_and_one_line(
    main: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    assert EXIT_STOPPED == 76
    assert stoppable(main)() == EXIT_STOPPED
    seen = capsys.readouterr()
    assert seen.err == STOPPED_LINE + "\n" and seen.out == ""


@pytest.mark.parametrize(
    "error",
    [ValueError("x"), KeyboardInterrupt(), SystemExit(3), ExceptionGroup("g", [ValueError("x")])],
)
def test_a_step_ended_by_anything_else_keeps_its_error(error: BaseException, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(type(error)) as raised:
        stoppable(_raising(error))()
    assert raised.value is error and STOPPED_LINE not in capsys.readouterr().err


# --- the gateway of a step -------------------------------------------------------------------------------------------


class _Conn:
    autocommit = True

    async def __aenter__(self) -> _Conn:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


def test_a_stop_set_before_the_gateway_opens_raises_before_postgres_is_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "stop").write_text("", encoding="utf-8")
    monkeypatch.setenv(SOURCE_STOP_ENV, str(tmp_path / "stop"))
    connected: list[str] = []

    async def connect() -> _Conn:
        connected.append("connect")
        return _Conn()

    async def go(**options: Any) -> None:
        async with open_source_gateway(Policy(allowed_hosts=frozenset({HOST})), connect=connect, **options):
            raise AssertionError("no gateway opens under the stop")

    with pytest.raises(SourcesStopped):
        asyncio.run(go())
    with pytest.raises(SourcesStopped):  # a halt among the options wins over the environment, and stops as well
        asyncio.run(go(halt=lambda: True))
    assert connected == []


@pytest.mark.parametrize("from_environment", [True, False])
def test_the_stop_reaches_the_gateway_it_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, from_environment: bool
) -> None:
    monkeypatch.setenv(SOURCE_STOP_ENV, str(tmp_path / "stop"))
    switch = Switch()
    sent: list[httpx.Request] = []
    options: dict[str, Any] = {} if from_environment else {"halt": switch}

    async def connect() -> _Conn:
        return _Conn()

    async def go() -> None:
        async with open_source_gateway(
            Policy(allowed_hosts=frozenset({HOST}), obey_robots=False), connect=connect, resolve=_public,
            transport=httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200)), **options,
        ) as gateway:
            switch.on = True
            (tmp_path / "stop").write_text("", encoding="utf-8")  # the stop is set while the gateway is open
            await gateway.get(URL)

    with pytest.raises(SourcesStopped):
        asyncio.run(go())
    assert sent == [], "the request after the stop was not sent"


# --- schedule ----------------------------------------------------------------------------------------------------------


def _bookkeeping(monkeypatch: pytest.MonkeyPatch) -> tuple[list[str], list[tuple[str, bool]]]:
    started: list[str] = []
    finished: list[tuple[str, bool]] = []
    monkeypatch.setattr(schedule, "last_runs", lambda conn: {})
    monkeypatch.setattr(schedule, "start", lambda conn, task, at: started.append(task))
    monkeypatch.setattr(schedule, "finish", lambda conn, task, at, *, ok: finished.append((task, ok)))
    return started, finished


def _run_due(error: Any) -> list[schedule.TaskOutcome]:
    async def check() -> str:
        raise error()

    async def materialize(config: object) -> str:
        return "ok"

    return asyncio.run(schedule.run_due(None, REGISTRY, now=NOW, check=check, materialize=materialize))  # type: ignore[arg-type]


def test_a_task_that_met_an_error_is_booked_failed_and_the_next_one_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    started, finished = _bookkeeping(monkeypatch)
    outcomes = _run_due(BROKEN)
    assert ("health", False) in finished and len(started) == len(finished) > 1
    assert not outcomes[0].ok and all(outcome.ok for outcome in outcomes[1:])


def test_a_task_that_met_the_stop_ends_the_pass_and_books_no_outcome(monkeypatch: pytest.MonkeyPatch) -> None:
    started, finished = _bookkeeping(monkeypatch)
    with pytest.raises(SourcesStopped):
        _run_due(STOP)
    assert started == ["health"], "no later task was started"
    assert finished == [], "no run of the pass is closed as failed"


# --- health ------------------------------------------------------------------------------------------------------------


def _check_entries(gateway: Failing) -> list[health.Row]:
    entries = [REGISTRY.get("sentinel-1-grd"), REGISTRY.get("sentinel-2-c1-l2a")]
    return asyncio.run(health.check_entries(entries, gateway=gateway, day=DAY, share="all"))  # type: ignore[arg-type]


def test_a_host_that_does_not_answer_fails_its_row_and_rests() -> None:
    rows = _check_entries(Failing(lambda: UpstreamUnreachable("down")))
    assert [(row.result, row.resting_host is not None) for row in rows] == [("failed", True), ("skipped", False)]


def test_the_stop_ends_the_health_check_and_stores_no_result(monkeypatch: pytest.MonkeyPatch) -> None:
    stored: list[object] = []
    monkeypatch.setattr(health, "record_results", lambda conn, results, now: stored.append(results))
    gateway = Failing(STOP)
    entries = [REGISTRY.get("sentinel-1-grd"), REGISTRY.get("sentinel-2-c1-l2a")]
    with pytest.raises(SourcesStopped):
        asyncio.run(health.run_check(None, entries, gateway=gateway, now=NOW, share="all"))  # type: ignore[arg-type]
    assert len(gateway.asked) == 1 and stored == [], "the second entry was not tried, no row is stored as failed"


# --- linkcheck ---------------------------------------------------------------------------------------------------------


GOVDATA_HOSTS = {"ckan.govdata.de": HostLimit(connections=2, interval_s=1.0, reason="test")}


def _due(key: str, host: str) -> DueLink:
    return DueLink(f"t.{key}", "t", "in_review", f"https://{host}/daten/{key}", "Bodenkarte", (key,), 0)


def _check_links(error: Any, links: list[DueLink], **options: Any) -> list[linkcheck.LinkResult]:
    return asyncio.run(
        linkcheck.check_links(
            links, rules=LINK_RULES, hosts=GOVDATA_HOSTS, open_gateway=_opened(Failing(error)), deadline=float("inf"), **options
        )
    )


def test_a_resting_and_a_blocked_host_leave_the_link_unchecked_and_never_broken() -> None:
    links = [_due("a", HOST)]
    for error in (BLOCKED, lambda: HostResting("robots.txt not readable", host=HOST)):
        assert [(r.outcome, r.reason) for r in _check_links(error, links)] == [("unchecked", "host_resting")]
    assert [(r.outcome, r.reason) for r in _check_links(lambda: UpstreamError(404), links)] == [("failed", "http_404")]


def test_the_stop_comes_through_the_hosts_of_a_round_and_the_rounds_of_a_catalogue() -> None:
    with pytest.raises(SourcesStopped):
        _check_links(STOP, [_due("a", HOST), _due("b", "static.example.com"), _due("c", "files.example.com")])
    sources = {"govdata": _govdata(True)}
    with pytest.raises(SourcesStopped):
        _check_links(STOP, [govdata_due("da-ist-er"), _due("a", HOST)], sources=sources)
    blocked = _check_links(BLOCKED, [govdata_due("da-ist-er")], sources=sources)
    assert [(r.outcome, r.reason) for r in blocked] == [("unchecked", "host_resting")]


def _run_linkcheck(monkeypatch: pytest.MonkeyPatch, error: Any, recorded: list[list[linkcheck.LinkResult]]) -> None:
    monkeypatch.setattr(linkcheck, "due_links", lambda conn, **_: [_due("a", HOST)])
    monkeypatch.setattr(linkcheck, "record_results", lambda conn, results, at: recorded.append(list(results)))
    monkeypatch.setattr(linkcheck, "guard_results", lambda conn, *_, **__: [])
    monkeypatch.setattr(linkcheck, "apply_results", lambda conn, **_: None)

    class Conn:
        def transaction(self) -> Any:
            return nullcontext()

    linkcheck.run_linkcheck(Conn(), rules=LINK_RULES, hosts={}, dry_run=False, open_gateway=_opened(Failing(error)))  # type: ignore[arg-type]


def test_a_run_of_the_link_check_books_a_blocked_host_unchecked_and_the_stop_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: list[list[linkcheck.LinkResult]] = []
    _run_linkcheck(monkeypatch, BLOCKED, recorded)
    assert [[(r.outcome, r.reason) for r in booked] for booked in recorded] == [[("unchecked", "host_resting")]]
    recorded.clear()
    with pytest.raises(SourcesStopped):
        _run_linkcheck(monkeypatch, STOP, recorded)
    assert recorded == [], "no link is kept, none as broken"


# --- registers ---------------------------------------------------------------------------------------------------------


CATALOGUES = {"a": ("https://stac.example.com/v1", "api"), "b": ("https://stac2.example.com/v1", "api")}


def test_a_root_that_cannot_be_read_is_a_result_and_the_stop_is_none() -> None:
    def probe(error: Any) -> dict[str, registers.RootCheck]:
        return asyncio.run(registers.probe_roots(CATALOGUES, {}, _opened(Failing(error))))

    assert {check.result for check in probe(lambda: UpstreamUnreachable("down")).values()} == {"unreachable"}
    assert {check.result for check in probe(BLOCKED).values()} == {"resting"}, "a blocked host rests, no more"
    with pytest.raises(SourcesStopped):
        probe(STOP)


def test_the_stop_ends_a_register_run_before_any_candidate_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = {"stac-index": read_sources()["stac-index"]}
    monkeypatch.setattr(registers, "_finds", lambda conn, source_id: ({"a": {"url": CATALOGUES["a"][0], "kind": "api"}}, set()))
    monkeypatch.setattr(registers, "due_keys", lambda *args: ["a"])
    with pytest.raises(SourcesStopped):
        asyncio.run(
            registers.run_registers(
                None, sources, out=tmp_path, day=DAY, limit=5, hosts={}, open_gateway=_opened(Failing(STOP)), known={}  # type: ignore[arg-type]
            )
        )
    assert list(tmp_path.iterdir()) == []


# --- propose -----------------------------------------------------------------------------------------------------------


class Heads(Failing):
    """``HEAD`` answers; ``GET`` raises."""

    async def head(self, url: str, **_: object) -> Any:
        return httpx.Response(200, headers={"content-type": "image/tiff"})


def test_a_file_check_books_an_error_as_unchecked_and_a_blocked_host_too_but_not_the_stop() -> None:
    check = lambda gateway: asyncio.run(propose.check_file(gateway, URL))  # type: ignore[arg-type]  # noqa: E731
    assert (check(Failing(BROKEN)).outcome, check(Failing(BROKEN)).reason) == ("unchecked", "error_runtimeerror")
    assert check(Failing(BLOCKED)).outcome == "unchecked"
    for gateway in (Failing(STOP), Heads(STOP)):  # the stop on the HEAD and on the GET
        with pytest.raises(SourcesStopped):
            check(gateway)


def test_the_items_of_a_collection_are_none_for_an_error_and_the_stop_comes_through() -> None:
    source = read_sources()["fsdi-stac"]
    fetch = lambda gateway: asyncio.run(propose.fetch_items(gateway, source, "c1"))  # type: ignore[arg-type]  # noqa: E731
    assert fetch(Failing(BROKEN)) == ([], "items_unreadable")
    with pytest.raises(SourcesStopped):
        fetch(Failing(STOP))


@pytest.mark.parametrize("error", [BROKEN, STOP], ids=["error", "stop"])
def test_a_source_that_fails_is_counted_and_the_others_go_on_but_the_stop_ends_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Any
) -> None:
    seen: list[propose.ProposeRun] = []
    asked: list[str] = []

    def one(conn: object, source: Any, *, run: propose.ProposeRun, **_: object) -> propose.SourceCount:
        seen.append(run)
        asked.append(source.source_id)
        if len(asked) == 1:
            raise error()
        return propose.SourceCount(new=1)

    monkeypatch.setattr(propose, "propose_source", one)
    sources = [read_sources()["govdata"], read_sources()["opendata-swiss"]]
    kwargs: dict[str, Any] = {"licences": None, "hosts": {}, "out": tmp_path, "day": DAY}
    if error is STOP:
        with pytest.raises(SourcesStopped):
            propose.run_propose(None, sources, **kwargs)  # type: ignore[arg-type]
        assert asked == ["govdata"] and seen[0].sources == {}, "the second source was not asked, none counted as failed"
    else:
        run = propose.run_propose(None, sources, **kwargs)  # type: ignore[arg-type]
        assert run.sources["govdata"].error == "RuntimeError" and run.sources["opendata-swiss"].new == 1


# --- display -----------------------------------------------------------------------------------------------------------


def _block() -> DueBlock:
    address = BlockAddress(DisplayKind.MAP_WMS, f"https://{HOST}/wms", "v1")
    return DueBlock("src.a", "src", "map-wms", address, (0.0, 0.0, 1.0, 1.0), "display_review")


def test_a_probe_that_met_an_error_is_a_note_and_the_stop_ends_the_step(monkeypatch: pytest.MonkeyPatch) -> None:
    due = _candidates([f"www.geoportal-{c}.example.org" for c in "ab"], 2)

    def probing(error: Any):  # type: ignore[no-untyped-def]
        async def probe(resource: object, profile: object, fetch: object) -> None:
            raise error()

        monkeypatch.setitem(display_run.PROBES, "map-wms", probe)
        clock, refused = _Time(), {}
        return asyncio.run(
            display_run._probe_all(due, _real(Switch(), []), {}, float("inf"), clock, 1.0, refused)
        ), refused

    found, _ = probing(BROKEN)
    assert [note.reason for _, note in found] == ["probe_error"] * 4
    with pytest.raises(SourcesStopped):
        probing(STOP)


def test_the_real_gateway_under_the_stop_ends_the_probe_and_the_check_before_a_request_is_sent() -> None:
    sent: list[httpx.Request] = []
    refused: dict[str, str] = {}
    clock = _Time()
    with pytest.raises(SourcesStopped):
        asyncio.run(display_run._probe_all(_candidates(["www.geoportal-a.example.org"], 3), _real(Switch(True), sent),
                                           {}, float("inf"), clock, 1.0, refused))
    with pytest.raises(SourcesStopped):
        asyncio.run(display_run._check_all([_block()], frozenset(), RULES, _real(Switch(True), sent), {}, float("inf"),
                                           clock, refused))
    assert sent == [] and refused == {}


def test_a_block_that_met_an_error_is_unchecked_and_the_stop_ends_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    def checking(error: Any) -> dict[str, Any]:
        async def check_block(*_: object, **__: object) -> None:
            raise error()

        monkeypatch.setattr(display_run, "check_block", check_block)
        return asyncio.run(display_run._check_all([_block()], frozenset(), RULES, _real(Switch(), []), {},
                                                  float("inf"), _Time()))

    assert checking(BROKEN)["src.a"].verdict.reason == "check_error"
    with pytest.raises(SourcesStopped):
        checking(STOP)


def test_the_head_of_a_vector_file_is_a_note_for_an_error_and_the_stop_comes_through() -> None:
    address = BlockAddress(DisplayKind.VECTOR, f"https://{HOST}/roads.gpkg", "v1", legend="style")
    blocks = [DueBlock(f"roads{n}", "src", "vector-file", address, (0.0, 0.0, 1.0, 1.0), "display_review")
              for n in range(3)]

    def heads(error: Any) -> dict[str, Any]:
        async def fetch(url: str, **_: object) -> Answer:
            raise error()

        return asyncio.run(head_vectors(blocks, {"vector-file": PROFILES["vector-file"]}, fetch, deadline=float("inf"),
                                        clock=_Time(), crawl_delay=lambda host: 0.0, max_crawl_delay=1.0, parallel=2))

    assert {note.reason for note in heads(BROKEN).values()} == {"probe_error"}
    with pytest.raises(SourcesStopped):
        heads(STOP)


def test_the_feature_info_of_a_block_is_an_error_code_for_an_error_and_the_stop_comes_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    blocks = [replace(_block(), dataset_id=f"src.{n}") for n in range(3)]

    def ask(error: Any) -> Mapping[str, Any]:
        async def ask_visible(*_: object, **__: object) -> None:
            raise error()

        monkeypatch.setattr(display_info, "ask_visible", ask_visible)
        return asyncio.run(display_info.ask_all(blocks, RULES, Failing(error).get, 1000, float("inf"), _Time(), 2))

    assert {step.result for step in ask(BROKEN).values()} == {"info_error"}
    with pytest.raises(SourcesStopped):
        ask(STOP)


def test_the_head_of_a_raster_file_is_a_note_for_an_error_and_the_stop_comes_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    address = BlockAddress(DisplayKind.RASTER, f"https://{HOST}/dem.tif", "v1")
    blocks = [DueBlock(f"dem{n}", "src", "raster-file", address, (0.0, 0.0, 1.0, 1.0), "display_review")
              for n in range(3)]

    def heads(error: Any) -> dict[str, Any]:
        async def head_raster_file(*_: object, **__: object) -> None:
            raise error()

        monkeypatch.setattr(display_raster, "head_raster_file", head_raster_file)
        return asyncio.run(display_raster.head_rasters(
            blocks, {}, Failing(error).get, rules=RULES, deadline=float("inf"), clock=_Time(),
            crawl_delay=lambda host: 0.0, max_crawl_delay=1.0, parallel=2,
        ))

    assert {note.reason for note in heads(BROKEN).values()} == {"probe_error"}
    with pytest.raises(SourcesStopped):
        heads(STOP)


def test_the_raster_trial_command_counts_an_error_as_aborted_and_lets_the_stop_through(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    class Connection:
        def __enter__(self) -> Connection:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def execute(self, *_: object) -> None:
            return None

    monkeypatch.setattr(trial, "user_agent_from_env", lambda: None)
    monkeypatch.setattr(trial, "read_display_rules", lambda: RULES)
    monkeypatch.setattr(trial, "registry", lambda: SimpleNamespace(host_limits={}))
    monkeypatch.setattr(trial.psycopg, "connect", lambda *_, **__: Connection())
    monkeypatch.setattr(trial, "pick_sources", lambda *_: [f"https://{HOST}/dem.tif"])
    drafts = tmp_path / "drafts.json"

    def run(error: Any) -> int:
        async def probe_sources(*_: object) -> None:
            raise error()

        monkeypatch.setattr(trial, "probe_sources", probe_sources)
        return trial.main(["--want", "1", "--drafts", str(drafts)])

    assert run(BROKEN) == 4
    assert "Raster-Proben abgebrochen (RuntimeError)" in capsys.readouterr().out
    with pytest.raises(SourcesStopped):
        run(STOP)
    assert "abgebrochen" not in capsys.readouterr().out
    assert not drafts.exists()


@pytest.mark.parametrize("stopped_at", [0, 1, 2])
def test_an_unanswered_tile_beside_the_stop_does_not_book_the_block(stopped_at: int) -> None:
    async def fetch(url: str, **_: object) -> Answer:
        if url == f"u{stopped_at}":
            raise SourcesStopped
        raise Unanswered("unreachable")

    urls = ["u0", "u1", "u2"]
    with pytest.raises(SourcesStopped):
        asyncio.run(display_check._fetch_all(fetch, urls))  # type: ignore[arg-type]

    async def only_unanswered(url: str, **_: object) -> Answer:
        raise Unanswered("unreachable")

    verdict = asyncio.run(display_check._fetch_all(only_unanswered, urls))  # type: ignore[arg-type]
    assert (verdict.outcome, verdict.reason) == ("unchecked", "unreachable")


@pytest.mark.parametrize("stop_on_first", [False, True], ids=["set-before", "set-during"])
def test_the_raster_trial_ends_at_the_stop_and_reports_no_probe(stop_on_first: bool) -> None:
    sources = [f"https://h{n}.example.com/f.tif" for n in range(4)]
    reported: list[object] = []
    sent: list[httpx.Request] = []
    opener = _real(Switch(not stop_on_first), sent, stop_on_first=stop_on_first)
    with pytest.raises(SourcesStopped):
        asyncio.run(trial.probe_sources(sources, opener, {}, RULES, 3, lambda index, probed: reported.append(probed)))
    assert reported == [] and len(sent) <= (1 if stop_on_first else 0) * len(sources)


# --- the pulse of the harvester ----------------------------------------------------------------------------------------


class Pulses:
    """The ``stop`` event of ``_pulse``, which ends after ``count`` waits and records them."""

    def __init__(self, count: int) -> None:
        self.left, self.waits = count, 0

    def is_set(self) -> bool:
        return self.left <= 0

    def wait(self, timeout: float) -> bool:
        self.left, self.waits = self.left - 1, self.waits + 1
        return False


def _pulse(monkeypatch: pytest.MonkeyPatch, tick: Any, pulses: int = 2) -> list[str]:
    calls: list[str] = []

    def counted() -> Any:
        calls.append("tick")
        return tick()

    monkeypatch.setattr(harvester.schedule, "tick", counted)
    harvester._pulse(Pulses(pulses))  # type: ignore[arg-type]
    return calls


def test_a_pulse_under_the_stop_runs_no_pass_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "stop").write_text("", encoding="utf-8")
    monkeypatch.setenv(SOURCE_STOP_ENV, str(tmp_path / "stop"))
    caplog.set_level(logging.INFO, logger="earthx.discovery.main")
    assert _pulse(monkeypatch, lambda: asyncio.sleep(0)) == []
    assert caplog.text.count("schedule pass skipped: sources stopped") == 2


@pytest.mark.parametrize("error", [SourcesStopped(), BaseExceptionGroup("g", [SourcesStopped()])], ids=["alone", "group"])
def test_a_pass_ended_by_the_stop_is_logged_and_the_next_pulse_runs(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, error: BaseException
) -> None:
    caplog.set_level(logging.INFO, logger="earthx.discovery.main")
    results = iter([error, None])

    async def tick() -> list[object]:
        if (outcome := next(results)) is not None:
            raise outcome
        return []

    assert _pulse(monkeypatch, tick) == ["tick", "tick"]
    assert caplog.text.count("schedule pass ended: sources stopped") == 1
    assert "failed" not in caplog.text and caplog.text.count("schedule: nothing due") == 1


def test_another_base_exception_in_a_pulse_is_not_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    def tick() -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        _pulse(monkeypatch, tick)


# --- the commands ------------------------------------------------------------------------------------------------------


async def _stopped_async(*_: object, **__: object) -> None:
    raise SourcesStopped


def _stopped(*_: object, **__: object) -> None:
    raise SourcesStopped


@pytest.mark.parametrize("name", ["harvest", "schedule", "linkcheck", "display_run", "propose", "registers"])
def test_each_command_ends_with_76_when_the_stop_ends_its_run(
    name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    module = __import__(f"earthx.discovery.{name}", fromlist=["main"])
    monkeypatch.setattr(module, "configure_logging", lambda: None)
    monkeypatch.setattr(module.psycopg, "connect", lambda *a, **k: nullcontext(object()))
    patches = {
        "harvest": ("_main_async", _stopped_async, ["govdata"]),
        "schedule": ("tick", _stopped_async, []),
        "linkcheck": ("run_linkcheck", _stopped, []),
        "display_run": ("run_display", _stopped, []),
        "propose": ("run_propose", _stopped, ["--out", str(tmp_path)]),
        "registers": ("_main_async", _stopped_async, ["--out", str(tmp_path)]),
    }
    attribute, replacement, argv = patches[name]
    monkeypatch.setattr(module, attribute, replacement)
    if hasattr(module, "guard_pauses"):
        # The line on the guard in the report (M6-30 §2.10) asks the database before the run.
        monkeypatch.setattr(module, "guard_pauses", lambda conn: 0)
    assert module.main(argv) == EXIT_STOPPED
    assert capsys.readouterr().err.endswith(STOPPED_LINE + "\n")


# --- harvest -----------------------------------------------------------------------------------------------------------


class _Source:
    """Answers each request with the next of ``answers``: a response or an exception to raise."""

    def __init__(self, error: Any) -> None:
        self.error, self.asked = error, 0

    async def get(self, url: str, **_: object) -> None:
        self.asked += 1
        raise self.error()


def test_the_stop_in_a_fetch_of_the_harvest_is_neither_counted_nor_waited_for() -> None:
    slept: list[float] = []
    counts = harvest_module.RunCounts()

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    source = _Source(STOP)
    fetch = harvest_module._Fetcher(source, HOST, counts, 50, renew=lambda: None, sleep=sleep)  # type: ignore[arg-type]
    with pytest.raises(SourcesStopped):
        asyncio.run(fetch(URL))
    assert (source.asked, counts.requests, fetch.failures, fetch.rate_limited, slept) == (1, 0, 0, 0, [])


@pytest.mark.parametrize(("protocol", "status"), [("govdata", "interrupted"), ("fsdi-stac", "failed")])
def test_a_run_ended_by_the_stop_is_closed_upstream_and_the_stop_goes_on(
    monkeypatch: pytest.MonkeyPatch, protocol: str, status: str
) -> None:
    finished: list[dict[str, Any]] = []
    pass_ = object()
    monkeypatch.setattr(harvest_module, "harvest_state", lambda conn, source_id: type("S", (), {"resting": False})())
    monkeypatch.setattr(harvest_module, "_kind", lambda conn, source, **_: ("full", None, None))
    monkeypatch.setattr(harvest_module, "start_run", lambda conn, source_id, kind: 1)
    monkeypatch.setattr(harvest_module, "begin_pass", lambda *a, **k: pass_)
    monkeypatch.setattr(harvest_module, "_build_index", lambda run: None)
    monkeypatch.setattr(harvest_module, "_fetch_and_extract", _stopped_async)
    monkeypatch.setattr(harvest_module, "_settle", lambda run: finished.append({"settled": True}))
    monkeypatch.setattr(harvest_module, "finish_run", lambda conn, run_id, **fields: finished.append(fields))
    source = read_sources()[protocol]
    with pytest.raises(SourcesStopped):
        asyncio.run(harvest_module.run_harvest(None, source, gateway=object()))  # type: ignore[arg-type]
    assert [(f["status"], f["stop_reason"]) for f in finished] == [(status, "upstream")]
