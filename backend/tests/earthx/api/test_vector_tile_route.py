"""The tile and style routes of a listed entry's vector block follow the state of the block (A4 plan §3.5, §7; adr/0039
§5.2).

The files are those of the synthetic fixture ``points.pmtiles`` in an in-process store (moto); ``servable_block`` is
stubbed with the answer a test needs, its rule is tested with the map image routes (``test_map_image_route``).
"""

from __future__ import annotations

import gzip
import json
import math
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from earthx.api import vector_tile_route
from earthx.api.vector_tile_route import VectorTiles, router
from earthx.catalog.display import DisplayKind, DisplayRules
from earthx.catalog.display_tiles import BlockAddress
from earthx.logging import RequestIdMiddleware
from earthx.objectstore.display import artifact_prefix, upload_artifact
from earthx.objectstore.errors import StoreUnavailable
from earthx.objectstore.results import Store
from earthx.readers.pmtiles import PMTilesReader, file_reader

from ..objectstore import conftest as objectstore_fixtures

FIXTURE = Path(__file__).parents[2] / "fixtures" / "display" / "vector" / "points.pmtiles"
ENTRY, VERSION = "entry-a", "v1abc"
BOUNDS = (7.0, 48.0, 10.0, 51.0)
STYLE = {"version": 1, "layer": "data", "geometry": "point", "colour": 3, "classes": None}
INSIDE = "8/133/86"
RULES = DisplayRules(paid_offer=False)

# The in-process store of the object store tests, as fixtures of this module.
store_env = objectstore_fixtures.store_env
store = objectstore_fixtures.store


class _Pool:
    @asynccontextmanager
    async def connection(self) -> Iterator[object]:
        yield object()


def _block(**changes: object) -> BlockAddress:
    fields: dict[str, object] = {"kind": DisplayKind.VECTOR, "endpoint": "", "version": VERSION, "bounds": BOUNDS}
    return BlockAddress(**{**fields, **changes})  # type: ignore[arg-type]


def _upload(store: Store, tmp_path: Path, version: str = VERSION, tiles: bytes | None = None) -> None:
    work = tmp_path / version
    work.mkdir()
    (work / "tiles.pmtiles").write_bytes(FIXTURE.read_bytes() if tiles is None else tiles)
    (work / "style.json").write_text(json.dumps(STYLE))
    (work / "data.fgb").write_bytes(b"FGB")
    upload_artifact(store, ENTRY, version, work, checked_at=datetime(2026, 12, 1, tzinfo=UTC))


class _Rig:
    def __init__(self, store: Store, answer: BlockAddress | str | None) -> None:
        self.answer = answer
        self.service = VectorTiles(_Pool(), MappingProxyType({}), RULES, frozenset(), store)
        self.app = FastAPI()
        self.app.add_middleware(RequestIdMiddleware)
        self.app.include_router(router)
        self.app.state.earthx_vector_tiles = self.service
        self.client = TestClient(self.app)

    def get(self, path: str, dataset_id: str = ENTRY):
        return self.client.get(f"/listed/{dataset_id}/{path}")


