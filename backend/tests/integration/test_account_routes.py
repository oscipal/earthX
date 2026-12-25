"""T-C: sign-in and account under `/account` against a fixture IdP (M6-17b plan §3.3, §3.6, §3.8, §5)."""

from __future__ import annotations

import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from psycopg_pool import ConnectionPool

from earthx.identity import sessions
from earthx.identity.sessions import SessionCache
from tests.earthx.identity.oidc_idp import OTHER_SUBJECT, PUBLIC_URL, SUBJECT, FixtureIdp, config, new_key
from tests.integration.identity_support import app_with, browser, open_accounts, sign_in

pytestmark = pytest.mark.anyio

JSON = {"Content-Type": "application/json"}


@pytest.fixture
def idp() -> FixtureIdp:
    idp = FixtureIdp()
    idp.add_user(SUBJECT, email="fangwert@example.invalid", passkeys=[
        {"id": "0f1e2d3c-0000-4000-8000-000000000001", "type": "webauthn-passwordless", "userLabel": "Laptop",
         "createdDate": 1_700_000_000_000, "credentialData": "{\"secret\": \"fangwert\"}"},
        {"id": "0f1e2d3c-0000-4000-8000-000000000002", "type": "password", "createdDate": 1_700_000_000_000},
    ])
    idp.add_user(OTHER_SUBJECT)
    return idp


async def rows(accounts, sql: str, *values):
    async with accounts.pool.connection() as conn:
        return await (await conn.execute(sql, values)).fetchall()


def cookie(response, name: str) -> str:
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(name + "="):
            return header
    raise AssertionError(f"no {name}")


# --- Off ---------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/account", "/account/login", "/account/callback", "/account/export"])
async def test_without_accounts_every_route_is_a_404(path: str) -> None:
    async with browser(app_with(None)) as client:
        answer = await client.get(path)
    assert answer.status_code == 404 and answer.headers["cache-control"] == "no-store"
    assert "www-authenticate" not in answer.headers


# --- Sign in -----------------------------------------------------------------------------------------------------------


