"""The tiles of a boundary set are served only for a built row (A21a; plan §4.2; ``api.boundary_tile_route``).

The archive is the synthetic ``points.pmtiles`` of A4 in the moto store, at the place of a boundary set; the row of
``earthx_boundary_set`` is a stand-in with the answer a test needs.
"""

from __future__ import annotations

import gzip
import json
import math
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from earthx.api import boundary_tile_route
from earthx.api.boundary_tile_route import BoundaryTiles, router
from earthx.logging import RequestIdMiddleware
from earthx.objectstore.errors import StoreUnavailable
from earthx.objectstore.reference import upload_boundaries
from earthx.objectstore.results import Store
from earthx.readers.pmtiles import PMTilesReader, file_reader

from ..objectstore import conftest as objectstore_fixtures

FIXTURE = Path(__file__).parents[2] / "fixtures" / "display" / "vector" / "points.pmtiles"
SET, STAND = "de-district", "1950-12-31"
BUILT_AT = datetime(1951, 6, 1, 9, 0, tzinfo=UTC)
ROW = ("a" * 64, 7.0, 48.0, 10.0, 51.0, 0, 8, BUILT_AT)
INSIDE = "8/133/86"

store_env = objectstore_fixtures.store_env
store = objectstore_fixtures.store


class _Tiles(BoundaryTiles):
    """The service with the row of the table as a stand-in."""

    answer: tuple | None = ROW
    asked: list

    async def built(self, set_id: str, stand: date) -> tuple | None:  # type: ignore[override]
        self.asked.append((set_id, stand))
        return self.answer


def _upload(store: Store, tmp_path: Path, tiles: bytes | None = None, stand: str = STAND) -> None:
    folder = tmp_path / stand
    folder.mkdir()
    (folder / "tiles.pmtiles").write_bytes(FIXTURE.read_bytes() if tiles is None else tiles)
    (folder / "keys.json").write_text("[]")
    upload_boundaries(store, SET, stand, folder)


class _Rig:
    def __init__(self, store: Store) -> None:
        self.service = _Tiles(object(), store)
        self.service.asked = []
        self.app = FastAPI()
        self.app.add_middleware(RequestIdMiddleware)
        self.app.include_router(router)
        self.app.state.earthx_boundary_tiles = self.service
        self.client = TestClient(self.app)

    def get(self, tile: str, set_id: str = SET, stand: str = STAND):
        return self.client.get(f"/boundaries/{set_id}/{stand}/{tile}.mvt")


@pytest.fixture
def rig(store: Store, tmp_path: Path) -> _Rig:
    _upload(store, tmp_path)
    return _Rig(store)


def _tile_at(z: int, lon: float, lat: float) -> str:
    n = 2**z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return f"{z}/{x}/{y}"


def test_a_tile_of_a_built_set_is_the_stored_bytes(rig: _Rig) -> None:
    response = rig.get(INSIDE)
    stored = PMTilesReader(file_reader(FIXTURE)).tile(8, 133, 86)
    assert stored is not None
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.mapbox-vector-tile"
    assert response.headers["content-encoding"] == "gzip"
    assert response.headers["cache-control"] == "public, max-age=3600"
    assert response.content == gzip.decompress(stored)
    assert rig.service.asked == [(SET, date(1950, 12, 31))]


def test_a_set_or_stand_that_is_not_built_is_not_found(rig: _Rig) -> None:
    rig.service.answer = None
    assert rig.get(INSIDE).status_code == 404


@pytest.mark.parametrize(
    ("set_id", "stand"),
    [("DE-district", STAND), ("de", STAND), ("x" * 40, STAND), (SET, "1950-13-01"), (SET, "19501231"),
     (SET, "1950-12-31x"), ("de-district..", STAND)],
)
def test_a_set_or_stand_of_another_shape_is_not_found_without_asking(rig: _Rig, set_id: str, stand: str) -> None:
    assert rig.get(INSIDE, set_id, stand).status_code == 404
    assert rig.service.asked == []


@pytest.mark.parametrize("tile", ["25/0/0", "2/4/0", "2/0/-1", "3/x/1", "-1/0/0"])
def test_a_tile_off_the_grid_is_not_found(rig: _Rig, tile: str) -> None:
    assert rig.get(tile).status_code in (404, 422)
    assert rig.service.asked == []


@pytest.mark.parametrize("tile", [_tile_at(9, 8.5, 49.5), _tile_at(8, -120.0, 40.0)])
def test_a_tile_beyond_the_zooms_or_the_extent_of_the_set_is_empty(rig: _Rig, tile: str) -> None:
    response = rig.get(tile)
    assert response.status_code == 204 and response.content == b""


