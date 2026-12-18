"""An applied migration is never edited: its checksum is pinned here (DOC-01, #183).

`apply_migrations` records a checksum per migration and refuses a file whose bytes no
longer match. A sweep over the repository that touches one comment line in an applied
`.sql` file therefore breaks `catalog-load` on every existing database, while a fresh
test database never notices. This test fails in CI instead.

New migrations are allowed; changing or deleting a pinned one is not. A new migration
is added to `PINNED` in the commit that creates it.
"""

from __future__ import annotations

import pytest

from earthx.catalog.schema import Migration, discover_migrations

PINNED = {
    "002_search_cache": "0f99adb09d65e015c87eeb1b7758f6c1804c73c52893d18b0b5bdfaa80d6c5e2",
    "003_stats_cache": "d893cd6f459681dad40aa77f43c8c39729782c0eaa6dbab79c64b8b2d363c864",
    "004_materialize_runs": "7ad38eaa6d920000539253bf95432b871e5864ac91994a3b1ce1625c39569e74",
    "005_geocode": "751f0c12be68f0e0442adb00332f433aafc46c1d0905b4fbaae93c609fd70f69",
    "006_jobs": "5671fc738a43d512745bd50518abf5993af00a25f62177e8fa9eedf1ca466b3b",
    "007_run_attachments": "c1b501cc67f184e8e4d007f24a65e4631f9d35787d630367dd21ce62becbced7",
    "008_run_disk": "d44b8ed453cde42fe18d32cb47be9018997194ad3dc59d0c442ababf3812e2fa",
    "009_job_acquired_on": "8a0f8fc86cd599c9a357ef9ad1eaad52b038a0aee7986ce0766aee9c920f1eea",
    "010_job_scene_aoi": "2d20a597e668c476b084a1b3e671332f26b4aa106e249a98f5d1568d74f3d3d0",
    "011_job_aoi_provenance": "598b0259b8840a3062dac3bc3d914edf2855ba5de251ac5afef1c46f495e126c",
    "012_permalink": "37e16cea89f782b4760d1fec9de154f912aa067b9c1498faec29de848e7588c0",
    "013_job_acquisition_years": "4d64fde4bcdc4700eb4af4bd9b6a6f298ff75e0e3e38be8328d55a8d17a7c733",
    "014_bundle": "3167ff08037bdfcaf497b607a24e83f5a243580b3b683e0f680c2267360cf4b9",
    "015_job_deleted": "874e012f886e1d3ba1e2f1f08c46d1932b33b79dddfea22ed984ed5221dac6df",
    "016_dataset_search": "1add871d20d56941a855822f398eae80c86a3c7f961beb0ab851ee09d0ac9e57",
    "017_mosaic_selection": "cbf22e4bf20f0dcca0036595d576a750b66e978bcd11a62980b841cb260563d3",
    "018_overview": "cad2d8957e52e6a40a141e3138e3ac2d7338103e983d6b4b2a25cdf2e86355cd",
    "019_overview_upkeep": "9ca8c2076a1a80c5294b36c14a6be10be1a4f3ecfd89a8762f876f3157a79ada",
    "020_overview_omitted": "c0deb0b7ff9f82b4da52f1e8314658012abb6c1a693bec21098fb6d50d1d572d",
    "022_source_host": "2baf8e09afcba973dad591908b66aa92b3865f3270d9815393c4982aad38371e",
    "023_source_account": "ff9043ed6c39551eb0b158ad8b7ec3f36c5720644b6ff60dfe49e380d953cf4d",
    "024_harvest": "7621716d99a3c08f2354f15bcc0fcc55cede14bb81d4ca5512c36a77c7bad930",
    "025_extractor_version": "d3d0b29666aa03c8cf3dcf4d6d75763b58f5b59d1937f67a025b76c6caf2f1e5",
    "026_harvest_listing_moved": "28ef0ed44d42ba5cc53459745f0c1fe47eb53df2da792ff2f9cfd1d4c7383745",
    "027_harvest_pass": "913ea2bb523dcdd7edc4ef0eace763dd3dd66c2528658e1007fdf8590e9af4ba",
    "028_harvest_budget_rest": "d878b627b0e2556d04b38afbc2502be2d985d3d537f595c6baa0cef4a620fd47",
    "029_materialize_units": "ca8566407f545693506bcd816c35d57752b02cad58ad6a0d328d3951f84d9c76",
    "030_harvest_keyset": "3a46084eede074453a7aa4c9e9741a9165638db7fae8f14553ae15d1b6a9eedc",
    "031_materialize_unit_expires": "b44b5e52ac9eca076ba6fbd9579f2fea20a29edb85648a125ebc454a97071590",
    "032_listing_approval": "c9e826e275b370dd573935b5f7334ab0947a4cc43c75e75723049d83df5f5f07",
    "033_municipality": "64b59924e020c0a9d77cf43f1fbb2b1302c0a0eabf867f5c548effe30a68849e",
    "034_delivery_page": "8def48d73d2c42cd97fba6d40b8257b77c8d689d505318cbdf50a255d11a488b",
    "039_search_embedding": "0cc39c71d53ff47c69efadf1f3397bc5e0f6f5b5bab348c28f30c58b644a69aa",
    "040_health_check": "9d314e8d78a47828efad7c3715a2b9de4d257e0476418eada0bebfaf99116795",
    "041_schedule_run": "d7876e1ae3381009ffe4383bf9ebe0ecaa4f967dc5bd77c6d064bc4bae717041",
    "042_listed_display": "26bd0cac2661599a642ffb9fd72f305b7b8d62c28fe11147350722f2f115bff0",
    "043_display_check": "69538b6d68377cfff540c1a6a134e9f43216620786881a6fae1039dd10e57d9d",
    "046_display_search_extent": "30d0bcb90c8155b32f06134e14fdde9dcf148b4c6862efcabed5cefc0c2e5705",
    "047_display_search_area": "2ee3183d8f8902d8a0a9ee9d18fe1f75300a0032e62bb22e1b546c421c28fbf0",
    "048_display_info": "4bff702a2bdafdd7b7f8dc9117f5e255a1a5f0339aced6a5e529c193b690c138",
    "057_display_block_per_art": "c92c7144ecb585da935d56f81cf912cbf436ebd14a48833eb17d502b60c98a13",
    "058_display_keys_per_art": "1296e39c48c05ddd8ae12063633dfe265ea6afbc7a7aba1f048c3f9bb2b179c9",
}


