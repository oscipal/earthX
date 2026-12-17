"""T-C: the upkeep of the accounts (M6-17b plan §3.7, §3.12; adr/0043 §7.3) against a fixture IdP and a fake relay."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest
from psycopg_pool import ConnectionPool

from earthx.api.account_sweep import jobs_step, one_round
from earthx.identity import sweep
from earthx.identity.mailer import Mailer
from earthx.identity.sessions import digest
from tests.earthx.identity.oidc_idp import OTHER_SUBJECT, SUBJECT, FixtureIdp
from tests.earthx.identity.test_mailer import CONFIG, FakeSmtp
from tests.integration.identity_support import app_with, browser, open_accounts, sign_in

pytestmark = pytest.mark.anyio

DAY_MS = 86_400_000
THIRD = "1a2b3c4d-5e6f-4a1b-8c2d-3e4f5a6b7c8d"


@pytest.fixture
def idp() -> FixtureIdp:
    idp = FixtureIdp()
    idp.add_user(SUBJECT, email="fangwert@example.invalid")
    return idp


@pytest.fixture(autouse=True)
def relay() -> list[FakeSmtp]:
    FakeSmtp.instances = []
    FakeSmtp.offers_starttls = True
    FakeSmtp.fail_at = None
    return FakeSmtp.instances


def mailer() -> Mailer:
    return Mailer(CONFIG, smtp_class=FakeSmtp)


def sent(relay: list[FakeSmtp]) -> list[tuple[str, str]]:
    return [(dict(smtp.steps)["send"]["To"], dict(smtp.steps)["send"]["Subject"]) for smtp in relay]


async def rows(accounts, sql: str, *values):
    async with accounts.pool.connection() as conn:
        return await (await conn.execute(sql, values)).fetchall()


def ago(days: float) -> int:
    return int((time.time() - days * 86_400) * 1000)


async def test_unconfirmed_users_go_after_seven_days(idp, require_postgres_env) -> None:
    idp.add_user(OTHER_SUBJECT, email_verified=False, created_ms=ago(8))
    idp.add_user(THIRD, email_verified=False, created_ms=ago(6))
    async with open_accounts(idp) as accounts:
        counts = await sweep.daily(accounts)
    assert counts["unverified_deleted"] == 1 and set(idp.users) == {SUBJECT, THIRD}


async def test_an_unconfirmed_account_that_signed_in_goes_the_whole_way(idp, require_postgres_env) -> None:
    """Signed in once without a confirmed address: after 7 days no account, no session stays here, the list has it."""
    idp.users[SUBJECT].email_verified = False
    idp.users[SUBJECT].created_ms = ago(8)
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        counts = await sweep.daily(accounts)
        assert counts["unverified_deleted"] == 1 and SUBJECT not in idp.users
        assert await rows(accounts, "SELECT 1 FROM identity.account") == []
        assert await rows(accounts, "SELECT 1 FROM identity.session") == []
        assert await rows(accounts, "SELECT subject_hash FROM identity.deletion") == [(digest(SUBJECT),)]


async def test_the_service_account_is_never_one_of_the_sweeps(idp, require_postgres_env) -> None:
    service = idp.add_user(OTHER_SUBJECT, email_verified=False, created_ms=ago(400))
    service.email = "service-account-earthx-admin-api"
    async with open_accounts(idp) as accounts:
        await sweep.daily(accounts)
    assert OTHER_SUBJECT in idp.users


async def test_a_dormant_account_is_warned_then_deleted_never_without_a_warning(idp, relay, require_postgres_env):
    async with open_accounts(idp, mailer=mailer()) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await rows(accounts, "UPDATE identity.account SET last_login_at = now() - interval '705 days' RETURNING 1")
        first = await sweep.daily(accounts)
        assert first["dormant_warned"] == 1 and sent(relay) == [
            ("fangwert@example.invalid", "Your account will be deleted in 30 days")
        ]
        assert (await sweep.daily(accounts))["dormant_warned"] == 0, "one warning, not one a day"
        # 24 months reached, but the warning is younger than 30 days: the account stays.
        later = datetime.now(UTC) + timedelta(days=26)
        assert (await sweep.daily(accounts, later))["dormant_deleted"] == 0
        assert await rows(accounts, "SELECT 1 FROM identity.account")
        gone = await sweep.daily(accounts, datetime.now(UTC) + timedelta(days=31))
        assert gone["dormant_deleted"] == 1 and SUBJECT not in idp.users
        assert await rows(accounts, "SELECT 1 FROM identity.account") == []
        assert await rows(accounts, "SELECT subject_hash FROM identity.deletion") == [(digest(SUBJECT),)]


async def test_signing_in_takes_the_warning_back(idp, relay, require_postgres_env) -> None:
    async with open_accounts(idp, mailer=mailer()) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await rows(accounts, "UPDATE identity.account SET last_login_at = now() - interval '705 days' RETURNING 1")
        await sweep.daily(accounts)
        await sign_in(client, idp)
        assert await rows(accounts, "SELECT 1 FROM identity.notice") == []
        assert (await sweep.daily(accounts, datetime.now(UTC) + timedelta(days=60)))["dormant_deleted"] == 0


async def test_without_mail_no_dormant_account_is_deleted(idp, require_postgres_env) -> None:
    idp.users[SUBJECT].created_ms = ago(800)
    async with open_accounts(idp) as accounts:
        counts = await sweep.daily(accounts, datetime.now(UTC) + timedelta(days=90))
    assert counts["dormant_not_warned"] == 1 and SUBJECT in idp.users


async def test_a_dormant_user_without_an_account_here_goes_from_the_idp(idp, relay, require_postgres_env) -> None:
    idp.add_user(OTHER_SUBJECT, email="other@example.invalid", created_ms=ago(705))
    async with open_accounts(idp, mailer=mailer()) as accounts:
        await sweep.daily(accounts)
        counts = await sweep.daily(accounts, datetime.now(UTC) + timedelta(days=31))
        assert counts["dormant_deleted"] == 1 and OTHER_SUBJECT not in idp.users
        assert (digest(OTHER_SUBJECT),) in await rows(accounts, "SELECT subject_hash FROM identity.deletion")


async def test_a_failed_warning_is_sent_again_next_time(idp, relay, require_postgres_env) -> None:
    idp.users[SUBJECT].created_ms = ago(705)
    FakeSmtp.fail_at = "login"
    async with open_accounts(idp, mailer=mailer()) as accounts:
        assert (await sweep.daily(accounts))["mail_failed"] == 1
        FakeSmtp.fail_at = None
        assert (await sweep.daily(accounts))["dormant_warned"] == 1


async def test_a_warning_counts_only_once_the_relay_took_it(idp, relay, require_postgres_env) -> None:
    """§3.7: no mark before the mail went out, so a crash or a failure never makes a warning that was not given."""
    idp.users[SUBJECT].created_ms = ago(705)
    FakeSmtp.fail_at = "send"
    async with open_accounts(idp, mailer=mailer()) as accounts:
        assert (await sweep.daily(accounts))["mail_failed"] == 1
        assert await rows(accounts, "SELECT 1 FROM identity.notice") == []
        later = await sweep.daily(accounts, datetime.now(UTC) + timedelta(days=60))
        assert later["dormant_deleted"] == 0 and SUBJECT in idp.users


async def test_an_address_that_breaks_the_header_fails_one_mail_not_the_round(idp, relay, require_postgres_env):
    idp.users[SUBJECT].created_ms = ago(705)
    idp.users[SUBJECT].email = "fangwert@example.invalid\r\nBcc: other@example.invalid"
    idp.add_user(OTHER_SUBJECT, email_verified=False, created_ms=ago(8))
    async with open_accounts(idp, mailer=mailer()) as accounts:
        counts = await sweep.daily(accounts)
    assert counts["mail_failed"] == 1 and counts["unverified_deleted"] == 1 and relay == []


async def test_an_unfinished_deletion_is_finished_by_the_next_round(idp, require_postgres_env) -> None:
    idp.fail["delete-user"] = 500
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await client.delete("/account", headers={"Content-Type": "application/json"})).status_code == 204
        del idp.fail["delete-user"]
        counts = await sweep.daily(accounts)
        assert counts["idp_deleted_later"] == 1 and SUBJECT not in idp.users
        assert await rows(accounts, "SELECT idp_subject_pending FROM identity.deletion") == [(None,)]


async def test_deleting_an_account_takes_what_it_holds_in_the_jobs(idp, require_postgres_env) -> None:
    """Step 2 of §3.6 with the step `api.main` wires in: the account's permalinks and downloads go (M6-17b PR 2)."""
    jobs = ConnectionPool(conninfo="", min_size=1, max_size=2, kwargs={"autocommit": True}, open=False)
    jobs.open(wait=True)
    try:
        async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
            accounts.jobs_step = jobs_step(jobs)
            await sign_in(client, idp)
            account_id = (await rows(accounts, "SELECT account_id FROM identity.account"))[0][0]
            with jobs.connection() as conn:
                conn.execute("TRUNCATE public.earthx_permalink, public.earthx_egress")
                for owner in (account_id, "account-of-another"):
                    conn.execute(
                        "INSERT INTO public.earthx_permalink (permalink_id, body, delete_key_hash, expires_at, owner)"
                        " VALUES (md5(%s), '{}', '\\x00', now() + interval '1 day', %s)",
                        (owner, owner),
                    )
                    conn.execute("INSERT INTO public.earthx_egress (owner, bytes) VALUES (%s, 1)", (owner,))
            assert (await client.delete("/account", headers={"Content-Type": "application/json"})).status_code == 204
            with jobs.connection() as conn:
                left = conn.execute(
                    "SELECT (SELECT array_agg(owner) FROM public.earthx_permalink),"
                    " (SELECT array_agg(owner) FROM public.earthx_egress)"
                ).fetchone()
    finally:
        jobs.close()
    assert left == (["account-of-another"], ["account-of-another"])