@pytest.fixture
def rig(store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Rig:
    _upload(store, tmp_path)
    built = _Rig(store, _block())

    async def servable(conn, dataset_id, art, terms, rules, blocked):  # noqa: ANN001, ANN202
        return built.answer

    monkeypatch.setattr(vector_tile_route, "servable_block", servable)
    return built


def _expected(z: int, x: int, y: int) -> bytes | None:
    return PMTilesReader(file_reader(FIXTURE)).tile(z, x, y)


def _tile_at(z: int, lon: float, lat: float) -> str:
    n = 2**z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return f"{z}/{x}/{y}"


def test_a_tile_inside_is_the_stored_bytes_unchanged(rig: _Rig) -> None:
    response = rig.get(f"vector/{INSIDE}.mvt")
    stored = _expected(8, 133, 86)
    assert stored is not None
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.mapbox-vector-tile"
    assert response.headers["content-encoding"] == "gzip"
    assert response.headers["x-earthx-source"] == "copy"
    assert response.headers["cache-control"] == "public, max-age=3600"
    assert response.content == gzip.decompress(stored)  # the client undid the encoding; the wire bytes are the stored


def test_the_wire_bytes_are_those_of_the_archive(rig: _Rig) -> None:
    with rig.client.stream("GET", f"/listed/{ENTRY}/vector/{INSIDE}.mvt") as response:
        wire = b"".join(response.iter_raw())
    assert response.status_code == 200 and wire == _expected(8, 133, 86)


def test_a_tile_without_compression_has_no_content_encoding(store: Store, tmp_path: Path, rig: _Rig) -> None:
    data = bytearray(FIXTURE.read_bytes())
    data[98] = 1
    _upload(store, tmp_path, "v2abc", bytes(data))
    rig.answer = _block(version="v2abc")
    response = rig.get(f"vector/{INSIDE}.mvt")
    assert response.status_code == 200 and "content-encoding" not in response.headers
    assert response.content == _expected(8, 133, 86)


def test_a_compression_that_is_not_served_is_a_bad_gateway(store: Store, tmp_path: Path, rig: _Rig) -> None:
    data = bytearray(FIXTURE.read_bytes())
    data[98] = 3
    _upload(store, tmp_path, "v2abc", bytes(data))
    rig.answer = _block(version="v2abc")
    assert rig.get(f"vector/{INSIDE}.mvt").status_code == 502


def test_header_and_directory_are_read_once_per_version(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    firsts: list[int] = []
    real = vector_tile_route.read_range

    def counting(store, dataset_id, version, name, offset, length):  # noqa: ANN001, ANN202
        firsts.append(offset)
        return real(store, dataset_id, version, name, offset, length)

    monkeypatch.setattr(vector_tile_route, "read_range", counting)
    for _ in range(3):
        assert rig.get(f"vector/{INSIDE}.mvt").status_code == 200
    assert firsts.count(0) == 1


def test_the_readers_are_kept_in_a_small_lru(store: Store) -> None:
    service = VectorTiles(_Pool(), MappingProxyType({}), RULES, frozenset(), store, cache_size=2)
    first = service.archive("a-entry", "v1abc")
    service.archive("b-entry", "v1abc")
    assert service.archive("a-entry", "v1abc") is first
    service.archive("c-entry", "v1abc")
    assert [key[0] for key in service._archives] == ["a-entry", "c-entry"]


@pytest.mark.parametrize(
    "tile",
    [
        _tile_at(9, 8.5, 49.5),  # above the zoom range of the archive, inside the bounds
        _tile_at(8, -120.0, 40.0),  # outside the bounds of the block
    ],
)
def test_a_tile_outside_zoom_or_bounds_is_empty(rig: _Rig, tile: str) -> None:
    response = rig.get(f"vector/{tile}.mvt")
    assert response.status_code == 204 and response.content == b""


def test_a_tile_the_archive_lacks_is_empty(rig: _Rig) -> None:
    archive = PMTilesReader(file_reader(FIXTURE))
    z = 8
    missing = next(
        (x, y)
        for x in range(2**z)
        for y in range(2**z)
        if archive.locate(z, x, y) is None and vector_tile_route.tile_meets(vector_tile_route.Tile(z, x, y), BOUNDS)
    )
    assert rig.get(f"vector/{z}/{missing[0]}/{missing[1]}.mvt").status_code == 204


def test_a_block_without_bounds_is_asked_of_the_archive(rig: _Rig) -> None:
    rig.answer = _block(bounds=None)
    assert rig.get(f"vector/{INSIDE}.mvt").status_code == 200
    assert rig.get(f"vector/{_tile_at(8, -120.0, 40.0)}.mvt").status_code == 204


def test_the_style_is_served(rig: _Rig) -> None:
    response = rig.get("style")
    assert response.status_code == 200 and response.json() == STYLE
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["cache-control"] == "public, max-age=3600"
    assert response.headers["x-earthx-source"] == "copy"


def test_a_style_larger_than_served_is_a_bad_gateway(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vector_tile_route, "MAX_STYLE_BYTES", 8)
    assert rig.get("style").status_code == 502


@pytest.mark.parametrize("path", [f"vector/{INSIDE}.mvt", "style"])
class TestThePathAnswersByTheStateOfTheBlock:
    def test_a_tombstone_is_gone(self, rig: _Rig, path: str) -> None:
        rig.answer = "gone"
        assert rig.get(path).status_code == 410

    def test_no_block_is_not_found(self, rig: _Rig, path: str) -> None:
        rig.answer = None
        assert rig.get(path).status_code == 404

    @pytest.mark.parametrize("kind", [DisplayKind.RASTER, DisplayKind.MAP_WMS])
    def test_another_kind_is_not_found(self, rig: _Rig, path: str, kind: DisplayKind) -> None:
        rig.answer = _block(kind=kind)
        assert rig.get(path).status_code == 404

    def test_files_that_are_gone_are_not_found(self, store: Store, rig: _Rig, path: str) -> None:
        for key in list(store.s3.list_keys(artifact_prefix(ENTRY, VERSION))):
            store.s3.delete_objects([key])
        assert rig.get(path).status_code == 404

    def test_a_failing_store_is_unavailable_and_logs_the_class_only(
        self, rig: _Rig, path: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def broken(*args: object) -> bytes:
            raise StoreUnavailable("secret-host-name down")

        monkeypatch.setattr(vector_tile_route, "read_range", broken)
        with caplog.at_level("WARNING"):
            assert rig.get(path).status_code == 503
        assert "StoreUnavailable" in caplog.text
        assert ENTRY not in caplog.text and "secret-host-name" not in caplog.text and VERSION not in caplog.text

    def test_a_version_that_is_no_prefix_is_not_found(self, rig: _Rig, path: str) -> None:
        rig.answer = _block(version="../x")
        assert rig.get(path).status_code == 404

    def test_an_id_that_is_too_long_is_not_found(self, rig: _Rig, path: str) -> None:
        assert rig.get(path, "a" * 257).status_code == 404

    def test_without_the_service_the_route_is_unavailable(self, path: str) -> None:
        app = FastAPI()
        app.include_router(router)
        assert TestClient(app).get(f"/listed/{ENTRY}/{path}").status_code == 503


def test_an_archive_that_is_malformed_is_a_bad_gateway(
    store: Store, tmp_path: Path, rig: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    _upload(store, tmp_path, "v2abc", b"not a pmtiles archive" * 20)
    rig.answer = _block(version="v2abc")
    with caplog.at_level("WARNING"):
        assert rig.get(f"vector/{INSIDE}.mvt").status_code == 502
    assert "PMTilesError" in caplog.text and ENTRY not in caplog.text


@pytest.mark.parametrize("tile", ["25/0/0", "2/4/0", "2/0/-1", "3/x/1", "-1/0/0"])
def test_a_tile_off_the_grid_is_not_found(rig: _Rig, tile: str) -> None:
    assert rig.get(f"vector/{tile}.mvt").status_code in (404, 422)


def test_the_tile_needs_its_extension(rig: _Rig) -> None:
    assert rig.get(f"vector/{INSIDE}").status_code == 404


def test_the_store_is_read_off_the_event_loop(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    seen: list[bool] = []
    real = vector_tile_route.read_range

    def watching(*args: object) -> bytes:
        try:
            asyncio.get_running_loop()
            seen.append(True)
        except RuntimeError:
            seen.append(False)
        return real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(vector_tile_route, "read_range", watching)
    assert rig.get(f"vector/{INSIDE}.mvt").status_code == 200 and rig.get("style").status_code == 200
    assert seen and not any(seen)


def test_the_access_log_names_no_entry(rig: _Rig, access_log_lines: list[str]) -> None:
    assert rig.get(f"vector/{INSIDE}.mvt").status_code == 200
    assert rig.get("style").status_code == 200
    assert len(access_log_lines) == 2
    assert json.loads(access_log_lines[0])["path"] == "/listed/{listedID}/vector/{z}/{x}/{y}.mvt"
    assert json.loads(access_log_lines[1])["path"] == "/listed/{listedID}/style"
    assert all(ENTRY not in line and INSIDE not in line for line in access_log_lines)


def test_a_new_version_is_read_from_its_own_archive(store: Store, tmp_path: Path, rig: _Rig,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """Review of A4 PR 2: the readers are kept by version, so a block that changed its version never reads the old one."""
    versions: list[str] = []
    real = vector_tile_route.read_range

    def counting(store, dataset_id, version, name, offset, length):  # noqa: ANN001, ANN202
        versions.append(version)
        return real(store, dataset_id, version, name, offset, length)

    monkeypatch.setattr(vector_tile_route, "read_range", counting)
    assert rig.get(f"vector/{INSIDE}.mvt").status_code == 200
    _upload(store, tmp_path, "v2abc")
    rig.answer = _block(version="v2abc")
    assert rig.get(f"vector/{INSIDE}.mvt").status_code == 200
    assert VERSION in versions and set(versions[versions.index("v2abc"):]) == {"v2abc"}


def test_an_archive_of_another_tile_type_is_a_bad_gateway(store: Store, tmp_path: Path, rig: _Rig) -> None:
    data = bytearray(FIXTURE.read_bytes())
    data[99] = 2  # PNG
    _upload(store, tmp_path, "v2abc", bytes(data))
    rig.answer = _block(version="v2abc")
    assert rig.get(f"vector/{INSIDE}.mvt").status_code == 502


def test_a_tile_larger_than_served_is_a_bad_gateway(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vector_tile_route, "MAX_TILE_BYTES", 10)
    assert rig.get(f"vector/{INSIDE}.mvt").status_code == 502


def test_the_bytes_of_a_tile_are_read_outside_the_lock_of_the_archive(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Review of A4 PR 2: a slow store must not hold the tiles of a layer in a queue."""
    held: list[bool] = []
    real = vector_tile_route.read_range

    def watching(store, dataset_id, version, name, offset, length):  # noqa: ANN001, ANN202
        archive = rig.service.archive(dataset_id, version)
        if offset != 0 and length < 16384:
            held.append(archive.lock.locked())
        return real(store, dataset_id, version, name, offset, length)

    monkeypatch.setattr(vector_tile_route, "read_range", watching)
    assert rig.get(f"vector/{INSIDE}.mvt").status_code == 200
    assert held and held[-1] is False
