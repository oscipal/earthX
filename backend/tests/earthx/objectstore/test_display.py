"""The files of the display way in the object store (adr/0039 §5.2, A4)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from earthx.objectstore.display import (
    DISPLAY_FILES,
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
