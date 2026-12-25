"""T-C: the users' keys under `/keys` (M5-45 plan §2, §4, §5; adr/0034 §5.2, T6, T10; adr/0043 §7.2, §7.3). Since M5-46
every key is checked before it is stored, here against the S3 fixture (the check itself: `test_user_key_check.py`)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from psycopg_pool import ConnectionPool

from earthx.api.account_sweep import one_round
from earthx.identity import keys as keys_module
from earthx.identity.keys import CheckOutcome
from earthx.identity.user_keys import Secret, parse_instance_keys
from earthx.jobs.submit import KeyedOrder, job_status, submit
from tests.earthx.identity.oidc_idp import SUBJECT, FixtureIdp
from tests.earthx.jobs.support import make_recipe
from tests.integration.identity_support import app_with, browser, checking, example_s3, open_accounts, sign_in

pytestmark = pytest.mark.anyio

JSON = {"Content-Type": "application/json"}
V1 = parse_instance_keys("1 " + "a1" * 32)
V1_V2 = parse_instance_keys("1 " + "a1" * 32 + "\n2 " + "b2" * 32)
V2 = parse_instance_keys("2 " + "b2" * 32)
V2_V3 = parse_instance_keys("2 " + "b2" * 32 + "\n3 " + "c3" * 32)
KEY = {"access_key_id": "AKIAEARTHXTEST000001", "secret_access_key": "earthx/test+secret0000000000000000000000"}


@pytest.fixture
def idp() -> FixtureIdp:
    idp = FixtureIdp()
    idp.add_user(SUBJECT)
    return idp


@asynccontextmanager
async def open_keys(idp: FixtureIdp, **changes) -> AsyncIterator:
    """Accounts with keys, checked against an S3 fixture that accepts :data:`KEY` (M5-46)."""
    s3 = example_s3(secrets={KEY["access_key_id"]: KEY["secret_access_key"]})
    async with open_accounts(idp, **changes) as accounts, checking(accounts, s3):
        yield accounts


async def rows(accounts, sql: str, *values):
    async with accounts.pool.connection() as conn:
        return await (await conn.execute(sql, values)).fetchall()


def no_keys_cookie(response) -> bool:
    """Since 2026-12-19 the key belongs to the account: no answer sets or clears a cookie of the keys."""
    return all("earthx-keys" not in header for header in response.headers.get_list("set-cookie"))


async def put(client, body: Mapping = KEY, provider: str = "example", **headers):
    return await client.put(f"/keys/{provider}", json=dict(body), headers=JSON | headers)


async def statuses(client) -> dict[str, dict]:
    answer = await client.get("/keys")
    assert answer.status_code == 200, answer.text
    return {entry["provider"]: entry for entry in answer.json()["keys"]}


# --- Off ---------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("method", "path"), [("GET", "/keys"), ("PUT", "/keys/example"), ("DELETE", "/keys/example")])
async def test_without_accounts_every_key_route_is_a_404(method: str, path: str) -> None:
    async with browser(app_with(None)) as client:
        answer = await client.request(method, path, headers=JSON, json=KEY if method == "PUT" else None)
    assert answer.status_code == 404 and answer.headers["cache-control"] == "no-store"


async def test_without_the_instance_key_keys_are_off_and_the_account_says_so(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await client.get("/keys")).status_code == 404
        assert (await put(client)).status_code == 404
        assert (await client.get("/account")).json()["keys"] is False


# --- Sign in first, CSRF, size, provider -------------------------------------------------------------------------------


async def test_without_a_session_the_answer_asks_for_one(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        for answer in (await client.get("/keys"), await put(client), await client.delete("/keys/example", headers=JSON)):
            assert answer.status_code == 401 and answer.headers["www-authenticate"] == "Session"
            assert answer.headers["cache-control"] == "no-store"
        assert await rows(accounts, "SELECT 1 FROM identity.key_attempt") == []


async def test_a_change_needs_json(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await client.put("/keys/example", content=b"{}", headers={"Content-Type": "text/plain"})).status_code == 415
        assert (await client.delete("/keys/example")).status_code == 415
        assert await rows(accounts, "SELECT 1 FROM identity.key_attempt") == []


@pytest.mark.parametrize("streamed", [False, True])
async def test_a_body_over_2_kib_is_refused_unread(idp, streamed: bool, require_postgres_env) -> None:
    body = b'{"access_key_id": "' + b"A" * 3000 + b'"}'
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        content = chunks(body[:1000], body[1000:]) if streamed else body
        answer = await client.put("/keys/example", content=content, headers=JSON)
        assert answer.status_code == 413 and "AAAA" not in answer.text
        assert await rows(accounts, "SELECT 1 FROM identity.user_key") == []


async def chunks(*parts: bytes):
    """A body without ``Content-Length``, as a browser streams one."""
    for part in parts:
        yield part


async def test_an_unknown_provider_is_a_404(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await put(client, provider="other")).status_code == 404
        assert (await client.delete("/keys/other", headers=JSON)).status_code == 404


# --- Store, status, remove ---------------------------------------------------------------------------------------------


async def test_a_stored_key_answers_with_its_status_and_no_cookie(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await statuses(client))["example"] == {
            "provider": "example", "title": "Example Space Agency", "status": "none",
            "expires_on": None, "checked_at": None, "stored": None, "rejected": False,
        }
        answer = await put(client, KEY | {"expires_on": "2099-12-31"})
        assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
        body = answer.json()
        assert {key: body[key] for key in ("status", "expires_on", "rejected")} == {
            "status": "valid", "expires_on": "2099-12-31", "rejected": False
        }
        assert body["checked_at"] is not None
        assert "here" not in body and no_keys_cookie(answer)
        assert "AKIA" not in answer.text and "secret" not in answer.text
        assert (await statuses(client))["example"]["status"] == "valid"
        stored = await rows(accounts, "SELECT provider, kind, status, key_version, expires_at FROM identity.user_key")
        assert stored == [("example", "s3", "valid", 1, datetime(2100, 1, 1, tzinfo=UTC))]
        assert await rows(accounts, "SELECT event, provider FROM identity.audit WHERE provider IS NOT NULL") == [
            ("key_stored", "example")
        ]
        assert (await client.get("/account")).json()["keys"] is True


async def test_every_browser_of_the_account_sees_the_same_key_and_replaces_the_one_row(idp,
                                                                                    require_postgres_env) -> None:
    """Decision of 2026-12-19: the key belongs to the account; one row per account and provider."""
    async with open_keys(idp, user_keys=V1) as accounts:
        app = app_with(accounts)
        async with browser(app) as first, browser(app) as second:
            await sign_in(first, idp)
            await sign_in(second, idp)
            await put(first, KEY | {"expires_on": "2099-12-31"})
            assert await statuses(second) == await statuses(first)
            assert (await statuses(second))["example"]["status"] == "valid"
            assert (await put(second)).status_code == 200
            assert (await statuses(first))["example"]["expires_on"] is None
            assert len(await rows(accounts, "SELECT 1 FROM identity.user_key")) == 1


async def test_remove_key_deletes_at_once_and_twice_is_fine(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await put(client)
        for _ in range(2):
            answer = await client.delete("/keys/example", headers=JSON)
            assert answer.status_code == 204 and answer.headers["cache-control"] == "no-store"
        assert await rows(accounts, "SELECT 1 FROM identity.user_key") == []
        assert (await statuses(client))["example"]["status"] == "none"
        assert await rows(accounts, "SELECT event FROM identity.audit WHERE provider = 'example' ORDER BY audit_id") == [
            ("key_stored",), ("key_removed",)
        ]


async def test_remove_key_ends_the_runs_that_read_with_it(idp, require_postgres_env) -> None:
    """M5-48 J4: the account's waiting run of that provider fails as `credential_removed`; a run of another provider
    and the runs of another account stay as they were."""
    pool = ConnectionPool(conninfo="", min_size=1, max_size=2, kwargs={"autocommit": True}, open=False)
    pool.open(wait=True)
    try:
        async with open_keys(idp, user_keys=V1) as accounts:
            app = app_with(accounts)
            app.state.earthx_job_api = SimpleNamespace(pool=pool)
            async with browser(app) as client:
                await sign_in(client, idp)
                [(account_id,)] = await rows(accounts, "SELECT account_id FROM identity.account")
                with pool.connection() as conn:
                    mine = submit(conn, make_recipe("KEYED_A"), owner=account_id,
                                  keyed=KeyedOrder("example", account_id, b"\x01" * 32, 2_000_000_000))
                    other = submit(conn, make_recipe("KEYED_B"), owner=account_id,
                                   keyed=KeyedOrder("other", account_id, b"\x01" * 32, 2_000_000_000))  # fmt: skip
                assert (await client.delete("/keys/example", headers=JSON)).status_code == 204
                with pool.connection() as conn:
                    assert (job_status(conn, mine).status, job_status(conn, mine).error_kind) == (
                        "failed", "credential_removed",
                    )  # fmt: skip
                    assert job_status(conn, other).status == "accepted"
                    runs = conn.execute(
                        "DELETE FROM public.earthx_job WHERE job_id = ANY(%s) RETURNING run_id, recipe_id",
                        ([mine, other],),
                    ).fetchall()
                    conn.execute("DELETE FROM public.earthx_run WHERE run_id = ANY(%s)", ([run for run, _ in runs],))
                    conn.execute("DELETE FROM public.earthx_recipe WHERE recipe_id = ANY(%s)", ([r for _, r in runs],))
    finally:
        pool.close()


async def test_a_day_that_is_over_is_expired(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
        answer = await put(client, KEY | {"expires_on": yesterday})
        assert answer.status_code == 422 and answer.json()["detail"] == "expires_on: the key has expired"
        await put(client, KEY | {"expires_on": "2099-12-31"})
        async with accounts.pool.connection() as conn:
            await conn.execute("UPDATE identity.user_key SET expires_at = now() - interval '1 minute'")
        assert (await statuses(client))["example"]["status"] == "expired"


async def test_logout_leaves_the_key_at_the_account(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await put(client)
        answer = await client.post("/account/logout", headers=JSON)
        assert no_keys_cookie(answer)
        assert (await client.get("/keys")).status_code == 401
        await sign_in(client, idp)
        assert (await statuses(client))["example"]["status"] == "valid"


# --- Limits ------------------------------------------------------------------------------------------------------------


async def test_five_inputs_an_hour_per_account_the_refused_forms_too(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await put(client, {"access_key_id": "short"})).status_code == 422
        for _ in range(4):
            assert (await put(client)).status_code == 200
        answer = await put(client)
        assert answer.status_code == 429 and 1 <= int(answer.headers["retry-after"]) <= 3601
        assert answer.json()["detail"] == "Too many tries; try again later"
        assert len(await rows(accounts, "SELECT 1 FROM identity.key_attempt")) == 5
        assert (await client.delete("/keys/example", headers=JSON)).status_code == 204


async def test_the_limit_over_all_accounts(idp, monkeypatch, require_postgres_env) -> None:
    monkeypatch.setattr(keys_module, "PER_HOUR", 2)
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        async with accounts.pool.connection() as conn:
            await conn.execute(
                "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
                " VALUES ('BBBBBBBBBBBBBBBBBBBBBB', 'https://x.invalid', 'other', 'user', true)"
            )
            await conn.execute("INSERT INTO identity.key_attempt (account_id) VALUES ('BBBBBBBBBBBBBBBBBBBBBB')")
        assert (await put(client)).status_code == 200
        assert (await put(client)).status_code == 429


# --- Check (the interface; the way through the gateway in test_user_key_check.py) ----------------------------------


class Check:
    def __init__(self, outcome: CheckOutcome) -> None:
        self.outcome = outcome
        self.seen: list[tuple[str, str, dict]] = []

    async def __call__(self, provider: str, kind: str, values: Mapping[str, Secret]) -> CheckOutcome:
        self.seen.append((provider, kind, {name: value.reveal() for name, value in values.items()}))
        return self.outcome


@pytest.mark.parametrize(
    ("outcome", "status", "stored", "event"),
    [
        (CheckOutcome.VALID, 200, [("valid", True)], "key_stored"),
        (CheckOutcome.INVALID, 422, [], "key_rejected"),
        (CheckOutcome.UNAVAILABLE, 503, [], None),
    ],
)
async def test_with_a_way_to_check_only_a_valid_key_is_stored(idp, outcome, status, stored, event,
                                                               require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        accounts.user_keys.check = check = Check(outcome)
        answer = await put(client)
        assert answer.status_code == status and check.seen == [("example", "s3", KEY)]
        if outcome is CheckOutcome.INVALID:
            assert answer.json()["detail"] == "Key rejected by Example Space Agency"
        assert await rows(accounts, "SELECT status, checked_at IS NOT NULL FROM identity.user_key") == stored
        events = await rows(accounts, "SELECT event FROM identity.audit WHERE provider IS NOT NULL")
        assert events == ([(event,)] if event else [])


# --- Rotation, account, export, upkeep ---------------------------------------------------------------------------------


async def _all_rows(accounts):
    async with accounts.pool.connection() as conn:
        return await keys_module.store.older_key_rows(conn, 0, list(range(1, 10)), ("", ""), 100)


async def test_reading_a_fresh_status_opens_and_changes_no_row(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await put(client)
        accounts.user_keys.instance = V1_V2
        before = await rows(accounts, "SELECT sealed, key_version FROM identity.user_key")
        assert (await statuses(client))["example"]["status"] == "valid"
        assert await rows(accounts, "SELECT sealed, key_version FROM identity.user_key") == before


async def test_the_sweep_seals_every_row_of_an_older_version_again_in_batches(idp, monkeypatch,
                                                                             require_postgres_env) -> None:
    """Rotation (decision of 2026-12-19): the round seals all rows of older versions again; then the old line may go."""
    monkeypatch.setattr(keys_module, "RESEAL_BATCH", 2)
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await put(client)
        async with accounts.pool.connection() as conn:
            for n in range(4):
                await conn.execute(
                    "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
                    " VALUES (%s, 'https://x.invalid', %s, 'user', true)", (f"{'B' * 21}{n}", f"other{n}")
                )
        for n in range(4):
            account = f"{'B' * 21}{n}"
            sealed = keys_module.seal(V1, account_id=account, provider="example", kind="s3", plaintext=b'{"n": 1}')
            async with accounts.pool.connection() as conn:
                await conn.execute(
                    "INSERT INTO identity.user_key (account_id, provider, kind, sealed, nonce, salt, key_version,"
                    " status) VALUES (%s, 'example', 's3', %s, %s, %s, 1, 'unchecked')",
                    (account, sealed.sealed, sealed.nonce, sealed.salt),
                )
        async with accounts.pool.connection() as conn:
            await conn.execute("DELETE FROM identity.key_attempt")
        accounts.user_keys.instance = V1_V2
        assert await one_round(accounts, daily=False) == {"keys_resealed": 5}
        assert await rows(accounts, "SELECT DISTINCT key_version FROM identity.user_key") == [(2,)]
        accounts.user_keys.instance = V2
        assert await one_round(accounts, daily=False) == {}
        assert len(await rows(accounts, "SELECT 1 FROM identity.user_key")) == 5
        opened = []
        for account_id, row in await _all_rows(accounts):
            opened.append(keys_module.unseal(
                V2, account_id=account_id, provider=row.provider, kind=row.kind, row=row.sealed
            ))
        assert all(value is not None for value in opened) and opened.count(b'{"n": 1}') == 4


async def test_a_row_that_does_not_open_stays_until_its_version_leaves_the_file(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V2_V3) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        accounts.user_keys.instance = V2
        await put(client)
        async with accounts.pool.connection() as conn:
            await conn.execute("UPDATE identity.user_key SET sealed = sealed || '\\x00'::bytea")
            await conn.execute("DELETE FROM identity.key_attempt")
        accounts.user_keys.instance = V2_V3
        assert await one_round(accounts, daily=False) == {"keys_unopened": 1}
        assert await rows(accounts, "SELECT key_version FROM identity.user_key") == [(2,)]


async def test_the_sweep_keeps_a_key_without_an_end_and_takes_expired_and_retired_ones(idp,
                                                                                     require_postgres_env) -> None:
    """Decision of 2026-12-19: no term without use; a key goes past its day, when removed or with the account."""
    async with open_keys(idp, user_keys=V2) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await put(client)
        assert await one_round(accounts, daily=False) == {}
        async with accounts.pool.connection() as conn:
            await conn.execute("UPDATE identity.key_attempt SET at = now() - interval '61 minutes'")
            await conn.execute(
                "UPDATE identity.user_key SET stored_at = now() - interval '400 days',"
                " last_used_at = now() - interval '400 days'"
            )
        assert (await one_round(accounts, daily=False)) == {"key_attempts": 1}
        assert len(await rows(accounts, "SELECT 1 FROM identity.user_key")) == 1
        for change, count in (("expires_at = now()", "keys_expired"), ("key_version = 1", "keys_retired")):
            await put(client)
            async with accounts.pool.connection() as conn:
                await conn.execute(f"UPDATE identity.user_key SET {change}")
                await conn.execute("DELETE FROM identity.key_attempt")
            assert await one_round(accounts, daily=False) == {count: 1}


async def test_deleting_the_account_takes_its_keys(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await put(client)
        answer = await client.delete("/account", headers=JSON)
        assert answer.status_code == 204
        assert no_keys_cookie(answer)
        assert await rows(accounts, "SELECT 1 FROM identity.user_key") == []
        assert await rows(accounts, "SELECT 1 FROM identity.key_attempt") == []


async def test_the_export_names_the_status_never_the_key(idp, require_postgres_env) -> None:
    async with open_keys(idp, user_keys=V1) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await put(client, KEY | {"expires_on": "2099-12-31"})
        answer = await client.get("/account/export")
        document = answer.json()
        assert [{key: entry[key] for key in ("provider", "kind", "status", "checked", "expires_on")}
                for entry in document["keys"]] == [
            {"provider": "example", "kind": "s3", "status": "valid", "checked": document["keys"][0]["checked"],
             "expires_on": "2099-12-31"}
        ]
        assert document["keys"][0]["checked"] == document["keys"][0]["check_tried"] is not None
        assert {"provider": "example"}.items() <= document["audit"][-2].items()
        assert "AKIA" not in answer.text and "secret0" not in answer.text and "sealed" not in answer.text
