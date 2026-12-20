"""Canary test of M5-45 (plan §7; adr/0034 §5.5, T7; M6-14 F4): a key put in at `/keys` shows in no log line, no answer
(body or header), no row of the database and no error, in no spelling (:mod:`tests.canaries`).

The way runs through storing, replacing, every refusal, the limit, a refused check, a failing database, the status,
the account, the export, removing and deleting the account, with the loggers at every level. Since M5-46 each key is
checked against the S3 fixture on the way (the check's own canaries: `test_user_key_check.py`).
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Iterator, Mapping

import httpx
import pytest

from earthx.identity import keys as keys_module
from earthx.identity import store
from earthx.identity.keys import CheckOutcome
from earthx.identity.user_keys import Secret, parse_instance_keys
from earthx.logging import JsonFormatter, RequestIdMiddleware, configure_logging
from tests.canaries import database_text, found_in, spellings
from tests.earthx.identity.oidc_idp import SUBJECT, FixtureIdp
from tests.integration.identity_support import app_with, browser, checking, example_s3, open_accounts, sign_in

pytestmark = pytest.mark.anyio

JSON = {"Content-Type": "application/json"}
KEY_ID = "AKIAEARTHXCANARY0001"
SECRET = "earthxcanary/secret+0000000000000000000000"
OTHER_KEY_ID = "AKIAEARTHXCANARY0002"
OTHER_SECRET = "earthxcanary/secret+1111111111111111111111"
CANARIES = (KEY_ID, SECRET, OTHER_KEY_ID, OTHER_SECRET, "earthxcanary")
KEY = {"access_key_id": KEY_ID, "secret_access_key": SECRET}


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


class Rejecting:
    async def __call__(self, provider: str, kind: str, values: Mapping[str, Secret]) -> CheckOutcome:
        return CheckOutcome.INVALID


def answer_text(response: httpx.Response) -> str:
    return "\n".join([response.url.path, response.url.query.decode(), response.text,
                      *(f"{name}: {value}" for name, value in response.headers.multi_items())])


def test_the_spellings_of_a_canary_are_found() -> None:
    assert found_in("x " + KEY_ID.lower() + " y", [KEY_ID]) == [KEY_ID]
    for spelling in spellings(SECRET):
        assert found_in(f"\\x{spelling}", [SECRET]) == [SECRET]
    assert found_in("nothing here", CANARIES) == []


async def test_a_key_shows_nowhere_on_its_whole_way(lines, monkeypatch, require_postgres_env) -> None:
    idp = FixtureIdp()
    idp.add_user(SUBJECT)
    answers: list[str] = []
    errors: list[str] = []
    s3 = example_s3(secrets={KEY_ID: SECRET, OTHER_KEY_ID: OTHER_SECRET})
    async with (
        open_accounts(idp, user_keys=parse_instance_keys("1 " + "c3" * 32)) as accounts,
        checking(accounts, s3),
    ):
        app = app_with(accounts)
        app.add_middleware(RequestIdMiddleware)
        async with browser(app) as client:

            async def call(method: str, path: str, **kwargs) -> httpx.Response:
                response = await client.request(method, path, **kwargs)
                answers.append(answer_text(response))
                return response

            await sign_in(client, idp)
            assert (await call("PUT", "/keys/example", json=KEY | {"expires_on": "2099-12-31"}, headers=JSON)).status_code == 200
            assert (await call("GET", "/keys")).status_code == 200
            refused = [
                {"access_key_id": "AKIA-EARTHXCANARY-01", "secret_access_key": SECRET},
                {"access_key_id": KEY_ID, "secret_access_key": "earthxcanary with spaces 0000"},
                KEY | {"earthxcanary_field": SECRET},
                KEY | {"expires_on": "earthxcanary"},
            ]
            for body in refused:
                assert (await call("PUT", "/keys/example", json=body, headers=JSON)).status_code == 422
            assert (await call("PUT", "/keys/example", json=KEY, headers=JSON)).status_code == 429
            await call("PUT", "/keys/example", content=f'{{"x": "{SECRET}"}}', headers={"Content-Type": "text/plain"})
            await call("PUT", "/keys/example", content=(f'"{SECRET}"' * 80).encode(), headers=JSON)
            monkeypatch.setattr(keys_module, "PER_ACCOUNT", 100)
            checker, accounts.user_keys.check = accounts.user_keys.check, Rejecting()
            assert (await call("PUT", "/keys/example", json={"access_key_id": OTHER_KEY_ID,
                                                             "secret_access_key": OTHER_SECRET}, headers=JSON)).status_code == 422
            accounts.user_keys.check = checker

            async def failing(*args, **kwargs):
                raise RuntimeError("the database is gone")

            put_key = store.put_key
            monkeypatch.setattr(store, "put_key", failing)
            with pytest.raises(RuntimeError) as failed:
                await client.put("/keys/example", json={"access_key_id": OTHER_KEY_ID,
                                                        "secret_access_key": OTHER_SECRET}, headers=JSON)
            errors.append("".join(traceback.format_exception(failed.value)))
            monkeypatch.setattr(store, "put_key", put_key)
            assert (await call("PUT", "/keys/example", json=KEY, headers=JSON)).status_code == 200
            assert (await call("GET", "/account")).status_code == 200
            assert (await call("GET", "/account/export")).status_code == 200
            async with accounts.pool.connection() as conn:
                stored = await database_text(conn)
                assert len(await (await conn.execute("SELECT 1 FROM identity.user_key")).fetchall()) == 1
            assert (await call("DELETE", "/keys/example", headers=JSON)).status_code == 204
            assert (await call("PUT", "/keys/example", json=KEY, headers=JSON)).status_code == 200
            assert (await call("DELETE", "/account", headers=JSON)).status_code == 204
            async with accounts.pool.connection() as conn:
                deleted = await database_text(conn)
    assert any('"request handled"' in line for line in lines)
    assert found_in("\n".join(lines), CANARIES) == []
    assert found_in("\n".join(answers), CANARIES) == []
    assert found_in("\n".join(errors), CANARIES) == []
    assert found_in(stored, CANARIES) == []
    assert found_in(deleted, CANARIES) == []
