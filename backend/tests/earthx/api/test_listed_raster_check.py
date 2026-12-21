"""A14b: the local check of the raster blocks prints numbers, never an id, address, extent or URL."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from earthx.api import listed_raster_route
from earthx.api.listed_raster_check import STORE, HostTally, _measure, center_tile, main, view_tiles, zooms_of
from earthx.api.listed_raster_route import ListedRasters
from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_tiles import BlockAddress
from earthx.catalog.listed_raster import RasterLook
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


def test_a_host_tally_remembers_whether_a_source_said_no_cache() -> None:
    tally = HostTally()
    assert tally.no_cache is None
    tally.add(200, 0, None)
    assert tally.no_cache is None, "a tile that asked nobody says nothing"
    tally.add(200, 3, False)
    assert tally.no_cache is False
    tally.add(200, 3, True)
    tally.add(200, 3, False)
    assert tally.no_cache is True, "one response with the header is enough"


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


def test_the_measure_names_neither_entry_nor_address(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
                            resolve=lambda host, port: ("192.0.2.7",))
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
    for secret in (ENTRY, "direct-entry", "secret/path", str(path), "192.0.2.7", "7.4", "46.9", "2132", "1441"):
        assert secret not in text, secret


def test_the_measure_reports_the_memory_it_was_given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
                            versions=versions, resolve=lambda host, port: ("192.0.2.7",))
    text = "\n".join(asyncio.run(_measure(service, ["direct-entry"])))
    assert "FILES): an" in text
    assert service.versions is versions and calls, "the comparison runs with and without the memory, then puts it back"
    assert "Trefferquote –" in text, "the stub counts nothing; the arithmetic is tested on its own"
    for secret in ("direct-entry", "secret/path", str(path), "192.0.2.7"):
        assert secret not in text, secret


def test_the_memory_line_gives_the_hit_rate_and_the_counts_and_no_address() -> None:
    from earthx.api.listed_raster_check import _memory

    line = "\n".join(_memory(SourceStats(hits=3, new=1, changed=0, expired=0, evicted=2, files=5)))
    assert "4 Aufrufe, Trefferquote 75 %, 3 Treffer, neu 1, geändert 0, abgelaufen 0, verdrängt 2, 5 Adressen" in line
    assert "Bereichs-Cache von GDAL: 256 MB je Prozess" in line
    off = "\n".join(_memory(None))
    assert off.startswith("Speicher der Fassungen: aus")
