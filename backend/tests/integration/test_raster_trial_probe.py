"""Which files the raster trial probes (A14a §10a, P1): read-only, extension first, one per host before a second.

The rows live in a transaction that is rolled back; nothing of the shared database changes.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import psycopg
import pytest

from earthx.discovery import raster_trial_probe as trial
from earthx.gateway import Gateway, Policy
from tests.earthx.discovery.test_display_raster_probe import STRIPS
from tests.integration.listed_rows import insert_row

DOMAIN = ".trial-probe.test"


def _entry(conn: psycopg.Connection, dataset_id: str, resources: list[dict[str, str]], state: str = "published") -> None:
    insert_row(conn, dataset_id, state=state)
    conn.execute(
        "UPDATE public.earthx_listed_entry SET content = content || jsonb_build_object('earthx:distributions', %s::jsonb)"
        " WHERE dataset_id = %s", (json.dumps(resources), dataset_id))


def _ours(picked: list[str]) -> list[str]:
    return [href for href in picked if DOMAIN in href]


@pytest.fixture
def entries(conn: psycopg.Connection) -> None:
    one, two, three = (f"https://{name}{DOMAIN}" for name in ("one", "two", "three"))
    _entry(conn, "tp-a", [{"format": "BIN", "href": f"{one}/a.tif"}, {"format": "GeoTIFF", "href": f"{one}/get.php?id=1"}])
    _entry(conn, "tp-b", [{"format": "TIFF", "href": f"{one}/b.TIFF?x=1"}, {"format": "TIFF", "href": f"{one}/c.tif"},
                          {"format": "TIFF", "href": f"{one}/d.tif"}])
    _entry(conn, "tp-c", [{"format": "JPEG 2000", "href": f"{two}/download"}])
    _entry(conn, "tp-d", [{"format": "WMS", "href": f"{three}/wms"}, {"format": "", "href": f"{three}/dem.asc"}])
    _entry(conn, "tp-e", [{"format": "GeoTIFF", "href": f"http://plain{DOMAIN}/f.tif"}])
    _entry(conn, "tp-f", [{"format": "COG", "href": f"https://hidden{DOMAIN}/g.tif"}], state="link_hidden")
    _entry(conn, "tp-g", [{"format": "GeoTIFF", "href": f"https://user:secret@eight{DOMAIN}/i.tif"}])
    _entry(conn, "tp-h", [{"format": "TIFF", "href": f"{one}/a.tif"}])
    # The same address without an extension, once as a page and once as a raster: the raster counts.
    _entry(conn, "tp-i", [{"format": "HTML", "href": f"https://four{DOMAIN}/file"}])
    _entry(conn, "tp-j", [{"format": "GeoTIFF", "href": f"https://four{DOMAIN}/file"}])


def test_extension_first_one_per_host_first_and_at_most_three_per_host(conn: psycopg.Connection, entries: None) -> None:
    picked = _ours(trial.pick_sources(conn, 10**6, "a14"))
    hosts = [href.split("/")[2] for href in picked]
    first_round = hosts[:4]
    assert sorted(first_round) == [f"four{DOMAIN}", f"one{DOMAIN}", f"three{DOMAIN}", f"two{DOMAIN}"], \
        "every host once before a second"
    assert f"https://four{DOMAIN}/file" in picked, "an address another entry names a raster is not lost to a page"
    assert hosts.count(f"one{DOMAIN}") == trial.PER_HOST
    assert len(picked) == len(set(picked)), "an address shared by two entries is probed once"
    assert f"https://three{DOMAIN}/dem.asc" in picked, "an extension alone is enough"
    assert f"https://two{DOMAIN}/download" in picked, "a raster format alone is enough"
    assert not any(url.endswith("/wms") or "plain" in url or "hidden" in url or "@" in url for url in picked)
    ones = [href for href in picked if f"one{DOMAIN}" in href]
    assert ones[0].split("?")[0].lower().endswith((".tif", ".tiff")), "a host offers its file with an extension first"
    assert f"https://one{DOMAIN}/get.php?id=1" not in ones[:2]
    assert _ours(trial.pick_sources(conn, 10**6, "a14")) == picked, "the same seed picks the same files"


def test_the_main_run_reads_only_and_writes_drafts_and_counts_without_addresses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    modes: list[str] = []
    sources = [f"https://h{n}{DOMAIN}/secret/f.tif" for n in range(3)] + [f"https://page{DOMAIN}/secret/x.tif"]

    def pick(conn: psycopg.Connection, count: int, seed: str) -> list[str]:
        modes.append(conn.execute("SHOW default_transaction_read_only").fetchone()[0])
        return sources

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.headers["host"].startswith("page"):
            return httpx.Response(200, headers={"content-type": "text/html"})
        if request.method == "HEAD":
            return httpx.Response(200, headers={"content-type": "image/tiff", "content-length": "4000000"})
        return httpx.Response(206, headers={"content-type": "image/tiff", "content-range": "bytes 0-16383/4000000"},
                              content=STRIPS[:16384])

    now = [0.0]

    async def nosleep(seconds: float) -> None:
        now[0] += seconds  # time moves by what the gateway waits: the turns of a grouped host are then free at once

    @asynccontextmanager
    async def opener(policy: Policy) -> AsyncIterator[Gateway]:
        async with Gateway(policy, transport=httpx.MockTransport(handler), resolve=lambda *_: ("93.184.216.34",),
                           sleep=nosleep, clock=lambda: now[0]) as gateway:
            yield gateway

    monkeypatch.setattr(trial, "pick_sources", pick)
    gateway_logger = logging.getLogger("earthx.gateway")
    monkeypatch.setattr(gateway_logger, "level", gateway_logger.level)
    drafts, counts = tmp_path / "drafts.json", tmp_path / "probe.json"
    argv = ["--want", "5", "--drafts", str(drafts), "--json", str(counts)]
    assert trial.main(argv, open_gateway=opener) == 0
    assert modes == ["on"], "the trial only reads from Postgres"
    written = json.loads(drafts.read_text())
    assert [(d["mode"], d["format"], d["size"]) for d in written] == [("convert", "geotiff", 4_000_000)] * 3
    document = json.loads(counts.read_text())
    assert document["codes"] == {"draft": 3, "landing_page": 1} and document["probed"] == 4
    printed = capsys.readouterr().out
    assert "Weniger als 5 kopierbare Entwuerfe" in printed
    assert "/secret/" not in printed + counts.read_text() and "https://" not in printed + counts.read_text()
    assert "gateway_query_sha" not in printed, "no line of a request, no digest"
