"""T-C: a user's key checked at its provider (M5-46 plan §4.2, §5, §6; adr/0034 §6.3 with Otto's addendum of 19.12.2026).

The check runs as in `api`: :class:`~earthx.api.key_checker.KeyChecker` signs one ``GET`` of a byte of the check object
through a gateway, answered by the S3 fixture, which verifies every signature with botocore. ``PUT`` stores only a key
the provider accepts; ``GET`` asks again after six hours, at most once in ten minutes, and deletes a key the provider
rejects; a key that cannot be checked stays.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import traceback
from collections.abc import AsyncIterator, Iterator, Mapping

import httpx
import pytest

from earthx.identity import store
from earthx.identity.keys import CheckOutcome
from earthx.identity.user_keys import Secret, parse_instance_keys, seal
from earthx.logging import JsonFormatter, configure_logging
from earthx.readers import key_check
from tests.canaries import database_text, found_in
from tests.earthx.identity.oidc_idp import SUBJECT, FixtureIdp
from tests.integration.identity_support import (
    EXAMPLE,
    EXAMPLE_CHECK,
    app_with,
    browser,
    checking,
    example_s3,
    open_accounts,
    sign_in,
)
from tests.s3_fixture import S3Fixture

pytestmark = pytest.mark.anyio

JSON = {"Content-Type": "application/json"}
V1 = parse_instance_keys("1 " + "d4" * 32)
KEY_ID = "AKIAEARTHXCHECK00001"
SECRET = "earthx/check+secret00000000000000000000"
KEY = {"access_key_id": KEY_ID, "secret_access_key": SECRET}
REJECTED = "Key rejected by Example Space Agency"
UNAVAILABLE = "The key can't be checked at Example Space Agency right now. Try again later."
OTHER = EXAMPLE.__class__(**{
    **{name: getattr(EXAMPLE, name) for name in EXAMPLE.__slots__},
    "provider_id": "other",
    "title": "Other Space Agency",
    "check_object": "other-bucket/check.bin",
    "check_host": "data.other.invalid",
    "key_hosts": frozenset({"data.other.invalid"}),
})


@pytest.fixture
def idp() -> FixtureIdp:
    idp = FixtureIdp()
    idp.add_user(SUBJECT)
    return idp


@pytest.fixture
def s3() -> S3Fixture:
    return example_s3(secrets={KEY_ID: SECRET})


@contextlib.asynccontextmanager
async def signed_in(idp: FixtureIdp, s3: S3Fixture, providers=(EXAMPLE,)) -> AsyncIterator[tuple]:
    async with (
        open_accounts(idp, user_keys=V1) as accounts,
        checking(accounts, s3, providers),
        browser(app_with(accounts, providers)) as client,
    ):
        await sign_in(client, idp)
        yield accounts, client


async def sql(accounts, statement: str, *values) -> list[tuple]:
    async with accounts.pool.connection() as conn:
        cursor = await conn.execute(statement, values)
        return await cursor.fetchall() if cursor.description else []


async def put(client, body: Mapping = KEY, provider: str = "example") -> httpx.Response:
    return await client.put(f"/keys/{provider}", json=dict(body), headers=JSON)


async def status(client, provider: str = "example") -> dict:
    answer = await client.get("/keys")
    assert answer.status_code == 200, answer.text
    return {entry["provider"]: entry for entry in answer.json()["keys"]}[provider]


async def age(accounts, checked: str = "7 hours", tried: str | None = None) -> None:
    """Moves the last yes and the last try of every key back, as the steps of the stack probe do (plan §7.1)."""
    await sql(
        accounts,
        "UPDATE identity.user_key SET checked_at = now() - %s::interval, check_tried_at = now() - %s::interval",
        checked, tried or checked,
    )


def checks(s3: S3Fixture, host: str = EXAMPLE_CHECK[0]) -> int:
    return len(s3.requests_to(host))


async def events(accounts) -> list[tuple]:
    return await sql(accounts, "SELECT event, provider FROM identity.audit WHERE provider IS NOT NULL ORDER BY audit_id")


# --- PUT ---------------------------------------------------------------------------------------------------------------


async def test_put_stores_an_accepted_key_with_one_signed_byte(idp, s3, require_postgres_env) -> None:
    async with signed_in(idp, s3) as (accounts, client):
        answer = await put(client)
        assert answer.status_code == 200 and answer.json()["status"] == "valid"
        [seen] = s3.requests_to(EXAMPLE_CHECK[0])
        assert (seen.method, seen.path, seen.headers["range"], seen.key_id, seen.status) == (
            "GET", EXAMPLE_CHECK[1], "bytes=0-0", KEY_ID, 206
        )
        [(state, checked, tried)] = await sql(
            accounts, "SELECT status, checked_at, check_tried_at FROM identity.user_key"
        )
        assert state == "valid" and checked == tried is not None


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"access_key_id": "AKIAEARTHXUNKNOWN001"}, "InvalidAccessKeyId"),
        ({"secret_access_key": "earthx/check+typo0000000000000000000000"}, "SignatureDoesNotMatch"),
    ],
)
async def test_a_rejected_key_is_not_stored_and_a_stored_one_stays(idp, s3, change, code,
                                                                   require_postgres_env) -> None:
    """N1, N7: the input replaces a stored key only once the provider accepts it."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        before = await sql(accounts, "SELECT sealed, stored_at FROM identity.user_key")
        answer = await put(client, KEY | change)
        assert answer.status_code == 422 and answer.json()["detail"] == REJECTED
        assert s3.seen[-1].status == 403 and code.encode() not in answer.content
        assert await sql(accounts, "SELECT sealed, stored_at FROM identity.user_key") == before
        assert await events(accounts) == [("key_stored", "example"), ("key_rejected", "example")]


