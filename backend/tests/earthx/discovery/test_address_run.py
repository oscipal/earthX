"""Takt je Adresse, PR 2 (QS-1b): what a display run plans and holds by address, and what a request that waited too long
for an address is (docs/plans/querschnitt/takt-je-adresse.md §3.6, §5.2, §7b.1).

The gateway is the real one with a stand-in resolver and ``httpx.MockTransport``; nothing is asked of a source
(adr/0002). The shared turns across processes are tested in ``tests/integration/test_source_addresses.py``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, date, datetime
from types import MappingProxyType

import httpx
import pytest

from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_checks import NOT_UNANSWERED, DueBlock
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.hosts import HostLimit, HostLimits
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.discovery import display_probe, display_run
from earthx.discovery.display_addresses import AddressPlans, Places
from earthx.discovery.display_fetch import TRANSIENT, Unanswered
from earthx.discovery.display_probe import Note
from earthx.discovery.display_queue import DisplayCandidate, ListedRow, build_display_queue, host_cap, queue_hosts
from earthx.discovery.display_run import _check_all, _plan_addresses, _probe_all, _reason, display_policy, gateway_fetch
from earthx.discovery.steering import Steering
from earthx.gateway import AddressBusy, AddressGroup, Gateway, HostResting, Policy

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)
RULES = DisplayRules(paid_offer=False)
PROFILES = read_display_profiles()
SHARED = "93.184.216.34"
ELSEWHERE = "93.184.216.35"
SECRET = (SHARED, ELSEWHERE, f"addr:{SHARED}")


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({"lic-k1": _term("lic-k1", "K1")})


def _wms(host: str, n: int) -> dict[str, str]:
    return {"format": "WMS", "href": f"https://{host}/{n}/wms?service=WMS"}


def _row(host: str, n: int, **values: object) -> ListedRow:
    fields = {"source_id": "src", "category": "elevation", "publisher": "Example Office", "license_ref": "lic-k1",
              "account": "none", "approved_on": date(2026, 11, 20), **values}
    return ListedRow(f"src.{host}.{n}", source_key=f"{host}.{n}", resources=(_wms(host, n),), **fields)  # type: ignore[arg-type]


def _queue(rows: list[ListedRow], groups: dict[str, object] | None, steering: Steering | None = None):
    return build_display_queue(rows, profiles=PROFILES, terms=TERMS, rules=RULES, blocked=(),
                               steering=steering or Steering(), probes=frozenset(PROFILES), now=NOW, address_of=groups)


def _per_host(queue) -> dict[str, int]:
    counts: dict[str, int] = {}
    for candidate in queue.due:
        host = candidate.resource["href"].split("/")[2]
        counts[host] = counts.get(host, 0) + 1
    return counts


# --- the amount of a run, per address -------------------------------------------------------------------------------


def test_the_hosts_of_one_address_share_what_fits_for_one_host_and_a_host_alone_keeps_its_own() -> None:
    shared = [f"www.geoportal-{i:02d}.example.org" for i in range(23)]
    rows = [_row(host, n) for host in shared for n in range(100)] + [_row("alone.example.org", n) for n in range(100)]
    groups = {host: "one-server" for host in shared} | {"alone.example.org": None}
    counts = _per_host(_queue(rows, groups))
    assert sum(counts[host] for host in shared) == host_cap(RULES) == 450
    assert counts["alone.example.org"] == 100


def test_the_amount_of_an_address_is_handed_out_to_its_hosts_in_turn() -> None:
    shared = [f"www.geoportal-{i:02d}.example.org" for i in range(23)]
    # The first host of the order has 400 entries, the others 17 each: it must not take the whole amount.
    rows = [_row(shared[0], n) for n in range(400)] + [_row(host, n) for host in shared[1:] for n in range(17)]
    counts = _per_host(_queue(rows, {host: "one-server" for host in shared}))
    assert sum(counts.values()) == 450
    assert all(counts[host] == 17 for host in shared[1:])
    assert counts[shared[0]] == 450 - 22 * 17


def test_without_the_addresses_the_queue_is_as_before() -> None:
    shared = [f"www.geoportal-{i:02d}.example.org" for i in range(3)]
    rows = [_row(host, n) for host in shared for n in range(500)]
    for groups in (None, {}, {host: None for host in shared}):
        assert set(_per_host(_queue(rows, groups)).values()) == {450}


def test_a_pinned_entry_keeps_its_place_in_the_turn_of_its_address() -> None:
    rows = [_row("a.example.org", n) for n in range(450)] + [_row("b.example.org", 0)]
    pinned = Steering(pin=("src.b.example.org.0",))
    queue = _queue(rows, {"a.example.org": "one-server", "b.example.org": "one-server"}, pinned)
    assert queue.due[0].row.dataset_id == "src.b.example.org.0"
    assert sum(_per_host(queue).values()) == 450


def test_the_hosts_the_run_resolves_are_those_of_entries_without_a_block_and_not_blocked() -> None:
    rows = [_row("a.example.org", 1), _row("b.example.org", 1, has_block=True), _row("c.example.org", 1)]
    assert queue_hosts(rows, {"c.example.org"}) == frozenset({"a.example.org"})
    broken = ListedRow("src.x", "src", "x", "elevation", None, None, None, None, ({"format": "WMS", "href": 4},))
    assert queue_hosts([broken]) == frozenset()


# --- the places of a step ---------------------------------------------------------------------------------------------


def _resolver(addresses: dict[str, str]):
    def resolve(host: str, port: int) -> tuple[str, ...]:
        return (addresses.get(host, SHARED),)

    return resolve


HOSTS = [f"www.geoportal-{c}.example.org" for c in "abc"]


@pytest.mark.anyio
async def test_the_plans_ask_for_each_host_once_and_a_host_that_is_not_grouped_stands_alone() -> None:
    policy = display_policy(frozenset({*HOSTS, "s3.example.org"}), {"s3.example.org": HostLimit(32, None, "r")},
                            probe=True, max_bytes=1024)
    asked: list[str] = []

    def resolve(host: str, port: int) -> tuple[str, ...]:
        asked.append(host)
        return (SHARED,)

    plans = AddressPlans()
    async with Gateway(policy, resolve=resolve) as gateway:
        await plans.resolve(gateway, [*HOSTS, "s3.example.org"])
        await plans.resolve(gateway, [*HOSTS, "s3.example.org"])
    assert sorted(asked) == sorted(HOSTS), "no resolution for a host with its own line, none twice"
    assert len({plans.group_of(host) for host in HOSTS}) == 1 and isinstance(plans.group_of(HOSTS[0]), AddressGroup)
    assert plans.group_of("s3.example.org") is None and plans.group_of("unknown.example.org") is None


@pytest.mark.anyio
async def test_a_host_that_does_not_resolve_plans_alone_and_its_error_says_nothing() -> None:
    def resolve(host: str, port: int) -> tuple[str, ...]:
        return ("10.0.0.7",) if host == HOSTS[0] else (SHARED,)

    plans = AddressPlans()
    async with Gateway(display_policy(frozenset(HOSTS), {}, probe=True, max_bytes=1), resolve=resolve) as gateway:
        await plans.resolve(gateway, HOSTS)
    assert plans.group_of(HOSTS[0]) is None and plans.group_of(HOSTS[1]) is not None
    assert "10.0.0.7" not in repr(plans.groups())


@pytest.mark.anyio
async def test_a_gateway_without_an_address_of_plans_every_host_alone() -> None:
    class Bare:
        pass

    plans = AddressPlans()
    await plans.resolve(Bare(), HOSTS)  # type: ignore[arg-type]
    assert [plans.group_of(host) for host in HOSTS] == [None, None, None]


@pytest.mark.anyio
async def test_blocks_of_one_address_work_one_at_a_time_and_the_others_go_on() -> None:
    plans = AddressPlans()
    plans._groups.update({HOSTS[0]: AddressGroup("a"), HOSTS[1]: AddressGroup("a"), HOSTS[2]: AddressGroup("b")})
    places = Places(plans, 1)
    inside: dict[str, int] = {"a": 0, "b": 0}
    most = {"a": 0, "b": 0}

    async def work(host: str, key: str) -> None:
        async with places.hold(host):
            inside[key] += 1
            most[key] = max(most[key], inside[key])
            for _ in range(5):
                await asyncio.sleep(0)
            inside[key] -= 1

    await asyncio.gather(*(work(HOSTS[i % 2], "a") for i in range(6)), *(work(HOSTS[2], "b") for _ in range(3)))
    assert most == {"a": 1, "b": 1}
    wider = Places(plans, 2)
    held = 0
    peak = 0

    async def pair() -> None:
        nonlocal held, peak
        async with wider.hold(HOSTS[0]):
            held += 1
            peak = max(peak, held)
            await asyncio.sleep(0.01)
            held -= 1

    await asyncio.gather(*(pair() for _ in range(5)))
    assert peak == 2


@pytest.mark.anyio
async def test_a_block_that_is_cancelled_while_it_waits_gives_nothing_back_twice() -> None:
    plans = AddressPlans()
    plans._groups[HOSTS[0]] = AddressGroup("a")
    places = Places(plans, 1)
    release = asyncio.Event()

    async def holder() -> None:
        async with places.hold(HOSTS[0]):
            await release.wait()

    first = asyncio.create_task(holder())
    await asyncio.sleep(0)
    waiter = asyncio.create_task(holder())
    await asyncio.sleep(0)
    waiter.cancel()
    release.set()
    await first
    with pytest.raises(asyncio.CancelledError):
        await waiter
    async with places.hold(HOSTS[0]):  # free again
        pass


def test_a_step_without_plans_holds_nothing() -> None:
    async def go() -> bool:
        async with Places(None, 1).hold(HOSTS[0]):
            return True

    assert asyncio.run(go())


# --- a step of the run over a gateway that groups ---------------------------------------------------------------------


def _candidates(hosts: list[str], per_host: int) -> list[DisplayCandidate]:
    profile = PROFILES["map-wms"]
    return [DisplayCandidate(_row(host, n), profile, "K1", resource=_wms(host, n)) for host in hosts for n in range(per_host)]


def _opener(addresses: dict[str, str], clock):  # type: ignore[no-untyped-def]
    @asynccontextmanager
    async def open_gateway(policy: Policy) -> AsyncIterator[Gateway]:
        async with Gateway(policy, transport=httpx.MockTransport(lambda r: httpx.Response(404)),
                           resolve=_resolver(addresses), sleep=clock.sleep, clock=clock) as gateway:
            yield gateway

    return open_gateway


class _Time:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


@pytest.mark.anyio
async def test_the_probe_holds_one_block_per_address_and_a_host_of_another_address_is_not_held_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inside: dict[str, int] = {}
    most: dict[str, int] = {}
    address_of = {HOSTS[0]: "a", HOSTS[1]: "a", HOSTS[2]: "b"}

    async def probe(resource, profile, fetch):  # type: ignore[no-untyped-def]
        key = address_of[resource["href"].split("/")[2]]
        inside[key] = inside.get(key, 0) + 1
        most[key] = max(most.get(key, 0), inside[key])
        for _ in range(4):
            await asyncio.sleep(0)
        inside[key] -= 1
        return Note("probed")

    monkeypatch.setitem(display_probe.PROBES, "map-wms", probe)
    monkeypatch.setitem(display_run.PROBES, "map-wms", probe)
    clock = _Time()
    addresses = {HOSTS[0]: SHARED, HOSTS[1]: SHARED, HOSTS[2]: ELSEWHERE}
    plans = AddressPlans()
    found = await _probe_all(_candidates(HOSTS, 6), _opener(addresses, clock), {}, float("inf"), clock, 1.0,
                             plans=plans)
    assert len(found) == 18 and all(note.reason == "probed" for _, note in found)
    assert most == {"a": 1, "b": 1}


@pytest.mark.anyio
async def test_blocks_that_do_not_start_after_the_budget_have_no_result_at_all(monkeypatch: pytest.MonkeyPatch) -> None:
    async def probe(resource, profile, fetch):  # type: ignore[no-untyped-def]
        raise AssertionError("no probe after the end of the budget")

    monkeypatch.setitem(display_run.PROBES, "map-wms", probe)
    clock = _Time()
    open_gateway = _opener({}, clock)
    assert await _probe_all(_candidates(HOSTS, 2), open_gateway, {}, clock() - 1, clock, 1.0) == []
    block = DueBlock("src.a", "src", "map-wms", BlockAddress(DisplayKind.MAP_WMS, f"https://{HOSTS[0]}/wms", "v1"),
                     (0.0, 0.0, 1.0, 1.0), "display_review")
    assert await _check_all([block], frozenset(), RULES, open_gateway, {}, clock() - 1, clock) == {}


@pytest.mark.anyio
async def test_the_planning_asks_nothing_of_a_host_twice_and_sends_nothing() -> None:
    sent: list[httpx.Request] = []
    asked: list[str] = []

    def resolve(host: str, port: int) -> tuple[str, ...]:
        asked.append(host)
        return (SHARED,)

    @asynccontextmanager
    async def open_gateway(policy: Policy) -> AsyncIterator[Gateway]:
        async with Gateway(policy, transport=httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200)),
                           resolve=resolve) as gateway:
            yield gateway

    plans = AddressPlans()
    await _plan_addresses(plans, set(HOSTS), open_gateway, {})
    await _plan_addresses(plans, set(HOSTS), open_gateway, {})
    assert sorted(asked) == sorted(HOSTS) and sent == []
    assert len(set(plans.groups().values())) == 1


# --- a request that waited too long for its address ------------------------------------------------------------------


def test_an_address_that_was_busy_is_no_resting_host_and_no_answer() -> None:
    busy = AddressBusy(host=HOSTS[0])
    assert isinstance(busy, HostResting), "the kind it is, so that a caller that knows only the host still stops"
    assert _reason(busy) == "address_busy" and _reason(HostResting("rests", host=HOSTS[0])) == "host_resting"
    assert "address_busy" in TRANSIENT and "address_busy" in NOT_UNANSWERED
    assert not any(secret in str(busy) + repr(busy) for secret in SECRET)


@pytest.mark.anyio
async def test_a_fetch_that_met_a_busy_address_is_unanswered_with_that_code() -> None:
    class Busy:
        async def get(self, url: str, **_: object) -> object:
            raise AddressBusy(host=HOSTS[0])

    with pytest.raises(Unanswered) as raised:
        await gateway_fetch(Busy(), "tile")(f"https://{HOSTS[0]}/x")  # type: ignore[arg-type]
    assert raised.value.reason == "address_busy"


def test_the_run_numbers_name_no_address(tmp_path) -> None:  # type: ignore[no-untyped-def]
    run = display_run.DisplayRun(dry_run=True, trial=False)
    run.checked[("map-wms", "unchecked", "address_busy")] += 3
    text = json.dumps(display_run.run_numbers(run), default=str) + display_run.summary_text(run)
    assert "address_busy" in text and not any(secret in text for secret in SECRET)


def test_hosts_with_a_line_and_in_the_list_keep_their_own_turn_in_every_step() -> None:
    hosts = HostLimits({"s3.example.org": HostLimit(32, None, "r")}, frozenset({"cdn.example.org"}))
    policy = display_policy(frozenset({"s3.example.org", "cdn.example.org", HOSTS[0]}), hosts, probe=True, max_bytes=1)
    assert [policy.groups_by_address(h) for h in ("s3.example.org", "cdn.example.org", "img.cdn.example.org", HOSTS[0])] == [
        False, False, False, True]
    assert replace(policy, group_by_address=False).groups_by_address(HOSTS[0]) is False


@pytest.mark.anyio
async def test_no_file_of_a_run_and_no_log_line_names_an_address(caplog: pytest.LogCaptureFixture) -> None:
    # Takt je Adresse §3.8: a gateway that groups hosts by their address (a stand-in resolver gives them one) runs the
    # probe of the display and the link check; their files and the lines of the log carry no address and no key.
    from earthx.catalog.link_checks import DueLink
    from earthx.discovery import linkcheck

    clock = _Time()
    addresses = {HOSTS[0]: SHARED, HOSTS[1]: SHARED, HOSTS[2]: ELSEWHERE}
    caplog.set_level("DEBUG")

    found = await _probe_all(_candidates(HOSTS, 2), _opener(addresses, clock), {}, float("inf"), clock, 1.0,
                             plans=AddressPlans())
    run = display_run.DisplayRun(dry_run=True, trial=False)
    for _, note in found:
        run.probed[("map-wms", "K1", note.reason)] += 1
    assert run.probed
    display_json = json.dumps(display_run.run_numbers(run), default=str)
    display_md = display_run.summary_text(run)

    due = [DueLink(f"t.{n}", "t", "in_review", f"https://{host}/daten/{n}", "X", (str(n),), 0)
           for n, host in enumerate(HOSTS)]
    link_run = linkcheck.LinkRun(dry_run=True, due=len(due))
    link_run.results = await linkcheck.check_links(
        due, rules=linkcheck.load_link_rules(), hosts={}, open_gateway=_opener(addresses, clock),
        deadline=float("inf"), clock=clock)
    assert len(link_run.results) == len(due)
    link_json = json.dumps(linkcheck.run_numbers(link_run, {}), default=str)
    link_md = linkcheck.summary_text(link_run, {})

    log = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    assert "gateway request" in log
    for name, text in (("display.json", display_json), ("anzeige.md", display_md), ("linkcheck.json", link_json),
                       ("linkcheck.md", link_md), ("log", log)):
        assert not any(secret in text for secret in SECRET), name
        assert "addr:" not in text, name
