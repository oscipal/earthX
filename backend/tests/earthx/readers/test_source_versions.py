"""GDAL's memory of a raster file read in place follows the version of its block (QS-6; plan ``qs6-kopf-direkter-cogs.md`` §3)."""

from __future__ import annotations

import threading

import pytest

from earthx.readers.cog import AssetPath
from earthx.readers.source_versions import (
    FILES_ENV,
    IGNORE_NO_CACHE_ENV,
    TTL_ENV,
    SourceVersions,
    source_versions_from_env,
)

SECRET = "files.example.org/secret/data.tif"


def _path(name: str = SECRET) -> AssetPath:
    return AssetPath(f"/vsicurl/https://{name}", dataset_id="listed", item_id="", asset="data")


class _Rig:
    def __init__(self, **options: object) -> None:
        self.now = 0.0
        self.cleared: list[str] = []
        self.versions = SourceVersions(clock=lambda: self.now, invalidate=self.cleared.append, **options)  # type: ignore[arg-type]


def test_a_new_address_is_cleared_once_and_then_hits() -> None:
    rig = _Rig()
    assert rig.versions.prepare(_path(), "abcd1234") == "new"
    assert rig.cleared == [f"https://{SECRET}"], "GDAL's memory of this address, without the /vsicurl/ prefix"
    for _ in range(3):
        assert rig.versions.prepare(_path(), "abcd1234") == "hit"
    assert len(rig.cleared) == 1
    stats = rig.versions.stats()
    assert (stats.hits, stats.new, stats.calls, stats.files) == (3, 1, 4, 1)
    assert stats.hit_rate == 0.75


def test_another_version_of_the_block_clears_the_address_again() -> None:
    rig = _Rig()
    rig.versions.prepare(_path(), "abcd1234")
    assert rig.versions.prepare(_path(), "beef5678") == "changed"
    assert rig.versions.prepare(_path(), "beef5678") == "hit"
    assert len(rig.cleared) == 2
    assert rig.versions.prepare(_path(), "abcd1234") == "changed", "back to the old version is another version too"


def test_an_entry_older_than_its_lifetime_clears_the_address_and_starts_its_time_again() -> None:
    rig = _Rig(ttl_s=60)
    rig.versions.prepare(_path(), "abcd1234")
    rig.now = 59.9
    assert rig.versions.prepare(_path(), "abcd1234") == "hit"
    rig.now = 60.0
    assert rig.versions.prepare(_path(), "abcd1234") == "expired"
    rig.now = 119.0
    assert rig.versions.prepare(_path(), "abcd1234") == "hit", "the time began again at the clearing"
    assert rig.versions.stats().expired == 1 and len(rig.cleared) == 2


def test_a_hit_does_not_renew_the_lifetime() -> None:
    rig = _Rig(ttl_s=60)
    rig.versions.prepare(_path(), "abcd1234")
    for second in (20, 40, 59):
        rig.now = second
        assert rig.versions.prepare(_path(), "abcd1234") == "hit"
    rig.now = 61
    assert rig.versions.prepare(_path(), "abcd1234") == "expired"


def test_the_least_recently_used_address_is_forgotten_and_is_new_again() -> None:
    rig = _Rig(files=2)
    for name in ("a.example.org/1.tif", "b.example.org/2.tif"):
        rig.versions.prepare(_path(name), "abcd1234")
    rig.versions.prepare(_path("a.example.org/1.tif"), "abcd1234")  # a is the more recent now
    rig.versions.prepare(_path("c.example.org/3.tif"), "abcd1234")  # b goes
    stats = rig.versions.stats()
    assert (stats.files, stats.evicted) == (2, 1)
    assert rig.versions.prepare(_path("b.example.org/2.tif"), "abcd1234") == "new"
    assert rig.versions.prepare(_path("a.example.org/1.tif"), "abcd1234") == "new", "a went for b's room"


def test_only_the_address_of_the_tile_is_cleared() -> None:
    rig = _Rig()
    rig.versions.prepare(_path("a.example.org/1.tif"), "abcd1234")
    rig.versions.prepare(_path("b.example.org/2.tif"), "abcd1234")
    rig.versions.prepare(_path("a.example.org/1.tif"), "beef5678")
    assert rig.cleared == ["https://a.example.org/1.tif", "https://b.example.org/2.tif", "https://a.example.org/1.tif"]


def test_clear_forgets_the_addresses_and_keeps_the_counters() -> None:
    rig = _Rig()
    rig.versions.prepare(_path(), "abcd1234")
    rig.versions.clear()
    assert rig.versions.stats().files == 0 and rig.versions.stats().new == 1
    assert rig.versions.prepare(_path(), "abcd1234") == "new"


