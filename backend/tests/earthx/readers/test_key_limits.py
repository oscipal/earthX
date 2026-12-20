"""The places of a user's key across all instances (M5-47 plan §3.7, H7 = 1; adr/0034 §7.3)."""

from __future__ import annotations

import asyncio

import pytest

from earthx.readers.key_limits import KEYED_INSTANCES_ENV, KeyLimits, keyed_instances, share_per_process

pytestmark = pytest.mark.anyio


class TestTheShare:
    @pytest.mark.parametrize(("instances", "share"), [(1, 4), (2, 2), (3, 1), (4, 1)])
    def test_each_process_gets_its_floor_so_the_sum_stays_within_the_provider(self, instances: int, share: int) -> None:
        assert share_per_process({"cdse": 4}, instances) == {"cdse": share}
        assert share * instances <= 4

    def test_a_share_of_none_is_an_error_naming_the_variable(self) -> None:
        with pytest.raises(ValueError, match=KEYED_INSTANCES_ENV):
            share_per_process({"cdse": 4, "other": 8}, 5)

    def test_without_the_variable_there_is_one_instance(self) -> None:
        assert keyed_instances({}) == 1
        assert keyed_instances({KEYED_INSTANCES_ENV: "3"}) == 3

    @pytest.mark.parametrize("raw", ["0", "-1", "two", "2.0", "", "65", " 2"])
    def test_a_wrong_count_of_instances_is_refused(self, raw: str) -> None:
        with pytest.raises(ValueError, match=KEYED_INSTANCES_ENV):
            keyed_instances({KEYED_INSTANCES_ENV: raw})

    @pytest.mark.parametrize("share", [0, -1, 1.5])
    def test_limits_without_a_place_are_refused(self, share: object) -> None:
        with pytest.raises(ValueError):
            KeyLimits({"cdse": share})  # type: ignore[dict-item]


class TestThePlaces:
    async def test_one_account_never_has_more_requests_in_flight_than_its_share(self) -> None:
        limits = KeyLimits({"cdse": 2})
        running = peak = 0

        async def request() -> None:
            nonlocal running, peak
            async with limits.place("account-a", "cdse"):
                running += 1
                peak = max(peak, running)
                await asyncio.sleep(0.01)
                running -= 1

        await asyncio.gather(*(request() for _ in range(9)))
        assert peak == 2
        assert limits.in_use("account-a", "cdse") == 0

    async def test_a_second_account_does_not_wait_for_the_first(self) -> None:
        limits = KeyLimits({"cdse": 1})
        held = asyncio.Event()
        release = asyncio.Event()

        async def first() -> None:
            async with limits.place("account-a", "cdse"):
                held.set()
                await release.wait()

        task = asyncio.create_task(first())
        await held.wait()
        async with asyncio.timeout(1):
            async with limits.place("account-b", "cdse"):
                assert limits.in_use("account-a", "cdse") == 1
        release.set()
        await task

    async def test_a_request_waits_and_is_not_refused(self) -> None:
        limits = KeyLimits({"cdse": 1})
        order: list[str] = []

        async def request(name: str) -> None:
            async with limits.place("account-a", "cdse"):
                order.append(name)
                await asyncio.sleep(0.01)

        await asyncio.gather(request("one"), request("two"))
        assert sorted(order) == ["one", "two"]

    async def test_a_failing_request_gives_its_place_back(self) -> None:
        limits = KeyLimits({"cdse": 1})
        with pytest.raises(RuntimeError):
            async with limits.place("account-a", "cdse"):
                raise RuntimeError("the source failed")
        async with asyncio.timeout(1):
            async with limits.place("account-a", "cdse"):
                pass
        assert limits.in_use("account-a", "cdse") == 0

    async def test_an_account_leaves_nothing_behind_when_its_last_request_ends(self) -> None:
        limits = KeyLimits({"cdse": 1})
        for number in range(50):
            async with limits.place(f"account-{number}", "cdse"):
                pass
        assert limits._places == {}

    async def test_a_provider_without_a_limit_or_a_request_without_account_is_refused(self) -> None:
        limits = KeyLimits({"cdse": 1})
        with pytest.raises(KeyError):
            async with limits.place("account-a", "elsewhere"):
                pass
        with pytest.raises(ValueError):
            async with limits.place("", "cdse"):
                pass
