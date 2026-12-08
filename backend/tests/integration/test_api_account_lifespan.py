"""What `api` opens for `/account` (M6-17b plan §3.8): nothing while accounts are off, no start on a bad setting."""

from __future__ import annotations

import httpx
import pytest

from earthx.api import main
from earthx.catalog.registry import DatasetRegistry
from earthx.identity.config import ConfigError

pytestmark = pytest.mark.anyio


async def test_with_accounts_off_the_routes_are_404_and_nothing_is_opened(
    monkeypatch: pytest.MonkeyPatch, require_postgres_env
) -> None:
    monkeypatch.delenv("EARTHX_ACCESS", raising=False)
    app = main.build_app(DatasetRegistry(()))
    async with app.router.lifespan_context(app):
        assert app.state.earthx_accounts is None
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            for path in ("/account", "/account/login", "/account/callback", "/account/export"):
                assert (await client.get(path)).status_code == 404
            assert (await client.post("/account/logout", headers={"Content-Type": "application/json"})).status_code == 404


@pytest.mark.parametrize("environ", [{"EARTHX_ACCESS": "public"}, {"EARTHX_ACCESS": "accounts"}])
async def test_a_bad_or_incomplete_setting_stops_the_start(
    environ: dict[str, str], monkeypatch: pytest.MonkeyPatch, require_postgres_env
) -> None:
    for name, value in environ.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("EARTHX_PUBLIC_URL", raising=False)
    app = main.build_app(DatasetRegistry(()))
    with pytest.raises(ConfigError):
        async with app.router.lifespan_context(app):
            pytest.fail("started")
