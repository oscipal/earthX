"""Every way to a source holds the turn of the address and names itself in the log (QS-4, Harvest-Lauf 19.12.2026).

The run of 19.12.2026 logged 139 requests to one host without ``gateway_kind``: the log could not say which way sent
them. Two guards: a walk over the syntax tree finds every ``Policy(...)`` in ``backend/earthx`` outside ``gateway`` and
asks that it names its way (``kind``), groups by address and keeps hosts with a line apart, unless it is listed below
with its reason (so is every ``replace`` that changes one of these); and the policy of each step of the harvest sends
two requests to two hosts without a line on one address, which, robots.txt included, must lie a turn apart and name the
step. A new way without either goes red here. Hosts with a line of their own keep their own turn
(``docs/plans/querschnitt/takt-je-adresse.md`` §3.3 rule 2); that is not this guard's to change.
"""

from __future__ import annotations

import ast
import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from earthx.catalog.hosts import HARVEST_MIN_INTERVAL_S, HostLimit, HostLimits
from earthx.discovery import display_run, harvest, health, linkcheck, materialize, propose, registers
from earthx.gateway import Policy, client
from earthx.gateway.client import Gateway
from earthx.gateway.policy import KIND_CODE

pytestmark = pytest.mark.anyio

PACKAGE = Path(__file__).resolve().parents[2] / "earthx"

#: The policies of a way to a source: ``module:function`` and the kind its lines name.
WAYS = {
    "api.dependencies:build_geocoder": "geocode",
    "api.dependencies:policy_from_registry": "read",
    "discovery.display_run:display_policy": "display",
    "discovery.harvest:source_policy": "catalog",
    "discovery.health:policy_for": "health",
    "discovery.linkcheck:link_policy": "link",
    "discovery.materialize:_policy_for": "materialize",
    "discovery.propose:file_policy": "file",
    "discovery.registers:root_policy": "register",
    "readers.cog:listed_raster_policy": "listed_raster",
    "readers.mapimage:map_image_policy": "map_image",
}
#: Ways that need no ``address_separate``, with the reason.
SEPARATE_NOT_NEEDED = {
    # One host from the environment per gateway, without the limits of hosts.yaml: no line it could keep apart.
    "api.dependencies:build_geocoder",
}
#: A way that names its kind and does not group here, with the reason.
UNGROUPED = {
    # A job reads the hosts of full entries, each with a line of its own (§3.3 rule 2); its turns are the supervisor's.
    "readers.access:read_access_for": "read",
    # One host per gateway; the job's supervisor holds the turn of host and address for it (M6-26).
    "readers.vector_source:_source_policy": "vector",
    # The keyed run's own gateway in its child (M5-48 §2.4): each read waits for its place of the key (KeyLimits) and the
    # turn of its host (`read_turn_async`) before it sends, as the reads of a job do.
    "readers.keyed:child_via": "read",
}
#: Policies that send nothing: an allowlist for ``inspect_url``, ``within`` or the options of GDAL.
CHECKS = {
    "api.intake:_check_hosts_of",
    "api.intake:_prepare",
    "api.intake:crop_recipe_json",
    "api.intake:describe_bands",
    "readers.access:check_hrefs",
    "readers.access:process_gdal_options",
}


#: The fields of a policy that set the turn or the name of a way; a ``replace`` that sets one is a way of its own.
PACING = {"group_by_address", "address_separate", "min_interval_s", "host_intervals", "kind"}
#: Every ``replace(policy, ...)`` that sets one of them, with the reason.
REPLACES = {
    # The read of a raster file through GDAL groups the policy of the job's read (``read``, M6-26).
    "processing.raster_convert:open_remote",
}


def _is_policy(call: ast.Call) -> bool:
    func = call.func
    return (isinstance(func, ast.Name) and func.id == "Policy") or (
        isinstance(func, ast.Attribute) and func.attr == "Policy"
    )


def _is_pacing_replace(call: ast.Call) -> bool:
    func = call.func
    named = (isinstance(func, ast.Name) and func.id == "replace") or (
        isinstance(func, ast.Attribute) and func.attr == "replace" and isinstance(func.value, ast.Name)
        and func.value.id == "dataclasses"
    )
    return named and any(keyword.arg in PACING for keyword in call.keywords)


