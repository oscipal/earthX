"""T-C: a user's key checked at its provider (M5-46 plan §4.2, §5, §6; adr/0034 §6.3 with Otto's addendum of 19.12.2026).

The check runs as in `api`: :class:`~earthx.api.key_checker.KeyChecker` signs one ``GET`` of a byte of the check object
through a gateway, answered by the S3 fixture, which verifies every signature with botocore. ``PUT`` stores a key the
provider accepts or does not know yet; ``GET`` asks again after six hours, at once for an unconfirmed key or one refused
lately, at most once in ten minutes; a key that cannot be checked stays. What deletes a key and what does not follows
M5-47 plan §3.11 (H22-H27): every check has up to five attempts, each over a connection of its own.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import traceback
from collections.abc import AsyncIterator, Iterator, Mapping
from datetime import timedelta

import httpx
import pytest

from earthx.identity import store
from earthx.identity.keys import CheckOutcome, KeySpec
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


async def codes(accounts) -> list[tuple]:
    return await sql(accounts, "SELECT event, code FROM identity.audit WHERE provider IS NOT NULL ORDER BY audit_id")


async def row(accounts) -> tuple:
    [found] = await sql(accounts, "SELECT status, checked_at IS NOT NULL, rejections FROM identity.user_key")
    return found


async def tried_back(accounts, by: str = "10 minutes 1 second") -> None:
    """The last try moves back past the lock of ten minutes (G5); the last yes stays."""
    await sql(accounts, "UPDATE identity.user_key SET check_tried_at = now() - %s::interval", by)


UNKNOWN_ANSWER = (403, {}, b"<Error><Code>InvalidAccessKeyId</Code></Error>")


class NotKnownAtFirst(httpx.AsyncBaseTransport):
    """The provider behind its load balancer (plan §9.2): the first ``misses`` requests do not know the key, then the S3
    fixture answers."""

    def __init__(self, s3: S3Fixture, misses: int) -> None:
        self.inner, self.misses, self.seen = s3.transport(), misses, 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.seen += 1
        if self.seen <= self.misses:
            status, headers, body = UNKNOWN_ANSWER
            return httpx.Response(status, headers=headers, content=body)
        return await self.inner.handle_async_request(request)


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


async def test_a_rejected_key_is_not_stored_and_a_stored_one_stays(idp, s3, require_postgres_env) -> None:
    """N1, N7: the input replaces a stored key only once the provider does not reject it; a rejection ends the check at
    its first attempt (H22) and the audit names its code."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        before = await sql(accounts, "SELECT sealed, stored_at FROM identity.user_key")
        answer = await put(client, KEY | {"secret_access_key": "earthx/check+typo0000000000000000000000"})
        assert answer.status_code == 422 and answer.json()["detail"] == REJECTED
        assert s3.seen[-1].status == 403 and b"SignatureDoesNotMatch" not in answer.content
        assert checks(s3) == 2
        assert await sql(accounts, "SELECT sealed, stored_at FROM identity.user_key") == before
        assert await codes(accounts) == [("key_stored", None), ("key_rejected", "SignatureDoesNotMatch")]