def _current() -> dict[str, str]:
    return {f"{m.version}_{m.name}": m.checksum for m in discover_migrations()}


def _changed(current: dict[str, str]) -> list[str]:
    return sorted(name for name, checksum in PINNED.items() if current.get(name) != checksum)


def test_no_applied_migration_was_changed_or_removed() -> None:
    changed = _changed(_current())
    assert not changed, (
        f"Applied migrations changed or missing: {changed}. catalog-load would refuse "
        "every existing database. Restore the file and write a new migration instead."
    )


def test_a_new_migration_is_allowed_next_to_the_pinned_ones() -> None:
    assert _changed({**_current(), "999_new": "0" * 64}) == []


@pytest.mark.parametrize("name", sorted(PINNED))
def test_an_edited_comment_line_is_caught(name: str) -> None:
    version, _, rest = name.partition("_")
    original = next(m for m in discover_migrations() if m.version == version)
    edited = Migration(version=version, name=rest, sql=original.sql.replace("--", "-- x", 1))
    assert _changed({**_current(), name: edited.checksum}) == [name]


def test_a_removed_migration_is_caught() -> None:
    current = _current()
    del current["006_jobs"]
    assert _changed(current) == ["006_jobs"]


def test_crlf_checkout_is_not_a_change() -> None:
    original = next(m for m in discover_migrations() if m.version == "002")
    crlf = Migration(version="002", name="search_cache", sql=original.sql.replace("\n", "\r\n"))
    assert crlf.checksum == PINNED["002_search_cache"]
