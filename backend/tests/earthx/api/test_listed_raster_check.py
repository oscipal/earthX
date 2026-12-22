"""A14b: the local check of the raster blocks prints numbers, never an id, address, extent or URL."""

from __future__ import annotations

import ast
import asyncio
import functools
import re
from collections.abc import Iterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

import httpx
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

import earthx
from earthx.api import listed_raster_check, listed_raster_route
from earthx.api.listed_raster_check import (
    STORE,
    HostTally,
    _measure,
    _sends_no_cache,
    center_tile,
    main,
    view_tiles,
    zooms_of,
)
from earthx.api.listed_raster_route import ListedRasters
from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.listed_raster import RasterLook
from earthx.gateway import Gateway
from earthx.readers.cog import AssetPath
from earthx.readers.source_versions import SourceStats, SourceVersions

ENTRY, HOST = "secret-entry-id", "files.example.org"
BOUNDS = (7.40, 46.926, 7.464, 46.99)
LOOK = RasterLook(mode="convert", format="geotiff", bands=1, data_type="uint16", nodata=0.0, scale=None, offset=None,
                  unit="m", look="grey", rescale=(100.0, 900.0), colormap=None, classes=None)


def _block(**changes: object) -> BlockAddress:
    fields: dict[str, object] = {"kind": DisplayKind.RASTER, "endpoint": f"https://{HOST}/secret/path.tif",
                                 "version": "abcd1234", "bounds": BOUNDS, "min_zoom": 0, "max_zoom": 14}
    return BlockAddress(**{**fields, **changes})  # type: ignore[arg-type]


def test_the_levels_are_the_first_a_middle_and_the_last() -> None:
    assert zooms_of(_block()) == (0, 7, 14)
    assert zooms_of(_block(min_zoom=3, max_zoom=3)) == (3,)
    assert zooms_of(_block(min_zoom=None, max_zoom=None)) == (0,)


def test_the_tile_is_the_middle_of_the_extent_also_across_the_antimeridian() -> None:
    assert center_tile(_block(), 12) == (12, 2132, 1441)
    z, x, _ = center_tile(_block(bounds=(170.0, -10.0, -170.0, 10.0)), 2)
    assert (z, x) == (2, 0) or (z, x) == (2, 3), "the middle lies on the antimeridian"
    assert center_tile(_block(bounds=None), 5) == (5, 0, 0)


def test_a_view_is_twelve_tiles_around_the_middle() -> None:
    tiles = view_tiles(_block(), 12)
    assert len(tiles) == 12 and len(set(tiles)) == 12
    assert (12, 2132, 1441) in tiles
    assert {x for _, x, _ in tiles} == {2130, 2131, 2132, 2133} and {y for _, _, y in tiles} == {1440, 1441, 1442}


def test_a_view_stays_inside_its_level() -> None:
    assert view_tiles(_block(), 0) == [(0, 0, 0)]
    tiles = view_tiles(_block(bounds=(-179.9, 80.0, -179.0, 85.0)), 3)
    assert all(0 <= x < 8 and 0 <= y < 8 for _, x, y in tiles)
    assert sorted(tiles) == [(3, 0, 0), (3, 0, 1), (3, 1, 0), (3, 1, 1)], "a corner: the tiles inside, each once"


def test_a_host_tally_starts_without_an_answer_about_no_cache() -> None:
    tally = HostTally()
    assert tally.no_cache is None
    tally.add(200, 3)
    assert tally.no_cache is None, "the tiles say nothing of it: only the request for the headers does"


def test_a_host_tally_keeps_the_most_per_tile() -> None:
    tally = HostTally()
    for status, requests in ((200, 3), (200, 1), (204, 0)):
        tally.add(status, requests)
    assert (tally.tiles, tally.requests, tally.most, dict(tally.statuses)) == (3, 4, 3, {200: 2, 204: 1})


@pytest.mark.parametrize("sample", ["-1", "6", "x"])
def test_a_sample_outside_zero_to_five_is_refused(sample: str) -> None:
    with pytest.raises(SystemExit):
        main(["--sample", sample])


class _Pool:
    @asynccontextmanager
    async def connection(self) -> Iterator[object]:
        yield object()


#: What a raw log of curl, or any output of this check, must never carry (plan QS-6, Otto 22.12.): signed URLs of the
#: store, cookies, headers of a request, addresses, GDAL's own lines.
LEAKS = re.compile(r"X-Amz-|Signature|Credential|Set-Cookie|Cookie:|Authorization|https?://|/vsicurl/|CURL_INFO"
                   r"|VSICURL|^\s*[*<>{}] ", re.IGNORECASE | re.MULTILINE)


def _source(monkeypatch: pytest.MonkeyPatch, headers: dict[str, str], status: int = 200) -> list[tuple[str, str]]:
    """The gateway of the check on a source that answers every request with ``headers``; what it was asked."""
    asked: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append((request.method, request.url.path))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(status, headers=headers)

    monkeypatch.setattr(listed_raster_check, "Gateway", functools.partial(Gateway, transport=httpx.MockTransport(handler)))
    return asked


