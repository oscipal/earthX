"""A STAC Collection as a schema.org ``Dataset`` (M5-25, plan §3.3, §4.3)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from earthx.catalog.collection import to_stac_collection
from earthx.catalog.listed import to_listed_collection
from earthx.catalog.schema_org import DESCRIPTION_MAX, to_schema_org_dataset
from tests.catalog.entries import REGISTRY
from tests.catalog.listed_entries import listed_entry

PAGE = "https://earthx.example/datasets/x"
HOME = "https://earthx.example/"
ITEMS = "https://earthx.example/stac/collections/x/items"


def _dataset(collection: dict[str, Any], **urls: str | None) -> dict[str, Any]:
    return to_schema_org_dataset(
        collection,
        page_url=urls.get("page_url", PAGE),
        catalog_url=urls.get("catalog_url", HOME),
        items_url=urls.get("items_url", ITEMS),
    )


@pytest.fixture
def worldcover() -> dict[str, Any]:
    return to_stac_collection(REGISTRY.get("esa-worldcover-2021"))


def test_the_named_fields_come_from_the_collection(worldcover: dict[str, Any]) -> None:
    dataset = _dataset(worldcover)
    assert dataset["@context"] == "https://schema.org/"
    assert dataset["@type"] == "Dataset"
    assert dataset["name"] == worldcover["title"]
    assert dataset["description"] == worldcover["description"]
    assert dataset["url"] == PAGE
    assert dataset["keywords"] == worldcover["keywords"]
    assert dataset["license"] == next(link["href"] for link in worldcover["links"] if link["rel"] == "license")
    assert dataset["isAccessibleForFree"] is True
    assert dataset["includedInDataCatalog"] == {"@type": "DataCatalog", "name": "EarthX", "url": HOME}
    assert dataset["distribution"] == [
        {"@type": "DataDownload", "contentUrl": ITEMS, "encodingFormat": "application/geo+json"}
    ]
    assert "isBasedOn" not in dataset


def test_the_box_is_south_west_then_north_east(worldcover: dict[str, Any]) -> None:
    worldcover["extent"]["spatial"]["bbox"] = [[5.9, 45.8, 10.5, 47.8]]
    assert _dataset(worldcover)["spatialCoverage"] == {
        "@type": "Place",
        "geo": {"@type": "GeoShape", "box": "45.8 5.9 47.8 10.5"},
    }


@pytest.mark.parametrize(
    ("interval", "expected"),
    [
        (["2021-01-01T00:00:00Z", "2021-12-31T23:59:59Z"], "2021-01-01T00:00:00Z/2021-12-31T23:59:59Z"),
        (["2014-10-03T00:00:00Z", None], "2014-10-03T00:00:00Z/.."),
        ([None, "2020-01-01T00:00:00Z"], "../2020-01-01T00:00:00Z"),
    ],
)
def test_the_time_is_an_interval_with_open_ends_as_two_dots(
    worldcover: dict[str, Any], interval: list[str | None], expected: str
) -> None:
    worldcover["extent"]["temporal"]["interval"] = [interval]
    assert _dataset(worldcover)["temporalCoverage"] == expected


def test_creator_is_the_producer_and_publisher_the_licensor(worldcover: dict[str, Any]) -> None:
    worldcover["providers"] = [
        {"name": "Agency", "roles": ["producer"], "url": "https://agency.example"},
        {"name": "Licensor", "roles": ["licensor"]},
        {"name": "Host", "roles": ["host"]},
    ]
    dataset = _dataset(worldcover)
    assert dataset["creator"] == [{"@type": "Organization", "name": "Agency", "url": "https://agency.example"}]
    assert dataset["publisher"] == {"@type": "Organization", "name": "Licensor"}


def test_without_a_licensor_the_producer_publishes(worldcover: dict[str, Any]) -> None:
    worldcover["providers"] = [{"name": "Agency", "roles": ["producer", "host"]}]
    assert _dataset(worldcover)["publisher"] == {"@type": "Organization", "name": "Agency"}


def test_a_long_description_is_cut_to_what_google_reads(worldcover: dict[str, Any]) -> None:
    worldcover["description"] = "word " * 2000
    description = _dataset(worldcover)["description"]
    assert len(description) <= DESCRIPTION_MAX
    assert description.endswith("…")


def test_a_short_description_stays_as_it_is(worldcover: dict[str, Any]) -> None:
    worldcover["description"] = "Short."
    assert _dataset(worldcover)["description"] == "Short."


def test_doi_and_citation_where_the_entry_has_them(worldcover: dict[str, Any]) -> None:
    worldcover["sci:doi"] = "10.5281/zenodo.7254221"
    worldcover["sci:citation"] = "Zanaga, D. et al. (2022)"
    dataset = _dataset(worldcover)
    assert dataset["identifier"] == "https://doi.org/10.5281/zenodo.7254221"
    assert dataset["citation"] == "Zanaga, D. et al. (2022)"


def test_an_entry_that_needs_an_account_is_not_free(worldcover: dict[str, Any]) -> None:
    worldcover["earthx:access"]["account"] = "free_account"
    assert _dataset(worldcover)["isAccessibleForFree"] is False


def test_without_absolute_addresses_nothing_points_nowhere(worldcover: dict[str, Any]) -> None:
    dataset = _dataset(worldcover, page_url=None, catalog_url=None, items_url=None)
    assert "url" not in dataset
    assert "distribution" not in dataset
    assert dataset["includedInDataCatalog"] == {"@type": "DataCatalog", "name": "EarthX"}


def test_a_licence_without_a_link_is_the_spdx_page(worldcover: dict[str, Any]) -> None:
    worldcover["links"] = []
    worldcover["license"] = "CC-BY-4.0"
    assert _dataset(worldcover)["license"] == "https://spdx.org/licenses/CC-BY-4.0.html"


@pytest.mark.parametrize("word", ["proprietary", "other", "various", ""])
def test_no_licence_is_made_up(worldcover: dict[str, Any], word: str) -> None:
    worldcover["links"] = []
    worldcover["license"] = word
    assert "license" not in _dataset(worldcover)


def test_a_collection_with_almost_nothing_keeps_only_what_it_has() -> None:
    dataset = to_schema_org_dataset({"id": "bare"}, page_url=None, catalog_url=None, items_url=None)
    assert dataset == {
        "@context": "https://schema.org/",
        "@type": "Dataset",
        "name": "bare",
        "includedInDataCatalog": {"@type": "DataCatalog", "name": "EarthX"},
    }


@pytest.mark.parametrize(
    "extent",
    [
        {"spatial": {"bbox": []}, "temporal": {"interval": [[None, None]]}},
        {"spatial": {"bbox": [["a", "b", "c", "d"]]}, "temporal": {"interval": []}},
        {"spatial": {"bbox": [[True, 1, 2, 3]]}, "temporal": {}},
        {"spatial": None, "temporal": None},
    ],
)
def test_a_broken_extent_is_left_out(worldcover: dict[str, Any], extent: dict[str, Any]) -> None:
    worldcover["extent"] = extent
    dataset = _dataset(worldcover)
    assert "spatialCoverage" not in dataset
    assert "temporalCoverage" not in dataset


def test_providers_without_a_name_are_skipped(worldcover: dict[str, Any]) -> None:
    worldcover["providers"] = [{"roles": ["producer"]}, "not a provider", {"name": "", "roles": ["licensor"]}]
    dataset = _dataset(worldcover)
    assert "creator" not in dataset
    assert "publisher" not in dataset


def test_a_listed_entry_points_to_its_source() -> None:
    collection = to_listed_collection(listed_entry())
    dataset = _dataset(collection, items_url=None)
    source = next(link["href"] for link in collection["links"] if link["rel"] == "via")
    assert dataset["isBasedOn"] == source
    assert dataset["distribution"] == [{"@type": "DataDownload", "contentUrl": source}]
    assert dataset["license"] == "https://example.org/license"


def test_the_collection_is_not_changed(worldcover: dict[str, Any]) -> None:
    before = copy.deepcopy(worldcover)
    _dataset(worldcover)
    assert worldcover == before


def test_the_catalogue_carries_the_name_it_is_given(worldcover: dict[str, Any]) -> None:
    dataset = to_schema_org_dataset(
        worldcover, page_url=None, catalog_url=None, items_url=None, catalog_name="Probe.Name"
    )
    assert dataset["includedInDataCatalog"] == {"@type": "DataCatalog", "name": "Probe.Name"}