async def test_a_key_the_provider_does_not_know_yet_is_stored_unconfirmed(idp, s3, require_postgres_env) -> None:
    """H22 = 1: five attempts that all say ``InvalidAccessKeyId`` store the key without a yes; it replaces a stored one."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        answer = await put(client, {"access_key_id": "AKIAEARTHXUNKNOWN001", "secret_access_key": SECRET})
        assert answer.status_code == 200 and answer.json()["status"] == "unconfirmed"
        assert answer.json()["checked_at"] is None and b"InvalidAccessKeyId" not in answer.content
        assert checks(s3) == 6
        [(state, checked, tried)] = await sql(
            accounts, "SELECT status, checked_at, check_tried_at FROM identity.user_key"
        )
        assert (state, checked) == ("unchecked", None) and tried is not None
        assert await codes(accounts) == [("key_stored", None), ("key_stored", None)]
        assert (await status(client))["status"] == "unconfirmed" and checks(s3) == 6, "locked for ten minutes"


@pytest.mark.parametrize("misses", [1, 4])
async def test_a_yes_after_not_known_confirms_the_key_at_once(idp, s3, misses, monkeypatch,
                                                              require_postgres_env) -> None:
    """H22 = 1, „gemischt“: one ``206`` among the attempts is enough, without a note."""
    async with signed_in(idp, s3) as (accounts, client):
        transport = NotKnownAtFirst(s3, misses)
        monkeypatch.setattr(accounts.user_keys.check._gateway, "_transport", transport)
        answer = await put(client)
        assert answer.status_code == 200 and answer.json()["status"] == "valid"
        assert transport.seen == misses + 1
        assert await row(accounts) == ("valid", True, 0)


async def test_an_unconfirmed_key_is_confirmed_by_its_first_yes(idp, s3, monkeypatch, require_postgres_env) -> None:
    async with signed_in(idp, s3) as (accounts, client):
        monkeypatch.setattr(accounts.user_keys.check._gateway, "_transport", NotKnownAtFirst(s3, 5))
        assert (await put(client)).json()["status"] == "unconfirmed"
        await tried_back(accounts)
        found = await status(client)
        assert (found["status"], found["rejected"]) == ("valid", False)
        assert await row(accounts) == ("valid", True, 0)


async def test_an_unconfirmed_key_goes_after_a_day_without_a_yes(idp, s3, require_postgres_env) -> None:
    """H23 = 1: found at the next check after 24 h, never by a job of its own; the audit names the code."""
    unknown = {"access_key_id": "AKIAEARTHXUNKNOWN001", "secret_access_key": SECRET}
    async with signed_in(idp, s3) as (accounts, client):
        assert (await put(client, unknown)).json()["status"] == "unconfirmed"
        await sql(accounts, "UPDATE identity.user_key SET stored_at = now() - interval '23 hours 59 minutes'")
        await tried_back(accounts)
        assert (await status(client))["status"] == "unconfirmed"
        await sql(accounts, "UPDATE identity.user_key SET stored_at = now() - interval '24 hours 1 minute'")
        await tried_back(accounts)
        found = await status(client)
        assert (found["status"], found["rejected"]) == ("none", True)
        assert await sql(accounts, "SELECT 1 FROM identity.user_key") == []
        assert await codes(accounts) == [("key_stored", None), ("key_rejected", "InvalidAccessKeyId")]


async def test_an_unconfirmed_key_the_provider_rejects_goes_at_once(idp, s3, monkeypatch,
                                                                    require_postgres_env) -> None:
    """H27 = 1: ``SignatureDoesNotMatch`` at a stored, unconfirmed key deletes it as ``PUT`` would refuse it."""
    async with signed_in(idp, s3) as (accounts, client):
        monkeypatch.setattr(accounts.user_keys.check._gateway, "_transport", NotKnownAtFirst(s3, 5))
        assert (await put(client)).json()["status"] == "unconfirmed"
        monkeypatch.setattr(accounts.user_keys.check._gateway, "_transport", s3.transport())
        s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
        await tried_back(accounts)
        assert (await status(client))["rejected"] is True
        assert await codes(accounts) == [("key_stored", None), ("key_rejected", "SignatureDoesNotMatch")]


async def test_the_answer_that_deletes_a_key_keeps_the_day_it_was_to_expire(idp, s3, monkeypatch,
                                                                           require_postgres_env) -> None:
    """H11 = 1: the page says "expired" rather than "rejected" when that day is past, so the answer keeps it; nothing else."""
    async with signed_in(idp, s3) as (accounts, client):
        monkeypatch.setattr(accounts.user_keys.check._gateway, "_transport", NotKnownAtFirst(s3, 5))
        assert (await put(client, KEY | {"expires_on": "2099-12-31"})).json()["status"] == "unconfirmed"
        monkeypatch.setattr(accounts.user_keys.check._gateway, "_transport", s3.transport())
        s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
        await tried_back(accounts)
        found = await status(client)
        assert (found["status"], found["rejected"], found["expires_on"]) == ("none", True, "2099-12-31")
        again = await status(client)
        assert (again["rejected"], again["expires_on"]) == (False, None)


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


async def test_a_confirmed_key_goes_after_three_rejections_over_half_an_hour(idp, s3, require_postgres_env) -> None:
    """N5, G11, H23 = 1: each check rejected by all five attempts counts; the row goes at the third such check once the
    first is 30 minutes old, with the audit event and its code; the answer that deleted it says ``rejected`` once."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
        await age(accounts)
        for count in (1, 2, 3, 4):
            found = await status(client)
            assert (found["status"], found["rejected"]) == ("unavailable", False)
            assert await row(accounts) == ("valid", True, count)
            await tried_back(accounts)
        assert checks(s3) == 1 + 4 * 5
        await sql(accounts, "UPDATE identity.user_key SET rejected_since = now() - interval '30 minutes 1 second'")
        found = await status(client)
        assert {key: found[key] for key in ("status", "rejected", "checked_at", "stored")} == {
            "status": "none", "rejected": True, "checked_at": None, "stored": None
        }
        assert await sql(accounts, "SELECT 1 FROM identity.user_key") == []
        assert await codes(accounts) == [("key_stored", None), ("key_rejected", "SignatureDoesNotMatch")]
        again = await status(client)
        assert again["status"] == "none" and again["rejected"] is False