@pytest.mark.parametrize(
    "answer",
    [
        (403, "AccessDenied"),
        (404, "NoSuchKey"),
        (400, "AuthorizationHeaderMalformed"),
        (429, "SlowDown"),
        (503, "ServiceUnavailable"),
        (500, "InternalError"),
        (301, None),
    ],
)
async def test_a_key_that_cannot_be_checked_is_not_stored(idp, s3, answer, require_postgres_env) -> None:
    """Plan §4.2: everything but the two codes of a rejected key is *unavailable*: 503, nothing stored or deleted."""
    status_code, code = answer
    body = b"" if code is None else (
        f"<Error><Code>{code}</Code><Message>{SECRET}</Message></Error>".encode()
    )
    headers = {"location": "https://data.example.invalid/elsewhere"} if status_code == 301 else {}
    s3.answers[EXAMPLE_CHECK[1]] = (status_code, headers, body)
    async with signed_in(idp, s3) as (accounts, client):
        response = await put(client)
        assert response.status_code == 503 and response.json()["detail"] == UNAVAILABLE
        assert await sql(accounts, "SELECT 1 FROM identity.user_key") == []
        assert await events(accounts) == []


class Stalling(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(206)


class Unreachable(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)


@pytest.mark.parametrize("transport", [Stalling(), Unreachable()], ids=["slow", "unreachable"])
async def test_the_source_unreachable_or_slow_is_unavailable(idp, s3, transport, monkeypatch,
                                                             require_postgres_env) -> None:
    monkeypatch.setattr(key_check, "CHECK_TIMEOUT_S", 0.05)
    async with signed_in(idp, s3) as (accounts, client):
        gateway = accounts.user_keys.check._gateway
        monkeypatch.setattr(gateway, "_transport", transport)
        assert (await put(client)).status_code == 503
        assert await sql(accounts, "SELECT 1 FROM identity.user_key") == []


async def test_without_a_way_to_check_nothing_is_stored(idp, s3, require_postgres_env) -> None:
    """``unchecked`` arises no more (plan §5): a key that cannot be checked is not stored, and the try counts."""
    async with signed_in(idp, s3) as (accounts, client):
        accounts.user_keys.check = None
        answer = await put(client)
        assert answer.status_code == 503 and answer.json()["detail"] == UNAVAILABLE
        assert checks(s3) == 0 and await sql(accounts, "SELECT 1 FROM identity.user_key") == []
        assert len(await sql(accounts, "SELECT 1 FROM identity.key_attempt")) == 1


async def test_a_provider_the_checker_does_not_know_is_unavailable(idp, s3, require_postgres_env) -> None:
    async with signed_in(idp, s3, providers=(EXAMPLE, OTHER)) as (accounts, client):
        accounts.user_keys.check._providers = {"example": EXAMPLE}
        assert (await put(client, provider="other")).status_code == 503
        assert checks(s3, "data.other.invalid") == 0


# --- GET: check again, lock, delete ------------------------------------------------------------------------------------


async def test_a_fresh_key_is_not_asked_again(idp, s3, require_postgres_env) -> None:
    """N3."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        for _ in range(3):
            assert (await status(client))["status"] == "valid"
        assert checks(s3) == 1


async def test_after_six_hours_get_asks_again_and_a_yes_renews_the_check(idp, s3, require_postgres_env) -> None:
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        await age(accounts, "6 hours 1 minute", "6 hours 1 minute")
        [(before,)] = await sql(accounts, "SELECT checked_at FROM identity.user_key")
        found = await status(client)
        assert checks(s3) == 2 and found["status"] == "valid" and found["rejected"] is False
        [(after, tried)] = await sql(accounts, "SELECT checked_at, check_tried_at FROM identity.user_key")
        assert after > before and tried > before
        assert (await status(client))["status"] == "valid" and checks(s3) == 2


async def test_a_key_the_provider_rejects_on_get_is_deleted_and_said_once(idp, s3, require_postgres_env) -> None:
    """N5, G11: the row goes with the audit event; the answer that deleted it says ``rejected`` once."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        del s3.secrets[KEY_ID]
        await age(accounts)
        found = await status(client)
        assert {key: found[key] for key in ("status", "rejected", "checked_at", "stored")} == {
            "status": "none", "rejected": True, "checked_at": None, "stored": None
        }
        assert await sql(accounts, "SELECT 1 FROM identity.user_key") == []
        assert await events(accounts) == [("key_stored", "example"), ("key_rejected", "example")]
        again = await status(client)
        assert again["status"] == "none" and again["rejected"] is False and checks(s3) == 2


async def test_a_changed_secret_is_rejected_on_get_too(idp, s3, require_postgres_env) -> None:
    """A key deleted at the provider answers SignatureDoesNotMatch (Otto's M1): it counts as rejected."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
        await age(accounts)
        assert (await status(client))["rejected"] is True
        assert s3.seen[-1].status == 403


async def test_a_key_that_cannot_be_checked_stays_and_waits_ten_minutes(idp, s3, require_postgres_env) -> None:
    """N6, N7: unavailable deletes nothing; the try counts, so the next check comes ten minutes later at the earliest."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        await age(accounts)
        [(checked_before,)] = await sql(accounts, "SELECT checked_at FROM identity.user_key")
        s3.hosts[EXAMPLE_CHECK[0]] = (503, {}, b"")
        assert (await status(client))["status"] == "valid" and checks(s3) == 2
        [(checked, tried)] = await sql(accounts, "SELECT checked_at, check_tried_at FROM identity.user_key")
        assert checked == checked_before and tried > checked
        del s3.hosts[EXAMPLE_CHECK[0]]
        assert (await status(client))["status"] == "valid" and checks(s3) == 2
        await age(accounts, "7 hours", "9 minutes")
        await status(client)
        assert checks(s3) == 2
        await age(accounts, "7 hours", "10 minutes 1 second")
        await status(client)
        assert checks(s3) == 3
        [(renewed,)] = await sql(accounts, "SELECT checked_at FROM identity.user_key")
        assert renewed > checked_before


async def test_two_answers_at_once_ask_once(idp, s3, require_postgres_env) -> None:
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        await age(accounts)
        found = await asyncio.gather(*(status(client) for _ in range(4)))
        assert {entry["status"] for entry in found} == {"valid"} and checks(s3) == 2


async def test_a_row_of_m5_45_is_checked_at_the_next_answer(idp, s3, require_postgres_env) -> None:
    async with signed_in(idp, s3) as (accounts, client):
        [(account_id,)] = await sql(accounts, "SELECT account_id FROM identity.account")
        sealed = seal(V1, account_id=account_id, provider="example", kind="s3", plaintext=json.dumps(KEY).encode())
        await sql(
            accounts,
            "INSERT INTO identity.user_key (account_id, provider, kind, sealed, nonce, salt, key_version, status)"
            " VALUES (%s, 'example', 's3', %s, %s, %s, 1, 'unchecked')",
            account_id, sealed.sealed, sealed.nonce, sealed.salt,
        )
        assert (await status(client))["status"] == "valid" and checks(s3) == 1


async def test_an_expired_key_is_not_asked(idp, s3, require_postgres_env) -> None:
    async with signed_in(idp, s3) as (accounts, client):
        await put(client, KEY | {"expires_on": "2099-12-31"})
        await age(accounts)
        await sql(accounts, "UPDATE identity.user_key SET expires_at = now() - interval '1 minute'")
        assert (await status(client))["status"] == "expired" and checks(s3) == 1


async def test_two_providers_one_rejected_one_unavailable(idp, s3, require_postgres_env) -> None:
    s3.put("data.other.invalid", "/other-bucket/check.bin", b"\x00", KEY_ID)
    async with signed_in(idp, s3, providers=(EXAMPLE, OTHER)) as (accounts, client):
        await put(client)
        await put(client, provider="other")
        await age(accounts)
        s3.objects[EXAMPLE_CHECK] = (s3.objects[EXAMPLE_CHECK][0], frozenset({KEY_ID}))
        s3.hosts["data.other.invalid"] = (503, {}, b"")
        s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
        answer = await client.get("/keys")
        found = {entry["provider"]: entry for entry in answer.json()["keys"]}
        assert (found["example"]["status"], found["example"]["rejected"]) == ("none", True)
        assert (found["other"]["status"], found["other"]["rejected"]) == ("valid", False)
        assert await sql(accounts, "SELECT provider FROM identity.user_key") == [("other",)]


class Meanwhile:
    """The real check, and before its answer the row changes: removed or replaced by another browser."""

    def __init__(self, accounts, check, change: str, outcome: CheckOutcome | None = None) -> None:
        self.accounts, self.check, self.change, self.outcome = accounts, check, change, outcome

    async def __call__(self, provider: str, kind: str, values: Mapping[str, Secret]) -> CheckOutcome:
        outcome = await self.check(provider, kind, values)
        await sql(self.accounts, self.change)
        return self.outcome or outcome


@pytest.mark.parametrize(
    ("change", "outcome", "expected", "rows"),
    [
        ("DELETE FROM identity.user_key", CheckOutcome.INVALID, "none", 0),
        ("DELETE FROM identity.user_key", CheckOutcome.VALID, "none", 0),
        ("UPDATE identity.user_key SET stored_at = now(), checked_at = now()", CheckOutcome.INVALID, "valid", 1),
    ],
)
async def test_a_row_that_changes_under_its_check_is_left_to_the_change(idp, s3, change, outcome, expected, rows,
                                                                        require_postgres_env) -> None:
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        await age(accounts)
        accounts.user_keys.check = Meanwhile(accounts, accounts.user_keys.check, change, outcome)
        found = await status(client)
        assert (found["status"], found["rejected"]) == (expected, False)
        assert len(await sql(accounts, "SELECT 1 FROM identity.user_key")) == rows
        assert ("key_rejected", "example") not in await events(accounts)


# --- Canaries (plan §6) ------------------------------------------------------------------------------------------------


class Lines(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.setFormatter(JsonFormatter())
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


@pytest.fixture
def lines() -> Iterator[list[str]]:
    configure_logging()
    handler = Lines()
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        yield handler.lines
    finally:
        root.removeHandler(handler)
        root.setLevel(level)


@pytest.mark.parametrize("net", [True, False], ids=["with-log-net", "without-log-net"])
async def test_the_key_shows_nowhere_on_the_way_of_its_checks(idp, s3, lines, monkeypatch, net,
                                                              require_postgres_env) -> None:
    """Storing, checking again, rejecting on ``GET`` and on ``PUT``, a failing database in the middle of a check: no
    canary in a log line, an answer, an error or the database, also without the net in the log (plan §6)."""
    if not net:
        monkeypatch.setattr(key_check, "in_use", lambda credential: contextlib.nullcontext())
    s3.message = f"{KEY_ID} {SECRET}"
    answers: list[str] = []
    errors: list[str] = []
    async with signed_in(idp, s3) as (accounts, client):

        async def call(method: str, path: str, **kwargs) -> httpx.Response:
            response = await client.request(method, path, **kwargs)
            answers.append("\n".join([str(response.url), response.text, *map(str, response.headers.multi_items())]))
            return response

        assert (await call("PUT", "/keys/example", json=KEY, headers=JSON)).status_code == 200
        await age(accounts)
        assert (await call("GET", "/keys")).status_code == 200
        s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
        assert (await call("PUT", "/keys/example", json=KEY, headers=JSON)).status_code == 422
        await age(accounts)

        async def failing(*args, **kwargs):
            raise RuntimeError("the database is gone")

        drop = store.drop_rejected_key
        monkeypatch.setattr(store, "drop_rejected_key", failing)
        with pytest.raises(RuntimeError) as failed:
            await client.get("/keys")
        errors.append("".join(traceback.format_exception(failed.value)))
        monkeypatch.setattr(store, "drop_rejected_key", drop)
        await age(accounts)
        assert (await call("GET", "/keys")).json()["keys"][0]["rejected"] is True
        async with accounts.pool.connection() as conn:
            stored = await database_text(conn)
    assert sum(seen.key_id == KEY_ID for seen in s3.seen) == 5
    assert any('"key checked"' in line for line in lines)
    for found in ("\n".join(lines), "\n".join(answers), "\n".join(errors), stored):
        assert found_in(found, [KEY_ID, SECRET]) == []
