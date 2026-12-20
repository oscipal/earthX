"""The policy `api` and `tiler` build from the registry carries the caps of hosts.yaml, and no spacing (M5-36, G3) but
where a catalogue asks for one (M5-47 S5)."""

from __future__ import annotations

import pytest

from earthx.api.dependencies import policy_from_registry
from earthx.catalog.datasets import read_registry
from earthx.catalog.registry import DatasetRegistry
from tests.catalog.entries import COP_DEM_GLO_30


def test_each_host_gets_its_cap_from_hosts_yaml() -> None:
    policy = policy_from_registry(read_registry())
    assert policy.connections_for("data.geo.admin.ch") == 6
    assert policy.connections_for("earth-search.aws.element84.com") == 6
    assert policy.connections_for("copernicus-dem-30m.s3.amazonaws.com") == 32


def test_tiles_and_search_keep_no_spacing_even_where_the_source_sets_one() -> None:
    policy = policy_from_registry(read_registry())
    assert policy.interval_for("data.geo.admin.ch") == 0.0
    # The one exception (M5-47 S5): CDSE's catalogue, which answers a burst with 429.
    assert dict(policy.host_intervals) == {"stac.dataspace.copernicus.eu": 1.0}


@pytest.mark.parametrize("instances", [1, 2, 3])
def test_the_spacing_of_a_catalogue_holds_for_all_instances_together(instances: int) -> None:
    """M5-47 S5: at most one request a second over all processes of api and tiler, so each keeps ``instances`` s."""
    policy = policy_from_registry(read_registry(), instances=instances)
    assert policy.interval_for("stac.dataspace.copernicus.eu") == 1.0 * instances
    assert policy.connections_for("stac.dataspace.copernicus.eu") == 1
    assert policy.interval_for("eodata.dataspace.copernicus.eu") == 0.0


def test_the_store_of_cdse_is_a_key_host_and_its_catalogue_is_none() -> None:
    policy = policy_from_registry(read_registry())
    assert dict(policy.key_hosts) == {"eodata.dataspace.copernicus.eu": "cdse"}


def test_a_registry_without_hosts_yaml_keeps_the_default_cap() -> None:
    policy = policy_from_registry(DatasetRegistry((COP_DEM_GLO_30,)))
    assert policy.connections_for("copernicus-dem-30m.s3.amazonaws.com") == 6
