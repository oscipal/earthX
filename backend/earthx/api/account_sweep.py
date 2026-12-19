"""`identity` in the process of `api`: its pool, its client to the IdP and the upkeep in the background (plan §3.7).

Only with ``EARTHX_ACCESS=accounts``. The pool connects as the role `earthx_identity` with a password file of its own
(A5); the daily round and the notices run in one instance at a time (``pg_try_advisory_lock``). One round by hand,
e.g. after a restore (docs/betrieb.md §12.4, A12)::

    python -m earthx.api.account_sweep
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from psycopg.conninfo import make_conninfo
from psycopg_pool import AsyncConnectionPool, ConnectionPool

from earthx.identity import sweep
from earthx.identity.accounts import Accounts, JobsStep
from earthx.identity.config import IDENTITY_DB_USER, IdentityConfig, from_environ
from earthx.identity.idp_client import IdpClient
from earthx.identity.mailer import Mailer
from earthx.jobs import owners

LOGGER = logging.getLogger("earthx.api.account_sweep")

# One key for the upkeep of the accounts among the advisory locks of the platform.
LOCK_KEY = 0x45585F4944  # "EX_ID"
NOTICE_EVERY_S = 300.0
DAILY_EVERY_S = 86_400.0
FIRST_ROUND_AFTER_S = 60.0


@asynccontextmanager
async def open_accounts(config: IdentityConfig) -> AsyncIterator[Accounts | None]:
    """The :class:`Accounts` of this process, or ``None`` while accounts are off (then nothing is opened)."""
    if not config.enabled:
        yield None
        return
    pool = AsyncConnectionPool(
        conninfo=make_conninfo(user=IDENTITY_DB_USER, passfile=config.db_passfile),
        min_size=1,
        max_size=4,
        timeout=5.0,
        kwargs={"autocommit": True},
        open=False,
    )
    await pool.open(wait=True)
    client = IdpClient(config.idp_internal_url)
    try:
        yield Accounts(config, pool, client, mailer=Mailer(config.smtp) if config.smtp else None)
    finally:
        await client.aclose()
        await pool.close()


def jobs_step(pool: ConnectionPool) -> JobsStep:
    """Step 2 of deleting an account (plan §3.6): what belongs to it in the tables of the jobs, on the pool of the
    jobs (`identity` neither knows them nor may reach them)."""

    async def forget(account_id: str) -> None:
        def run() -> int:
            with pool.connection() as conn:
                return owners.forget(conn, account_id)

        taken = await asyncio.to_thread(run)
        LOGGER.info("jobs of a deleted account taken", extra={"jobs": taken})

    return forget


async def one_round(accounts: Accounts, *, daily: bool) -> dict[str, int] | None:
    """One round, unless another instance holds the lock (``None`` then)."""
    async with accounts.pool.connection() as conn:
        if not (await (await conn.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,))).fetchone())[0]:
            return None
        try:
            counts = await sweep.logins(accounts)
            counts.update(await sweep.notices(accounts))
            counts.update(await sweep.keys(accounts))
            if daily:
                counts.update(await sweep.daily(accounts))
            return dict(counts)
        finally:
            await conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))


async def _rounds(accounts: Accounts) -> None:
    await asyncio.sleep(FIRST_ROUND_AFTER_S)
    last_daily: float | None = None
    while True:
        daily = last_daily is None or time.monotonic() - last_daily >= DAILY_EVERY_S
        try:
            if await one_round(accounts, daily=daily) is not None and daily:
                last_daily = time.monotonic()
        except Exception as error:  # the next round tries again; the process goes on
            LOGGER.warning("account sweep failed", extra={"error": type(error).__name__})
        await asyncio.sleep(NOTICE_EVERY_S)


@asynccontextmanager
async def sweeping(accounts: Accounts | None) -> AsyncIterator[None]:
    """The rounds in the background while the process runs."""
    if accounts is None:
        yield
        return
    task = asyncio.create_task(_rounds(accounts), name="account-sweep")
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def _main() -> int:
    config = from_environ()
    if not config.enabled:
        print("accounts are off (EARTHX_ACCESS): nothing to sweep", file=sys.stderr)
        return 1
    job_pool = ConnectionPool(conninfo="", min_size=1, max_size=1, kwargs={"autocommit": True}, open=False)
    await asyncio.to_thread(job_pool.open, True)
    try:
        async with open_accounts(config) as accounts:
            assert accounts is not None
            accounts.jobs_step = jobs_step(job_pool)
            counts = await one_round(accounts, daily=True)
    finally:
        await asyncio.to_thread(job_pool.close)
    if counts is None:
        print("another instance is sweeping; try again later", file=sys.stderr)
        return 1
    print(json.dumps(counts, sort_keys=True))
    return 0


if __name__ == "__main__":
    from earthx.logging import configure_logging

    configure_logging()
    sys.exit(asyncio.run(_main()))