async def test_three_rejections_in_less_than_half_an_hour_delete_nothing(idp, s3, require_postgres_env) -> None:
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
        await age(accounts)
        for _ in range(3):
            await status(client)
            await tried_back(accounts)
        await sql(accounts, "UPDATE identity.user_key SET rejected_since = now() - interval '29 minutes'")
        assert (await status(client))["status"] == "unavailable"
        assert await row(accounts) == ("valid", True, 4)


async def test_a_yes_between_rejections_starts_the_count_again(idp, s3, require_postgres_env) -> None:
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
        await age(accounts)
        await status(client)
        await tried_back(accounts)
        await status(client)
        assert await row(accounts) == ("valid", True, 2)
        s3.secrets[KEY_ID] = SECRET
        await tried_back(accounts)
        assert (await status(client))["status"] == "valid"
        assert await sql(accounts, "SELECT rejections, rejected_since, unknown_since FROM identity.user_key") == [
            (0, None, None)
        ]


async def test_one_rejection_among_the_attempts_of_a_confirmed_key_counts_nothing(idp, s3, monkeypatch,
                                                                                  require_postgres_env) -> None:
    """H23: a stored key counts as rejected only when every attempt says so."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        await age(accounts)
        monkeypatch.setattr(accounts.user_keys.check._gateway, "_transport", NotKnownAtFirst(s3, 4))
        s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
        assert (await status(client))["status"] == "unavailable"
        assert await sql(accounts, "SELECT rejections, unknown_since IS NOT NULL FROM identity.user_key") == [(0, True)]


async def test_a_confirmed_key_the_provider_does_not_know_is_never_deleted(idp, s3, require_postgres_env) -> None:
    """H23 = 1: ``InvalidAccessKeyId`` alone never deletes a confirmed key; it is unavailable for now."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        del s3.secrets[KEY_ID]
        await age(accounts)
        await sql(accounts, "UPDATE identity.user_key SET stored_at = now() - interval '3 days'")
        for _ in range(4):
            found = await status(client)
            assert (found["status"], found["rejected"]) == ("unavailable", False)
            await tried_back(accounts, "1 hour")
        assert await sql(accounts, "SELECT rejections, unknown_since IS NOT NULL FROM identity.user_key") == [(0, True)]
        assert await codes(accounts) == [("key_stored", None)]
        s3.secrets[KEY_ID] = SECRET
        assert (await status(client))["status"] == "valid"


async def test_a_key_in_use_is_confirmed_once_the_provider_reads_with_it(idp, s3, monkeypatch,
                                                                         require_postgres_env) -> None:
    """H22: the first ``206`` in use (a tile) confirms an unconfirmed key."""
    async with signed_in(idp, s3) as (accounts, client):
        monkeypatch.setattr(accounts.user_keys.check._gateway, "_transport", NotKnownAtFirst(s3, 5))
        assert (await put(client)).json()["status"] == "unconfirmed"
        [(account_id, stored_at)] = await sql(accounts, "SELECT account_id, stored_at FROM identity.user_key")
        assert await accounts.user_keys.confirm(account_id, "example", stored_at) is True
        assert (await status(client))["status"] == "valid"
        assert await accounts.user_keys.confirm(account_id, "example", stored_at - timedelta(seconds=1)) is False


