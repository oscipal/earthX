"""The turns of a run's hosts in its estimate (M6-26 §2.4), and the lines of ``hosts.yaml`` they come from.

No source: the estimate reads nothing, the lines come from a mapping given here or from the catalogue's own file.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from earthx.catalog.hosts import HostLimit
from earthx.processing import core, plan, source_turns
from earthx.processing.operators import REGISTRY
from earthx.processing.plan import TURN_READS_PER_BLOCK, TURN_READS_PER_FILE, estimate, turn_seconds
from tests.earthx.processing.recipes import crop_data, recipe_data, recipe_of_data
from tests.earthx.processing.testops import OPERATORS

FSDI = "data.geo.admin.ch"
BUCKET = "e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com"


def _on(host: str, data: dict[str, Any]) -> dict[str, Any]:
    data = copy.deepcopy(data)
    for entry in data["inputs"]:
        for item in entry["resolved"]:
            asset = item["asset"]
            item["asset"]["href"] = f"https://{host}/{asset['item_id']}/{asset['asset']}.tif"
    return data


def _seconds(data: dict[str, Any]) -> float:
    return estimate(recipe_of_data(data, OPERATORS), OPERATORS).seconds


class TestTheShareOfTheTurns:
    def test_a_bucket_without_spacing_adds_nothing(self) -> None:
        recipe = recipe_of_data(_on(BUCKET, recipe_data()), OPERATORS)
        assert turn_seconds(recipe, 2, 100) == 0.0

    def test_a_host_with_spacing_adds_its_reads_times_the_spacing(self) -> None:
        recipe = recipe_of_data(_on(FSDI, recipe_data()), OPERATORS)
        spacing = source_turns.host_line(FSDI).interval_s  # type: ignore[union-attr]
        assert spacing and turn_seconds(recipe, 2, 10) == pytest.approx(
            spacing * (TURN_READS_PER_FILE * 2 + TURN_READS_PER_BLOCK * 10)
        )

    def test_a_host_without_a_line_adds_nothing(self) -> None:
        """The object store behind a result is no source (adr/0015 §14c)."""
        assert turn_seconds(recipe_of_data(recipe_data(), OPERATORS), 2, 10) == 0.0

    def test_the_raster_estimate_grows_by_the_share_of_its_hosts(self) -> None:
        on_bucket, on_fsdi = _seconds(_on(BUCKET, recipe_data())), _seconds(_on(FSDI, recipe_data()))
        recipe = recipe_of_data(_on(FSDI, recipe_data()), OPERATORS)
        files = estimate(recipe, OPERATORS).assets
        # Two assets, read for every block (at least one) besides their opening.
        assert on_fsdi - on_bucket >= turn_seconds(recipe, files, 2) > 0

    def test_an_export_grows_too(self) -> None:
        data = crop_data([["ITEM_A", "ITEM_B"]])
        for item in data["inputs"][0]["resolved"]:
            item["asset"]["href"] = f"https://{FSDI}/{item['asset']['item_id']}.tif"
        on_fsdi = estimate(recipe_of_data(data, REGISTRY), REGISTRY).seconds
        for item in data["inputs"][0]["resolved"]:
            item["asset"]["href"] = f"https://{BUCKET}/{item['asset']['item_id']}.tif"
        assert on_fsdi > estimate(recipe_of_data(data, REGISTRY), REGISTRY).seconds

    def test_the_blocks_are_the_cores(self) -> None:
        assert plan.RUN_BLOCK_SIZE == core.BLOCK_SIZE


class TestTheLines:
    LIMITS = {
        "geo.example.org": HostLimit(connections=6, interval_s=0.25, reason="test", timeout_s=30.0),
        "bucket.example.org": HostLimit(connections=32, interval_s=None, reason="test"),
    }

    def test_every_host_with_its_places_and_spacing_none_is_zero(self) -> None:
        assert source_turns.source_turn_limits(self.LIMITS) == {
            "geo.example.org": (6, 0.25),
            "bucket.example.org": (32, 0.0),
        }

    @pytest.mark.parametrize(
        ("host", "expected"),
        [("geo.example.org", 30.0), ("data.geo.example.org", 30.0), ("example.org", None), ("other.example.net", None)],
    )
    def test_a_subdomain_takes_the_line_of_its_parent(self, host: str, expected: float | None) -> None:
        line = source_turns.host_line(host, self.LIMITS)
        assert (None if line is None else line.timeout_s) == expected

    def test_the_longest_spacing_of_the_hosts(self) -> None:
        assert source_turns.host_interval(["bucket.example.org", "data.geo.example.org"], self.LIMITS) == 0.25
        assert source_turns.host_interval([], self.LIMITS) == 0.0

    def test_the_guards_limits_are_those_of_source_guard_yaml(self) -> None:
        maximum, window, pause = source_turns.failed_connect_limits()
        assert maximum > 0 and window > 0 and pause > 0

    def test_every_host_of_the_catalogue_has_a_line(self) -> None:
        assert {FSDI, BUCKET, "data.bev.gv.at"} <= set(source_turns.source_turn_limits())

