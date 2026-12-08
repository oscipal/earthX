"""The probes of the raster trial (A14a §10a, P1): the probe of the step through the gateway, until enough drafts.

Every answer is made up here and served by a mock transport (adr/0002); the TIFFs are those of the probe tests.
"""

from __future__ import annotations

import asyncio
import json
import stat
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_profiles import format_token, read_display_profiles
from earthx.discovery import raster_trial_probe as trial
from earthx.discovery.display_fetch import TRANSIENT
from earthx.discovery.display_probe import Draft, Note, RasterDraft
from earthx.gateway import Gateway, Policy
from tests.earthx.discovery.test_display_raster_probe import COG, STRIPS

RULES = DisplayRules(paid_offer=False)
HTML = b"<!doctype html><html><body>Download</body></html>"


def test_the_formats_and_extensions_are_those_of_the_profile() -> None:
    profile = read_display_profiles()["raster-file"]
    assert frozenset(trial.FORMATS) == profile.formats
    assert all(format_token(name) == name for name in trial.FORMATS)
    assert frozenset(trial.EXTENSIONS) == profile.extensions
    assert trial.PROBE_BYTES == profile.max_bytes


def _public(host: str, _port: int) -> tuple[str, ...]:
    """An address of its own for each host: hosts on one address wait for each other's turn (Takt je Adresse)."""
    return (f"93.184.{sum(host.encode()) % 200}.{len(host) % 200 + 1}",)


def _server(files: dict[str, bytes], asked: list[str], *, robots: dict[str, str] | None = None,
            sizes: dict[str, int] | None = None) -> Callable[[httpx.Request], httpx.Response]:
    """A file by host and path: ``HEAD`` with its size and type, ``GET`` with ``Range`` as ``206``."""

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        path = request.url.raw_path.decode()
        if path == "/robots.txt":
            text = (robots or {}).get(host)
            return httpx.Response(200, text=text) if text else httpx.Response(404)
        key = f"{host}{path}"
        asked.append(f"{request.method} {key}")
        body = files.get(key)
        if body is None:
            return httpx.Response(404)
        page = body.startswith(b"<!doctype html")
        kind = "text/html" if page else "image/tiff"
        total = (sizes or {}).get(key, len(body))
        if request.method == "HEAD":
            return httpx.Response(200, headers={"content-type": kind, "content-length": str(total), "etag": '"1"'})
        if page:
            return httpx.Response(200, headers={"content-type": kind}, content=body)
        first = body[:16384]
        return httpx.Response(206, headers={"content-type": kind, "content-range": f"bytes 0-{len(first) - 1}/{total}"},
                              content=first)

    return handler


def _opener(handler: Callable[[httpx.Request], httpx.Response], policies: list[Policy]):  # type: ignore[no-untyped-def]
    now = [0.0]

    async def nosleep(seconds: float) -> None:
        now[0] += seconds  # time moves only by what the gateway waits: the turns of a grouped host are then free at once

    @asynccontextmanager
    async def open_gateway(policy: Policy) -> AsyncIterator[Gateway]:
        policies.append(policy)
        async with Gateway(policy, transport=httpx.MockTransport(handler), resolve=_public, sleep=nosleep,
                           clock=lambda: now[0]) as gateway:
            yield gateway

    return open_gateway


def _probe(sources: list[str], files: dict[str, bytes], want: int, **server: object
           ) -> tuple[list[trial.Probed], list[str], list[Policy]]:
    asked: list[str] = []
    policies: list[Policy] = []
    opener = _opener(_server(files, asked, **server), policies)  # type: ignore[arg-type]
    probed = asyncio.run(trial.probe_sources(sources, opener, {}, RULES, want))
    return probed, asked, policies


def test_each_file_gets_the_probe_of_the_step_through_the_gateway() -> None:
    files = {"a.example.org/dem.tif": COG, "b.example.org/page.tif": HTML, "c.example.org/strips.tif": STRIPS}
    probed, asked, policies = _probe([f"https://{key}" for key in files], files, want=10)
    found = {item.host: item.found for item in probed}
    assert found["a.example.org"] == Draft(found["a.example.org"].address, raster=RasterDraft("direct", "cog", len(COG)))  # type: ignore[union-attr]
    assert found["b.example.org"] == Note("landing_page")
    assert isinstance(found["c.example.org"], Draft) and found["c.example.org"].raster.mode == "convert"  # type: ignore[union-attr]
    assert "GET b.example.org/page.tif" not in asked, "a page is known by its HEAD; nothing of it is read"
    (policy,) = policies
    assert policy.obey_robots and policy.max_connections_per_host == 1 and policy.min_interval_s == 1.0
    assert not policy.log_paths
    assert policy.allowed_hosts == frozenset(found)


def test_the_probes_stop_once_enough_drafts_can_be_copied() -> None:
    files = {f"h{n}.example.org/f.tif": STRIPS for n in range(20)}
    probed, asked, _ = _probe([f"https://{key}" for key in files], files, want=3)
    assert len(probed) == trial.BATCH, "one batch gives three drafts; no further file is asked"
    assert len({line.split()[1] for line in asked}) == trial.BATCH