async def test_a_key_that_cannot_be_checked_stays_and_waits_ten_minutes(idp, s3, require_postgres_env) -> None:
    """N6, N7: unavailable deletes nothing; the try counts, so the next check comes ten minutes later at the earliest."""
    async with signed_in(idp, s3) as (accounts, client):
        await put(client)
        await age(accounts)
        [(checked_before,)] = await sql(accounts, "SELECT checked_at FROM identity.user_key")
        s3.hosts[EXAMPLE_CHECK[0]] = (503, {}, b"")
        assert (await status(client))["status"] == "valid" and checks(s3) == 6
        [(checked, tried)] = await sql(accounts, "SELECT checked_at, check_tried_at FROM identity.user_key")
        assert checked == checked_before and tried > checked
        del s3.hosts[EXAMPLE_CHECK[0]]
        assert (await status(client))["status"] == "valid" and checks(s3) == 6
        await age(accounts, "7 hours", "9 minutes")
        await status(client)
        assert checks(s3) == 6
        await age(accounts, "7 hours", "10 minutes 1 second")
        await status(client)
        assert checks(s3) == 7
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
        assert (found["example"]["status"], found["example"]["rejected"]) == ("unavailable", False)
        assert (found["other"]["status"], found["other"]["rejected"]) == ("valid", False)
        assert await sql(accounts, "SELECT provider, rejections FROM identity.user_key ORDER BY provider") == [
            ("example", 1), ("other", 0)
        ]


class Meanwhile:
    """The real check, and before its answer the row changes: removed or replaced by another browser."""

    def __init__(self, accounts, check, change: str, outcome: CheckOutcome | None = None) -> None:
        self.accounts, self.check, self.change, self.outcome = accounts, check, change, outcome

    async def __call__(
        self, provider: str, kind: str, values: Mapping[str, Secret], *, strict: bool = False
    ) -> CheckOutcome:
        outcome = await self.check(provider, kind, values, strict=strict)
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
        # The third rejected check of a confirmed key over half an hour deletes it (H23); the database fails there.
        await sql(accounts, "UPDATE identity.user_key SET rejections = 2, rejected_since = now() - interval '1 hour'")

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
    assert sum(seen.key_id == KEY_ID for seen in s3.seen) == 1 + 1 + 1 + 5 + 5
    assert any('"key checked"' in line for line in lines)
    for found in ("\n".join(lines), "\n".join(answers), "\n".join(errors), stored):
        assert found_in(found, [KEY_ID, SECRET]) == []


# --- What `/keyed/` asks of the keys (M5-47 plan §3.4, H22, H23) ---------------------------------------------------


def _spec():
    from earthx.identity.keys import KeySpec

    return KeySpec(EXAMPLE.provider_id, EXAMPLE.title, EXAMPLE.credential.value, EXAMPLE.fields)


async def test_a_tile_opens_a_usable_key_and_asks_the_provider_nothing(idp, s3, require_postgres_env) -> None:
    async with signed_in(idp, s3) as (accounts, client):
        assert (await put(client)).json()["status"] == "valid"
        asked = checks(s3)
        [(account,)] = await sql(accounts, "SELECT account_id::text FROM identity.user_key")
        opened = await accounts.user_keys.opened(account, _spec())
        assert opened is not None and opened.shown == "valid"
        assert {name: value.reveal() for name, value in opened.values.items()} == KEY
        assert checks(s3) == asked
        assert KEY_ID not in repr(opened) and SECRET not in repr(opened)


