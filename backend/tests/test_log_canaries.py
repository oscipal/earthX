"""M6-16: canaries that no log line may carry (`adr/0034` §5.5, plan `docs/plans/m6/m6-16-logs-ohne-kennungen.md` §3.4).

Every canary is plainly fake and lives in test code only: a scene, a selection, a job, a permalink, a bundle and a
result in the paths of `deploy/proxy/log-paths.txt`; a request ID that misses the pattern; a search text; a scene a
worker child reads. The lines are searched as the processes write them (`JsonFormatter`), and as the proxy's filter
writes them (the Caddyfile's rules, `tests/test_log_paths_match.py`).
"""

from __future__ import annotations

import asyncio
import json
import logging
import multiprocessing
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from starlette.testclient import TestClient

from earthx.gateway import LOG_PATHS_ENV, Gateway, GatewayError, Policy, address_key, day_key
from earthx.logging import REQUEST_ID_HEADER, JsonFormatter
from tests.earthx.adapters.conftest import NOMINATIM_POLICY, load_nominatim
from tests.earthx.adapters.test_nominatim import BASE_URL, FakeRateSlot
from tests.earthx.jobs import child_targets
from tests.earthx.processing import sources
from tests.earthx.processing.recipes import resolved
from tests.test_log_paths_match import PAIRS, _as_caddy

CANARY = re.compile("fangwert", re.IGNORECASE)
REQUEST_ID = "fangwert-request-id-0000"
SEARCH_TEXT = "Fangwertweg 7, Fangwertdorf"
WORKER_ITEM = "FANGWERT_SZENE_WORKER"
GATEWAY_HOST = "store.example.invalid"

#: The cases of M6-17b (`adr/0043` §10, plan `docs/plans/m6/m6-17b-konten-backend.md` §3.9) and where they are
#: checked: sessions and accounts need Postgres, so their canaries run with the T-C tests; Keycloak's own log needs a
#: Keycloak, which CI does not run, so its canaries are in the local check of the plan (A11 = 1).
ELSEWHERE = {
    "session cookie": "backend/tests/integration/test_account_log_canaries.py",
    "account id": "backend/tests/integration/test_account_log_canaries.py",
    "email": "backend/tests/integration/test_account_log_canaries.py",
    "keycloak log": "docs/plans/m6/m6-17b-konten-backend.md",
}


class Lines(logging.Handler):
    """Every record as the JSON line the process writes."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.setFormatter(JsonFormatter())
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


@pytest.fixture
def lines() -> Iterator[list[str]]:
    """The lines of the root logger, at every level, while a test runs."""
    handler = Lines()
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        yield handler.lines
    finally:
        root.removeHandler(handler)
        root.setLevel(level)


def _caught(lines: list[str]) -> list[str]:
    return [line for line in lines if CANARY.search(line)]


@pytest.fixture
def apps() -> dict[str, Any]:
    """Asked for before `lines`: an app sets up the process's logging when it is imported, and so drops the handler."""
    from earthx.api.main import app as api
    from earthx.api.tiler import app as tiler
    from earthx.discovery.main import app as harvester
    from earthx.jobs.main import app as worker

    return {"api": api, "tiler": tiler, "worker": worker, "harvester": harvester}


@pytest.mark.parametrize("name", ["api", "tiler", "worker", "harvester"])
def test_no_path_of_the_list_leaves_a_canary_in_a_process_log(
    name: str, apps: dict[str, Any], lines: list[str]
) -> None:
    """Every path with an identifier, as a client sends it, with a request ID of its own: answered or refused."""
    client = TestClient(apps[name], raise_server_exceptions=False, follow_redirects=False)
    for path, _ in PAIRS:
        response = client.get(path, headers={REQUEST_ID_HEADER: REQUEST_ID})
        if response.status_code < 500:  # a 500 comes from Starlette's outermost middleware, which sets no header
            assert re.fullmatch(r"[0-9a-f]{32}", response.headers[REQUEST_ID_HEADER])
    for method in ("DELETE", "POST"):
        client.request(method, "/processing/jobs/FANGWERTJOB_0000000000", headers={REQUEST_ID_HEADER: REQUEST_ID})
    handled = [line for line in lines if '"request handled"' in line]
    assert len(handled) == len(PAIRS) + 2
    assert not _caught(lines)


def test_no_path_of_the_list_leaves_a_canary_in_the_proxy_log() -> None:
    assert sum(bool(CANARY.search(path)) for path, _ in PAIRS) >= 30
    assert not [path for path, _ in PAIRS if CANARY.search(_as_caddy(path))]


def _gateway(handler: Any, policy: Policy) -> Gateway:
    async def no_wait(seconds: float) -> None:
        return None

    return Gateway(
        policy, transport=httpx.MockTransport(handler), resolve=lambda host, port: ("93.184.216.34",), sleep=no_wait
    )


