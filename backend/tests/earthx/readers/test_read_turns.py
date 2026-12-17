"""The turns of a run's reads (M6-26 §2.1): every read of a source asks for its host's turn and accounts for it after.

No source: the reads here are files on disk, which a fake set of turns treats as a host; the supervisor that answers
over the pipe is in ``tests/earthx/jobs``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import rasterio
from rasterio.errors import RasterioIOError

from earthx.gateway import UpstreamTimeout, UpstreamUnreachable
from earthx.readers import limits
from earthx.readers.failures import connection_failure_kind
from earthx.readers.limits import pace_reads, read_turn, read_turn_async

from .mini_cog import build_mini_cog

HOST = "data.example.org"


class Turns:
    """Records what a read asks and tells, as :class:`~earthx.jobs.child.RunTurns` sends it over the pipe."""

    def __init__(self, *, hosts: frozenset[str] = frozenset({HOST}), refuse: BaseException | None = None) -> None:
        self.hosts = hosts
        self.refuse = refuse
        self.calls: list[tuple] = []

    def paces(self, host: str) -> bool:
        return host in self.hosts

    def timeout_s(self, host: str) -> float | None:
        return 30.0

    def wait(self, host: str) -> None:
        self.calls.append(("pace", host))
        if self.refuse is not None:
            raise self.refuse

    def account(
        self, host: str, requests: int, *, failed: bool = False, retry_after: float | None = None, kind: str | None = None
    ) -> None:
        self.calls.append(("account", host, requests, failed, retry_after, kind))


@pytest.fixture
def turns() -> Iterator[Turns]:
    fake = Turns()
    pace_reads(fake)
    yield fake
    pace_reads(None)


class Cancelled(Exception):
    pass


def test_without_turns_nothing_waits() -> None:
    assert limits.paced_reads() is None
    with read_turn(HOST):
        pass


def test_a_read_takes_one_turn_and_accounts_for_it(turns: Turns) -> None:
    with read_turn(HOST):
        assert limits._IN_TURN.get()
    assert turns.calls == [("pace", HOST), ("account", HOST, 0, False, None, None)]
    assert not limits._IN_TURN.get()


def test_a_read_inside_a_read_takes_no_second_turn(turns: Turns) -> None:
    """A window that opens its file: one turn, the requests of both counted on it."""
    with read_turn(HOST), read_turn(HOST):
        pass
    assert [call[0] for call in turns.calls] == ["pace", "account"]


@pytest.mark.parametrize("host", [None, "results.example.org"])
def test_a_file_on_disk_or_the_store_of_the_results_takes_no_turn(turns: Turns, host: str | None) -> None:
    with read_turn(host):
        pass
    assert turns.calls == []


def test_the_requests_gdal_makes_in_the_turn_are_counted(turns: Turns, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Counter:
        def take(self) -> tuple[int, int]:
            return 3, 4096

    @contextmanager
    def counting(**kwargs: object) -> Iterator[Counter]:
        assert kwargs == {"own_thread_only": True}
        yield Counter()

    monkeypatch.setattr(limits, "counting_gdal_lines", counting)
    path = build_mini_cog(tmp_path / "a.tif")
    with read_turn(HOST), rasterio.open(path) as dataset:
        dataset.read(1)
        assert rasterio.env.getenv()["GDAL_HTTP_TIMEOUT"] == "30"
        assert rasterio.env.getenv()["CPL_DEBUG"] == "ON"
    assert turns.calls[-1] == ("account", HOST, 3, False, None, None)


@pytest.mark.parametrize(
    ("error", "failed", "kind"),
    [
        (RasterioIOError("CURL error: Connection refused"), True, "refused"),
        (RasterioIOError("CURL error: Operation timed out after 15000 milliseconds"), True, None),
        (RasterioIOError("HTTP response code: 503"), True, None),
        (RasterioIOError("HTTP response code: 404"), False, None),
        (ValueError("a block that does not decode"), False, None),
    ],
)
def test_a_read_that_fails_accounts_for_how_it_ended(
    turns: Turns, error: BaseException, failed: bool, kind: str | None
) -> None:
    with pytest.raises(type(error)), read_turn(HOST):
        raise error
    assert turns.calls[-1] == ("account", HOST, 0, failed, None, kind)


def test_a_cancel_while_waiting_accounts_for_nothing(turns: Turns) -> None:
    """The run ends, its supervisor gives back what it asked for (M6-26 §5, Haken)."""
    turns.refuse = Cancelled()
    with pytest.raises(Cancelled), read_turn(HOST):
        raise AssertionError("no read without a turn")
    assert turns.calls == [("pace", HOST)]
    assert not limits._IN_TURN.get()


def test_a_key_of_a_store_takes_one_turn_and_accounts_one_request(turns: Turns) -> None:
    async def read() -> None:
        async with read_turn_async(HOST):
            pass

    asyncio.run(read())
    assert turns.calls == [("pace", HOST), ("account", HOST, 1, False, None, None)]


def test_the_keys_of_a_store_take_their_turns_one_after_the_other(turns: Turns) -> None:
    """One turn at a time per child (``TurnKeeper``): a shard's ranges gathered at once wait in line."""
    inside: list[int] = []

    async def read(index: int) -> None:
        async with read_turn_async(HOST):
            inside.append(index)
            await asyncio.sleep(0)
            assert inside[-1] == index, "another key read while this one held the turn"

    async def gather() -> None:
        await asyncio.gather(*(read(index) for index in range(4)))

    asyncio.run(gather())
    assert [call[0] for call in turns.calls] == ["pace", "account"] * 4


