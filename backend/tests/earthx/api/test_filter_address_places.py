"""The cloud filters of the search hold the place of a scene's address too where the policy groups its host (Takt je
Adresse §12, M6-26 F6), and only the host's place where it does not. Nothing is read: the measuring is replaced."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from earthx.access.aoi_clouds import AoiClouds
from earthx.access.resolve import resolve_asset
from earthx.api import aoi_cloud_filter, pass_filter
from earthx.api.aoi_cloud_filter import AoiMeasurer
from earthx.api.pass_filter import PassMeasurer
from earthx.gateway import Policy
from tests.catalog.entries import SENTINEL_2_L2A

HOST = SENTINEL_2_L2A.source.asset_hosts[0]
SHARED = "93.184.216.34"
SQUARE = {"type": "Polygon", "coordinates": [[[8.0, 47.0], [8.1, 47.0], [8.1, 47.1], [8.0, 47.1], [8.0, 47.0]]]}
COUNTS = AoiClouds(cloud_pixels=1, data_pixels=2, aoi_pixels=3, resolution=80.0)


class Places:
    """A counter of reads that keeps which places were asked for."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str | None]] = []

    @contextmanager
    def slot(self, host: str, address: str | None = None) -> Iterator[None]:
        self.asked.append((host, address))
        yield


def _policy(grouped: bool) -> Policy:
    return Policy(allowed_hosts=frozenset({HOST}), group_by_address=grouped)


def _ref(number: int) -> Any:
    item = {"id": f"S2_{number:04d}", "properties": {},
            "assets": {"scl": {"href": f"https://{HOST}/sentinel-s2-l2a-cogs/{number}/SCL.tif"}}}
    return resolve_asset(item, SENTINEL_2_L2A, "scl")


def _measurer(kind: type[AoiMeasurer], grouped: bool, places: Places, **more: Any) -> Any:
    return kind(SENTINEL_2_L2A, SQUARE, policy=_policy(grouped), resolver=lambda host, port: (SHARED,),
                gdal_options={}, slots=places, cache=None, **more)


@pytest.mark.parametrize(("grouped", "address"), [(True, SHARED), (False, None)])
def test_one_scene_holds_its_host_and_where_grouped_its_address(
    monkeypatch: pytest.MonkeyPatch, grouped: bool, address: str | None
) -> None:
    monkeypatch.setattr(aoi_cloud_filter, "measure_aoi_clouds", lambda *args: COUNTS)
    places = Places()
    outcome = _measurer(AoiMeasurer, grouped, places)._read(_ref(1), 5.0)
    assert outcome.counts == COUNTS
    assert places.asked == [(HOST, address)]


@pytest.mark.parametrize(("grouped", "address"), [(True, SHARED), (False, None)])
def test_each_scene_of_a_pass_holds_its_host_and_where_grouped_its_address(
    monkeypatch: pytest.MonkeyPatch, grouped: bool, address: str | None
) -> None:
    def measure(paths: Any, aoi: Any, classes: Any, *, enter: Any) -> AoiClouds:
        for path in paths:
            with enter(path):
                pass
        return COUNTS

    monkeypatch.setattr(pass_filter, "measure_aoi_pass", measure)
    places = Places()
    measurer = _measurer(PassMeasurer, grouped, places, aoi_outlines=None)
    outcome = measurer._read_pass([_ref(1), _ref(2)], 5.0)
    assert outcome.counts == COUNTS
    assert places.asked == [(HOST, address), (HOST, address)]