def test_a_file_over_the_limit_read_in_place_is_a_draft_but_no_copy() -> None:
    files = {"big.example.org/cog.tif": COG, "small.example.org/s.tif": STRIPS}
    sizes = {"big.example.org/cog.tif": RULES.max_raster_bytes + 1}
    probed, _, _ = _probe([f"https://{key}" for key in files], files, want=1, sizes=sizes)
    big, small = probed
    assert isinstance(big.found, Draft) and big.found.raster.mode == "direct"  # type: ignore[union-attr]
    assert not big.copyable(RULES.max_raster_bytes) and small.copyable(RULES.max_raster_bytes)


def test_robots_and_a_long_crawl_delay_are_notes_as_in_the_step() -> None:
    files = {"closed.example.org/f.tif": STRIPS, "slow.example.org/f.tif": STRIPS}
    robots = {"closed.example.org": "User-agent: *\nDisallow: /\n",
              "slow.example.org": f"User-agent: *\nCrawl-delay: {RULES.max_crawl_delay + 5:g}\n"}
    probed, asked, _ = _probe([f"https://{key}" for key in files], files, want=5, robots=robots)
    assert {item.host: item.found for item in probed} == {"closed.example.org": Note("robots"),
                                                         "slow.example.org": Note("crawl_delay")}
    assert not any("closed.example.org" in line for line in asked)


def test_an_unreachable_host_and_a_broken_probe_are_notes_and_the_run_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    files = {"ok.example.org/f.tif": STRIPS, "broken.example.org/f.tif": STRIPS}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["host"] == "down.example.org":
            raise httpx.ConnectError("refused", request=request)
        return _server(files, [])(request)

    real = trial.head_raster_file

    async def probe(resource, fetch, *, rules):  # type: ignore[no-untyped-def]
        if "broken" in resource["href"]:
            raise RuntimeError("a parser fell over")
        return await real(resource, fetch, rules=rules)

    monkeypatch.setattr(trial, "head_raster_file", probe)
    sources = ["https://down.example.org/f.tif", "https://broken.example.org/f.tif", "https://ok.example.org/f.tif"]
    probed = asyncio.run(trial.probe_sources(sources, _opener(handler, []), {}, RULES, want=5))
    found = {item.host: item.found for item in probed}
    assert isinstance(found["down.example.org"], Note) and found["down.example.org"].reason in TRANSIENT, \
        "no answer: a code of the gateway, as in the step"
    assert found["broken.example.org"] == Note("probe_error")
    assert isinstance(found["ok.example.org"], Draft)


def test_an_address_without_a_host_is_left_out() -> None:
    probed, asked, policies = _probe(["https://", "https://exa mple.org/x.tif"], {}, want=1)
    assert probed == [] and asked == [] and policies == []


def _probed(host: str, mode: str, size: int | None, href: str = "") -> trial.Probed:
    from earthx.catalog.display import DisplayKind
    from earthx.catalog.display_tiles import BlockAddress

    href = href or f"https://{host}/f.tif"
    return trial.Probed(host, href, Draft(BlockAddress(DisplayKind.RASTER, href, "v", legend="style"),
                                          raster=RasterDraft(mode, "geotiff", size)))


def test_the_drafts_are_the_copies_wanted_smallest_first_then_a_few_direct_reads() -> None:
    limit = RULES.max_raster_bytes
    probed = [_probed("a", "convert", 900), trial.Probed("n", "https://n/x.tif", Note("landing_page")),
              _probed("b", "convert", None), _probed("c", "direct", limit + 1), _probed("d", "convert", 100),
              _probed("f", "direct", limit + 2), _probed("g", "direct", limit + 3), _probed("e", "convert", 50)]
    drafts = trial._drafts(probed, 3, limit)
    assert [(d["host"], d["mode"], d["size"]) for d in drafts] == [
        ("d", "convert", 100), ("a", "convert", 900), ("b", "convert", None), ("c", "direct", limit + 1),
        ("f", "direct", limit + 2)], "the copies first, then at most MAX_DIRECT direct reads"
    assert trial.MAX_DIRECT == 2


def test_a_summary_names_no_address() -> None:
    item = _probed("a.example.org", "convert", 3 * 1024**2, href="https://a.example.org/secret/f.tif")
    assert item.summary() == {"host": "a.example.org", "code": "draft", "mode": "convert", "format": "geotiff",
                              "size_mb": 3.0}
    note = trial.Probed("a.example.org", "https://a.example.org/secret", Note("not_raster", ("pdf",)))
    assert note.summary() == {"host": "a.example.org", "code": "not_raster", "detail": ["pdf"]}


@pytest.mark.parametrize("argv", [["--want", "0"], ["--want", "51"], ["--want", "5", "--max-probes", "0"],
                                  ["--want", "5", "--max-probes", "201"]])
def test_the_numbers_are_bounded(argv: list[str]) -> None:
    with pytest.raises(SystemExit):
        trial._parse_args([*argv, "--drafts", "d.json"])


def test_the_drafts_file_is_readable_by_its_user_only(tmp_path: Path) -> None:
    path = tmp_path / "drafts.json"
    trial._write_private(path, json.dumps([]))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
