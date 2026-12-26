"""The supervisor of a keyed run asks `api` for the key and hands it to the child first (M5-48 plan §2.1, §2.3, §2.6).

`api`'s socket runs on a loop of its own in the test process, against the queue's database; the supervisor and its
spawned children are the real ones of ``test_worker.py``, the child the stand-in ``with_key``. A key `api` will not
open fails the attempt as ``credential_missing`` before any child starts; a socket nobody answers is tried again as
``key_unreachable``; a refusal of the source is reported to `api` with the second ticket, which checks the key.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from earthx.api.key_socket import KeySocket
from earthx.identity.keys import Keys
from earthx.identity.user_keys import grant
from earthx.jobs import queue
from earthx.jobs.config import WorkerConfig
from earthx.jobs.entry import ChildTarget
from earthx.jobs.submit import job_status, submit
from earthx.jobs.worker import Supervisor
from earthx.objectstore.results import Store, result_written
from tests.canaries import found_in
from tests.earthx.jobs.support import make_recipe, run_row, wait_until
from tests.earthx.jobs.test_key_socket import (  # noqa: F401
    ACCOUNT,
    CANARIES,
    IDENTITY,
    STRANGER,
    V1,
    store_key,
    unix_sockets_here,
)
from tests.earthx.jobs.test_worker import FAST
from tests.integration.identity_support import EXAMPLE


class Api:
    """`api`'s socket on a loop in a thread of its own, as in the `api` process."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.rechecked: list[tuple[str, str, bool]] = []

    def start(self) -> None:
        self.thread.start()

        async def open_() -> tuple[AsyncConnectionPool, KeySocket]:
            pool = AsyncConnectionPool(conninfo="", min_size=1, max_size=4, kwargs={"autocommit": True}, open=False)
            await pool.open(wait=True)
            keys = Keys(V1, pool)
            rechecked = self.rechecked

            async def refused_in_use(account_id: str, spec: Any, *, rejected: bool) -> None:
                rechecked.append((account_id, spec.provider, rejected))

            keys.refused_in_use = refused_in_use  # type: ignore[method-assign]
            server = KeySocket(self.directory, pool=pool, keys=keys, providers={"example": EXAMPLE}, name="api-1")
            await server.start()
            return pool, server

        self.pool, self.server = asyncio.run_coroutine_threadsafe(open_(), self.loop).result(10)

    def stop(self) -> None:
        async def close() -> None:
            await self.server.stop()
            await self.pool.close()

        asyncio.run_coroutine_threadsafe(close(), self.loop).result(10)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(10)
        self.loop.close()


@pytest.fixture
def sockets(tmp_path: Path) -> Path:
    directory = tmp_path / "keys"
    directory.mkdir()
    os.chmod(directory, 0o770)
    return directory


@pytest.fixture
def accounts(db: psycopg.Connection) -> None:
    db.execute(f"TRUNCATE {IDENTITY}")
    for account in (ACCOUNT, STRANGER):
        db.execute(
            "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
            " VALUES (%s, 'https://idp.invalid', %s, 'user', true)",
            (account, account),
        )


@pytest.fixture
def api(sockets: Path, accounts: None) -> Iterator[Api]:
    served = Api(sockets)
    served.start()
    try:
        yield served
    finally:
        served.stop()


@pytest.fixture
def supervisor(
    store: Store, tmp_path: Path, sockets: Path
) -> Iterator[Callable[..., Supervisor]]:
    made: list[Supervisor] = []

    def make(key_socket: Path | None = sockets, **overrides: Any) -> Supervisor:
        config = WorkerConfig(**{**FAST, "workdir": tmp_path / f"work{len(made)}", **overrides})
        made.append(
            Supervisor(
                config, store, target=ChildTarget("tests.earthx.jobs.child_targets", "with_key"),
                name=f"test-{len(made)}", key_socket=key_socket,
            )  # fmt: skip
        )
        made[-1].start()
        return made[-1]

    yield make
    for each in made:
        each.stop(30)


def keyed_job(db: psycopg.Connection, account: str = ACCOUNT, item: str = "ITEM_A") -> tuple[str, int]:
    """A job whose run reads with the key of ``account``, with the grant `api` signs (``submit`` gets it in M5-48 §2.5;
    here the row is written as it will be)."""
    job_id = submit(db, make_recipe(item))
    (run_id,) = db.execute("SELECT run_id FROM public.earthx_run ORDER BY run_id DESC LIMIT 1").fetchone()
    until = int(time.time()) + 3600
    db.execute(
        "UPDATE public.earthx_run SET key_provider = 'example', key_owner = %s, key_grant = %s,"
        " key_grant_until = to_timestamp(%s) WHERE run_id = %s",
        (account, grant(V1, account_id=account, provider="example", until=until), until, run_id),
    )
    return job_id, run_id