def _calls(test: Callable[[ast.Call], bool]) -> dict[str, list[ast.Call]]:
    """Every matching call outside ``gateway``, by the innermost function around it (``<module>`` outside any)."""
    found: dict[str, list[ast.Call]] = defaultdict(list)
    for path in sorted(PACKAGE.rglob("*.py")):
        if path.parent.name == "gateway":
            continue
        module = ".".join(path.relative_to(PACKAGE).with_suffix("").parts)

        def visit(node: ast.AST, where: str, module: str = module) -> None:
            for child in ast.iter_child_nodes(node):
                inner = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else where
                if isinstance(child, ast.Call) and test(child):
                    found[f"{module}:{inner}"].append(child)
                visit(child, inner)

        visit(ast.parse(path.read_text(encoding="utf-8")), "<module>")
    return found


def _policy_calls() -> dict[str, list[ast.Call]]:
    """Every ``Policy(...)`` outside ``gateway``, by the function that calls it."""
    return _calls(_is_policy)


def _keyword(call: ast.Call, name: str) -> object:
    for keyword in call.keywords:
        if keyword.arg == name and isinstance(keyword.value, ast.Constant):
            return keyword.value.value
    return None


def _has_keyword(call: ast.Call, name: str) -> bool:
    return any(keyword.arg == name for keyword in call.keywords)


def test_every_policy_is_a_known_way_or_a_check() -> None:
    """A new ``Policy(...)`` names its way here before it sends: kind and turn of the address, or why not."""
    calls = _policy_calls()
    assert set(calls) == set(WAYS) | set(UNGROUPED) | CHECKS


def test_every_replace_that_paces_or_names_a_way_is_known() -> None:
    """``replace(policy, group_by_address=False)`` or ``kind=None`` would undo a way here; each one is listed."""
    assert set(_calls(_is_pacing_replace)) == REPLACES


@pytest.mark.parametrize("name", sorted(WAYS))
def test_every_way_names_its_kind_and_groups_by_address(name: str) -> None:
    for call in _policy_calls()[name]:
        assert _keyword(call, "kind") == WAYS[name], name
        assert _keyword(call, "group_by_address") is True, name


@pytest.mark.parametrize("name", sorted(set(WAYS) - SEPARATE_NOT_NEEDED))
def test_every_grouping_way_keeps_hosts_with_a_line_apart(name: str) -> None:
    """§3.3 rule 2: a host with a line of its own keeps its own turn; a way without ``address_separate`` would group it."""
    for call in _policy_calls()[name]:
        assert _has_keyword(call, "address_separate"), name


@pytest.mark.parametrize("name", sorted(UNGROUPED))
def test_a_way_paced_elsewhere_still_names_its_kind(name: str) -> None:
    for call in _policy_calls()[name]:
        assert _keyword(call, "kind") == UNGROUPED[name]


def test_the_kinds_are_short_codes() -> None:
    assert all(KIND_CODE.fullmatch(kind) for kind in {**WAYS, **UNGROUPED}.values())


# --- the steps of the harvest, sending ---------------------------------------------------------------------------------

LINED = "catalog.example.org"
A = "www.amt-a.example.org"
B = "www.amt-b.example.org"
SHARED = "93.184.216.34"
LIMITS = HostLimits({LINED: HostLimit(6, 0.25, "x")})
SOURCE = SimpleNamespace(host=LINED, robots_exception=None)

#: Step, its policy for the hosts asked, and the kind of its lines. The source's own host has a line and keeps its own
#: turn; the other steps ask hosts without a line, two of them on one address.
STEPS: dict[str, tuple[Callable[[frozenset[str]], Policy], str]] = {
    "display": (lambda hosts: display_run.display_policy(hosts, LIMITS, probe=True, max_bytes=1024), "display"),
    "tiles": (lambda hosts: display_run.display_policy(hosts, LIMITS, probe=False, max_bytes=1024), "display"),
    "links": (lambda hosts: linkcheck.link_policy(hosts, LIMITS, SimpleNamespace(max_page_bytes=1024)), "link"),
    "files": (lambda hosts: propose.file_policy(hosts, LIMITS), "file"),
    "registers": (lambda hosts: registers.root_policy(hosts, LIMITS), "register"),
}


