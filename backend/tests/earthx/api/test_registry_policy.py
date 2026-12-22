"""The policy `api` and `tiler` build from the registry carries the caps of hosts.yaml, and no spacing (M5-36, G3) but
where a catalogue asks for one (M5-47 S5)."""

from __future__ import annotations

import httpx
import pytest

from earthx.api.dependencies import policy_from_registry
from earthx.catalog.datasets import read_registry
from earthx.catalog.registry import DatasetRegistry
from earthx.gateway import Gateway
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
    """M5-47 S5: at most one request a second over all processes of api and tiler, so each keeps ``instances`` s. The
    cap of 2 is one place for each of api and tiler (M6-11 Q9); the spacing, not the cap, holds the rate."""
    policy = policy_from_registry(read_registry(), instances=instances)
    assert policy.interval_for("stac.dataspace.copernicus.eu") == 1.0 * instances
    assert policy.connections_for("stac.dataspace.copernicus.eu") == max(1, 2 // instances)
    assert policy.interval_for("eodata.dataspace.copernicus.eu") == 0.0


def test_the_store_of_cdse_is_a_key_host_and_its_catalogue_is_none() -> None:
    policy = policy_from_registry(read_registry())
    assert dict(policy.key_hosts) == {"eodata.dataspace.copernicus.eu": "cdse"}


def test_a_registry_without_hosts_yaml_keeps_the_default_cap() -> None:
    policy = policy_from_registry(DatasetRegistry((COP_DEM_GLO_30,)))
    assert policy.connections_for("copernicus-dem-30m.s3.amazonaws.com") == 6


CDSE_HOSTS = ("stac.dataspace.copernicus.eu", "eodata.dataspace.copernicus.eu")


@pytest.mark.parametrize("host", CDSE_HOSTS)
def test_the_hosts_of_cdse_have_fixed_limits_for_connecting_and_reading(host: str) -> None:
    """Otto, 21.12.2026: a first call to CDSE without a time limit hung for minutes, with 10 s it answered at once."""
    policy = policy_from_registry(read_registry())
    assert 0 < policy.connect_timeout_s <= 10
    assert 0 < policy.read_timeout_for(host) <= 15


@pytest.mark.anyio
@pytest.mark.parametrize("host", CDSE_HOSTS)
async def test_every_request_to_cdse_carries_those_limits(host: str) -> None:
    policy = policy_from_registry(read_registry())
    seen: list[dict[str, float]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"])
        return httpx.Response(200, content=b"x")

    def public(name: str, port: int) -> tuple[str, ...]:
        return ("93.184.216.34",)

    async with Gateway(policy, transport=httpx.MockTransport(handle), resolve=public) as gateway:
        await gateway.get(f"https://{host}/eodata/synthetic/object", retry=False)
    assert seen == [
        {
            "connect": policy.connect_timeout_s,
            "read": policy.read_timeout_for(host),
            "write": policy.connect_timeout_s,
            "pool": policy.connect_timeout_s,
        }
    ]
