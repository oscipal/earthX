"""The socket that opens the key of a run (M5-48 plan §2.1, §4; Auflagen Otto zu J1, 23.12.2026).

`api`'s side (:class:`~earthx.api.key_socket.KeySocket`) runs on the loop of the test against the queue's own database;
the worker's side (:mod:`earthx.jobs.key_socket`) asks it from a thread, as the supervisor does. The run is picked up by
:func:`~earthx.jobs.queue.claim`, so its tickets are those of a real attempt. A wrong, used, foreign or late ticket, a run
that is not running, a grant nobody signed and a removed key all get the same refusal; the values of the key are in
none of the rows, the audit or the log.
"""

from __future__ import annotations

import _socket
import asyncio
import json
import logging
import os
import socket
import stat
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from earthx.api.key_socket import MAX_CONNECTIONS, KeySocket, _spec
from earthx.identity.keys import CheckOutcome, Keys
from earthx.identity.user_keys import grant, parse_instance_keys, seal
from earthx.jobs import key_socket, queue
from tests.canaries import database_text, found_in
from tests.earthx.jobs.support import add_run
from tests.integration.identity_support import EXAMPLE

pytestmark = pytest.mark.anyio

V1 = parse_instance_keys("1 " + "a7" * 32)
OTHER_INSTANCE = parse_instance_keys("1 " + "5c" * 32)
ACCOUNT = "AAAAAAAAAAAAAAAAAAAAAA"
STRANGER = "BBBBBBBBBBBBBBBBBBBBBB"
KEY_ID = "AKIAEARTHXSOCKET0001"
SECRET = "earthx/socket+secret0000000000000000000"
VALUES = {"access_key_id": KEY_ID, "secret_access_key": SECRET}
CANARIES = (KEY_ID, SECRET)
EXAMPLE_SPEC = _spec(EXAMPLE)
IDENTITY = "identity.audit, identity.user_key, identity.key_attempt, identity.session, identity.account"


