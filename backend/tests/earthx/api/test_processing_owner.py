"""The job routes under the stage ``accounts`` (M6-17b PR 2; plan §4.2, §4.3, A10 = 1).

The queue database is the real one of the job API tests; the accounts are a stand-in that answers ``session`` the
way :class:`earthx.identity.accounts.Accounts` does, by the value of the session cookie (the sign-in itself is
tested in ``tests/integration/test_account_routes.py``). Without accounts every route stays as it was: the other
tests of the job API run without them.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import FastAPI

from earthx.api.aoi_upload_route import router as aoi_router
from earthx.identity.sessions import SESSION_COOKIE, Session
from earthx.objectstore.results import Store
from tests.earthx.api.conftest import Rig
from tests.earthx.api.test_intake import order
from tests.earthx.api.test_permalink_route import body as permalink_body
from tests.earthx.api.test_processing_route import EXECUTION, RESULT, envelope, finish, problem
from tests.earthx.api.test_result_zip_route import zipped

from ..objectstore.conftest import store  # noqa: F401 - fixture

pytestmark = pytest.mark.anyio

ESTIMATE = "/processing/processes/recipe/estimate"
JOBS = "/processing/jobs"
PERMALINKS = "/processing/permalinks"
BUNDLES = "/processing/bundles"
ALICE, BOB, OTTO, NEW = "alice", "bob", "otto", "new"
LIMITS = {"running": 1, "waiting": 3, "daily_slot_seconds": 3600, "window_slot_seconds": 36000, "window_days": 30,
          "result_bytes": 10_000_000_000, "egress_bytes": 50_000_000_000, "permalinks": 50}


class Accounts:
    """The two calls of `Accounts` the job routes make: the session behind a cookie, ``None`` for any other, and
    whether it accepted the terms of use (all do, unless named in ``pending_terms``)."""

    def __init__(self) -> None:
        now = datetime.now(UTC)

        def session(name: str, role: str = "user", verified: bool = True) -> Session:
            return Session(name.encode(), f"account-{name}", f"subject-{name}", role, verified, now, now,
                           now + timedelta(days=30))

        self.sessions = {ALICE: session(ALICE), BOB: session(BOB), OTTO: session(OTTO, "operator"),
                         NEW: session(NEW, verified=False)}
        self.pending_terms: set[str] = set()

    async def session(self, value: str | None) -> Session | None:
        return None if value is None else self.sessions.get(value)

    def terms_accepted(self, session: Session) -> bool:
        return session.account_id not in self.pending_terms


@pytest.fixture
def mocked(store: Store) -> Store:  # noqa: F811
    """The moto bucket first, so that the rig's store is built inside it and reads the same objects."""
    return store


@pytest.fixture
def accounts(rig: Rig) -> Accounts:
    accounts = Accounts()
    rig.app.state.earthx_accounts = accounts
    rig.db.execute("UPDATE public.earthx_account_limits SET " + ", ".join(f"{key} = {value}" for key, value in LIMITS.items()))
    return accounts


def as_(rig: Rig, who: str | None) -> None:
    """Every following request of the rig's client comes with ``who``'s session cookie, or with none."""
    rig.client.headers.pop("cookie", None)
    if who is not None:
        rig.client.headers["cookie"] = f"{SESSION_COOKIE}={who}"


def limit(rig: Rig, **values: int) -> None:
    rig.db.execute("UPDATE public.earthx_account_limits SET " + ", ".join(f"{key} = %s" for key in values),
                   tuple(values.values()))


def spent(rig: Rig, job_id: str) -> None:
    """The account of ``job_id`` used more than all of today's compute time with it."""
    limit(rig, daily_slot_seconds=1)
    rig.db.execute(
        "UPDATE public.earthx_run SET slot_seconds = 2 WHERE run_id = (SELECT run_id FROM public.earthx_job WHERE job_id = %s)",
        (job_id,),
    )


def scaled(factor: float) -> dict[str, Any]:
    """An order of its own: another factor is another recipe, so another run."""
    return order(steps=[{"op": "scale", "op_version": 1, "params": {"factor": factor}}])


async def place(rig: Rig, who: str | None, document: dict[str, Any] | None = None) -> httpx.Response:
    as_(rig, who)
    return await rig.client.post(EXECUTION, json=envelope(document))


async def placed(rig: Rig, who: str | None, document: dict[str, Any] | None = None) -> str:
    response = await place(rig, who, document)
    assert response.status_code == 201, response.text
    return response.json()["jobID"]


