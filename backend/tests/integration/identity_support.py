"""What the T-C tests of accounts share (M6-17b): the tables emptied, an :class:`Accounts` on the test database with a
fixture IdP, an app with the routes under `/account`, and a sign-in as the browser does it."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
from fastapi import FastAPI
from psycopg_pool import AsyncConnectionPool

from earthx.api.account_route import router
from earthx.api.key_checker import KeyChecker
from earthx.api.keys_route import router as keys_router
from earthx.catalog.providers import CredentialKind, KeyProvider
from earthx.gateway import Gateway, Policy
from earthx.identity.accounts import Accounts
from earthx.identity.idp_client import IdpClient
from earthx.identity.mailer import Mailer
from tests.earthx.identity.oidc_idp import INTERNAL_URL, PUBLIC_URL, SUBJECT, FixtureIdp, config
from tests.s3_fixture import S3Fixture

TABLES = (
    "identity.session, identity.login, identity.audit, identity.deletion, identity.notice, identity.user_key,"
    " identity.key_attempt, identity.account"
)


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


#: A provider of ``providers.yaml`` as M5-44 reads it, for the routes under `/keys` (M5-45).
EXAMPLE = KeyProvider(
    provider_id="example",
    title="Example Space Agency",
    credential=CredentialKind.S3,
    fields=("access_key_id", "secret_access_key", "expires_on"),
    check="s3_range",
    s3_region="default",
    check_object="probe-bucket/check.bin",
    check_host="data.example.invalid",
    key_hosts=frozenset({"data.example.invalid"}),
    connections_per_key=2,
    job_connections_per_key=1,
    create_key_url="https://example.invalid/keys",
    terms_url="https://example.invalid/terms",
    results_shareable=False,
    path_checked_at=None,
)


#: The check object of :data:`EXAMPLE` at its key host, as the S3 fixture keeps it.
EXAMPLE_CHECK = ("data.example.invalid", "/probe-bucket/check.bin")


def example_s3(*key_ids: str, secrets: dict[str, str] | None = None) -> S3Fixture:
    """An S3 fixture whose check object of :data:`EXAMPLE` the keys ``secrets`` may read (M5-46)."""
    s3 = S3Fixture(secrets=dict(secrets or {}))
    s3.put(*EXAMPLE_CHECK, b"\x00" * 1024, *(key_ids or tuple(s3.secrets)))
    return s3


async def _no_sleep(_: float) -> None:
    return None


@asynccontextmanager
async def checking(
    accounts: Accounts, s3: S3Fixture, providers: tuple[KeyProvider, ...] = (EXAMPLE,)
) -> AsyncIterator[Gateway]:
    """The keys of ``accounts`` checked as `api` does (M5-46): :class:`KeyChecker` through a gateway whose key hosts are
    those of ``providers``, answered by ``s3``."""
    hosts = {host: provider.provider_id for provider in providers for host in provider.key_hosts}
    policy = Policy(allowed_hosts=frozenset(hosts), key_hosts=hosts, user_agent="EarthX-test/0.1")
    gateway = Gateway(policy, transport=s3.transport(), resolve=lambda host, port: ("93.184.216.34",), sleep=_no_sleep)
    accounts.user_keys.check = KeyChecker({provider.provider_id: provider for provider in providers}, gateway)
    try:
        yield gateway
    finally:
        await gateway.aclose()


def app_with(accounts: Accounts | None, providers: tuple[KeyProvider, ...] = (EXAMPLE,)) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.include_router(keys_router)
    app.state.earthx_accounts = accounts
    app.state.earthx_registry = SimpleNamespace(providers={provider.provider_id: provider for provider in providers})
    return app


def browser(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=PUBLIC_URL)


async def sign_in(client: httpx.AsyncClient, idp: FixtureIdp, subject: str = SUBJECT, **params) -> httpx.Response:
    """`/account/login`, the page of the IdP, `/account/callback`: the answer of the callback."""
    started = await client.get("/account/login", params=params)
    assert started.status_code == 302, started.text
    return await client.get("/account/callback", params=idp.authorize(started.headers["location"], subject))