@pytest.fixture(autouse=True)
def unix_sockets_here(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The guard of tests/conftest.py stays for every other address: only a Unix socket under this test's directory
    may be reached, as the one of `api` is."""
    guarded = socket.socket.connect

    def connect(self: socket.socket, address: object) -> None:
        if self.family == socket.AF_UNIX and isinstance(address, str) and Path(address).is_relative_to(tmp_path):
            _socket.socket.connect(self, address)
            return
        guarded(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)


@pytest.fixture
def sockets(tmp_path: Path) -> Path:
    directory = tmp_path / "keys"
    directory.mkdir()
    os.chmod(directory, 0o770)
    return directory


@asynccontextmanager
async def serving(db: psycopg.Connection, directory: Path, instance=V1) -> AsyncIterator[KeySocket]:
    db.execute(f"TRUNCATE {IDENTITY}")
    for account in (ACCOUNT, STRANGER):
        db.execute(
            "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
            " VALUES (%s, 'https://idp.invalid', %s, 'user', true)",
            (account, account),
        )
    pool = AsyncConnectionPool(conninfo="", min_size=1, max_size=4, kwargs={"autocommit": True}, open=False)
    await pool.open(wait=True)
    server = KeySocket(directory, pool=pool, keys=Keys(instance, pool), providers={"example": EXAMPLE}, name="api-1")
    await server.start()
    try:
        yield server
    finally:
        await server.stop()
        await pool.close()


def store_key(db: psycopg.Connection, account: str = ACCOUNT, status: str = "valid") -> None:
    sealed = seal(V1, account_id=account, provider="example", kind="s3", plaintext=json.dumps(VALUES).encode())
    db.execute(
        "INSERT INTO identity.user_key (account_id, provider, kind, sealed, nonce, salt, key_version, status,"
        " checked_at, check_tried_at) VALUES (%s, 'example', 's3', %s, %s, %s, 1, %s, now(), now())",
        (account, sealed.sealed, sealed.nonce, sealed.salt, status),
    )


def keyed_run(db: psycopg.Connection, account: str = ACCOUNT, *, signed_by=V1, for_account: str | None = None) -> int:
    """A waiting run with the grant `api` signs when it accepts the order (``for_account``: signed for another)."""
    run_id, _ = add_run(db)
    until = int(time.time()) + 3600
    signed = grant(signed_by, account_id=for_account or account, provider="example", until=until)
    db.execute(
        "UPDATE public.earthx_run SET key_provider = 'example', key_owner = %s, key_grant = %s,"
        " key_grant_until = to_timestamp(%s) WHERE run_id = %s",
        (account, signed, until, run_id),
    )
    return run_id


def picked(db: psycopg.Connection) -> queue.Claim:
    claim = queue.claim(db, worker="w1", lease_seconds=60)
    assert claim is not None and claim.key_provider == "example" and claim.key_ticket and claim.report_ticket
    return claim


async def ask(directory: Path, run_id: int, attempt: int, ticket: str) -> dict[str, str] | None:
    return await asyncio.to_thread(key_socket.open_key, directory, run_id, attempt, ticket)


async def test_the_ticket_of_the_attempt_opens_the_key_once(db, sockets) -> None:
    async with serving(db, sockets):
        store_key(db)
        keyed_run(db)
        claim = picked(db)
        assert await ask(sockets, claim.run_id, claim.attempt, claim.key_ticket) == VALUES
        assert await ask(sockets, claim.run_id, claim.attempt, claim.key_ticket) is None
        audit = db.execute("SELECT event, provider, code FROM identity.audit ORDER BY audit_id").fetchall()
        assert audit == [("key_used", "example", None)]


@pytest.mark.parametrize("change", ["wrong", "other_run", "other_attempt", "late", "not_running", "lease_over"])
async def test_a_ticket_that_is_not_the_runs_opens_nothing(db, sockets, change: str) -> None:
    async with serving(db, sockets):
        store_key(db)
        keyed_run(db)
        claim = picked(db)
        run_id, attempt, ticket = claim.run_id, claim.attempt, claim.key_ticket
        if change == "wrong":
            ticket = ("x" if ticket[0] != "x" else "y") + ticket[1:]
        elif change == "other_run":
            other = keyed_run(db, STRANGER)
            run_id = other
        elif change == "other_attempt":
            attempt += 1
        elif change == "late":
            db.execute("UPDATE public.earthx_run SET key_ticket_until = now() - interval '1 second'")
        elif change == "not_running":
            db.execute("UPDATE public.earthx_run SET status = 'accepted', lease_until = NULL, worker = NULL")
        elif change == "lease_over":
            db.execute("UPDATE public.earthx_run SET lease_until = now() - interval '1 second'")
        assert await ask(sockets, run_id, attempt, ticket) is None
        assert db.execute("SELECT count(*) FROM identity.audit").fetchone() == (0,)


async def test_a_ticket_of_another_account_opens_nothing(db, sockets) -> None:
    """The run is moved to the stranger after the pick-up: the hash binds the ticket to the account it was made for."""
    async with serving(db, sockets):
        store_key(db)
        store_key(db, STRANGER)
        keyed_run(db)
        claim = picked(db)
        until = int(time.time()) + 3600
        db.execute(
            "UPDATE public.earthx_run SET key_owner = %s, key_grant = %s, key_grant_until = to_timestamp(%s)",
            (STRANGER, grant(V1, account_id=STRANGER, provider="example", until=until), until),
        )
        assert await ask(sockets, claim.run_id, claim.attempt, claim.key_ticket) is None


@pytest.mark.parametrize("forged", ["other_instance", "other_account", "no_grant"])
async def test_a_run_nobody_signed_opens_nothing(db, sockets, forged: str) -> None:
    """A row written past `api` (the worker shares its database role): without the grant of the instance key it opens
    no key, whatever its tickets say."""
    async with serving(db, sockets):
        store_key(db)
        if forged == "other_instance":
            keyed_run(db, signed_by=OTHER_INSTANCE)
        elif forged == "other_account":
            keyed_run(db, for_account=STRANGER)
        else:
            keyed_run(db)
            db.execute("UPDATE public.earthx_run SET key_grant = NULL, key_grant_until = NULL")
            claim = queue.claim(db, worker="w1", lease_seconds=60)
            assert claim is not None and claim.key_ticket is None
            return
        claim = picked(db)
        assert await ask(sockets, claim.run_id, claim.attempt, claim.key_ticket) is None
        assert db.execute("SELECT count(*) FROM identity.audit").fetchone() == (0,)


@pytest.mark.parametrize("status", [None, "expired", "invalid"])
async def test_no_usable_key_opens_nothing(db, sockets, status: str | None) -> None:
    async with serving(db, sockets):
        if status is not None:
            store_key(db, status=status)
        keyed_run(db)
        claim = picked(db)
        assert await ask(sockets, claim.run_id, claim.attempt, claim.key_ticket) is None


async def test_without_the_instance_key_every_ticket_is_refused(db, sockets) -> None:
    db.execute(f"TRUNCATE {IDENTITY}")
    pool = AsyncConnectionPool(conninfo="", min_size=1, max_size=2, kwargs={"autocommit": True}, open=False)
    await pool.open(wait=True)
    server = KeySocket(sockets, pool=pool, keys=None, providers={"example": EXAMPLE}, name="api-1")
    await server.start()
    try:
        db.execute(
            "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
            " VALUES (%s, 'https://idp.invalid', 'a', 'user', true)",
            (ACCOUNT,),
        )
        keyed_run(db)
        claim = picked(db)
        assert await ask(sockets, claim.run_id, claim.attempt, claim.key_ticket) is None
    finally:
        await server.stop()
        await pool.close()


async def test_the_key_is_in_no_row_and_no_log(db, sockets, caplog, capfd) -> None:
    caplog.set_level(logging.DEBUG)
    async with serving(db, sockets) as server:
        store_key(db)
        keyed_run(db)
        claim = picked(db)
        assert await ask(sockets, claim.run_id, claim.attempt, claim.key_ticket) == VALUES
        async with server.pool.connection() as conn:
            text = await database_text(conn)
        recipe = db.execute("SELECT body::text FROM public.earthx_recipe").fetchall()
    assert not found_in(text, CANARIES) and not found_in(str(recipe), CANARIES)
    assert not found_in(str(claim), (claim.key_ticket, claim.report_ticket) + CANARIES)
    assert not found_in(text, (claim.key_ticket, claim.report_ticket))
    logs = "\n".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records)
    assert not found_in(logs + "".join(capfd.readouterr()), CANARIES + (claim.key_ticket,))


async def test_a_refusal_is_reported_once_with_the_second_ticket(db, sockets, monkeypatch) -> None:
    rechecked: list[tuple[str, str, bool]] = []

    async def refused_in_use(self, account_id, spec, *, rejected):  # type: ignore[no-untyped-def]
        rechecked.append((account_id, spec.provider, rejected))

    monkeypatch.setattr(Keys, "refused_in_use", refused_in_use)
    async with serving(db, sockets):
        store_key(db)
        keyed_run(db)
        claim = picked(db)
        report = claim.report_ticket
        reported = await asyncio.to_thread(
            key_socket.report_refusal, sockets, claim.run_id, claim.attempt, report, "SignatureDoesNotMatch"
        )
        again = await asyncio.to_thread(
            key_socket.report_refusal, sockets, claim.run_id, claim.attempt, report, "SignatureDoesNotMatch"
        )
        # The ticket that opens is not the one that reports.
        crossed = await asyncio.to_thread(
            key_socket.report_refusal, sockets, claim.run_id, claim.attempt, claim.key_ticket, "InvalidAccessKeyId"
        )
    assert (reported, again, crossed) == (True, False, False)
    assert rechecked == [(ACCOUNT, "example", True)]
    with pytest.raises(ValueError):
        key_socket.report_refusal(sockets, claim.run_id, claim.attempt, report, "AccessDenied")


class Checks:
    """The check of a key at the provider, as `api` hands it to :class:`Keys`: the outcome it is told, and how often."""

    def __init__(self, outcome: CheckOutcome) -> None:
        self.outcome, self.asked = outcome, 0

    async def __call__(self, provider: str, kind: str, values: dict, *, strict: bool) -> CheckOutcome:
        self.asked += 1
        return self.outcome


def key_row(db: psycopg.Connection) -> tuple:
    row = db.execute(
        "SELECT status, rejections, rejected_since IS NOT NULL, unknown_since IS NOT NULL FROM identity.user_key"
    ).fetchone()
    assert row is not None
    return row


async def report(db: psycopg.Connection, directory: Path, code: str) -> bool:
    keyed_run(db)
    claim = picked(db)
    return await asyncio.to_thread(key_socket.report_refusal, directory, claim.run_id, claim.attempt, claim.report_ticket, code)


@pytest.mark.parametrize(("code", "row"), [("SignatureDoesNotMatch", ("valid", 1, True, False)),
                                           ("InvalidAccessKeyId", ("valid", 0, False, True))])
async def test_a_refusal_right_after_a_check_marks_the_key_refused_lately(db, sockets, code: str, row: tuple) -> None:
    """Gesamtprobe #620, J-K5: the key was checked minutes before, so no check was free (G5) and the refusal of the job
    was lost; the key stayed green. Within a minute of a check it is kept without asking the provider: unavailable, and
    due for a check."""
    checks = Checks(CheckOutcome.INVALID)
    async with serving(db, sockets) as server:
        server.keys = Keys(V1, server.keys.pool, check=checks)
        store_key(db)  # checked and tried just now
        assert await report(db, sockets, code)
        assert checks.asked == 0 and key_row(db) == row
        status, _ = await server.keys.for_a_job(ACCOUNT, EXAMPLE_SPEC)
        assert status.status == "unavailable" and checks.asked == 0
        # Once a check is free, GET /keys asks again (due); a yes ends the refusal.
        db.execute("UPDATE identity.user_key SET check_tried_at = now() - interval '11 minutes'")
        checks.outcome = CheckOutcome.VALID
        status, _ = await server.keys.for_a_job(ACCOUNT, EXAMPLE_SPEC)
        assert status.status == "valid" and checks.asked == 1 and key_row(db) == ("valid", 0, False, False)


async def test_a_refusal_a_minute_after_a_check_asks_the_provider_and_counts_that_check(db, sockets) -> None:
    checks = Checks(CheckOutcome.INVALID)
    async with serving(db, sockets) as server:
        server.keys = Keys(V1, server.keys.pool, check=checks)
        store_key(db)
        # Within the ten minutes of G5, as at a job a few minutes after "Unlock", but past the minute of a report.
        db.execute("UPDATE identity.user_key SET check_tried_at = now() - interval '2 minutes'")
        assert await report(db, sockets, "SignatureDoesNotMatch")
        assert checks.asked == 1 and key_row(db) == ("valid", 1, True, False)
        status, _ = await server.keys.for_a_job(ACCOUNT, EXAMPLE_SPEC)
    assert status.status == "unavailable" and checks.asked == 1


async def test_a_refusal_in_use_counts_no_check_and_never_deletes_the_key(db, sockets) -> None:
    """Refusals of jobs, however many and however long, count as one rejection: deleting a confirmed key takes checks
    (H23)."""
    checks = Checks(CheckOutcome.INVALID)
    async with serving(db, sockets) as server:
        server.keys = Keys(V1, server.keys.pool, check=checks)
        store_key(db)
        for _ in range(5):
            assert await report(db, sockets, "SignatureDoesNotMatch")
            db.execute("TRUNCATE public.earthx_run CASCADE")  # one run with the key per account at a time
        db.execute("UPDATE identity.user_key SET rejected_since = now() - interval '2 hours'")
        assert await report(db, sockets, "SignatureDoesNotMatch")
    assert checks.asked == 0 and key_row(db) == ("valid", 1, True, False)


async def test_a_refusal_marks_no_key_that_is_not_confirmed(db, sockets) -> None:
    async with serving(db, sockets):
        store_key(db)
        db.execute("UPDATE identity.user_key SET status = 'unchecked', checked_at = NULL")
        assert await report(db, sockets, "SignatureDoesNotMatch")
    assert key_row(db) == ("unchecked", 0, False, False)


@pytest.mark.parametrize(
    "line",
    [
        b"not json\n",
        b"[1, 2]\n",
        b'{"ticket": "short", "run": 1, "attempt": 1}\n',
        b'{"ticket": "aaaaaaaaaaaaaaaaaaaaaa", "run": true, "attempt": 1}\n',
        b'{"ticket": "aaaaaaaaaaaaaaaaaaaaaa", "run": 1, "attempt": 1, "more": 1}\n',
        b'{"report": "aaaaaaaaaaaaaaaaaaaaaa", "run": 1, "attempt": 1, "code": "AccessDenied"}\n',
        b'{"ticket": "' + b"a" * 2000 + b'", "run": 1, "attempt": 1}\n',
    ],
)
async def test_a_line_that_is_no_question_gets_no_answer(db, sockets, line: bytes) -> None:
    async with serving(db, sockets) as server:
        assert await server.answer(line) is None
        reader, writer = await asyncio.open_unix_connection(str(server.path))
        writer.write(line)
        await writer.drain()
        assert await asyncio.wait_for(reader.read(), 6) == b""
        writer.close()


async def test_more_than_its_share_at_once_is_closed(db, sockets) -> None:
    async with serving(db, sockets) as server:
        held = [await asyncio.open_unix_connection(str(server.path)) for _ in range(MAX_CONNECTIONS)]
        await asyncio.sleep(0.05)
        reader, writer = await asyncio.open_unix_connection(str(server.path))
        assert await asyncio.wait_for(reader.read(), 2) == b""
        for _, held_writer in held + [(reader, writer)]:
            held_writer.close()


async def test_the_socket_and_its_directory_are_for_their_users_alone(db, sockets) -> None:
    async with serving(db, sockets) as server:
        assert stat.S_IMODE(os.stat(server.path).st_mode) == 0o660 and server.healthy()
        assert key_socket.socket_dir_ready(sockets)
        os.chmod(sockets, 0o775)
        assert not server.healthy() and not key_socket.socket_dir_ready(sockets)
        os.chmod(sockets, 0o770)
        os.chmod(server.path, 0o666)
        assert not server.healthy()
    assert not server.path.exists()


def test_no_socket_answers(tmp_path: Path) -> None:
    with pytest.raises(key_socket.KeyUnreachable):
        key_socket.open_key(tmp_path, 1, 1, "a" * 22)
    stale = tmp_path / "gone.sock"
    with socket.socket(socket.AF_UNIX) as bound:
        bound.bind(str(stale))
    with pytest.raises(key_socket.KeyUnreachable):
        key_socket.open_key(tmp_path, 1, 1, "a" * 22)


@pytest.mark.parametrize(("value", "found"), [("", None), ("  ", None), ("/run/earthx-keys", Path("/run/earthx-keys"))])
def test_the_directory_comes_from_the_environment(value: str, found: Path | None) -> None:
    assert key_socket.socket_dir({key_socket.SOCKET_DIR_ENV: value}) == found


def test_a_relative_directory_is_refused() -> None:
    with pytest.raises(ValueError):
        key_socket.socket_dir({key_socket.SOCKET_DIR_ENV: "keys"})