def _service() -> ListedRasters:
    return ListedRasters(_Pool(), MappingProxyType({}), DisplayRules(paid_offer=False), frozenset(), None,
                         resolve=lambda host, port: ("93.184.216.34",))


def _serving(monkeypatch: pytest.MonkeyPatch, hosts: frozenset[str]) -> None:
    async def served(conn, terms, rules, blocked, *, art=None):  # noqa: ANN001, ANN202
        return hosts

    monkeypatch.setattr(listed_raster_route, "servable_hosts", served)


@pytest.mark.parametrize(("headers", "expected"), [
    ({"Cache-Control": "no-cache"}, True),
    ({"cache-control": " No-Cache "}, True),
    ({"Cache-Control": "no-cache, no-store"}, False),
    ({"Cache-Control": "max-age=0"}, False),
    ({"ETag": '"x"'}, False),
])
def test_the_check_asks_the_source_once_whether_it_sends_no_cache(
    monkeypatch: pytest.MonkeyPatch, headers: dict[str, str], expected: bool,
) -> None:
    asked = _source(monkeypatch, headers)
    _serving(monkeypatch, frozenset({HOST}))
    assert asyncio.run(_sends_no_cache(_service(), HOST, f"https://{HOST}/secret/path.tif")) is expected
    assert [method for method, path in asked if path != "/robots.txt"] == ["HEAD"], "one request, a HEAD, through the gateway"


def test_a_host_that_is_not_served_is_not_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _source(monkeypatch, {"Cache-Control": "no-cache"})
    _serving(monkeypatch, frozenset({"other.example.org"}))
    assert asyncio.run(_sends_no_cache(_service(), HOST, f"https://{HOST}/secret/path.tif")) is None
    assert asked == []


def test_a_refused_request_names_its_class_and_nothing_else(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _source(monkeypatch, {}, status=503)
    _serving(monkeypatch, frozenset({HOST}))
    assert asyncio.run(_sends_no_cache(_service(), HOST, f"https://{HOST}/secret/path.tif?X-Amz-Signature=abc")) is None
    seen = capsys.readouterr()
    assert "Fehler bei der Kopfzeilen-Anfrage:" in seen.err
    assert not LEAKS.search(seen.out + seen.err) and "secret" not in seen.out + seen.err and "abc" not in seen.err


def test_the_measure_names_neither_entry_nor_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str],
) -> None:
    _source(monkeypatch, {"Cache-Control": "no-cache"})
    path = tmp_path / "data.tif"
    with rasterio.open(path, "w", driver="COG", height=64, width=64, count=1, dtype="uint16", crs="EPSG:4326",
                       transform=from_origin(7.40, 46.99, 0.001, 0.001), nodata=0) as out:
        out.write(np.full((1, 64, 64), 500, dtype="uint16"))
    answers = {ENTRY: (_block(), LOOK), "direct-entry": (_block(), replace(LOOK, mode="direct"))}

    async def servable(conn, dataset_id, art, terms, rules, blocked):  # noqa: ANN001, ANN202
        return answers[dataset_id][0]

    async def look(conn, dataset_id, version):  # noqa: ANN001, ANN202
        return answers[dataset_id][1]

    async def hosts(conn, terms, rules, blocked, *, art=None):  # noqa: ANN001, ANN202
        return frozenset({HOST})

    def local(*_: object, **__: object) -> AssetPath:
        return AssetPath(str(path), dataset_id="listed", item_id="", asset="data", georeferencing="as_written")

    for name, value in (("servable_block", servable), ("raster_look", look), ("servable_hosts", hosts),
                        ("stored_path", local), ("asset_path", local)):
        monkeypatch.setattr(listed_raster_route, name, value)
    service = ListedRasters(_Pool(), MappingProxyType({}), DisplayRules(paid_offer=False), frozenset(), None,
                            resolve=lambda host, port: ("93.184.216.34",))
    monkeypatch.setattr(ListedRasters, "copy_url", lambda self, dataset_id, version: str(path))
    monkeypatch.setattr(SourceVersions, "prepare", lambda self, path, version: "hit")
    lines = asyncio.run(_measure(service, [ENTRY, "direct-entry"]))
    text = "\n".join(lines)
    assert "laut Umgebung (EARTHX_RASTER_IGNORE_NO_CACHE, EARTHX_RASTER_SOURCE_FILES): aus" in text and "Speicher der Fassungen: aus" in text
    assert "Vergleich mit und ohne Schalter" in text and text.count("mit Schalter (an)") == 1
    assert text.count("ohne Schalter (aus)") == 1 and "Größe" in text and "Bereiche" in text
    assert "Bereichs-Cache von GDAL: 256 MB je Prozess" in text
    assert service.versions is None, "the check puts the memory back as it was"
    assert "sample 1: Kopie, geotiff" in text and "sample 2: direkt, geotiff" in text
    assert text.count("Ansicht z7, 12 Kacheln zugleich:") == 2 and "Status {200: " in text
    assert f"{STORE}: 6 Kacheln" in text and f"{HOST}: 6 Kacheln" in text and "1 Adresse(n)" in text
    assert ", sendet no-cache: ja" in text and text.count("sendet no-cache") == 1, "the store is not asked, the host once"
    for secret in (ENTRY, "direct-entry", "secret/path", str(path), "93.184.216.34", "7.4", "46.9", "2132", "1441"):
        assert secret not in text, secret
    seen = capfd.readouterr()
    for output in (text, seen.out, seen.err):
        assert not LEAKS.search(output), "the block prints numbers: no URL, header, cookie or line of GDAL or curl"