def test_a_hit_rate_needs_a_call() -> None:
    assert SourceVersions().stats().hit_rate is None


@pytest.mark.parametrize("files", [0, -1, 100_001, True, 1.5, "5"])
def test_a_bad_number_of_files_is_refused(files: object) -> None:
    with pytest.raises(ValueError, match="files"):
        SourceVersions(files=files)  # type: ignore[arg-type]


@pytest.mark.parametrize("ttl_s", [0, -1, 7 * 24 * 3600 + 1, True, "5", None])
def test_a_bad_lifetime_is_refused(ttl_s: object) -> None:
    with pytest.raises(ValueError, match="ttl_s"):
        SourceVersions(ttl_s=ttl_s)  # type: ignore[arg-type]


def test_a_plain_string_is_no_path() -> None:
    with pytest.raises(TypeError, match="AssetPath"):
        SourceVersions().prepare(f"/vsicurl/https://{SECRET}", "abcd1234")  # type: ignore[arg-type]


@pytest.mark.parametrize("version", ["", None, 5])
def test_a_version_is_a_non_empty_string(version: object) -> None:
    with pytest.raises(ValueError, match="version"):
        SourceVersions().prepare(_path(), version)  # type: ignore[arg-type]


def test_a_file_on_disk_has_no_source_version() -> None:
    local = AssetPath("/work/data.tif", dataset_id="listed", item_id="", asset="data")
    with pytest.raises(ValueError, match="HTTP") as raised:
        SourceVersions().prepare(local, "abcd1234")
    assert "/work" not in str(raised.value)


def test_no_address_is_in_what_the_memory_shows_of_itself() -> None:
    rig = _Rig()
    rig.versions.prepare(_path(), "abcd1234")
    shown = repr(rig.versions) + repr(rig.versions.stats())
    assert "example.org" not in shown and "secret" not in shown


def test_threads_that_prepare_at_once_leave_a_consistent_count() -> None:
    rig = _Rig(files=8)
    names = [f"h{i}.example.org/f.tif" for i in range(16)]

    def work() -> None:
        for _ in range(50):
            for name in names:
                rig.versions.prepare(_path(name), "abcd1234")

    threads = [threading.Thread(target=work) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    stats = rig.versions.stats()
    assert stats.calls == 6 * 50 * 16 and stats.files <= 8
    assert stats.evicted == stats.new - stats.files, "every address that came in and is not held now was pushed out"


# --- the environment of the tiler ---------------------------------------------------------------------------------


def test_the_environment_gives_the_values_of_otto() -> None:
    versions = source_versions_from_env({})
    assert versions is not None and repr(versions) == "SourceVersions(files=512, ttl_s=3600.0)"


def test_the_environment_can_change_every_value() -> None:
    versions = source_versions_from_env({FILES_ENV: "7", TTL_ENV: "90", IGNORE_NO_CACHE_ENV: "on"})
    assert repr(versions) == "SourceVersions(files=7, ttl_s=90.0)"


@pytest.mark.parametrize("switch", ["off", "OFF", "0", "false", "no", " off "])
def test_the_switch_turns_the_ignoring_off_without_code(switch: str) -> None:
    assert source_versions_from_env({IGNORE_NO_CACHE_ENV: switch}) is None


@pytest.mark.parametrize("switch", ["on", "ON", "1", "true", "yes", "", " "])
def test_the_switch_is_on_unless_it_says_off(switch: str) -> None:
    assert source_versions_from_env({IGNORE_NO_CACHE_ENV: switch}) is not None


def test_no_files_switches_the_memory_and_with_it_the_ignoring_off() -> None:
    assert source_versions_from_env({FILES_ENV: "0"}) is None


@pytest.mark.parametrize(
    ("name", "value"),
    [(IGNORE_NO_CACHE_ENV, "maybe"), (IGNORE_NO_CACHE_ENV, "2"), (FILES_ENV, "-1"), (FILES_ENV, "many"),
     (FILES_ENV, "100001"), (FILES_ENV, "1.5"), (TTL_ENV, "0"), (TTL_ENV, "soon"), (TTL_ENV, "604801"),
     (TTL_ENV, "-5")],
)
def test_a_bad_value_stops_the_start_and_names_the_variable_not_the_value(name: str, value: str) -> None:
    with pytest.raises(ValueError, match=name) as raised:
        source_versions_from_env({name: value})
    message = str(raised.value)
    assert message.startswith(f"{name}:")
    assert not value.isalpha() or value not in message, "words of the value do not come back"


def test_a_bad_value_stops_the_start_also_where_the_switch_is_off() -> None:
    with pytest.raises(ValueError, match=TTL_ENV):
        source_versions_from_env({IGNORE_NO_CACHE_ENV: "off", TTL_ENV: "soon"})
