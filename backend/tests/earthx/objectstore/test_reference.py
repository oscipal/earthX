"""The boundaries in the object store: one prefix per set and stand, no term (A21a, plan §4.2)."""

from __future__ import annotations

from pathlib import Path

import pytest

from earthx.objectstore import results
from earthx.objectstore.reference import (
    BOUNDARY_FILES,
    boundary_prefix,
    delete_boundaries,
    read_boundary_range,
    stored_boundaries,
    upload_boundaries,
)
from earthx.objectstore.results import Store

SET, STAND = "de-district", "1950-12-31"


def _folder(tmp_path: Path, tiles: bytes = b"PMTiles-0123456789", keys: bytes = b"[]") -> Path:
    folder = tmp_path / SET
    folder.mkdir(exist_ok=True)
    (folder / "tiles.pmtiles").write_bytes(tiles)
    (folder / "keys.json").write_bytes(keys)
    return folder


def test_the_prefix_is_set_and_stand() -> None:
    assert boundary_prefix(SET, STAND) == "reference/boundaries/de-district/1950-12-31/"


@pytest.mark.parametrize(
    ("set_id", "stand"),
    [("DE-district", STAND), ("de", STAND), ("de-district/..", STAND), ("../x", STAND), (SET, "1950-12-32"),
     (SET, "1950-1-31"), (SET, "19501231"), (SET, "1950-12-31/x"), (SET, "")],
)
def test_a_part_of_another_shape_is_refused(set_id: str, stand: str) -> None:
    with pytest.raises(ValueError):
        boundary_prefix(set_id, stand)


def test_the_two_files_go_up_without_a_term_and_are_read_by_range(store: Store, tmp_path: Path) -> None:
    upload_boundaries(store, SET, STAND, _folder(tmp_path))
    keys = sorted(store.s3.list_keys("reference/"))
    assert keys == sorted(boundary_prefix(SET, STAND) + name for name in BOUNDARY_FILES)
    head = store.s3._internal.head_object(Bucket=store.config.bucket, Key=boundary_prefix(SET, STAND) + "keys.json")
    assert head["Metadata"] == {}
    assert head["ContentType"] == "application/json"
    assert read_boundary_range(store, SET, STAND, 8, 4) == b"0123"


def test_a_second_build_of_a_stand_replaces_its_files(store: Store, tmp_path: Path) -> None:
    upload_boundaries(store, SET, STAND, _folder(tmp_path, tiles=b"old-tiles"))
    store.s3.put_object(boundary_prefix(SET, STAND) + "stray.bin", _folder(tmp_path).joinpath("keys.json").open("rb"),
                        "application/octet-stream")
    upload_boundaries(store, SET, STAND, _folder(tmp_path, tiles=b"new-tiles"))
    assert read_boundary_range(store, SET, STAND, 0, 9) == b"new-tiles"
    assert "stray.bin" not in "".join(store.s3.list_keys("reference/"))


def test_a_large_file_goes_up_in_parts(store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("earthx.objectstore.display.MULTIPART_THRESHOLD", 1024)
    beats: list[int] = []
    tiles = bytes(range(256)) * (results.PART_SIZE // 256 + 8)
    upload_boundaries(store, SET, STAND, _folder(tmp_path, tiles=tiles), beat=lambda: beats.append(1))
    assert read_boundary_range(store, SET, STAND, len(tiles) - 4, 4) == tiles[-4:]
    assert len(beats) >= 3


def test_delete_takes_one_stand_only(store: Store, tmp_path: Path) -> None:
    upload_boundaries(store, SET, STAND, _folder(tmp_path))
    upload_boundaries(store, SET, "1951-12-31", _folder(tmp_path))
    delete_boundaries(store, SET, STAND)
    assert sorted(store.s3.list_keys("reference/")) == sorted(
        boundary_prefix(SET, "1951-12-31") + name for name in BOUNDARY_FILES
    )
    delete_boundaries(store, SET, STAND)


@pytest.mark.parametrize(("offset", "length"), [(-1, 4), (0, 0), (0, -2)])
def test_a_range_of_no_bytes_is_refused(store: Store, offset: int, length: int) -> None:
    with pytest.raises(ValueError):
        read_boundary_range(store, SET, STAND, offset, length)


def test_the_stored_sets_are_those_with_a_file_or_an_open_upload(store: Store, tmp_path: Path) -> None:
    upload_boundaries(store, SET, STAND, _folder(tmp_path))
    upload_boundaries(store, "de-state", "1951-12-31", _folder(tmp_path))
    store.s3._internal.create_multipart_upload(Bucket=store.config.bucket,
                                               Key=boundary_prefix("de-municipality", STAND) + "tiles.pmtiles")
    assert stored_boundaries(store) == {(SET, STAND), ("de-state", "1951-12-31"), ("de-municipality", STAND)}


@pytest.mark.parametrize(
    "key",
    ["reference/boundaries/readme.txt", "reference/boundaries/DE-district/1950-12-31/tiles.pmtiles",
     "reference/boundaries/de-district/1950-12-32/tiles.pmtiles", "reference/boundaries/de-district/x/1/tiles.pmtiles",
     "reference/other/de-district/1950-12-31/tiles.pmtiles", "reference/boundaries/de-district/1950-12-31/readme.txt",
     "reference/boundaries/de-district/1950-12-31/sub/tiles.pmtiles"],
)
def test_a_key_of_another_shape_is_no_stored_set(store: Store, tmp_path: Path, key: str) -> None:
    """A prefix without a file of the build is never found, so never deleted by its clean-up (F19)."""
    store.s3.put_object(key, _folder(tmp_path).joinpath("keys.json").open("rb"), "application/octet-stream")
    assert stored_boundaries(store) == set()