def test_a_tile_the_archive_lacks_is_empty(rig: _Rig) -> None:
    rig.service.answer = (ROW[0], -180.0, -85.0, 180.0, 85.0, 0, 8, BUILT_AT)
    assert rig.get(_tile_at(8, -120.0, 40.0)).status_code == 204


def test_files_that_are_gone_are_not_found(store: Store, rig: _Rig) -> None:
    store.s3.delete_objects(list(store.s3.list_keys("reference/")))
    assert rig.get(INSIDE).status_code == 404


def test_a_failing_store_is_unavailable_and_logs_the_class_only(
    rig: _Rig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*args: object) -> bytes:
        raise StoreUnavailable("secret-host-name down")

    monkeypatch.setattr(boundary_tile_route, "read_boundary_range", broken)
    with caplog.at_level("WARNING"):
        assert rig.get(INSIDE).status_code == 503
    [record] = [record for record in caplog.records if record.name == "earthx.api.boundary_tile_route"]
    assert (record.getMessage(), record.status, record.error) == ("boundary tile failed", 503, "StoreUnavailable")
    assert not record.args and not hasattr(record, "set_id") and not hasattr(record, "tile")
    assert "secret-host-name" not in caplog.text and SET not in caplog.text and STAND not in caplog.text


def test_an_archive_that_is_malformed_is_a_bad_gateway(store: Store, tmp_path: Path,
                                                       caplog: pytest.LogCaptureFixture) -> None:
    _upload(store, tmp_path, b"not a pmtiles archive" * 20)
    with caplog.at_level("WARNING"):
        assert _Rig(store).get(INSIDE).status_code == 502
    [record] = [record for record in caplog.records if record.name == "earthx.api.boundary_tile_route"]
    assert (record.getMessage(), record.status, record.error) == ("boundary tile failed", 502, "PMTilesError")


def test_a_tile_compression_that_is_not_served_is_a_bad_gateway(rig: _Rig, monkeypatch: pytest.MonkeyPatch,
                                                                caplog: pytest.LogCaptureFixture) -> None:
    def zstd(*args: object) -> tuple[bytes, int]:
        return b"x", 4

    monkeypatch.setattr(boundary_tile_route, "_read_tile", zstd)
    with caplog.at_level("WARNING"):
        assert rig.get(INSIDE).status_code == 502
    [record] = [record for record in caplog.records if record.name == "earthx.api.boundary_tile_route"]
    assert (record.status, record.error) == (502, "tile_compression")


def test_a_stand_built_again_is_read_from_its_new_archive(store: Store, tmp_path: Path, rig: _Rig) -> None:
    assert rig.get(INSIDE).status_code == 200
    store.s3.delete_objects(list(store.s3.list_keys("reference/")))
    (tmp_path / "again").mkdir()
    _upload(store, tmp_path / "again", b"not a pmtiles archive" * 20)
    rig.service.answer = ("b" * 64, *ROW[1:])
    assert rig.get(INSIDE).status_code == 502
    assert [key[2] for key in rig.service._archives] == ["a" * 64, "b" * 64]


def test_the_same_file_built_again_is_read_anew(store: Store, tmp_path: Path, rig: _Rig) -> None:
    """A rebuild from the same file (a level changed in boundaries.yaml) keeps the hash but not the time."""
    assert rig.get(INSIDE).status_code == 200
    store.s3.delete_objects(list(store.s3.list_keys("reference/")))
    (tmp_path / "again").mkdir()
    _upload(store, tmp_path / "again", b"not a pmtiles archive" * 20)
    rig.service.answer = (*ROW[:7], datetime(1951, 6, 2, 9, 0, tzinfo=UTC))
    assert rig.get(INSIDE).status_code == 502
    assert len(rig.service._archives) == 2


def test_without_the_service_the_route_is_unavailable() -> None:
    app = FastAPI()
    app.include_router(router)
    assert TestClient(app).get(f"/boundaries/{SET}/{STAND}/{INSIDE}.mvt").status_code == 503


def test_the_access_log_names_no_tile(rig: _Rig, access_log_lines: list[str]) -> None:
    assert rig.get(INSIDE).status_code == 200
    assert [json.loads(line)["path"] for line in access_log_lines] == [f"/boundaries/{SET}/{STAND}/{{z}}/{{x}}/{{y}}.mvt"]
    assert "133" not in access_log_lines[0] and "/86" not in access_log_lines[0]
