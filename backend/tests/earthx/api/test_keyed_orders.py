"""A job on an entry read with the account's own key (M5-48 plan §2.5, §2.9; J3, J10).

The order goes through the job route of the rig onto the queue's database; the account and its key are stand-ins with
the answers of :meth:`~earthx.identity.keys.Keys.for_a_job`. A confirmed key places the job with a grant `api` signed;
every other state answers in the words of the Data catalogue and places nothing; no request goes to the key host
without the key, and two accounts never share a run.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from earthx.api.key_lock import LOCKED_HEADER
from earthx.identity.keys import KeySpec, KeyStatus
from earthx.identity.sessions import SESSION_COOKIE
from earthx.identity.user_keys import grant_holds, parse_instance_keys
from tests.catalog.entries import REGISTRY
from tests.earthx.api.conftest import Rig
from tests.earthx.api.test_intake import order
from tests.earthx.api.test_processing_route import finish, place

pytestmark = pytest.mark.anyio

KEYED = "sentinel-1-grd-cdse"
PROVIDER = REGISTRY.key_provider(REGISTRY.get(KEYED))
STORE = PROVIDER.check_host
TITLE = PROVIDER.title
V1 = parse_instance_keys("1 " + "3e" * 32)
PAGE = json.loads((Path(__file__).resolve().parents[2] / "fixtures" / "cdse" / "search_page.json").read_text("utf-8"))


def _item() -> dict[str, Any]:
    item = json.loads(json.dumps(PAGE["features"][0]))
    for asset in item["assets"].values():
        asset["href"] = asset["href"].replace("s3://eodata/", f"https://{STORE}/eodata/")
    return item


ITEM = _item()


class Keys:
    """What the route asks of the keys: the status at the order, and the instance key that signs the grant."""

    def __init__(self) -> None:
        self.instance = V1
        self.answer: tuple[KeyStatus, bool] = (KeyStatus(PROVIDER.provider_id, TITLE, "valid"), False)
        self.asked: list[tuple[str, str]] = []

    async def for_a_job(self, account_id: str, spec: KeySpec) -> tuple[KeyStatus, bool]:
        self.asked.append((account_id, spec.provider))
        return self.answer


class Accounts:
    def __init__(self, keys: Keys | None) -> None:
        self.user_keys = keys

    async def session(self, session_id: str | None) -> Any:
        if not session_id or not session_id.startswith("session-"):
            return None
        return SimpleNamespace(account_id=session_id.removeprefix("session-"), role="user", email_verified=True)

    def terms_accepted(self, session: Any) -> bool:
        return True


@pytest.fixture
def keys(rig: Rig) -> Keys:
    stored = Keys()
    rig.app.state.earthx_accounts = Accounts(stored)
    rig.source.items[(KEYED, ITEM["id"])] = ITEM
    rig.client.cookies.set(SESSION_COOKIE, "session-AAAAAAAAAAAAAAAAAAAAAA")
    return stored


def keyed_order() -> dict[str, Any]:
    return order(KEYED, ((ITEM["id"],),), assets=("vv",))


def _runs(rig: Rig) -> list[tuple]:
    return rig.db.execute(
        "SELECT key_provider, key_owner, key_grant, extract(epoch FROM key_grant_until)::bigint, cache_key"
        " FROM public.earthx_run ORDER BY run_id"
    ).fetchall()


async def test_a_confirmed_key_places_the_job_with_a_grant(rig: Rig, keys: Keys) -> None:
    before = time.time()
    response = await place(rig, keyed_order())
    assert response.status_code == 201, response.text
    [(provider, owner, signed, until, cache_key)] = _runs(rig)
    assert (provider, owner) == ("cdse", "AAAAAAAAAAAAAAAAAAAAAA") and cache_key.endswith(":" + owner)
    assert before + 24 * 3600 - 5 <= until <= time.time() + 24 * 3600
    assert grant_holds(V1, account_id=owner, provider="cdse", until=until, signed=bytes(signed))
    assert keys.asked == [("AAAAAAAAAAAAAAAAAAAAAA", "cdse")]
    assert not [request for request in rig.heads.requests if request.url.host == STORE]


async def test_two_accounts_never_share_a_run(rig: Rig, keys: Keys) -> None:
    assert (await place(rig, keyed_order())).status_code == 201
    assert (await place(rig, keyed_order())).status_code == 201
    rig.client.cookies.set(SESSION_COOKIE, "session-BBBBBBBBBBBBBBBBBBBBBB")
    assert (await place(rig, keyed_order())).status_code == 201
    owners = [row[1] for row in _runs(rig)]
    assert owners == ["AAAAAAAAAAAAAAAAAAAAAA", "BBBBBBBBBBBBBBBBBBBBBB"]
    jobs = rig.db.execute("SELECT count(*) FROM public.earthx_job").fetchone()
    assert jobs == (3,)


@pytest.mark.parametrize(
    ("status", "unreachable", "code", "detail", "locked"),
    [
        (KeyStatus("cdse", TITLE, "unconfirmed"), False, 409, f"Key stored. Not confirmed by {TITLE} yet.", False),
        (KeyStatus("cdse", TITLE, "unavailable"), False, 409, f"{TITLE} doesn't accept this key right now.", True),
        (KeyStatus("cdse", TITLE, "expired"), False, 409, f"Key for {TITLE} expired. Enter a new one.", True),
        (KeyStatus("cdse", TITLE, "none", rejected=True), False, 409, f"Key rejected by {TITLE}. Enter a new one.", True),
        (KeyStatus("cdse", TITLE, "none"), False, 409, f"Needs a key from {TITLE}", True),
        (
            KeyStatus("cdse", TITLE, "valid"), True, 503,
            f"The key can't be checked at {TITLE} right now. Try again later.", False,
        ),
        (
            KeyStatus("cdse", TITLE, "valid", expires_on=time.strftime("%Y-%m-%d", time.gmtime())), False, 409,
            f"Key for {TITLE} expires before the job could end.", False,
        ),
    ],
)  # fmt: skip
async def test_any_other_state_of_the_key_places_nothing(
    rig: Rig, keys: Keys, status: KeyStatus, unreachable: bool, code: int, detail: str, locked: bool
) -> None:
    keys.answer = (status, unreachable)
    response = await place(rig, keyed_order())
    assert response.status_code == code and response.json()["detail"] == detail
    assert (response.headers.get(LOCKED_HEADER) == "cdse") is locked
    assert "no-store" in response.headers["cache-control"]
    assert rig.db.execute("SELECT count(*) FROM public.earthx_run").fetchone() == (0,)


async def test_a_key_that_lasts_past_the_grant_places_the_job(rig: Rig, keys: Keys) -> None:
    later = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 2 * 86400))
    keys.answer = (KeyStatus("cdse", TITLE, "valid", expires_on=later), False)
    assert (await place(rig, keyed_order())).status_code == 201


async def test_without_keys_on_the_platform_it_is_locked(rig: Rig, keys: Keys) -> None:
    rig.app.state.earthx_accounts = Accounts(None)
    response = await place(rig, keyed_order())
    assert response.status_code == 409 and response.headers[LOCKED_HEADER] == "cdse"


async def test_without_accounts_it_is_locked(rig: Rig) -> None:
    rig.source.items[(KEYED, ITEM["id"])] = ITEM
    response = await place(rig, keyed_order())
    assert response.status_code == 409 and response.headers[LOCKED_HEADER] == "cdse"
    assert response.json()["detail"] == f"Needs a key from {TITLE}"
    assert rig.db.execute("SELECT count(*) FROM public.earthx_job").fetchone() == (0,)


async def test_a_permalink_of_the_order_holds_no_job_or_result_and_shows_another_only_the_order(
    rig: Rig, keys: Keys
) -> None:
    """J19 = 1 (Otto, 25.12.2026): the link of an order read with a key keeps the order and the view, never a job or a result."""
    job_id = (await place(rig, keyed_order())).json()["jobID"]
    result_id = finish(rig.db, job_id)
    view = {"center": [1.5, 1.5], "zoom": 9.0}
    made = await rig.client.post("/processing/permalinks", json={"order": keyed_order(), "view": view})
    assert made.status_code == 201, made.text
    [(stored,)] = rig.db.execute("SELECT body FROM public.earthx_permalink").fetchall()
    assert set(stored) == {"order", "view"}
    rig.client.cookies.clear()
    opened = await rig.client.get(f"/processing/permalinks/{made.json()['id']}")
    assert opened.status_code == 200
    assert set(opened.json()) == {"order", "view", "expires_at"}
    assert opened.json()["order"] == keyed_order()
    for text in (json.dumps(stored), opened.text):
        for marker in (job_id, result_id, "jobID", "result", "href", STORE, "/keyed/"):
            assert marker not in text, marker