def test_a_key_that_fails_to_connect_counts_for_the_guard(turns: Turns) -> None:
    async def read() -> None:
        async with read_turn_async(HOST):
            raise UpstreamUnreachable("could not be reached") from httpx.ConnectTimeout("timed out")

    with pytest.raises(UpstreamUnreachable):
        asyncio.run(read())
    assert turns.calls[-1] == ("account", HOST, 1, True, None, "connect_timeout")


class TestConnectionFailureKind:
    @pytest.mark.parametrize(
        ("text", "kind"),
        [
            ("CURL error: Failed to connect to data.example.org port 443: Connection refused", "refused"),
            ("CURL error: Connection timed out after 5001 milliseconds", "connect_timeout"),
            ("CURL error: Failed to connect to data.example.org port 443 after 5000 ms: Timed out", "connect_timeout"),
            ("CURL error: Failed to connect to data.example.org port 443: No route to host", "unreachable"),
            ("CURL error: Couldn't connect to server", "unreachable"),
            ("CURL error: Could not resolve host: data.example.org", None),
            ("CURL error: Operation timed out after 15000 milliseconds with 0 bytes received", None),
            ("CURL error: SSL certificate problem: unable to get local issuer certificate", None),
            ("Connection refused", None),
        ],
    )
    def test_gdal_says_it_in_the_words_of_libcurl(self, text: str, kind: str | None) -> None:
        assert connection_failure_kind(RasterioIOError(text)) == kind

    def test_a_gdal_error_wrapped_in_another_is_found(self) -> None:
        try:
            try:
                raise RasterioIOError("CURL error: Connection refused")
            except RasterioIOError as inner:
                raise RuntimeError("a block could not be read") from inner
        except RuntimeError as outer:
            assert connection_failure_kind(outer) == "refused"

    @pytest.mark.parametrize(
        ("cause", "kind"),
        [
            (httpx.ConnectTimeout("timed out"), "connect_timeout"),
            (httpx.ReadTimeout("timed out"), None),
            (httpx.ConnectError("failed", request=None), "unreachable"),  # type: ignore[arg-type]
        ],
    )
    def test_a_gateway_says_it_in_its_cause(self, cause: Exception, kind: str | None) -> None:
        try:
            raise UpstreamTimeout("did not answer") from cause
        except UpstreamTimeout as error:
            assert connection_failure_kind(error) == kind

    def test_a_refused_connection_of_a_gateway(self) -> None:
        refused = httpx.ConnectError("failed")
        refused.__cause__ = ConnectionRefusedError(111, "refused")
        try:
            raise UpstreamUnreachable("could not be reached") from refused
        except UpstreamUnreachable as error:
            assert connection_failure_kind(error) == "refused"
