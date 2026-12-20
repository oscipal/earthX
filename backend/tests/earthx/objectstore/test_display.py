"""The files of the display way in the object store (adr/0039 §5.2, A4)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from earthx.objectstore.display import (
    DISPLAY_FILES,
    RASTER_FILES,
    TABLE_FILES,
    artifact_prefix,
    delete_artifact,
    display_keys,
    display_lifecycle_ok,
    extend_artifact,
    read_range,
    upload_artifact,
)
from earthx.objectstore.errors import ResultNotFound
from earthx.objectstore.overviews import CHECKED_AT
from earthx.objectstore.results import MULTIPART_THRESHOLD, Store

from .conftest import BUCKET, DISPLAY_RULE, OVERVIEWS_RULE, RESULTS_RULE, put_rules

WHEN = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def _files(workdir: Path, *, tiles: bytes = b"PMTiles-bytes") -> Path:
    (workdir / "data.fgb").write_bytes(b"fgb-bytes")
    (workdir / "tiles.pmtiles").write_bytes(tiles)
    (workdir / "style.json").write_text('{"version": 1}', encoding="utf-8")
    return workdir


def _raster_files(workdir: Path, *, data: bytes = b"tiff-bytes") -> Path:
    (workdir / "data.tif").write_bytes(data)
    (workdir / "look.json").write_text('{"look": "grey"}', encoding="utf-8")
    return workdir


def _metadata(store: Store, key: str) -> dict[str, str]:
    return store.s3._internal.head_object(Bucket=BUCKET, Key=key)["Metadata"]


def test_the_prefix_has_the_shape_the_block_checks() -> None:
    assert artifact_prefix("de.example-1", "ab12cd34") == "display/de.example-1/ab12cd34/"


@pytest.mark.parametrize(
    ("dataset_id", "version"),
    [("Upper", "ab12"), ("-lead", "ab12"), ("proto-x", "ab12"), ("a/b", "ab12"), ("ok", "AB12"), ("ok", "abc"),
     ("ok", "ab/12"), ("ok", "a" * 65)],
)
def test_a_part_of_the_wrong_shape_is_refused(dataset_id: str, version: str) -> None:
    with pytest.raises(ValueError):
        artifact_prefix(dataset_id, version)


def test_the_three_files_go_up_with_checked_at(store: Store, tmp_path: Path) -> None:
    upload_artifact(store, "entry", "v0001", _files(tmp_path), checked_at=WHEN)
    keys = sorted(display_keys(store))
    assert keys == sorted(f"display/entry/v0001/{name}" for name in DISPLAY_FILES)
    for key in keys:
        assert _metadata(store, key)[CHECKED_AT] == WHEN.isoformat()


def test_a_large_file_goes_in_parts_and_still_carries_checked_at(store: Store, tmp_path: Path) -> None:
    upload_artifact(store, "entry", "v0001", _files(tmp_path, tiles=b"x" * (MULTIPART_THRESHOLD + 10)), checked_at=WHEN)
    assert _metadata(store, "display/entry/v0001/tiles.pmtiles")[CHECKED_AT] == WHEN.isoformat()
    assert read_range(store, "entry", "v0001", "tiles.pmtiles", MULTIPART_THRESHOLD, 10) == b"x" * 10


def test_a_naive_time_is_refused(store: Store, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="timezone"):
        upload_artifact(store, "entry", "v0001", _files(tmp_path), checked_at=datetime(2026, 12, 1))


def test_a_range_reads_exactly_its_bytes(store: Store, tmp_path: Path) -> None:
    upload_artifact(store, "entry", "v0001", _files(tmp_path), checked_at=WHEN)
    assert read_range(store, "entry", "v0001", "tiles.pmtiles", 3, 5) == b"iles-"


@pytest.mark.parametrize(("name", "offset", "length"), [("other.bin", 0, 1), ("data.fgb", -1, 1), ("data.fgb", 0, 0)])
def test_a_range_of_another_file_or_no_bytes_is_refused(store: Store, name: str, offset: int, length: int) -> None:
    with pytest.raises(ValueError):
        read_range(store, "entry", "v0001", name, offset, length)


def test_a_missing_file_is_not_found(store: Store) -> None:
    with pytest.raises(ResultNotFound):
        read_range(store, "entry", "v0001", "data.fgb", 0, 1)


def test_an_extension_rewrites_each_file_with_the_new_time(store: Store, tmp_path: Path) -> None:
    upload_artifact(store, "entry", "v0001", _files(tmp_path), checked_at=WHEN)
    later = datetime(2026, 12, 20, tzinfo=UTC)
    assert extend_artifact(store, "entry", "v0001", later) == 3
    assert {_metadata(store, key)[CHECKED_AT] for key in display_keys(store)} == {later.isoformat()}
    assert read_range(store, "entry", "v0001", "data.fgb", 0, 9) == b"fgb-bytes"


def test_an_extension_of_nothing_is_zero(store: Store) -> None:
    assert extend_artifact(store, "entry", "v0001", WHEN) == 0


def test_delete_leaves_other_versions(store: Store, tmp_path: Path) -> None:
    upload_artifact(store, "entry", "v0001", _files(tmp_path), checked_at=WHEN)
    upload_artifact(store, "entry", "v0002", _files(tmp_path), checked_at=WHEN)
    delete_artifact(store, "entry", "v0001")
    assert {key.split("/")[2] for key in display_keys(store)} == {"v0002"}


def test_the_rule_is_recognised_by_its_content(store: Store) -> None:
    put_rules(store, [RESULTS_RULE, OVERVIEWS_RULE])
    assert not display_lifecycle_ok(store)
    put_rules(store, [RESULTS_RULE, OVERVIEWS_RULE, {**DISPLAY_RULE, "ID": "another-name"}])
    assert display_lifecycle_ok(store)
    put_rules(store, [{**DISPLAY_RULE, "Expiration": {"Days": 30}}])
    assert not display_lifecycle_ok(store)


# --- the files of a raster copy (A14) --------------------------------------------------------------------------------


def test_the_two_files_of_a_raster_copy_go_up_with_checked_at_and_their_content_types(
    store: Store, tmp_path: Path
) -> None:
    upload_artifact(store, "entry", "v0001", _raster_files(tmp_path), checked_at=WHEN, files=RASTER_FILES)
    keys = sorted(display_keys(store))
    assert keys == ["display/entry/v0001/data.tif", "display/entry/v0001/look.json"]
    for key in keys:
        head = store.s3._internal.head_object(Bucket=BUCKET, Key=key)
        assert head["Metadata"][CHECKED_AT] == WHEN.isoformat()
        assert head["ContentType"] == RASTER_FILES[key.rsplit("/", 1)[1]]
    assert RASTER_FILES["data.tif"] == "image/tiff; application=geotiff; profile=cloud-optimized"
    assert RASTER_FILES["look.json"] == "application/json"


def test_a_vector_upload_does_not_look_for_the_raster_files(store: Store, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        upload_artifact(store, "entry", "v0001", _raster_files(tmp_path), checked_at=WHEN)


def test_a_large_raster_file_goes_in_parts_and_still_carries_checked_at(store: Store, tmp_path: Path) -> None:
    data = b"x" * (MULTIPART_THRESHOLD + 10)
    upload_artifact(store, "entry", "v0001", _raster_files(tmp_path, data=data), checked_at=WHEN, files=RASTER_FILES)
    assert _metadata(store, "display/entry/v0001/data.tif")[CHECKED_AT] == WHEN.isoformat()
    assert read_range(store, "entry", "v0001", "data.tif", MULTIPART_THRESHOLD, 10) == b"x" * 10


def test_a_range_of_the_raster_files_is_read_and_a_range_of_another_file_is_not(store: Store, tmp_path: Path) -> None:
    upload_artifact(store, "entry", "v0001", _raster_files(tmp_path), checked_at=WHEN, files=RASTER_FILES)
    assert read_range(store, "entry", "v0001", "data.tif", 5, 5) == b"bytes"
    assert read_range(store, "entry", "v0001", "look.json", 0, 1) == b"{"
    with pytest.raises(ValueError):
        read_range(store, "entry", "v0001", "source", 0, 1)


def test_an_extension_rewrites_the_raster_files_only_where_asked_and_keeps_their_content_type(
    store: Store, tmp_path: Path
) -> None:
    upload_artifact(store, "entry", "v0001", _raster_files(tmp_path), checked_at=WHEN, files=RASTER_FILES)
    later = datetime(2026, 12, 20, tzinfo=UTC)
    assert extend_artifact(store, "entry", "v0001", later) == 0, "the vector files are the default"
    assert extend_artifact(store, "entry", "v0001", later, files=RASTER_FILES) == 2
    for key in display_keys(store):
        head = store.s3._internal.head_object(Bucket=BUCKET, Key=key)
        assert head["Metadata"][CHECKED_AT] == later.isoformat()
        assert head["ContentType"] == RASTER_FILES[key.rsplit("/", 1)[1]]
    assert read_range(store, "entry", "v0001", "data.tif", 0, 4) == b"tiff"


def test_delete_takes_the_raster_files_of_one_version_and_leaves_the_others(store: Store, tmp_path: Path) -> None:
    for version in ("v0001", "v0002"):
        upload_artifact(store, "entry", version, _raster_files(tmp_path), checked_at=WHEN, files=RASTER_FILES)
    delete_artifact(store, "entry", "v0001")
    assert {key.split("/")[2] for key in display_keys(store)} == {"v0002"}


def test_the_raster_files_are_no_vector_files() -> None:
    assert not set(RASTER_FILES) & set(DISPLAY_FILES)


def test_a_table_file_goes_up_reads_back_and_is_deleted_alone(store: Store, tmp_path: Path) -> None:
    (tmp_path / "values.json.gz").write_bytes(b"values")
    _files(tmp_path)
    upload_artifact(store, "entry", "v0001", tmp_path, checked_at=WHEN)
    upload_artifact(store, "entry", "v0001", tmp_path, checked_at=WHEN, files=TABLE_FILES)
    assert read_range(store, "entry", "v0001", "values.json.gz", 0, 6) == b"values"
    delete_artifact(store, "entry", "v0001", files=TABLE_FILES)
    assert sorted(key.rsplit("/", 1)[1] for key in display_keys(store)) == sorted(DISPLAY_FILES), (
        "only the file of the table goes; the vector files of the same prefix stay"
    )


def test_each_owner_deletes_only_its_own_files_and_open_uploads(store: Store, tmp_path: Path) -> None:
    (tmp_path / "values.json.gz").write_bytes(b"values")
    _files(tmp_path)
    upload_artifact(store, "entry", "v0001", tmp_path, checked_at=WHEN)
    upload_artifact(store, "entry", "v0001", tmp_path, checked_at=WHEN, files=TABLE_FILES)
    prefix = "display/entry/v0001/"
    store.s3.create_multipart_upload(prefix + "values.json.gz", "application/gzip")
    store.s3.create_multipart_upload(prefix + "data.fgb", "application/octet-stream")

    def open_uploads() -> list[str]:
        return sorted(key.rsplit("/", 1)[1] for key, _ in store.s3.list_multipart_uploads(prefix))

    delete_artifact(store, "entry", "v0001")
    assert [key.rsplit("/", 1)[1] for key in display_keys(store)] == ["values.json.gz"], (
        "the vector side leaves the file of the table"
    )
    assert open_uploads() == ["values.json.gz"]
    delete_artifact(store, "entry", "v0001", files=TABLE_FILES)
    assert list(display_keys(store)) == [] and open_uploads() == []


def test_the_table_file_is_no_vector_or_raster_file() -> None:
    assert not set(TABLE_FILES) & (set(RASTER_FILES) | set(DISPLAY_FILES))