class Clock:
    """Moves only when the gateway sleeps."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture(autouse=True)
def fresh_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "_ADDRESS_HOSTS", defaultdict(set))


async def _send(policy: Policy, urls: list[str]) -> list[tuple[str, str, float]]:
    """Host, path and start of every request, robots.txt included, through a gateway on a stand-in resolver and
    transport."""
    clock = Clock()
    starts: list[tuple[str, str, float]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        starts.append((request.headers["host"], request.url.path, clock.now))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=b"{}")

    async with Gateway(policy, transport=httpx.MockTransport(answer), resolve=lambda host, port: (SHARED,),
                       clock=clock, sleep=clock.sleep) as gateway:
        for url in urls:
            await gateway.get(url, retry=False)
    return starts


def _pages(starts: list[tuple[str, str, float]]) -> list[tuple[str, float]]:
    return [(host, at) for host, path, at in starts if path != "/robots.txt"]


def _kinds(caplog: pytest.LogCaptureFixture) -> list[object]:
    """The kind of every request's line; robots.txt names itself (``robots``) on every way."""
    return [record.gateway_kind for record in caplog.records if record.getMessage() == "gateway request"]


@pytest.mark.parametrize("step", sorted(STEPS))
async def test_two_hosts_on_one_address_take_one_turn_in_every_step(step: str, caplog: pytest.LogCaptureFixture) -> None:
    build, kind = STEPS[step]
    caplog.set_level(logging.INFO, logger="earthx.gateway")
    starts = await _send(build(frozenset({A, B})), [f"https://{A}/x", f"https://{B}/x"])
    assert [host for host, _ in _pages(starts)] == [A, B]
    # robots.txt of a host takes a turn of the address too; without it the own turn of B alone would space its page
    # a second after its robots.txt and hide a missing turn of the address.
    times = sorted(at for _, _, at in starts)
    assert all(later - earlier >= 1.0 for earlier, later in zip(times, times[1:], strict=False)), (
        "every request to the address waits for the turn of the one before"
    )
    assert set(_kinds(caplog)) - {"robots"} == {kind}


@pytest.mark.parametrize(("limit", "spacing"), [(HostLimit(6, 0.25, "x"), 1.0),
                                               (HostLimit(6, 0.25, "x", harvest_interval_s=3.0), 3.0)])
async def test_the_catalogue_keeps_the_turn_of_its_line_at_the_spacing_of_the_harvest_and_names_itself(
    caplog: pytest.LogCaptureFixture, limit: HostLimit, spacing: float
) -> None:
    """The source's host keeps its own turn (§3.3 rule 2), at least 1 s and its ``harvest_interval_s`` (QS-4 F21 = 3);
    a line of 0.25 s is the worker's."""
    caplog.set_level(logging.INFO, logger="earthx.gateway")
    policy = harvest.source_policy(SOURCE, HostLimits({LINED: limit}))  # type: ignore[arg-type]
    assert policy.group_by_address is True and not policy.groups_by_address(LINED)
    starts = _pages(await _send(policy, [f"https://{LINED}/a", f"https://{LINED}/b", f"https://{LINED}/c"]))
    assert [round(b - a, 2) for (_, a), (_, b) in zip(starts, starts[1:], strict=False)] == [spacing, spacing]
    assert _kinds(caplog) == ["robots", "catalog", "catalog", "catalog"]


# --- no way of the harvest below a second ------------------------------------------------------------------------------

#: Hosts with every kind of line, and one without (QS-4 F21 = 3).
FAIR = "fair.example.org"
FLOOR = HostLimits({
    FAIR: HostLimit(6, 0.25, "fair use", harvest_interval_s=3.0),
    "fast.example.org": HostLimit(6, 0.25, "the worker's"),
    "zero.example.org": HostLimit(6, 0.0, "none"),
    "bare.example.org": HostLimit(32, None, "a bucket"),
})
EVERY = frozenset({*FLOOR, "free.example.org"})
#: The ways that serve no run of the harvest: the user's place search, the jobs of the worker and the tiles keep their
#: lines (F21: 0.25 s for the jobs, M6-26 F9).
NOT_HARVEST = {
    "api.dependencies:build_geocoder",
    "api.dependencies:policy_from_registry",
    "readers.cog:listed_raster_policy",
    "readers.mapimage:map_image_policy",
}


def _health(monkeypatch: pytest.MonkeyPatch) -> list[Policy]:
    monkeypatch.setattr(health, "registry", lambda: SimpleNamespace(host_limits=FLOOR))
    monkeypatch.setattr(health, "_hosts", lambda config: set(EVERY))
    return [health.policy_for([SimpleNamespace()])]  # type: ignore[list-item]