async def test_after_a_restore_the_deletion_list_is_played_again(idp, require_postgres_env) -> None:
    """A12: the restore brings back the account here and the user in the IdP; the list deletes both again."""
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        [(account_id,)] = await rows(accounts, "SELECT account_id FROM identity.account")
        await client.delete("/account", headers={"Content-Type": "application/json"})
        # The "restore": the rows of the account and the user of the IdP come back, the list stays (newer dump).
        idp.add_user(SUBJECT, email="fangwert@example.invalid")
        await rows(
            accounts,
            "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
            " VALUES (%s, 'https://platform.example.invalid/auth/realms/earthx', %s, 'user', true) RETURNING 1",
            account_id,
            SUBJECT,
        )
        counts = await sweep.daily(accounts)
        assert counts["deleted_again"] >= 1 and SUBJECT not in idp.users
        assert await rows(accounts, "SELECT 1 FROM identity.account") == []


async def test_expired_rows_go(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await client.get("/account/login")
        await rows(accounts, "UPDATE identity.session SET expires_at = now() RETURNING 1")
        await rows(accounts, "UPDATE identity.audit SET at = now() - interval '91 days' RETURNING 1")
        counts = await sweep.daily(accounts)
        assert (counts["expired_sessions"], counts["expired_audit"]) == (1, 2)


async def test_a_login_that_never_came_back_goes_in_the_next_short_round(idp, require_postgres_env, caplog) -> None:
    """Plan §4.4b: not only once a day; a login still in its 10 minutes stays."""
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await client.get("/account/login")
        await client.get("/account/login")
        await rows(accounts, "UPDATE identity.login SET expires_at = now() WHERE ctid IN"
                   " (SELECT ctid FROM identity.login LIMIT 1) RETURNING 1")
        caplog.set_level("INFO", logger="earthx.identity.sweep")
        assert await one_round(accounts, daily=False) == {"expired_logins": 1}
        assert len(await rows(accounts, "SELECT 1 FROM identity.login WHERE expires_at > now()")) == 1
        assert await rows(accounts, "SELECT 1 FROM identity.login WHERE expires_at <= now()") == []
        assert await one_round(accounts, daily=False) == {}
    lines = [record for record in caplog.records if record.getMessage() == "expired logins"]
    assert [line.counts for line in lines] == [{"expired_logins": 1}]


async def test_the_daily_part_leaves_logins_to_the_short_round(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await client.get("/account/login")
        await rows(accounts, "UPDATE identity.login SET expires_at = now() RETURNING 1")
        assert "expired_logins" not in await sweep.daily(accounts)
        assert (await one_round(accounts, daily=True))["expired_logins"] == 1


async def test_the_previous_address_hears_of_a_change_once(idp, relay, require_postgres_env) -> None:
    """F14 = 1: one notice per event `UPDATE_EMAIL`, to the old address, never to the new one."""
    idp.events = [
        {"id": "e1", "time": 1, "type": "UPDATE_EMAIL", "userId": SUBJECT,
         "details": {"previous_email": "old-fangwert@example.invalid", "updated_email": "fangwert@example.invalid"}},
        {"id": "e2", "time": 2, "type": "UPDATE_EMAIL", "userId": SUBJECT,
         "details": {"previous_email": "same@example.invalid", "updated_email": "same@example.invalid"}},
        {"id": "e3", "time": 3, "type": "UPDATE_EMAIL", "userId": SUBJECT, "details": {}},
    ]
    async with open_accounts(idp, mailer=mailer()) as accounts:
        assert (await sweep.notices(accounts))["notified"] == 1
        assert (await sweep.notices(accounts))["notified"] == 0
    assert sent(relay) == [("old-fangwert@example.invalid", "The email address of your account was changed")]


async def test_without_a_relay_account_no_notice_is_asked_for(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts:
        assert await sweep.notices(accounts) == {}
    assert all(kind != "events" for kind, _, _ in idp.calls)


async def test_a_round_runs_in_one_instance_at_a_time(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, open_accounts(idp) as other:
        async with other.pool.connection() as conn:
            await conn.execute("SELECT pg_advisory_lock(%s)", (0x45585F4944,))
            assert await one_round(accounts, daily=True) is None
            await conn.execute("SELECT pg_advisory_unlock(%s)", (0x45585F4944,))
        assert await one_round(accounts, daily=True) is not None


async def test_an_idp_that_does_not_answer_stops_nothing(idp, require_postgres_env) -> None:
    idp.fail["users"] = 503
    async with open_accounts(idp) as accounts:
        counts = await sweep.daily(accounts)
    assert counts["idp_failed"] == 1