async def test_an_unconfirmed_key_is_checked_at_its_first_use_after_a_day(idp, s3, require_postgres_env) -> None:
    """H23 = 1: at the next use as at the next check; still unknown, it goes, and no tile reads with it."""
    unknown = {"access_key_id": "AKIAEARTHXUNKNOWN001", "secret_access_key": SECRET}
    async with signed_in(idp, s3) as (accounts, client):
        assert (await put(client, unknown)).json()["status"] == "unconfirmed"
        [(account,)] = await sql(accounts, "SELECT account_id::text FROM identity.user_key")
        opened = await accounts.user_keys.opened(account, _spec())
        assert opened is not None and opened.shown == "unconfirmed"
        await sql(accounts, "UPDATE identity.user_key SET stored_at = now() - interval '24 hours 1 minute'")
        await tried_back(accounts)
        assert await accounts.user_keys.opened(account, _spec()) is None
        assert await sql(accounts, "SELECT 1 FROM identity.user_key") == []
        assert await codes(accounts) == [("key_stored", None), ("key_rejected", "InvalidAccessKeyId")]


@pytest.mark.parametrize("way", ["put", "delete", "rejected"])
async def test_each_way_a_key_changes_tells_the_tiles(idp, s3, way, require_postgres_env) -> None:
    """What `/keyed/` keeps of a key goes when it is stored again, removed or deleted after a refusal (plan §3.4)."""
    told: list[tuple[str, str | None]] = []
    async with signed_in(idp, s3) as (accounts, client):
        assert (await put(client)).json()["status"] == "valid"
        [(account,)] = await sql(accounts, "SELECT account_id::text FROM identity.user_key")
        accounts.user_keys.on_change = lambda account_id, provider: told.append((account_id, provider))
        if way == "put":
            assert (await put(client)).status_code == 200
        elif way == "delete":
            assert (await client.delete("/keys/example", headers=JSON)).status_code == 204
        else:
            s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
            await sql(accounts, "UPDATE identity.user_key SET status = 'unchecked', checked_at = NULL")
            await tried_back(accounts)
            await accounts.user_keys.recheck(account, _spec())
            assert await sql(accounts, "SELECT 1 FROM identity.user_key") == []
        assert told == [(account, "example")]


async def test_a_confirmed_key_refused_at_a_tile_stays(idp, s3, require_postgres_env) -> None:
    """H24 = 1 with H23 = 1: one check of a refused read leaves a confirmed key; ``/keys`` says it is unavailable."""
    async with signed_in(idp, s3) as (accounts, client):
        assert (await put(client)).json()["status"] == "valid"
        [(account,)] = await sql(accounts, "SELECT account_id::text FROM identity.user_key")
        s3.secrets[KEY_ID] = "earthx/check+renewed000000000000000000"
        await tried_back(accounts)
        found = await accounts.user_keys.recheck(account, _spec())
        assert found.status == "unavailable"
        assert await sql(accounts, "SELECT 1 FROM identity.user_key") == [(1,)]


# --- At the order of a job (M5-48 plan §2.5) ------------------------------------------------------------------------
async def test_the_order_of_a_job_checks_the_key_as_a_refused_tile_does(idp, s3, require_postgres_env) -> None:
    """G5 holds: a check of the last ten minutes stands; after it, the key is asked again, and a provider that cannot
    be asked says so, while the key stays."""
    spec = KeySpec("example", EXAMPLE.title, "s3", EXAMPLE.fields)
    async with signed_in(idp, s3) as (accounts, client):
        [(account_id,)] = await sql(accounts, "SELECT account_id FROM identity.account")
        status, unreachable = await accounts.user_keys.for_a_job(account_id, spec)
        assert (status.status, unreachable) == ("none", False) and checks(s3) == 0
        await put(client)
        status, unreachable = await accounts.user_keys.for_a_job(account_id, spec)
        assert (status.status, unreachable, checks(s3)) == ("valid", False, 1)
        await age(accounts, "11 minutes")
        s3.hosts[EXAMPLE_CHECK[0]] = (503, {}, b"")
        status, unreachable = await accounts.user_keys.for_a_job(account_id, spec)
        assert (status.status, unreachable) == ("valid", True)
        assert await sql(accounts, "SELECT count(*) FROM identity.user_key") == [(1,)]
        before = checks(s3)
        status, unreachable = await accounts.user_keys.for_a_job(account_id, spec)
        assert (status.status, unreachable, checks(s3)) == ("valid", False, before)
