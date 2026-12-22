"""M5-47 H3 option 2: an entry shows the coverage of another entry of the same scenes (``coverage.same_as``, S4).

CDSE's catalogue counts nothing (no aggregation, S3), so ``sentinel-1-grd-cdse`` shows the coverage of
``sentinel-1-grd``, which Earth Search aggregates. The registry checks that the other entry can stand in for it, the
coverage route asks the other entry's source, and the search filters of this entry narrow there.
"""

from __future__ import annotations

from dataclasses import replace
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from earthx.adapters import ADAPTER_SPECS
from earthx.api.coverage_route import build_router
from earthx.catalog.registry import AccessInfo, AccountKind, AccountPath, ConfigError, DatasetRegistry
from tests.catalog.entries import REGISTRY, registry_of
from tests.earthx.adapters.conftest import gateway_for, load

KEYED = REGISTRY.get("sentinel-1-grd-cdse")
ANONYMOUS = REGISTRY.get("sentinel-1-grd")
COPIED = replace(ANONYMOUS, dataset_id="earthx-test-s1-copy")


def _borrowing(**coverage: object) -> object:
    return replace(KEYED, coverage=replace(KEYED.coverage, **coverage))


def _registry(*entries: object) -> DatasetRegistry:
    return DatasetRegistry(entries, providers=REGISTRY.providers)  # type: ignore[arg-type]


class TestTheRegistry:
    def test_the_released_entry_borrows_from_the_anonymous_one(self) -> None:
        assert KEYED.coverage.same_as == ANONYMOUS.dataset_id and ANONYMOUS.coverage.same_as is None

    def test_an_entry_not_in_the_registry(self) -> None:
        with pytest.raises(ConfigError, match="is no other entry of the registry"):
            _registry(_borrowing(same_as="never-existed"))

    def test_itself(self) -> None:
        with pytest.raises(ConfigError, match="is no other entry of the registry"):
            _registry(_borrowing(same_as=KEYED.dataset_id), ANONYMOUS)

    def test_a_chain(self) -> None:
        middle = replace(COPIED, coverage=replace(COPIED.coverage, same_as=ANONYMOUS.dataset_id))
        with pytest.raises(ConfigError, match="borrows its coverage too"):
            _registry(_borrowing(same_as=middle.dataset_id), middle, ANONYMOUS)

    def test_an_entry_that_needs_an_account(self) -> None:
        other = replace(KEYED, dataset_id="earthx-test-keyed-copy", coverage=replace(KEYED.coverage, same_as=None))
        with pytest.raises(ConfigError, match="needs an account"):
            _registry(_borrowing(same_as=other.dataset_id), other)

    @pytest.mark.parametrize(
        "change",
        [
            {"typical_footprint_km": 100.0},
            {"max_geotile_level": 6},
        ],
    )
    def test_another_way_of_counting(self, change: dict[str, object]) -> None:
        other = replace(COPIED, coverage=replace(COPIED.coverage, **change))
        with pytest.raises(ConfigError, match="counts another way"):
            _registry(_borrowing(same_as=other.dataset_id), other)

    def test_a_filter_the_other_entry_does_not_know(self) -> None:
        other = replace(COPIED, search_filters=COPIED.search_filters[1:])
        with pytest.raises(ConfigError, match="has no search filter on sat:orbit_state"):
            _registry(_borrowing(same_as=other.dataset_id), other)

    def test_a_test_registry_of_the_entry_brings_the_other_one(self) -> None:
        assert ANONYMOUS.dataset_id in registry_of(KEYED)


class TestTheRoute:
    def _client(self, seen: list[httpx.Request]) -> TestClient:
        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=load("aggregate_complete"))

        app = FastAPI()
        app.include_router(build_router(registry_of(KEYED), ADAPTER_SPECS))
        app.state.earthx_gateway = gateway_for(handler)
        app.state.earthx_cache_pool = None
        return TestClient(app)

    def test_the_coverage_asks_the_source_of_the_other_entry(self) -> None:
        seen: list[httpx.Request] = []
        response = self._client(seen).get(f"/coverage/{KEYED.dataset_id}", params={"zoom": 5})
        assert response.status_code == 200, response.text
        assert [request.headers["host"] for request in seen] == ["earth-search.aws.element84.com"]
        assert parse_qs(seen[0].url.query.decode())["collections"] == ["sentinel-1-grd"]

    def test_a_filter_of_this_entry_narrows_there(self) -> None:
        seen: list[httpx.Request] = []
        query = {"sat:orbit_state": {"in": ["ascending"]}}
        response = self._client(seen).post(f"/coverage/{KEYED.dataset_id}", json={"zoom": 5, "query": query})
        assert response.status_code == 200, response.text
        assert "ascending" in seen[0].url.query.decode()

    def test_a_filter_of_neither_entry_is_refused(self) -> None:
        query = {"eo:cloud_cover": {"lte": 10}}
        response = self._client([]).post(f"/coverage/{KEYED.dataset_id}", json={"zoom": 5, "query": query})
        assert response.status_code == 400


def test_no_account_kind_but_free_account_carries_w3() -> None:
    assert KEYED.access.account is AccountKind.FREE_ACCOUNT and KEYED.access.account_paths == (AccountPath.W3,)
    assert isinstance(KEYED.access, AccessInfo)
