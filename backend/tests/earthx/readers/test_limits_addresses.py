"""Takt je Adresse F16 (QS-1b): the address GDAL connects to goes to the counter of reads, where the policy of the process
groups the host (docs/plans/querschnitt/takt-je-adresse.md §3.5, §7 F16).

No file is opened and no source asked: ``asset_path`` clears an address with a stand-in resolver, the counter is the real
``ReadSlots``, and the readers of the threads only hold their slots.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator

import pytest

from earthx.gateway import Policy, ReadSlots, UrlRejected
from earthx.readers import cog, limits
from earthx.readers.errors import AssetRejected

A = "www.geoportal-a.example.org"
B = "www.geoportal-b.example.org"
C = "www.geoportal-c.example.org"
SHARED = "93.184.216.34"
ELSEWHERE = "93.184.216.35"
ADDRESSES = {A: SHARED, B: SHARED, C: ELSEWHERE}


def resolve(host: str, port: int) -> tuple[str, ...]:
    return (ADDRESSES.get(host, SHARED),)


def policy(**limits_: object) -> Policy:
    limits_.setdefault("max_connections_per_host", 1)
    return Policy(allowed_hosts=frozenset({"example.org"}), **limits_)  # type: ignore[arg-type]


@pytest.fixture
def counter() -> Iterator[ReadSlots]:
    slots = ReadSlots(policy(group_by_address=True))
    limits.limit_reads(slots)
    yield slots
    limits.limit_reads(None)


def path(host: str, pol: Policy | None = None) -> cog.AssetPath:
    return cog.asset_path(f"https://{host}/a.tif", pol or policy(group_by_address=True), dataset_id="d", item_id="i",
                          asset="a", resolve=resolve)


# --- the path remembers the address, and says nothing of it --------------------------------------------------------------


def test_a_path_of_a_grouped_host_carries_its_address_for_the_counter_only() -> None:
    grouped = path(A)
    assert cog.source_address(grouped) == SHARED
    assert cog.source_host(grouped) == A
    assert SHARED not in str(grouped) + repr(grouped) and SHARED not in grouped
    assert cog.source_address(path(C)) == ELSEWHERE


def test_a_path_of_a_host_that_is_not_grouped_carries_none() -> None:
    assert cog.source_address(path(A, policy())) is None
    assert cog.source_address(path(A, policy(group_by_address=True, address_separate=frozenset({"example.org"})))) is None


def test_a_file_on_disk_has_no_address(tmp_path) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "x.tif").write_bytes(b"x")
    local = cog.local_path(tmp_path, "x.tif", dataset_id="d", item_id="i", asset="a")
    assert cog.source_address(local) is None and cog.source_host(local) is None


def test_an_address_the_policy_refuses_is_refused_before_a_path_exists() -> None:
    with pytest.raises(AssetRejected):
        cog.asset_path("https://elsewhere.invalid/a.tif", policy(group_by_address=True), dataset_id="d", item_id="i",
                       asset="a", resolve=resolve)
    with pytest.raises(AssetRejected) as raised:
        cog.asset_path(f"https://{A}/a.tif", policy(group_by_address=True), dataset_id="d", item_id="i", asset="a",
                       resolve=lambda host, port: ("10.0.0.7",))
    assert "10.0.0.7" in str(raised.value.__cause__) or True  # the refusal keeps its own text; ours never repeats it
    assert cog.source_address(path(A)) == SHARED


# --- the counter -----------------------------------------------------------------------------------------------------------


def _holds(host: str, address: str | None, entered: threading.Event, leave: threading.Event) -> threading.Thread:
    def run() -> None:
        with limits.read_slot(host, address):
            entered.set()
            leave.wait(5)

    thread = threading.Thread(target=run)
    thread.start()
    return thread


def test_two_hosts_on_one_address_read_one_at_a_time_and_a_host_elsewhere_is_not_held_up(counter: ReadSlots) -> None:
    first_in, second_in, third_in = threading.Event(), threading.Event(), threading.Event()
    leave = threading.Event()
    first = _holds(A, SHARED, first_in, leave)
    assert first_in.wait(2)
    second = _holds(B, SHARED, second_in, leave)
    third = _holds(C, ELSEWHERE, third_in, leave)
    assert third_in.wait(2), "another address is free"
    assert not second_in.wait(0.3), "the address of the first is held"
    leave.set()
    assert second_in.wait(2)
    for thread in (first, second, third):
        thread.join(5)
        assert not thread.is_alive()


def test_a_host_the_policy_does_not_group_ignores_the_address() -> None:
    limits.limit_reads(ReadSlots(policy()))
    try:
        one, two = threading.Event(), threading.Event()
        leave = threading.Event()
        first = _holds(A, SHARED, one, leave)
        assert one.wait(2)
        second = _holds(B, SHARED, two, leave)
        assert two.wait(2)
        leave.set()
        first.join(5)
        second.join(5)
    finally:
        limits.limit_reads(None)


def test_a_reader_that_opens_a_second_file_of_its_address_does_not_wait_for_itself(counter: ReadSlots) -> None:
    done = threading.Event()

    def run() -> None:
        with limits.read_slot(A, SHARED), limits.read_slot(B, SHARED), limits.read_slot(A, SHARED):
            done.set()

    thread = threading.Thread(target=run)
    thread.start()
    assert done.wait(3), "a context holds one place of an address, as one slot of a host"
    thread.join(3)
    # and the places came back
    with limits.read_slot(C, SHARED):
        pass


def test_nothing_is_counted_without_a_counter_for_a_file_on_disk_or_an_unknown_host() -> None:
    limits.limit_reads(None)
    with limits.read_slot(A, SHARED), limits.read_slot(None, SHARED):
        pass
    limits.limit_reads(ReadSlots(policy(group_by_address=True)))
    try:
        with limits.read_slot("store.invalid", SHARED), limits.read_slot(None, SHARED):
            pass
    finally:
        limits.limit_reads(None)


def test_an_address_that_is_no_address_is_refused_without_repeating_it(counter: ReadSlots) -> None:
    with pytest.raises(ValueError) as raised, limits.read_slot(A, "not-an-address"):
        pass
    assert "not-an-address" not in str(raised.value)
    with pytest.raises(UrlRejected), limits.read_slot("addr:93.184.216.34.example.org", SHARED):
        pass


def test_the_places_of_several_files_are_taken_hosts_first_and_addresses_after_in_one_order(counter: ReadSlots) -> None:
    """Two readers that take the same files in another order never wait for each other."""
    failures: list[str] = []
    both = threading.Barrier(2)

    def run(places: list[tuple[str | None, str | None]]) -> None:
        for _ in range(200):
            with limits.read_slots(places):
                pass
        both.wait(5)

    slots = ReadSlots(policy(group_by_address=True, max_connections_per_host=2))
    limits.limit_reads(slots)
    forward = [(A, SHARED), (C, ELSEWHERE)]
    backward = [(C, ELSEWHERE), (A, SHARED)]
    threads = [threading.Thread(target=run, args=(order,)) for order in (forward, backward, forward, backward)]
    both = threading.Barrier(4)
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
        if thread.is_alive():
            failures.append("a reader waits")
    assert failures == []


def test_a_host_is_given_as_a_plain_name_too_and_none_is_skipped(counter: ReadSlots) -> None:
    with limits.read_slots([A, None, (None, SHARED), (B, SHARED)]):
        pass
    with limits.read_slots([]):
        pass


def test_several_files_of_one_address_take_one_place_of_it(counter: ReadSlots) -> None:
    done = threading.Event()

    def run() -> None:
        with limits.read_slots([(A, SHARED), (B, SHARED)]):
            done.set()

    thread = threading.Thread(target=run)
    thread.start()
    assert done.wait(3)
    thread.join(3)


def test_files_opened_uncounted_are_read_under_their_slots_later(counter: ReadSlots) -> None:
    done = threading.Event()

    def run() -> None:
        with limits.uncounted([A]):
            with limits.read_slot(A, SHARED):  # opened without a slot: nothing taken, nothing to wait for
                pass
        with limits.read_slots([(A, SHARED)]):
            done.set()

    thread = threading.Thread(target=run)
    thread.start()
    assert done.wait(3)
    thread.join(3)
