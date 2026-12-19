"""Every way to a source holds the turn of the address and names itself in the log (QS-4, Harvest-Lauf 19.12.2026).

The run of 19.12.2026 logged 139 requests to one host without ``gateway_kind``: the log could not say which way sent
them. Two guards: a walk over the syntax tree finds every ``Policy(...)`` in ``backend/earthx`` outside ``gateway`` and
asks that it names its way (``kind``) and groups by address, unless it is listed below with its reason; and the policy
of each step of the harvest sends two requests to two hosts without a line on one address, which must lie a turn apart
and name the step. A new way without either goes red here. Hosts with a line of their own keep their own turn
(``docs/plans/querschnitt/takt-je-adresse.md`` §3.3 rule 2); that is not this guard's to change.
"""

from __future__ import annotations

import ast
import logging
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from earthx.catalog.hosts import HostLimit, HostLimits
from earthx.discovery import display_run, harvest, linkcheck, propose, registers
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
    "readers.mapimage:map_image_policy": "map_image",
}
#: A way that names its kind and does not group here, with the reason.
UNGROUPED = {
    # A job reads the hosts of full entries, each with a line of its own (§3.3 rule 2); its turns are the supervisor's.
    "readers.access:read_access_for": "read",
    # One host per gateway; the job's supervisor holds the turn of host and address for it (M6-26).
    "readers.vector_source:_source_policy": "vector",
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


def _policy_calls() -> dict[str, list[ast.Call]]:
    """Every ``Policy(...)`` outside ``gateway``, by the function that calls it."""
    found: dict[str, list[ast.Call]] = defaultdict(list)
    for path in sorted(PACKAGE.rglob("*.py")):
        if path.parent.name == "gateway":
            continue
        module = ".".join(path.relative_to(PACKAGE).with_suffix("").parts)
        for function in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for call in ast.walk(function):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "Policy":
                    found[f"{module}:{function.name}"].append(call)
    return found


def _keyword(call: ast.Call, name: str) -> object:
    for keyword in call.keywords:
        if keyword.arg == name and isinstance(keyword.value, ast.Constant):
            return keyword.value.value
    return None


def test_every_policy_is_a_known_way_or_a_check() -> None:
    """A new ``Policy(...)`` names its way here before it sends: kind and turn of the address, or why not."""
    calls = _policy_calls()
    assert set(calls) == set(WAYS) | set(UNGROUPED) | CHECKS


@pytest.mark.parametrize("name", sorted(WAYS))
def test_every_way_names_its_kind_and_groups_by_address(name: str) -> None:
    for call in _policy_calls()[name]:
        assert _keyword(call, "kind") == WAYS[name], name
        assert _keyword(call, "group_by_address") is True, name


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


async def _send(policy: Policy, urls: list[str]) -> list[tuple[str, float]]:
    """The start of every request but robots.txt, through a gateway on a stand-in resolver and transport."""
    clock = Clock()
    starts: list[tuple[str, float]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        starts.append((request.headers["host"], clock.now))
        return httpx.Response(200, content=b"{}")

    async with Gateway(policy, transport=httpx.MockTransport(answer), resolve=lambda host, port: (SHARED,),
                       clock=clock, sleep=clock.sleep) as gateway:
        for url in urls:
            await gateway.get(url, retry=False)
    return starts


def _kinds(caplog: pytest.LogCaptureFixture) -> list[object]:
    """The kind of every request's line; robots.txt names itself (``robots``) on every way."""
    return [record.gateway_kind for record in caplog.records if record.getMessage() == "gateway request"]


@pytest.mark.parametrize("step", sorted(STEPS))
async def test_two_hosts_on_one_address_take_one_turn_in_every_step(step: str, caplog: pytest.LogCaptureFixture) -> None:
    build, kind = STEPS[step]
    caplog.set_level(logging.INFO, logger="earthx.gateway")
    starts = await _send(build(frozenset({A, B})), [f"https://{A}/x", f"https://{B}/x"])
    assert [host for host, _ in starts] == [A, B]
    assert starts[1][1] - starts[0][1] >= 1.0, "the second host on the address waits for the turn of the first"
    assert set(_kinds(caplog)) - {"robots"} == {kind}


async def test_the_catalogue_keeps_the_turn_of_its_line_and_names_itself(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="earthx.gateway")
    policy = harvest.source_policy(SOURCE, LIMITS)  # type: ignore[arg-type]
    assert policy.group_by_address is True and not policy.groups_by_address(LINED)
    starts = await _send(policy, [f"https://{LINED}/a", f"https://{LINED}/b", f"https://{LINED}/c"])
    assert [round(b - a, 2) for (_, a), (_, b) in zip(starts, starts[1:], strict=False)] == [0.25, 0.25]
    assert _kinds(caplog) == ["robots", "catalog", "catalog", "catalog"]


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


async def test_a_policy_without_a_kind_logs_none(caplog: pytest.LogCaptureFixture) -> None:
    """The default of a bare ``Policy`` (tests, ``policy_from_env``): no kind, as before."""
    caplog.set_level(logging.INFO, logger="earthx.gateway")
    async with Gateway(Policy(allowed_hosts=frozenset({LINED})), transport=httpx.MockTransport(
            lambda request: httpx.Response(200)), resolve=lambda host, port: (SHARED,)) as gateway:
        await gateway.get(f"https://{LINED}/x", retry=False)
    assert _kinds(caplog) == [None]