def one(rig: Rig, sql: str, *values: Any) -> Any:
    row = rig.db.execute(sql, values).fetchone()
    assert row is not None
    return row[0] if len(row) == 1 else row


def unauthorised(response: httpx.Response) -> None:
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Session"
    assert "basic" not in response.headers["www-authenticate"].lower()


# --- Without a session or with an address not confirmed ----------------------------------------------------------------


class TestSession:
    @pytest.mark.parametrize("path", [EXECUTION, ESTIMATE, PERMALINKS, BUNDLES])
    async def test_what_creates_something_wants_a_session(self, rig: Rig, accounts: Accounts, path: str) -> None:
        as_(rig, None)
        response = await rig.client.post(path, json=envelope())
        unauthorised(response)
        assert problem(response)["detail"] == "sign in first"
        assert one(rig, "SELECT count(*) FROM public.earthx_job") == 0

    async def test_a_cookie_that_is_no_session_is_none(self, rig: Rig, accounts: Accounts) -> None:
        unauthorised(await place(rig, "forged"))

    @pytest.mark.parametrize("tail", ["", "/events", "/results"])
    async def test_the_state_of_a_job_wants_a_session(self, rig: Rig, accounts: Accounts, tail: str) -> None:
        job_id = await placed(rig, ALICE)
        as_(rig, None)
        unauthorised(await rig.client.get(f"{JOBS}/{job_id}{tail}"))

    async def test_the_list_wants_a_session(self, rig: Rig, accounts: Accounts) -> None:
        as_(rig, None)
        unauthorised(await rig.client.get(JOBS))

    @pytest.mark.parametrize("path", [EXECUTION, ESTIMATE])
    async def test_an_address_not_confirmed_runs_nothing(self, rig: Rig, accounts: Accounts, path: str) -> None:
        as_(rig, NEW)
        response = await rig.client.post(path, json=envelope())
        assert problem(response, 403)["detail"] == "Confirm your email address to run jobs"
        assert rig.source.calls == [] and one(rig, "SELECT count(*) FROM public.earthx_job") == 0

    @pytest.mark.parametrize("path", [EXECUTION, ESTIMATE, PERMALINKS])
    async def test_before_the_terms_are_accepted_nothing_is_placed(
        self, rig: Rig, accounts: Accounts, path: str
    ) -> None:
        accounts.pending_terms.add("account-alice")
        as_(rig, ALICE)
        response = await rig.client.post(path, json=permalink_body() if path == PERMALINKS else envelope())
        assert problem(response, 403)["detail"] == "Accept the terms of use first"
        assert rig.source.calls == [] and one(rig, "SELECT count(*) FROM public.earthx_job") == 0
        assert one(rig, "SELECT count(*) FROM public.earthx_permalink") == 0
        as_(rig, BOB)
        assert (await rig.client.post(ESTIMATE, json=envelope())).status_code == 200

    async def test_an_address_not_confirmed_is_named_before_the_terms(self, rig: Rig, accounts: Accounts) -> None:
        accounts.pending_terms.add("account-new")
        as_(rig, NEW)
        response = await rig.client.post(ESTIMATE, json=envelope())
        assert problem(response, 403)["detail"] == "Confirm your email address to run jobs"

    async def test_an_upload_of_an_area_waits_for_the_terms(self, accounts: Accounts) -> None:
        accounts.pending_terms.add("account-alice")
        app = FastAPI()
        app.include_router(aoi_router)
        app.state.earthx_accounts = accounts
        area = json.dumps({"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [0, 0]]]})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            client.headers["cookie"] = f"{SESSION_COOKIE}={ALICE}"
            refused = await client.post("/aoi/upload", params={"filename": "aoi.geojson"}, content=area)
            client.headers["cookie"] = f"{SESSION_COOKIE}={BOB}"
            taken = await client.post("/aoi/upload", params={"filename": "aoi.geojson"}, content=area)
        assert refused.status_code == 403 and refused.json()["detail"] == "Accept the terms of use first"
        assert taken.status_code == 200

    async def test_an_upload_of_an_area_wants_a_session(self, accounts: Accounts) -> None:
        app = FastAPI()
        app.include_router(aoi_router)
        app.state.earthx_accounts = accounts
        area = json.dumps({"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [0, 0]]]})
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            refused = await client.post("/aoi/upload", params={"filename": "aoi.geojson"}, content=area)
            client.headers["cookie"] = f"{SESSION_COOKIE}={ALICE}"
            taken = await client.post("/aoi/upload", params={"filename": "aoi.geojson"}, content=area)
        unauthorised(refused)
        assert taken.status_code == 200


# --- Whose job ----------------------------------------------------------------------------------------------------------


class TestOwner:
    async def test_a_job_belongs_to_the_account_that_placed_it(self, rig: Rig, accounts: Accounts) -> None:
        job_id = await placed(rig, ALICE)
        assert one(rig, "SELECT owner, counted FROM public.earthx_job") == ("account-alice", True)
        assert one(rig, "SELECT owner FROM public.earthx_run") == "account-alice"
        as_(rig, ALICE)
        assert (await rig.client.get(f"{JOBS}/{job_id}")).status_code == 200

    async def test_an_operator_s_job_has_an_owner_and_counts_nowhere(self, rig: Rig, accounts: Accounts) -> None:
        await placed(rig, OTTO)
        assert one(rig, "SELECT owner, counted FROM public.earthx_job") == ("account-otto", False)
        assert one(rig, "SELECT owner FROM public.earthx_run") is None

    @pytest.mark.parametrize(("method", "tail"), [("GET", ""), ("GET", "/events"), ("GET", "/results"),
                                                  ("DELETE", ""), ("POST", "/restore")])
    async def test_another_s_job_is_the_404_of_one_that_is_not_there(
        self, rig: Rig, accounts: Accounts, method: str, tail: str
    ) -> None:
        job_id = await placed(rig, ALICE)
        finish(rig.db, job_id)
        as_(rig, BOB)
        foreign = await rig.client.request(method, f"{JOBS}/{job_id}{tail}")
        unknown = await rig.client.request(method, f"{JOBS}/{'A' * 22}{tail}")
        assert problem(foreign, 404)["type"].endswith("/no-such-job")
        assert foreign.text == unknown.text and job_id not in foreign.text
        assert one(rig, "SELECT dismissed OR deleted_until IS NOT NULL FROM public.earthx_job") is False

    async def test_another_s_deleted_job_cannot_be_taken_back(self, rig: Rig, accounts: Accounts) -> None:
        job_id = await placed(rig, ALICE)
        finish(rig.db, job_id)
        as_(rig, ALICE)
        assert (await rig.client.delete(f"{JOBS}/{job_id}")).status_code == 200
        as_(rig, BOB)
        assert (await rig.client.post(f"{JOBS}/{job_id}/restore")).status_code == 404
        as_(rig, ALICE)
        assert (await rig.client.post(f"{JOBS}/{job_id}/restore")).status_code == 200

    async def test_a_job_from_before_the_accounts_is_an_operator_s_to_see(self, rig: Rig, accounts: Accounts) -> None:
        rig.app.state.earthx_accounts = None
        job_id = await placed(rig, None)
        rig.app.state.earthx_accounts = accounts
        assert one(rig, "SELECT owner, counted FROM public.earthx_job") == (None, False)
        as_(rig, ALICE)
        assert (await rig.client.get(f"{JOBS}/{job_id}")).status_code == 404
        as_(rig, OTTO)
        assert (await rig.client.get(f"{JOBS}/{job_id}")).status_code == 200

    async def test_an_operator_does_not_see_an_account_s_job(self, rig: Rig, accounts: Accounts) -> None:
        job_id = await placed(rig, ALICE)
        as_(rig, OTTO)
        assert (await rig.client.get(f"{JOBS}/{job_id}")).status_code == 404

    async def test_a_result_link_is_read_by_its_identifier_without_a_session(
        self, rig: Rig, accounts: Accounts
    ) -> None:
        job_id = await placed(rig, ALICE)
        finish(rig.db, job_id)
        as_(rig, None)
        response = await rig.client.get(f"{JOBS}/{job_id}/results/result.tif")
        assert response.status_code == 303


def keyed_run(rig: Rig, job_id: str) -> None:
    """The run of ``job_id`` was read with the key of its owner (M5-48)."""
    rig.db.execute(
        "UPDATE public.earthx_run SET key_provider = 'cdse' WHERE run_id = "
        "(SELECT run_id FROM public.earthx_job WHERE job_id = %s)",
        (job_id,),
    )


class TestKeyedResult:
    """M5-48 §2.10, J7: a result read with an account's key is that account's alone, its links included."""

    @pytest.mark.parametrize("name", ["result.tif", "mask.tif", "recipe.json", "methods.txt"])
    async def test_its_links_open_only_with_the_owners_session(self, rig: Rig, accounts: Accounts, name: str) -> None:
        job_id = await placed(rig, ALICE)
        finish(rig.db, job_id)
        keyed_run(rig, job_id)
        unknown = None
        for who in (None, BOB):
            as_(rig, who)
            refused = await rig.client.get(f"{JOBS}/{job_id}/results/{name}")
            assert problem(refused, 404)["type"].endswith("/no-such-job"), who
            unknown = unknown or (await rig.client.get(f"{JOBS}/{'A' * 22}/results/{name}")).text
            assert refused.text == unknown and job_id not in refused.text
        as_(rig, ALICE)
        assert (await rig.client.get(f"{JOBS}/{job_id}/results/{name}")).status_code in (200, 303)

    async def test_without_accounts_its_links_are_nobodys(self, rig: Rig, accounts: Accounts) -> None:
        job_id = await placed(rig, ALICE)
        finish(rig.db, job_id)
        keyed_run(rig, job_id)
        rig.app.state.earthx_accounts = None
        assert (await rig.client.get(f"{JOBS}/{job_id}/results/result.tif")).status_code == 404

    async def test_its_tiles_are_linked_under_keyed_of_the_api(self, rig: Rig, accounts: Accounts) -> None:
        job_id = await placed(rig, ALICE)
        result_id = finish(rig.db, job_id)
        as_(rig, ALICE)
        plain = (await rig.client.get(f"{JOBS}/{job_id}/results")).json()["tiles"]["href"]
        keyed_run(rig, job_id)
        keyed = (await rig.client.get(f"{JOBS}/{job_id}/results")).json()["tiles"]["href"]
        tail = f"/results/{result_id}/WebMercatorQuad/tilejson.json"
        assert plain.endswith(tail) and "/keyed/" not in plain
        assert urlsplit(keyed).path == f"/keyed{tail}"


    @pytest.mark.parametrize(
        ("kind", "code", "text"),
        [
            ("credential_missing", 409,
             "No key for {p} when the job started. Add one in the Data catalogue and run again."),
            ("credential_removed", 409, "Stopped: the key for {p} was removed."),
            ("credential_rejected", 409,
             "{p} rejected the key during the job. Update it in the Data catalogue and run again."),
            ("credential_unknown", 503, "{p} doesn't accept this key right now. Try again later."),
            ("key_unreachable", 503, "The job could not start. Try again later."),
        ],
    )
    async def test_a_keyed_failure_names_its_provider(
        self, rig: Rig, accounts: Accounts, kind: str, code: int, text: str
    ) -> None:
        """M5-48 §2.7: the text at the job, the same in its status and in the answer of its results."""
        job_id = await placed(rig, ALICE)
        finish(rig.db, job_id, status="failed", kind=kind)
        keyed_run(rig, job_id)
        expected = text.format(p=rig.app.state.earthx_job_api.registry.providers["cdse"].title)
        as_(rig, ALICE)
        assert (await rig.client.get(f"{JOBS}/{job_id}")).json()["message"] == expected
        body = problem(await rig.client.get(f"{JOBS}/{job_id}/results"), code)
        assert (body["type"], body["title"]) == (f"urn:earthx:job-failed:{kind}", expected)

    async def test_a_keyed_kind_on_a_run_without_a_key_is_unknown(self, rig: Rig, accounts: Accounts) -> None:
        job_id = await placed(rig, ALICE)
        finish(rig.db, job_id, status="failed", kind="credential_removed")
        as_(rig, ALICE)
        assert (await rig.client.get(f"{JOBS}/{job_id}")).json()["message"] == "The job failed"
        assert problem(await rig.client.get(f"{JOBS}/{job_id}/results"), 500)["type"].endswith(":unknown")


class TestList:
    async def test_the_list_holds_the_account_s_own_jobs_newest_first(self, rig: Rig, accounts: Accounts) -> None:
        first = await placed(rig, ALICE, scaled(2.0))
        await placed(rig, BOB, scaled(3.0))
        second = await placed(rig, ALICE, scaled(4.0))
        as_(rig, ALICE)
        response = await rig.client.get(JOBS)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert [job["jobID"] for job in response.json()["jobs"]] == [second, first]
        assert response.json()["links"][0]["rel"] == "self"
        assert [job["jobID"] for job in (await rig.client.get(JOBS, params={"limit": 1})).json()["jobs"]] == [second]

    async def test_a_dismissed_job_is_not_listed(self, rig: Rig, accounts: Accounts) -> None:
        job_id = await placed(rig, ALICE)
        as_(rig, ALICE)
        await rig.client.delete(f"{JOBS}/{job_id}")
        assert (await rig.client.get(JOBS)).json()["jobs"] == []

    @pytest.mark.parametrize("value", ["0", "101", "-1", "many"])
    async def test_a_limit_out_of_range_is_a_400(self, rig: Rig, accounts: Accounts, value: str) -> None:
        as_(rig, ALICE)
        problem(await rig.client.get(JOBS, params={"limit": value}), 400)

    async def test_without_accounts_there_is_no_list(self, rig: Rig) -> None:
        problem(await rig.client.get(JOBS), 404)


# --- Limits -------------------------------------------------------------------------------------------------------------


class TestLimits:
    async def test_a_full_queue_of_the_account_refuses_the_next_order(self, rig: Rig, accounts: Accounts) -> None:
        limit(rig, waiting=1)
        await placed(rig, ALICE, scaled(2.0))
        refused = await place(rig, ALICE, scaled(3.0))
        body = problem(refused, 429)
        assert body["type"] == "urn:earthx:limit-reached" and "wait" in body["detail"]
        assert body["limit"] == "waiting" and "until" not in body
        assert "retry-after" not in refused.headers
        assert one(rig, "SELECT count(*) FROM public.earthx_job") == 1
        assert (await place(rig, BOB, scaled(3.0))).status_code == 201

    async def test_no_compute_time_left_names_the_moment_it_comes_back(self, rig: Rig, accounts: Accounts) -> None:
        spent(rig, await placed(rig, ALICE, scaled(2.0)))
        refused = await place(rig, ALICE, scaled(3.0))
        body = problem(refused, 429)
        tomorrow = (datetime.now(UTC) + timedelta(days=1)).strftime("%Y-%m-%dT00:00:00+00:00")
        assert body["detail"].endswith(f"possible again from {tomorrow}")
        assert (body["limit"], body["until"]) == ("compute_today", tomorrow)
        assert 0 < int(refused.headers["retry-after"]) <= 86_400
        assert one(rig, "SELECT count(*) FROM public.earthx_recipe") == 1

    async def test_an_operator_has_no_limits(self, rig: Rig, accounts: Accounts) -> None:
        limit(rig, waiting=0, daily_slot_seconds=1)
        assert (await place(rig, OTTO, scaled(2.0))).status_code == 201
        assert (await place(rig, OTTO, scaled(3.0))).status_code == 201

    async def test_an_estimate_is_not_limited(self, rig: Rig, accounts: Accounts) -> None:
        spent(rig, await placed(rig, ALICE))
        as_(rig, ALICE)
        assert (await rig.client.post(ESTIMATE, json=envelope())).status_code == 200


class TestDownloads:
    async def test_a_result_link_counts_for_the_owner_of_the_job(self, rig: Rig, accounts: Accounts) -> None:
        job_id = await placed(rig, ALICE)
        finish(rig.db, job_id)
        as_(rig, BOB)
        assert (await rig.client.get(f"{JOBS}/{job_id}/results/result.tif")).status_code == 303
        assert one(rig, "SELECT owner, bytes FROM public.earthx_egress") == ("account-alice", RESULT["bytes"])

    async def test_over_the_limit_there_is_no_link(self, rig: Rig, accounts: Accounts) -> None:
        limit(rig, egress_bytes=RESULT["bytes"] + 1)
        job_id = await placed(rig, ALICE)
        finish(rig.db, job_id)
        assert (await rig.client.get(f"{JOBS}/{job_id}/results/result.tif")).status_code == 303
        refused = await rig.client.get(f"{JOBS}/{job_id}/results/result.tif")
        body = problem(refused, 429)
        assert body["type"] == "urn:earthx:limit-reached" and body["limit"] == "downloads"
        assert datetime.fromisoformat(body["until"]) > datetime.now(UTC)
        assert "location" not in refused.headers and int(refused.headers["retry-after"]) > 0
        assert one(rig, "SELECT count(*) FROM public.earthx_egress") == 1

    async def test_the_recipe_and_an_operator_s_result_count_nothing(self, rig: Rig, accounts: Accounts) -> None:
        mine = await placed(rig, ALICE, scaled(2.0))
        finish(rig.db, mine)
        operator = await placed(rig, OTTO, scaled(3.0))
        finish(rig.db, operator)
        assert (await rig.client.get(f"{JOBS}/{mine}/results/recipe.json")).status_code == 200
        assert (await rig.client.get(f"{JOBS}/{operator}/results/result.tif")).status_code == 303
        assert one(rig, "SELECT count(*) FROM public.earthx_egress") == 0

    async def test_the_zip_counts_the_bytes_it_sends(self, mocked: Store, rig: Rig, accounts: Accounts) -> None:
        as_(rig, ALICE)
        _, _, url = await zipped(rig)
        whole = await rig.client.get(url)
        part = await rig.client.get(url, headers={"Range": "bytes=0-99"})
        assert (whole.status_code, part.status_code) == (200, 206)
        assert [row[0] for row in rig.db.execute("SELECT bytes FROM public.earthx_egress ORDER BY at")] == [
            len(whole.content), 100
        ]


# --- Permalinks and bundles ---------------------------------------------------------------------------------------------


class TestPermalinks:
    async def test_a_permalink_belongs_to_its_account_and_counts(self, rig: Rig, accounts: Accounts) -> None:
        limit(rig, permalinks=1)
        as_(rig, ALICE)
        assert (await rig.client.post(PERMALINKS, json=permalink_body())).status_code == 201
        refused = await rig.client.post(PERMALINKS, json=permalink_body())
        body = problem(refused, 429)
        assert body["type"] == "urn:earthx:limit-reached" and body["limit"] == "permalinks"
        assert one(rig, "SELECT owner FROM public.earthx_permalink") == "account-alice"
        as_(rig, OTTO)
        assert (await rig.client.post(PERMALINKS, json=permalink_body())).status_code == 201

    async def test_its_owner_deletes_it_without_the_key(self, rig: Rig, accounts: Accounts) -> None:
        as_(rig, ALICE)
        made = (await rig.client.post(PERMALINKS, json=permalink_body())).json()
        as_(rig, BOB)
        assert problem(await rig.client.delete(f"{PERMALINKS}/{made['id']}"), 404)
        as_(rig, None)
        assert problem(await rig.client.delete(f"{PERMALINKS}/{made['id']}"), 400)
        as_(rig, ALICE)
        assert (await rig.client.delete(f"{PERMALINKS}/{made['id']}")).status_code == 204
        assert one(rig, "SELECT count(*) FROM public.earthx_permalink") == 0

    async def test_the_key_still_deletes_it_without_a_session(self, rig: Rig, accounts: Accounts) -> None:
        as_(rig, ALICE)
        made = (await rig.client.post(PERMALINKS, json=permalink_body())).json()
        as_(rig, None)
        response = await rig.client.delete(f"{PERMALINKS}/{made['id']}", headers={"X-Delete-Key": made["delete_key"]})
        assert response.status_code == 204

    async def test_a_permalink_is_read_by_its_identifier_without_a_session(self, rig: Rig, accounts: Accounts) -> None:
        as_(rig, ALICE)
        made = (await rig.client.post(PERMALINKS, json=permalink_body())).json()
        as_(rig, None)
        assert (await rig.client.get(f"{PERMALINKS}/{made['id']}")).status_code == 200


class TestBundles:
    async def test_only_the_account_s_own_jobs_go_into_a_bundle(self, mocked: Store, rig: Rig, accounts: Accounts) -> None:
        as_(rig, ALICE)
        job_id, _, _ = await zipped(rig)
        as_(rig, BOB)
        foreign = await rig.client.post(BUNDLES, json={"jobs": [job_id]})
        unknown = await rig.client.post(BUNDLES, json={"jobs": ["A" * 22]})
        assert problem(foreign, 422)["detail"] == "every job of the list is one of your own"
        assert foreign.text == unknown.text
        as_(rig, ALICE)
        made = await rig.client.post(BUNDLES, json={"jobs": [job_id]})
        assert made.status_code == 201
        assert one(rig, "SELECT owner FROM public.earthx_bundle") == "account-alice"
        as_(rig, None)
        read = await rig.client.get(made.json()["href"].removeprefix("http://test"))
        assert read.status_code == 200
        assert one(rig, "SELECT owner, bytes FROM public.earthx_egress") == ("account-alice", len(read.content))