async def test_a_listed_account_signs_in_and_gets_a_session_of_its_own(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        started = await client.get("/account/login", params={"return_to": "/map?x=1"})
        login = cookie(started, sessions.LOGIN_COOKIE)
        assert "SameSite=Lax" in login and "Secure" in login and "HttpOnly" in login and "Max-Age=600" in login
        query = idp.location_query(started.headers["location"])
        assert set(query) == {"response_type", "client_id", "redirect_uri", "scope", "state", "nonce",
                              "code_challenge", "code_challenge_method"}
        answer = await client.get("/account/callback", params=idp.authorize(started.headers["location"]))
        assert answer.status_code == 302 and answer.headers["location"] == "/map?x=1"
        session = cookie(answer, sessions.SESSION_COOKIE)
        assert "SameSite=Strict" in session and "Path=/" in session and "Domain" not in session
        assert f"Max-Age={30 * 86400}" in session
        assert "Max-Age=0" in cookie(answer, sessions.LOGIN_COOKIE)
        value = session.split(";")[0].split("=", 1)[1]
        stored = await rows(accounts, "SELECT session_hash, idp_session FROM identity.session")
        assert stored == [(sessions.digest(value), stored[0][1])] and stored[0][1] in idp.sessions
        assert await rows(accounts, "SELECT event FROM identity.audit ORDER BY audit_id") == [
            ("account_created",), ("login",)
        ]
        me = await client.get("/account")
        assert me.status_code == 200 and me.headers["cache-control"] == "no-store"
        body = me.json()
        assert body["role"] == "user" and body["email"] == "fangwert@example.invalid" and body["access"] == "accounts"
        assert [key["name"] for key in body["passkeys"]] == ["Laptop"]
        assert body["passkeys"][0]["remove"].endswith("action=delete_credential:0f1e2d3c-0000-4000-8000-000000000001")
        assert "credentialData" not in me.text and "auth/realms/earthx/account" not in me.text
        assert body["links"]["change_email"] == "/account/login?return_to=/account&action=UPDATE_EMAIL"
        # The tag of what the browsers keep (M6-39 PR 2): random, the account's own, neither its ID nor the subject nor the address.
        (account_id, subject, tag), = await rows(accounts, "SELECT account_id, subject, browser_tag FROM identity.account")
        assert body["browser_tag"] == tag and len(tag) == 32 and tag not in (account_id, subject)
        assert account_id not in me.text and subject not in me.text
        # A second login gets a new ID, and the old one ends (session fixation).
        again = await sign_in(client, idp)
        assert again.status_code == 302 and cookie(again, sessions.SESSION_COOKIE) != session
        assert len(await rows(accounts, "SELECT 1 FROM identity.session")) == 1
        assert len(await rows(accounts, "SELECT 1 FROM identity.account")) == 1
        assert (await client.get("/account")).json()["browser_tag"] == tag, "the same tag at every login"


async def test_no_table_holds_the_email_or_the_session_id(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        answer = await sign_in(client, idp)
        value = cookie(answer, sessions.SESSION_COOKIE).split(";")[0].split("=", 1)[1]
        dump = str(await rows(accounts, "SELECT a, s, l FROM identity.account a, identity.session s"
                                        " LEFT JOIN identity.login l ON true"))
    assert "fangwert" not in dump and value not in dump


@pytest.mark.parametrize(
    "return_to",
    ["https://elsewhere.example.invalid/", "//elsewhere.example.invalid/", "/\\elsewhere", "/a/../../x", "map",
     "/x\r\nSet-Cookie: a=b", "/" + "a" * 600, "javascript:alert(1)", "https:/elsewhere.example.invalid",
     "/\t/elsewhere.example.invalid", " /map", "\\\\elsewhere.example.invalid"],
)
async def test_a_return_address_that_leaves_the_origin_becomes_the_start_page(idp, return_to, require_postgres_env):
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        answer = await sign_in(client, idp, return_to=return_to)
    assert answer.headers["location"] == "/"


@pytest.mark.parametrize("return_to", ["/?account=passkey-add", "/?dataset=s2-l2a&permalink=abc", "/datasets/x?y=1"])
async def test_the_return_addresses_of_the_app_arrive_unchanged(idp, return_to, require_postgres_env) -> None:
    """M6-18 §8b: the app sets the return itself, a path of this origin with the query of the page."""
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        answer = await sign_in(client, idp, return_to=return_to)
    assert answer.headers["location"] == return_to


async def test_an_account_off_the_list_gets_no_session(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        answer = await sign_in(client, idp, OTHER_SUBJECT)
        assert answer.status_code == 403 and "not enabled" in answer.text
        assert sessions.SESSION_COOKIE not in answer.headers.get("set-cookie", "")
        assert await rows(accounts, "SELECT 1 FROM identity.account") == []


async def test_with_sign_up_open_any_account_of_the_idp_signs_in(idp, require_postgres_env) -> None:
    async with open_accounts(idp, signup_open=True) as accounts, browser(app_with(accounts)) as client:
        assert (await sign_in(client, idp, OTHER_SUBJECT)).status_code == 302


@pytest.mark.parametrize(("listed", "roles", "role"), [(True, ("operator",), "operator"), (True, (), "user"),
                                                       (False, ("operator",), "user")])
async def test_operator_needs_the_list_and_the_realm_role(idp, listed, roles, role, require_postgres_env) -> None:
    idp.users[SUBJECT].roles = roles
    operators = frozenset({SUBJECT}) if listed else frozenset()
    async with open_accounts(idp, operators=operators) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await client.get("/account")).json()["role"] == role


# --- What the callback refuses -----------------------------------------------------------------------------------------


async def _refused(client, params) -> None:
    answer = await client.get("/account/callback", params=params)
    assert answer.status_code in (400, 403, 503), answer.status_code
    assert answer.headers["content-type"].startswith("text/html")
    assert sessions.SESSION_COOKIE not in answer.headers.get("set-cookie", "")
    for value in params.values():
        assert value not in answer.text


async def test_a_callback_without_its_login_or_with_another_state_is_refused(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await _refused(client, {"code": "fangwert", "state": "fangwert"})
        started = await client.get("/account/login")
        back = idp.authorize(started.headers["location"])
        await _refused(client, {"code": back["code"], "state": "x" * 43})
        # The login is used up by the failed try: the right state does not open it again.
        await _refused(client, back)


async def test_a_login_is_used_once(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        started = await client.get("/account/login")
        back = idp.authorize(started.headers["location"])
        login = client.cookies.get(sessions.LOGIN_COOKIE)
        assert (await client.get("/account/callback", params=back)).status_code == 302
        client.cookies.set(sessions.LOGIN_COOKIE, login, domain=urlsplit(PUBLIC_URL).hostname)
        await _refused(client, back)


async def test_a_login_cookie_from_another_browser_does_not_fit(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        started = await client.get("/account/login")
        back = idp.authorize(started.headers["location"])
        client.cookies.clear()
        await _refused(client, back)


@pytest.mark.parametrize(
    "claims",
    [{"nonce": "x" * 43}, {"iss": "https://elsewhere.example.invalid/auth/realms/earthx"}, {"aud": "other"},
     {"exp": int(time.time()) - 600}, {"auth_time": None}],
    ids=lambda claims: next(iter(claims)),
)
async def test_an_id_token_that_fails_a_check_opens_no_session(idp, claims, require_postgres_env) -> None:
    idp.claims = claims
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        started = await client.get("/account/login")
        await _refused(client, idp.authorize(started.headers["location"]))
        assert await rows(accounts, "SELECT 1 FROM identity.session") == []


async def test_an_id_token_signed_by_another_key_opens_no_session(idp, require_postgres_env) -> None:
    idp.sign_with = new_key()
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        started = await client.get("/account/login")
        await _refused(client, idp.authorize(started.headers["location"]))


async def test_a_wrong_pkce_verifier_is_refused_by_the_idp(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        started = await client.get("/account/login")
        back = idp.authorize(started.headers["location"])
        next(iter(idp.codes.values())).challenge = "x" * 43
        await _refused(client, back)


async def test_an_idp_that_does_not_answer_gives_a_503_page(idp, require_postgres_env) -> None:
    idp.fail["token"] = 502
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        started = await client.get("/account/login")
        answer = await client.get("/account/callback", params=idp.authorize(started.headers["location"]))
    assert answer.status_code == 503


async def test_an_expired_login_page_starts_once_more_then_stops(idp, require_postgres_env) -> None:
    """M6-17a §8: `temporarily_unavailable` with `authentication_expired` restarts once; the second time a page."""
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        started = await client.get("/account/login", params={"return_to": "/map"})
        state = idp.location_query(started.headers["location"])["state"]
        expired = {"error": "temporarily_unavailable", "error_description": "authentication_expired"}
        again = await client.get("/account/callback", params={**expired, "state": state})
        assert again.status_code == 302 and again.headers["location"].startswith(PUBLIC_URL + "/auth/realms/earthx/")
        state = idp.location_query(again.headers["location"])["state"]
        stop = await client.get("/account/callback", params={**expired, "state": state})
        assert stop.status_code == 400 and "start again" in stop.text
        # Any other error of the IdP: the page at once.
        started = await client.get("/account/login")
        state = idp.location_query(started.headers["location"])["state"]
        assert (await client.get("/account/callback", params={"error": "server_error", "state": state})).status_code == 400


async def test_a_cancelled_action_of_the_account_page_goes_back_without_a_new_session(idp, require_postgres_env):
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        started = await client.get("/account/login", params={"return_to": "/account", "action": "UPDATE_EMAIL"})
        query = idp.location_query(started.headers["location"])
        assert query["kc_action"] == "UPDATE_EMAIL"
        back = await client.get("/account/callback", params={"error": "access_denied", "state": query["state"]})
        assert back.status_code == 302 and back.headers["location"] == "/account"
        assert (await client.get("/account")).status_code == 200


async def test_an_unknown_action_is_refused(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        answer = await client.get("/account/login", params={"action": "delete_account"})
    assert answer.status_code == 400 and "location" not in answer.headers


# --- Session ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, "fangwert", "a" * 43])
async def test_without_a_session_the_answer_is_401_without_a_dialog(idp, value, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        if value is not None:
            client.cookies.set(sessions.SESSION_COOKIE, value, domain=urlsplit(PUBLIC_URL).hostname)
        answer = await client.get("/account")
    assert answer.status_code == 401 and answer.headers["www-authenticate"] == "Session"
    assert answer.headers["content-type"] == "application/problem+json"


async def test_an_idle_or_old_session_ends(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await rows(accounts, "UPDATE identity.session SET last_seen_at = now() - interval '15 days' RETURNING 1")
        accounts.cache = sessions.SessionCache()
        assert (await client.get("/account")).status_code == 401
        await rows(accounts, "UPDATE identity.session SET last_seen_at = now(), expires_at = now() RETURNING 1")
        assert (await client.get("/account")).status_code == 401


async def test_logging_out_ends_the_session_here_and_in_the_idp(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert len(idp.sessions) == 1
        assert (await client.post("/account/logout")).status_code == 415
        answer = await client.post("/account/logout", headers=JSON)
        assert answer.status_code == 204 and "Max-Age=0" in cookie(answer, sessions.SESSION_COOKIE)
        assert idp.sessions == set() and await rows(accounts, "SELECT 1 FROM identity.session") == []
        assert ("logout",) in await rows(accounts, "SELECT event FROM identity.audit")
        assert (await client.get("/account")).status_code == 401


async def test_logging_out_still_works_when_the_idp_does_not(idp, require_postgres_env) -> None:
    idp.fail["end-session"] = 500
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await client.post("/account/logout", headers=JSON)).status_code == 204
        assert await rows(accounts, "SELECT 1 FROM identity.session") == []


async def test_the_account_page_answers_503_while_the_idp_is_away(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        idp.fail["user"] = 500
        answer = await client.get("/account")
    assert answer.status_code == 503 and answer.headers["content-type"] == "application/problem+json"


# --- Terms of use (M6-18 PR 2, plan §2.7, T4) --------------------------------------------------------------------------


async def test_without_a_version_nobody_is_asked(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert "terms" not in (await client.get("/account")).json()
        refused = await client.post("/account/terms", json={"version": "2027-01"})
        assert refused.status_code == 404
        assert await rows(accounts, "SELECT terms_version FROM identity.account") == [(None,)]


async def test_the_consent_is_taken_once_for_the_version_asked_for(idp, require_postgres_env) -> None:
    async with open_accounts(idp, terms_version="2027-01") as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await client.get("/account")).json()["terms"] == {"version": "2027-01", "accepted": False}
        assert (await client.post("/account/terms", json={"version": "2027-01"})).status_code == 204
        assert (await client.get("/account")).json()["terms"] == {"version": "2027-01", "accepted": True}
        session = await accounts.session(client.cookies.get(sessions.SESSION_COOKIE))
        assert session is not None and accounts.terms_accepted(session)
        events = await rows(accounts, "SELECT event FROM identity.audit ORDER BY audit_id")
        assert events[-1] == ("terms_accepted",)
        export = (await client.get("/account/export")).json()
        assert export["terms"]["version"] == "2027-01" and export["terms"]["accepted"].endswith("Z")


async def test_a_new_version_asks_again(idp, require_postgres_env) -> None:
    async with open_accounts(idp, terms_version="2027-01") as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        await client.post("/account/terms", json={"version": "2027-01"})
        accounts.config = config(terms_version="2027-06")
        accounts.cache = SessionCache()
        assert (await client.get("/account")).json()["terms"] == {"version": "2027-06", "accepted": False}
        session = await accounts.session(client.cookies.get(sessions.SESSION_COOKIE))
        assert session is not None and not accounts.terms_accepted(session)


@pytest.mark.parametrize(
    ("headers", "content", "status"),
    [
        ({}, b'{"version": "2027-01"}', 415),
        (JSON, b'{"version": "2026-01"}', 409),
        (JSON, b'{"version": ""}', 400),
        (JSON, b'{"version": 2027}', 400),
        (JSON, b'["2027-01"]', 400),
        (JSON, b"not json", 400),
        (JSON, b"\xff\xfe", 400),
    ],
)
async def test_a_consent_that_does_not_fit_is_not_taken(idp, headers, content, status, require_postgres_env) -> None:
    async with open_accounts(idp, terms_version="2027-01") as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        answer = await client.post("/account/terms", content=content, headers=headers)
        assert answer.status_code == status and answer.headers["content-type"] == "application/problem+json"
        assert await rows(accounts, "SELECT terms_version FROM identity.account") == [(None,)]
        assert ("terms_accepted",) not in await rows(accounts, "SELECT event FROM identity.audit")


async def test_a_consent_wants_a_session(idp, require_postgres_env) -> None:
    async with open_accounts(idp, terms_version="2027-01") as accounts, browser(app_with(accounts)) as client:
        answer = await client.post("/account/terms", json={"version": "2027-01"})
    assert answer.status_code == 401 and answer.headers["www-authenticate"] == "Session"


# --- Export and deletion ----------------------------------------------------------------------------------------------


async def test_the_export_holds_the_account_and_no_credential_data(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        answer = await client.get("/account/export")
    assert answer.status_code == 200 and answer.headers["content-disposition"].startswith("attachment")
    body = answer.json()
    assert body["email"] == "fangwert@example.invalid" and body["passkeys"] == [
        {"name": "Laptop", "created": "2023-11-14T22:13:20Z"}
    ]
    assert [row["event"] for row in body["audit"]] == ["account_created", "login", "exported"]
    assert "credentialData" not in answer.text and "secret" not in answer.text and SUBJECT not in answer.text


async def test_account_and_export_show_what_the_jobs_hold_for_the_account(idp, require_postgres_env) -> None:
    """Usage beside its limits, and the permalinks, bundles and jobs by identifier and time (M6-17b PR 2, §4.3)."""
    jobs = ConnectionPool(conninfo="", min_size=1, max_size=2, kwargs={"autocommit": True}, open=False)
    jobs.open(wait=True)
    try:
        async with open_accounts(idp) as accounts:
            app = app_with(accounts)
            async with browser(app) as client:
                await sign_in(client, idp)
                without = (await client.get("/account")).json()
                app.state.earthx_job_api = SimpleNamespace(pool=jobs)
                account_id = (await rows(accounts, "SELECT account_id FROM identity.account"))[0][0]
                with jobs.connection() as conn:
                    conn.execute("TRUNCATE public.earthx_permalink, public.earthx_bundle, public.earthx_egress")
                    conn.execute(
                        "INSERT INTO public.earthx_permalink (permalink_id, body, delete_key_hash, expires_at, owner)"
                        " VALUES ('P' || repeat('a', 21), '{}', '\\x00', now() + interval '1 day', %s)",
                        (account_id,),
                    )
                    conn.execute("INSERT INTO public.earthx_egress (owner, bytes) VALUES (%s, 1234)", (account_id,))
                me = (await client.get("/account")).json()
                export = (await client.get("/account/export")).json()
    finally:
        jobs.close()
    assert without["usage"] is None
    assert me["usage"]["permalinks"] == {"used": 1, "limit": 50}
    assert me["usage"]["egress_bytes_window"] == {"used": 1234, "limit": 50_000_000_000, "days": 30}
    assert export["usage"] == me["usage"]
    assert export["jobs"] == [] and export["bundles"] == []
    assert [row["id"] for row in export["permalinks"]] == ["P" + "a" * 21]


async def test_deleting_wants_json_and_a_fresh_sign_in(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await client.delete("/account")).status_code == 415
        await rows(accounts, "UPDATE identity.session SET auth_time = now() - interval '11 minutes' RETURNING 1")
        accounts.cache = sessions.SessionCache()
        stale = await client.delete("/account", headers=JSON)
        assert stale.status_code == 401 and stale.json()["reauth"] == "/account/login?return_to=/account&fresh=1"
        fresh = await client.get("/account/login", params={"return_to": "/account", "fresh": "1"})
        query = idp.location_query(fresh.headers["location"])
        assert (query["max_age"], query["prompt"]) == ("0", "login")


async def test_a_fresh_sign_in_that_is_not_fresh_is_refused(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        started = await client.get("/account/login", params={"fresh": "1"})
        back = idp.authorize(started.headers["location"], auth_time=int(time.time()) - 3600)
        answer = await client.get("/account/callback", params=back)
    assert answer.status_code == 400


async def test_deleting_removes_the_account_here_and_in_the_idp(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        [(account_id,)] = await rows(accounts, "SELECT account_id FROM identity.account")
        answer = await client.delete("/account", headers=JSON)
        assert answer.status_code == 204 and "Max-Age=0" in cookie(answer, sessions.SESSION_COOKIE)
        assert SUBJECT not in idp.users
        assert await rows(accounts, "SELECT 1 FROM identity.account") == []
        assert await rows(accounts, "SELECT 1 FROM identity.session") == []
        assert await rows(accounts, "SELECT event, account_id, account_hash FROM identity.audit") == [
            ("account_deleted", None, sessions.digest(account_id))
        ]
        assert await rows(accounts, "SELECT subject_hash, idp_subject_pending FROM identity.deletion") == [
            (sessions.digest(SUBJECT), None)
        ]
        assert (await client.get("/account")).status_code == 401


async def test_a_deletion_the_idp_refuses_stays_on_the_list_and_signing_in_again_fails(idp, require_postgres_env):
    idp.fail["delete-user"] = 500
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        await sign_in(client, idp)
        assert (await client.delete("/account", headers=JSON)).status_code == 204
        assert await rows(accounts, "SELECT idp_subject_pending FROM identity.deletion") == [(SUBJECT,)]
        answer = await sign_in(client, idp)
        assert answer.status_code == 403 and "deleted" in answer.text
        assert await rows(accounts, "SELECT 1 FROM identity.account") == []


async def test_the_callback_query_stays_out_of_every_value_it_answers(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        started = await client.get("/account/login")
        back = idp.authorize(started.headers["location"])
        answer = await client.get("/account/callback", params=back)
    location = answer.headers["location"]
    assert back["code"] not in location and back["state"] not in location
    assert parse_qs(urlsplit(location).query) == {}


async def test_a_session_follows_the_lists_as_they_are_now(idp, require_postgres_env) -> None:
    """A14, A6: taken off EARTHX_OPERATORS a session is a user's again; taken off EARTHX_ACCOUNTS it ends."""
    idp.users[SUBJECT].roles = ("operator",)
    async with open_accounts(idp, operators=frozenset({SUBJECT}), accounts=frozenset({SUBJECT})) as accounts:
        async with browser(app_with(accounts)) as client:
            await sign_in(client, idp)
            assert (await client.get("/account")).json()["role"] == "operator"
            accounts.config = config(operators=frozenset(), accounts=frozenset({SUBJECT}))
            accounts.cache = SessionCache()
            assert (await client.get("/account")).json()["role"] == "user"
            accounts.config = config(operators=frozenset(), accounts=frozenset())
            accounts.cache = SessionCache()
            assert (await client.get("/account")).status_code == 401


async def test_a_new_key_of_the_realm_is_read_once_more(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        assert (await sign_in(client, idp)).status_code == 302
        idp.key, idp.kid = new_key(), "rotated"
        assert (await sign_in(client, idp)).status_code == 302
        assert [kind for kind, _, _ in idp.calls].count("certs") == 2


async def test_an_action_with_letters_outside_ascii_is_refused_before_the_database(idp, require_postgres_env) -> None:
    async with open_accounts(idp) as accounts, browser(app_with(accounts)) as client:
        answer = await client.get("/account/login", params={"action": "delete_credential:\u00e9\u0663"})
        assert answer.status_code == 400
