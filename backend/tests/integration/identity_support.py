"""What the T-C tests of accounts share (M6-17b): the tables emptied, an :class:`Accounts` on the test database with a
fixture IdP, an app with the routes under `/account`, and a sign-in as the browser does it."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from psycopg_pool import AsyncConnectionPool

from earthx.api.account_route import router
from earthx.identity.accounts import Accounts
from earthx.identity.idp_client import IdpClient
from earthx.identity.mailer import Mailer
from tests.earthx.identity.oidc_idp import INTERNAL_URL, PUBLIC_URL, SUBJECT, FixtureIdp, config

TABLES = "identity.session, identity.login, identity.audit, identity.deletion, identity.notice, identity.account"


@asynccontextmanager
async def open_accounts(idp: FixtureIdp, mailer: Mailer | None = None, **changes) -> AsyncIterator[Accounts]:
    """Committed, like `api`: the pool works in autocommit. The tables are emptied first; every run has databases of
    its own (tests/worker_database.py), so nothing outlives it."""
    pool = AsyncConnectionPool(conninfo="", min_size=1, max_size=4, kwargs={"autocommit": True}, open=False)
    await pool.open(wait=True)
    async with pool.connection() as conn:
        await conn.execute(f"TRUNCATE {TABLES}")
    client = IdpClient(INTERNAL_URL, transport=idp.transport)
    try:
        yield Accounts(config(**changes), pool, client, mailer=mailer)
    finally:
        await client.aclose()
        await pool.close()


def app_with(accounts: Accounts | None) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.state.earthx_accounts = accounts
    return app


def browser(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=PUBLIC_URL)


async def sign_in(client: httpx.AsyncClient, idp: FixtureIdp, subject: str = SUBJECT, **params) -> httpx.Response:
    """`/account/login`, the page of the IdP, `/account/callback`: the answer of the callback."""
    started = await client.get("/account/login", params=params)
    assert started.status_code == 302, started.text
    return await client.get("/account/callback", params=idp.authorize(started.headers["location"], subject))