def test_a_fetch_for_a_user_logs_neither_the_scene_nor_the_search_text(
    lines: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(LOG_PATHS_ENV, raising=False)
    path = "/collections/ds-1/items/FANGWERT_SZENE_GATEWAY/asset.tif"

    async def fetch() -> None:
        handler = lambda request: httpx.Response(200, content=b"x")  # noqa: E731
        async with _gateway(handler, Policy(allowed_hosts=frozenset({GATEWAY_HOST}))) as gateway:
            await gateway.get(f"https://{GATEWAY_HOST}{path}", params={"q": SEARCH_TEXT})

    asyncio.run(fetch())
    logged = [json.loads(line) for line in lines if '"gateway_' in line]
    assert len(logged) == 1
    assert logged[0]["gateway_path_hmac"] == day_key.digest(path)
    assert not _caught(lines)


def test_a_place_search_logs_no_search_text(lines: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    from earthx.adapters.nominatim import geocode

    monkeypatch.delenv(LOG_PATHS_ENV, raising=False)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=load_nominatim("search_hit_with_outline"))

    async def search() -> None:
        async with _gateway(handler, NOMINATIM_POLICY) as gateway:
            await geocode(SEARCH_TEXT, gateway=gateway, base_url=BASE_URL, cache=None, rate_slot=FakeRateSlot())

    asyncio.run(search())
    assert CANARY.search(str(seen[0].url)), "the search text did reach the source"
    assert [line for line in lines if '"gateway_query_sha"' in line]
    assert not _caught(lines)


def test_a_grouped_host_leaves_neither_its_address_nor_its_key_in_a_line_or_an_error(lines: list[str]) -> None:
    """Takt je Adresse §3.8: the address of the stand-in and its key ``addr:…`` reach no log line and no error text,
    whether the request is answered, times out or ends as ``AddressBusy``."""
    address = "93.184.216.37"
    hosts = [f"www.geoportal-{n}.example.invalid" for n in range(3)]
    errors: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["host"] == hosts[1]:
            raise httpx.ConnectTimeout("slow", request=request)
        return httpx.Response(200, content=b"x")

    async def no_wait(seconds: float) -> None:
        return None

    async def fetch() -> None:
        policy = Policy(allowed_hosts=frozenset(hosts), group_by_address=True, min_interval_s=40.0)
        gateway = Gateway(policy, transport=httpx.MockTransport(handler), resolve=lambda host, port: (address,),
                          sleep=no_wait, clock=lambda: 1000.0)
        async with gateway:
            assert address not in repr(gateway.address_of(hosts[0]))
            for host in hosts:
                try:
                    await gateway.get(f"https://{host}/x", retry=False)
                except GatewayError as error:
                    kinds.append(type(error).__name__)
                    errors.append(f"{error!s} {error!r}")

    kinds: list[str] = []
    asyncio.run(fetch())
    assert kinds == ["UpstreamTimeout", "AddressBusy"]
    assert len([line for line in lines if '"gateway request"' in line]) == 2
    for text in lines + errors:
        assert address not in text and address_key(address) not in text


def _child_recipe(href: str) -> str:
    entry = resolved(WORKER_ITEM, "big", href=href)
    data = {
        "recipe_version": 1,
        "inputs": [
            {"name": "s2", "dataset": "synthetic", "groups": [[WORKER_ITEM]], "assets": ["big"], "resolved": [entry]}
        ],
        "aoi": sources.whole(64, 64),
        "steps": [],
        "output": {"kind": "raster", "format": "cog", "dtype": "float32"},
        "recipe_id": "F" * 22,
    }
    return json.dumps(data)


def _run_child(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cog: Path) -> list[tuple]:
    workdir = tmp_path / "run"
    workdir.mkdir()
    (workdir / "recipe.json").write_text(_child_recipe(sources.url("fangwert_szene_worker")))
    monkeypatch.setenv("CHILD_COG", str(cog))
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe(duplex=True)
    process = ctx.Process(target=child_targets.end_to_end, args=(str(workdir), child))
    process.start()
    child.close()
    received = []
    while parent.poll(90):
        try:
            received.append(parent.recv())
        except EOFError:
            break
    process.join(90)
    assert not process.is_alive()
    return received


@pytest.mark.parametrize("readable", [True, False], ids=["run done", "read failed"])
def test_a_worker_child_logs_no_scene_it_reads(
    readable: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """The real child of `worker` (spawned, its log on stdout as in production) on a synthetic scene, or on none."""
    cog = (
        sources.build_band_cog(tmp_path / "scene.tif", sources.ramp(64, 64, 1200))
        if readable
        else tmp_path / "gone.tif"
    )
    messages = _run_child(tmp_path, monkeypatch, cog)
    assert messages[-1][0] == ("done" if readable else "failed")
    out, err = capfd.readouterr()
    assert '"processing run started"' in out
    assert not CANARY.search(out + err)


def test_every_case_checked_elsewhere_names_a_file_that_checks_it() -> None:
    repo = Path(__file__).resolve().parents[2]
    for case, where in ELSEWHERE.items():
        text = (repo / where).read_text(encoding="utf-8")
        assert "fangwert" in text.lower(), case
    assert "<!-- local-check:m6-17b-probe" in (repo / ELSEWHERE["keycloak log"]).read_text(encoding="utf-8")