#: Every way of the harvest and the policies it builds for the hosts of :data:`FLOOR`.
HARVEST_WAYS: dict[str, Callable[[pytest.MonkeyPatch], list[Policy]]] = {
    "discovery.harvest:source_policy": lambda _: [
        harvest.source_policy(SimpleNamespace(host=host, robots_exception=None), FLOOR)  # type: ignore[arg-type]
        for host in FLOOR
    ],
    "discovery.linkcheck:link_policy": lambda _: [
        linkcheck.link_policy(EVERY, FLOOR, SimpleNamespace(max_page_bytes=1024))  # type: ignore[arg-type]
    ],
    "discovery.registers:root_policy": lambda _: [registers.root_policy(EVERY, FLOOR)],
    "discovery.propose:file_policy": lambda _: [propose.file_policy(EVERY, FLOOR)],
    "discovery.display_run:display_policy": lambda _: [
        display_run.display_policy(EVERY, FLOOR, probe=probe, max_bytes=1024) for probe in (True, False)
    ],
    "discovery.health:policy_for": _health,
    "discovery.materialize:_policy_for": lambda _: [
        materialize._policy_for(  # type: ignore[arg-type]
            SimpleNamespace(source=SimpleNamespace(endpoint=f"https://{FAIR}/stac", asset_hosts=tuple(EVERY))), FLOOR
        )
    ],
}


def test_every_way_is_a_way_of_the_harvest_or_named_as_none() -> None:
    """A new way says here whether it serves the harvest and so keeps its floor."""
    assert set(HARVEST_WAYS) == set(WAYS) - NOT_HARVEST


@pytest.mark.parametrize("name", sorted(HARVEST_WAYS))
def test_no_way_of_the_harvest_asks_a_host_more_often_than_once_a_second(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """QS-4 F21 = 3: at least 1 s to every host, also one with a shorter line; 3 s where the line asks for it."""
    for policy in HARVEST_WAYS[name](monkeypatch):
        for host in policy.allowed_hosts:
            assert policy.interval_for(host) >= HARVEST_MIN_INTERVAL_S, (name, host)
        if FAIR in policy.allowed_hosts:
            assert policy.interval_for(FAIR) == 3.0, name


def test_the_jobs_and_the_tiles_keep_the_line() -> None:
    """F21: the worker and the tiles of the user keep ``interval_s`` (0.25 s, M6-26 F9); only the harvest has a floor."""
    from earthx.readers import mapimage

    policy = mapimage.map_image_policy(frozenset({FAIR}), intervals={FAIR: FLOOR[FAIR].interval_s})  # type: ignore[dict-item]
    assert policy.interval_for(FAIR) == 0.25


async def test_a_request_that_names_its_kind_keeps_it(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="earthx.gateway")
    policy = harvest.source_policy(SOURCE, LIMITS)  # type: ignore[arg-type]
    transport = httpx.MockTransport(lambda request: httpx.Response(404 if request.url.path == "/robots.txt" else 200))
    async with Gateway(policy, transport=transport, resolve=lambda host, port: (SHARED,)) as gateway:
        await gateway.get(f"https://{LINED}/items", kind="items", retry=False)
    assert _kinds(caplog) == ["robots", "items"]


@pytest.mark.parametrize("kind", ["", "Catalog", "kind with space", "a" * 25, "1st", 7])
def test_a_policy_refuses_a_kind_that_is_no_short_code(kind: object) -> None:
    with pytest.raises(ValueError, match="short code"):
        Policy(allowed_hosts=frozenset({LINED}), kind=kind)  # type: ignore[arg-type]


def test_robots_is_no_kind_of_a_way() -> None:
    """The count of a run tells robots.txt from the way by this kind; a way may not take it."""
    with pytest.raises(ValueError, match="gateway's own"):
        Policy(allowed_hosts=frozenset({LINED}), kind="robots")


def test_a_replaced_policy_checks_its_kind_again() -> None:
    policy = Policy(allowed_hosts=frozenset({LINED}), kind="catalog")
    assert replace(policy, kind="link").kind == "link"
    with pytest.raises(ValueError, match="short code"):
        replace(policy, kind="Link")


async def test_a_policy_without_a_kind_logs_none(caplog: pytest.LogCaptureFixture) -> None:
    """The default of a bare ``Policy`` (tests, ``policy_from_env``): no kind, as before."""
    caplog.set_level(logging.INFO, logger="earthx.gateway")
    async with Gateway(Policy(allowed_hosts=frozenset({LINED})), transport=httpx.MockTransport(
            lambda request: httpx.Response(200)), resolve=lambda host, port: (SHARED,)) as gateway:
        await gateway.get(f"https://{LINED}/x", retry=False)
    assert _kinds(caplog) == [None]
