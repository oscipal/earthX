"""M6-16 placeholders filled by M6-17b (plan §3.9): no log line carries a session cookie, an account ID or an email.

The whole way of an account with canaries everywhere it can leak: the session and login IDs, `state`, the code of the
IdP, the internal ID, the `sub` of the IdP, its session and the email address in the id_token, the Admin API and an
error of the IdP. The lines are the JSON lines of the process (`JsonFormatter`, `RequestIdMiddleware`), at every
level, with the loggers of `httpx` where `configure_logging` leaves them.
"""

from __future__ import annotations

import itertools
import logging
from collections.abc import Iterator

import pytest

from earthx.identity import accounts as accounts_module
from earthx.identity import sweep
from earthx.logging import JsonFormatter, RequestIdMiddleware, configure_logging
from tests.earthx.identity.oidc_idp import FixtureIdp
from tests.integration.identity_support import app_with, browser, open_accounts, sign_in

pytestmark = pytest.mark.anyio

SUBJECT = "fangwert-sub-0000-0000-0000-000000000000"
JSON = {"Content-Type": "application/json"}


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


@pytest.fixture
def canaries(monkeypatch: pytest.MonkeyPatch) -> FixtureIdp:
    counter = itertools.count()
    monkeypatch.setattr(accounts_module, "new_secret", lambda: f"fangwert{next(counter):035d}")
    monkeypatch.setattr(accounts_module, "new_account_id", lambda: "fangwertAccountId00000")
    idp = FixtureIdp()
    idp.add_user(SUBJECT, email="fangwert@example.invalid", passkeys=[
        {"id": "fangwert-credential", "type": "webauthn-passwordless", "userLabel": "fangwert key"}
    ])
    return idp


def caught(lines: list[str]) -> list[str]:
    return [line for line in lines if "fangwert" in line.lower()]


async def test_the_way_of_an_account_leaves_no_canary_in_a_log_line(canaries, lines, require_postgres_env) -> None:
    async with open_accounts(canaries, accounts=frozenset({SUBJECT}), operators=frozenset({SUBJECT})) as accounts:
        app = app_with(accounts)
        app.add_middleware(RequestIdMiddleware)
        async with browser(app) as client:
            assert (await sign_in(client, canaries, SUBJECT, return_to="/fangwert")).status_code == 302
            assert (await client.get("/account")).status_code == 200
            assert (await client.get("/account/export")).status_code == 200
            assert (await client.post("/account/logout", headers=JSON)).status_code == 204
            await sign_in(client, canaries, SUBJECT)
            canaries.fail["delete-user"] = 500
            assert (await client.delete("/account", headers=JSON)).status_code == 204
            del canaries.fail["delete-user"]
            await sweep.daily(accounts)
            canaries.add_user(SUBJECT, email="fangwert@example.invalid")
            assert (await sign_in(client, canaries, SUBJECT)).status_code == 403
            client.cookies.set("__Host-earthx-session", "fangwert" + "0" * 35, domain="platform.example.invalid")
            assert (await client.get("/account")).status_code == 401
            await client.get("/account/callback", params={"code": "fangwert-code", "state": "fangwert-state"})
            canaries.claims = {"nonce": "fangwert-wrong-nonce"}
            assert (await sign_in(client, canaries, SUBJECT)).status_code == 400
    handled = [line for line in lines if '"request handled"' in line]
    assert len(handled) >= 8 and any("/account/callback" in line for line in handled)
    assert not caught(lines)