def ended(db: psycopg.Connection, job_id: str) -> Any:
    wait_until(lambda: job_status(db, job_id).status in ("successful", "failed"), 30)
    return job_status(db, job_id)


def test_the_child_gets_the_key_first_and_the_run_succeeds(db, api, supervisor, store: Store) -> None:
    store_key(db)
    job_id, run_id = keyed_job(db)
    supervisor()
    status = ended(db, job_id)
    assert status.status == "successful", status
    assert db.execute("SELECT event, provider FROM identity.audit").fetchall() == [("key_used", "example")]
    assert run_row(db, run_id, "key_ticket_sha", "key_ticket_until")[0] is None
    assert status.keyed == "example"
    for name in ("result.tif", "mask.tif"):
        assert result_written(store, status.result_id, name)[1] == "example", "the tiler locks it before reading"


def test_the_key_is_in_no_row_object_or_log_of_the_run(db, api, supervisor, store: Store, caplog, capfd) -> None:
    """J1: not in the order's copy, the run (its cache key and result), the result's files, the audit or a log line."""
    caplog.set_level(logging.DEBUG)
    store_key(db)
    job_id, _ = keyed_job(db)
    supervisor()
    assert ended(db, job_id).status == "successful"
    rows = " ".join(
        str(row)
        for table in ("public.earthx_run", "public.earthx_job", "public.earthx_recipe", "identity.audit")
        for row in db.execute(f"SELECT * FROM {table}").fetchall()  # noqa: S608 - fixed names
    )
    listed = store.s3._internal.list_objects_v2(Bucket=store.config.bucket).get("Contents") or []
    objects = b"".join(
        store.s3._internal.get_object(Bucket=store.config.bucket, Key=entry["Key"])["Body"].read() for entry in listed
    )
    assert listed and not found_in(rows, CANARIES)
    assert not found_in(objects.decode("latin-1"), CANARIES)
    logs = "\n".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records)
    assert not found_in(logs + "".join(capfd.readouterr()), CANARIES)


def test_a_key_api_will_not_open_fails_the_run_before_a_child_starts(db, api, supervisor) -> None:
    job_id, run_id = keyed_job(db)
    supervisor()
    status = ended(db, job_id)
    assert (status.status, status.error_kind) == ("failed", "credential_missing")
    assert run_row(db, run_id, "attempt")[0] == 1


def test_a_worker_without_the_socket_runs_no_keyed_run(db, api, supervisor) -> None:
    store_key(db)
    job_id, _ = keyed_job(db)
    supervisor(key_socket=None)
    assert ended(db, job_id).error_kind == "credential_missing"


def test_a_socket_nobody_answers_is_tried_again(db, accounts, supervisor, sockets) -> None:
    store_key(db)
    job_id, run_id = keyed_job(db)
    supervisor()
    status = ended(db, job_id)
    assert (status.error_kind, run_row(db, run_id, "attempt")[0]) == ("key_unreachable", 3)


def test_a_refused_key_is_reported_and_fails_the_run(db, api, supervisor, monkeypatch) -> None:
    monkeypatch.setenv("CHILD_KIND", "credential_rejected")
    store_key(db)
    job_id, run_id = keyed_job(db)
    supervisor()
    status = ended(db, job_id)
    assert (status.error_kind, run_row(db, run_id, "attempt")[0]) == ("credential_rejected", 1)
    assert api.rechecked == [(ACCOUNT, "example", True)]


def test_an_unknown_key_is_tried_once_more_and_reported_then(db, api, supervisor, monkeypatch) -> None:
    monkeypatch.setenv("CHILD_KIND", "credential_unknown")
    store_key(db)
    job_id, run_id = keyed_job(db)
    supervisor()
    status = ended(db, job_id)
    assert (status.error_kind, run_row(db, run_id, "attempt")[0]) == ("credential_unknown", 2)
    assert api.rechecked == [(ACCOUNT, "example", False)]


def test_one_keyed_run_per_account_and_provider_at_a_time(db, accounts) -> None:
    store_key(db)
    store_key(db, STRANGER)
    for account, item in ((ACCOUNT, "ITEM_A"), (ACCOUNT, "ITEM_B"), (STRANGER, "ITEM_C")):
        keyed_job(db, account, item)
    picked = []
    while (claim := queue.claim(db, worker="w", lease_seconds=60)) is not None:
        picked.append(claim.run_id)
    assert len(picked) == 2
    assert {row[0] for row in db.execute(
        "SELECT key_owner FROM public.earthx_run WHERE status = 'running'"
    ).fetchall()} == {ACCOUNT, STRANGER}  # fmt: skip
