"""The check of a vector import on its own archive, without the tools (adr/0039 §8.4; A4b, probe of 17.12.2026).

The archives are built here from synthetic tiles: where the tiles at the centre and the corners of the extent hold
nothing, the check reads the tiles of the same zoom the archive holds within the extent.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from earthx.catalog.display_tiles import Tile, check_tiles
from earthx.processing import vector_import
from earthx.processing.vector_import import LAYER, TILES_NAME
from earthx.processing.vector_style import auto_style
from earthx.readers.pmtiles import Entry, PMTilesReader, file_reader, zxy_to_tile_id
from tests.earthx.readers.test_mvt import command, feature, layer, tile, zigzag
from tests.earthx.readers.test_pmtiles import NONE, _encode_directory, _header

#: An extent of about 25 km by 28 km; the check reads it at zoom 12.
BOUNDS = (5.95, 46.1, 6.25, 46.35)
STYLE = auto_style("entry-a", "point", [], 1)


def _points(name: str = LAYER) -> bytes:
    return tile(layer(name, [feature(1, [command(1, 1), zigzag(100), zigzag(100)])]))


def _write(workdir: Path, tiles: dict[Tile, bytes], *, compression: int = NONE) -> None:
    """An archive of ``tiles`` (each its own bytes) at zooms 0 to 14."""
    data, entries = b"", []
    for place in sorted(tiles, key=lambda t: zxy_to_tile_id(t.z, t.x, t.y)):
        entries.append(Entry(zxy_to_tile_id(place.z, place.x, place.y), len(data), len(tiles[place]), 1))
        data += tiles[place]
    root = _encode_directory(entries)
    header = bytearray(_header(root=(127, len(root)), leaves=(127 + len(root), 0),
                               tiles=(127 + len(root), len(data)), tile_compression=compression, zooms=(0, 14)))
    (workdir / TILES_NAME).write_bytes(bytes(header) + root + data)


def _inside() -> tuple[Tile, ...]:
    chosen = check_tiles(BOUNDS, outside_degrees=10.0, min_zoom=0, max_zoom=14)
    assert chosen is not None and len(chosen.inside) == 3
    return chosen.inside


def _away(step: int = 1) -> Tile:
    """A tile within the extent ``step`` tiles off the centre, not at the centre or a corner."""
    centre, south_west, north_east = _inside()
    candidate = Tile(centre.z, centre.x + step, centre.y)
    if candidate in (south_west, north_east):
        candidate = Tile(centre.z, centre.x, centre.y + step)
    assert candidate not in _inside()
    assert south_west.x <= candidate.x <= north_east.x and north_east.y <= candidate.y <= south_west.y
    return candidate


def test_features_away_from_the_centre_and_the_corners_pass_and_name_that_tile(tmp_path: Path) -> None:
    _write(tmp_path, {_away(): _points()})
    result = vector_import._check(tmp_path, BOUNDS, STYLE)
    assert (result["outcome"], result["check_reason"]) == ("passed", "ok")
    assert [(t["z"], t["x"], t["y"]) for t in result["readback"]] == [(_away().z, _away().x, _away().y)]


def test_the_tiles_at_the_centre_and_the_corners_are_read_first(tmp_path: Path) -> None:
    centre = _inside()[0]
    _write(tmp_path, {centre: _points(), _away(): _points()})
    result = vector_import._check(tmp_path, BOUNDS, STYLE)
    assert result["outcome"] == "passed" and [(t["x"], t["y"]) for t in result["readback"]] == [(centre.x, centre.y)]


def test_an_archive_without_a_tile_in_the_extent_stays_empty(tmp_path: Path) -> None:
    _write(tmp_path, {Tile(3, 0, 0): _points()})
    assert vector_import._check(tmp_path, BOUNDS, STYLE)["check_reason"] == "empty"


def test_tiles_of_another_layer_only_stay_empty(tmp_path: Path) -> None:
    _write(tmp_path, {_away(): _points("other")})
    result = vector_import._check(tmp_path, BOUNDS, STYLE)
    assert (result["outcome"], result["check_reason"]) == ("failed", "empty")


def test_a_tile_found_away_that_cannot_be_decoded_is_invalid(tmp_path: Path) -> None:
    _write(tmp_path, {_away(): b"\x1a\xff\xff\xff"})
    result = vector_import._check(tmp_path, BOUNDS, STYLE)
    assert (result["check_reason"], result["readback"]) == ("invalid_tile", [])


def test_an_unknown_compression_is_invalid_even_where_no_tile_is_held(tmp_path: Path) -> None:
    _write(tmp_path, {}, compression=9)
    assert vector_import._check(tmp_path, BOUNDS, STYLE)["check_reason"] == "invalid_tile"


def test_the_tiles_held_are_taken_nearest_to_the_centre_first_and_three_at_most(tmp_path: Path) -> None:
    centre = _inside()[0]
    held = [Tile(centre.z, centre.x + dx, centre.y + dy) for dx, dy in ((0, 2), (1, 0), (0, 1), (1, 2))]
    held = [place for place in held if place not in _inside()]
    _write(tmp_path, dict.fromkeys(held, _points()))
    reader = PMTilesReader(file_reader(tmp_path / TILES_NAME))
    found = vector_import._held_within(reader, _inside())
    distance = [abs(t.x - centre.x) + abs(t.y - centre.y) for t in found]
    assert len(found) == min(3, len(held)) and distance == sorted(distance)


def test_the_search_looks_up_no_more_places_than_its_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path, {_away(2): _points()})
    monkeypatch.setattr(vector_import, "_SEARCH_TILES", 4)
    assert vector_import._check(tmp_path, BOUNDS, STYLE)["check_reason"] == "empty"
    monkeypatch.setattr(vector_import, "_SEARCH_TILES", 4096)
    assert vector_import._check(tmp_path, BOUNDS, STYLE)["check_reason"] == "ok"