def test_the_measure_reports_the_memory_it_was_given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _source(monkeypatch, {})
    path = tmp_path / "data.tif"
    with rasterio.open(path, "w", driver="COG", height=64, width=64, count=1, dtype="uint16", crs="EPSG:4326",
                       transform=from_origin(7.40, 46.99, 0.001, 0.001), nodata=0) as out:
        out.write(np.full((1, 64, 64), 500, dtype="uint16"))

    async def servable(conn, dataset_id, art, terms, rules, blocked):  # noqa: ANN001, ANN202
        return _block()

    async def look(conn, dataset_id, version):  # noqa: ANN001, ANN202
        return replace(LOOK, mode="direct")

    async def hosts(conn, terms, rules, blocked, *, art=None):  # noqa: ANN001, ANN202
        return frozenset({HOST})

    def local(*_: object, **__: object) -> AssetPath:
        return AssetPath(str(path), dataset_id="listed", item_id="", asset="data", georeferencing="as_written")

    for name, value in (("servable_block", servable), ("raster_look", look), ("servable_hosts", hosts),
                        ("asset_path", local)):
        monkeypatch.setattr(listed_raster_route, name, value)
    calls: list[str] = []
    monkeypatch.setattr(SourceVersions, "prepare", lambda self, path, version: calls.append(version) or "hit")
    versions = SourceVersions()
    service = ListedRasters(_Pool(), MappingProxyType({}), DisplayRules(paid_offer=False), frozenset(), None,
                            versions=versions, resolve=lambda host, port: ("93.184.216.34",))
    text = "\n".join(asyncio.run(_measure(service, ["direct-entry"])))
    assert "FILES): an" in text
    assert service.versions is versions and calls, "the comparison runs with and without the memory, then puts it back"
    assert "Trefferquote –" in text, "the stub counts nothing; the arithmetic is tested on its own"
    assert ", sendet no-cache: nein" in text
    for secret in ("direct-entry", "secret/path", str(path), "93.184.216.34"):
        assert secret not in text, secret


def test_the_memory_line_gives_the_hit_rate_and_the_counts_and_no_address() -> None:
    from earthx.api.listed_raster_check import _memory

    line = "\n".join(_memory(SourceStats(hits=3, new=1, changed=0, expired=0, evicted=2, files=5)))
    assert "4 Aufrufe, Trefferquote 75 %, 3 Treffer, neu 1, geändert 0, abgelaufen 0, verdrängt 2, 5 Adressen" in line
    assert "Bereichs-Cache von GDAL: 256 MB je Prozess" in line
    off = "\n".join(_memory(None))
    assert off.startswith("Speicher der Fassungen: aus")


def test_no_code_of_the_tiler_or_the_check_turns_the_log_of_curl_on() -> None:
    """``CPL_CURL_VERBOSE=YES`` makes libcurl write headers, cookies and signed URLs raw to standard error (Otto,
    22.12.): nothing of ``earthx`` may set it to anything but off, neither as a GDAL option nor in the environment."""
    off = {"NO", "OFF", "FALSE", "0", False}
    found: list[str] = []
    for source in Path(earthx.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            value: ast.expr | None = None
            if isinstance(node, ast.keyword) and node.arg == "CPL_CURL_VERBOSE":
                value = node.value
            elif isinstance(node, ast.Dict):
                for key, item in zip(node.keys, node.values, strict=True):
                    if isinstance(key, ast.Constant) and key.value == "CPL_CURL_VERBOSE":
                        value = item
            elif isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value == "CPL_CURL_VERBOSE"
                for t in node.targets
            ):
                value = node.value
            if value is not None and not (isinstance(value, ast.Constant) and value.value in off):
                found.append(f"{source.name}:{node.lineno}")
    assert found == [], found


def test_the_deploy_files_of_the_tiler_do_not_set_the_log_of_curl() -> None:
    root = Path(earthx.__file__).resolve().parents[2]
    for name in ("docker-compose.yml", "compose.prod.yaml", ".env.example", "backend/Dockerfile", "Dockerfile"):
        path = root / name
        if path.is_file():
            assert "CPL_CURL_VERBOSE" not in path.read_text(encoding="utf-8"), name
