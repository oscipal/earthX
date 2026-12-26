"""The job API: place a job, read it, dismiss it, fetch its result (M4-08b; adr/0013 §8 point 9, adr/0015 §6).

A real queue database and a real pool and hub; the order's items come from a function, the
``HEAD`` side from a mock transport behind a real ``Gateway``; the worker is played by
``finish``, which writes the end state a worker would. Everything is synthetic and offline.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import psycopg
import pytest
from psycopg_pool import ConnectionPool

from earthx.api.intake import MAX_ORDER_ITEMS
from earthx.api.job_events import JobEvents
from earthx.api.processing_route import _FAILURES, LINK_NAMES, MAX_BODY_BYTES, JobApi
from earthx.catalog.registry import DatasetRegistry, LicenseTier
from earthx.jobs.submit import RecipeIdTaken
from earthx.objectstore.errors import StoreUnavailable
from earthx.processing.errors import AoiOutsideInputs, ExportTooLarge, JobTooLarge, RecipeInvalid, UnsupportedRecipe
from earthx.processing.operators import REGISTRY as REAL_OPERATORS
from earthx.processing.recipe import job_recipe_document
from tests.catalog.entries import REGISTRY
from tests.conftest import own_log_text
from tests.earthx.api.conftest import Rig, build_app
from tests.earthx.api.test_intake import (
    CROP,
    DEM,
    NEAR,
    PLACE,
    S2_HOST,
    SCALE_STEP,
    dem_item,
    order,
    s2_item,
)
from tests.earthx.api.test_intake_mosaic import scene

pytestmark = pytest.mark.anyio

EXECUTION = "/processing/processes/recipe/execution"
ID = re.compile(r"^[A-Za-z0-9_-]{22}$")
FINISHED_AT = "2026-03-05 10:00:00+00"
#: A corner of the area (9.01, 47.01) standing as a number of its own: not the tail of a longer number or of the seconds of a timestamp.
AOI_COORDINATE = re.compile(r"(?<![\d.])(?:9|47)\.01(?!\d)")
RESULT = {
    "properties": {"proj:code": "EPSG:32632", "processing:lineage": "scale"},
    "scaling": [{"input": "scene", "asset": "red", "source": "item", "scales": [0.0001], "offsets": [-0.1]}],
    "blocks": 4,
    "valid_pixels": 100,
    "engine": {"earthx": "0.0.0", "gdal": "3.12.2", "rasterio": "1.5.0", "numexpr": "2.14.0", "numpy": "2.3.0"},
    "width": 64,
    "height": 48,
    "bands": 2,
    "bytes": 12345,
}


def envelope(document: dict[str, Any] | None = None, **extra: Any) -> dict[str, Any]:
    return {"inputs": {"recipe": order() if document is None else document}, **extra}


async def place(rig: Rig, document: dict[str, Any] | None = None, **extra: Any) -> httpx.Response:
    return await rig.client.post(EXECUTION, json=envelope(document, **extra))


async def placed(rig: Rig, document: dict[str, Any] | None = None) -> str:
    response = await place(rig, document)
    assert response.status_code == 201, response.text
    return response.json()["jobID"]


def finish(
    db: psycopg.Connection,
    job_id: str,
    *,
    status: str = "successful",
    kind: str | None = None,
    expires: str = "7 days",
    result: dict[str, Any] | None = None,
) -> str:
    """Write the end of the run the way the worker does; returns the ``result_id``."""
    result_id = secrets.token_urlsafe(16)
    db.execute(
        """
        UPDATE public.earthx_run SET status = %s, error_kind = %s, progress = 100,
               result_id = %s, result = %s::jsonb,
               started_at = %s::timestamptz - interval '1 minute', finished_at = %s::timestamptz,
               expires_at = clock_timestamp() + %s::interval
        WHERE run_id = (SELECT run_id FROM public.earthx_job WHERE job_id = %s)
        """,
        (
            status,
            kind,
            result_id if status == "successful" else None,
            json.dumps(RESULT if result is None else result) if status == "successful" else None,
            FINISHED_AT,
            FINISHED_AT,
            expires,
            job_id,
        ),
    )
    return result_id


def count(db: psycopg.Connection, table: str) -> int:
    row = db.execute(f"SELECT count(*) FROM public.{table}").fetchone()
    assert row is not None
    return row[0]


def problem(response: httpx.Response, status: int | None = None) -> dict[str, Any]:
    assert response.headers["content-type"] == "application/problem+json", response.text
    body = response.json()
    # Only a refusal over a limit adds members: the code of the limit and, where known, when it frees (M6-18 PR 2).
    extra = {"limit", "until"} if body.get("type") == "urn:earthx:limit-reached" else set()
    assert {"type", "title", "status", "detail"} <= set(body) <= {"type", "title", "status", "detail"} | extra
    assert body["status"] == response.status_code
    if status is not None:
        assert response.status_code == status
    return body


def untouched(rig: Rig) -> None:
    """Nothing was fetched, resolved or queued."""
    assert rig.source.calls == [] and rig.heads.requests == []
    assert (count(rig.db, "earthx_recipe"), count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (0, 0, 0)


class TestPlacing:
    async def test_a_valid_order_is_a_job_that_waits(self, rig: Rig) -> None:
        response = await place(rig)
        assert response.status_code == 201
        body = response.json()
        assert ID.match(body["jobID"]) and ID.match(body["recipeID"])
        assert (body["processID"], body["type"], body["status"], body["progress"]) == (
            "recipe",
            "process",
            "accepted",
            0,
        )
        assert response.headers["location"] == f"/processing/jobs/{body['jobID']}"
        assert response.headers["cache-control"] == "no-store"
        assert body["skippedItems"] == []
        assert datetime.fromisoformat(body["expires"]) > datetime.now(UTC) + timedelta(days=6)
        rels = {link["rel"]: link["href"] for link in body["links"]}
        assert rels["self"] == rels["monitor"].removesuffix("/events") == f"/processing/jobs/{body['jobID']}"
        assert "http://www.opengis.net/def/rel/ogc/1.0/results" not in rels
        assert (count(rig.db, "earthx_recipe"), count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (1, 1, 1)

    async def test_the_answer_is_asynchronous_with_or_without_a_preference(self, rig: Rig) -> None:
        plain = await place(rig)
        assert plain.status_code == 201 and "preference-applied" not in plain.headers
        for prefer in ("respond-async", "respond-async, wait=10", "return=minimal; respond-async"):
            response = await rig.client.post(EXECUTION, json=envelope(), headers={"Prefer": prefer})
            assert response.status_code == 201
            assert response.headers["preference-applied"] == "respond-async"
        sync = await rig.client.post(EXECUTION, json=envelope(), headers={"Prefer": "respond-sync"})
        assert sync.status_code == 201 and sync.json()["status"] == "accepted"

    async def test_equal_orders_share_a_run_but_not_a_job_or_a_recipe(self, rig: Rig) -> None:
        first, second = await place(rig), await place(rig)
        a, b = first.json(), second.json()
        assert a["jobID"] != b["jobID"] and a["recipeID"] != b["recipeID"]
        assert (count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (1, 2)

    async def test_the_outputs_of_the_process_may_be_asked_for_by_reference(self, rig: Rig) -> None:
        response = await place(
            rig,
            outputs={"result": {"transmissionMode": "reference"}, "mask": {}, "recipe": {}, "bundle": {}},
            response="document",
        )
        assert response.status_code == 201

    async def test_items_the_area_does_not_touch_are_named_and_left_out(self, rig: Rig) -> None:
        response = await place(rig, order(groups=(("S2_A", "S2_FAR"),)))
        assert response.status_code == 201
        assert response.json()["skippedItems"] == ["S2_FAR"]

    async def test_a_second_equal_order_after_a_good_run_is_answered_from_the_cache(self, rig: Rig) -> None:
        first = await placed(rig)
        finish(rig.db, first)
        response = await place(rig)
        body = response.json()
        assert response.status_code == 201 and body["status"] == "successful" and body["progress"] == 100
        assert body["jobID"] != first and count(rig.db, "earthx_run") == 1
        assert "http://www.opengis.net/def/rel/ogc/1.0/results" in {link["rel"] for link in body["links"]}

    async def test_a_result_with_less_than_a_day_left_is_not_a_hit(self, rig: Rig) -> None:
        first = await placed(rig)
        finish(rig.db, first, expires="23 hours")
        body = (await place(rig)).json()
        assert body["status"] == "accepted" and count(rig.db, "earthx_run") == 2

    async def test_an_order_without_a_version_is_computed_again(self, rig: Rig) -> None:
        item = s2_item()
        for asset in ("red", "nir"):
            item["assets"][asset].pop("file:checksum")
        item["properties"].pop("updated")
        rig.source.items[("sentinel-2-c1-l2a", "S2_A")] = item
        # A source that gives no ETag either: the version stays empty, and an empty one is never a hit.
        rig.heads._answer = lambda request: httpx.Response(200)
        first = await placed(rig)
        finish(rig.db, first)
        assert (await place(rig)).json()["status"] == "accepted"

    async def test_a_dem_order_asks_the_source_for_its_version_and_places_the_job(self, rig: Rig) -> None:
        rig.source.items[("cop-dem-glo-30", "DEM_N47_E009")] = dem_item()
        document = order("cop-dem-glo-30", (("DEM_N47_E009",),), ("data",))
        assert (await place(rig, document)).status_code == 201
        assert len(rig.heads.requests) == 1 and rig.heads.requests[0].method == "HEAD"


class TestWhatIsNotAnInlineOrder:
    """F4: an input by reference is the part of OGC the platform does not do (B8). Nothing is fetched for it."""

    @pytest.mark.parametrize(
        "reference",
        [
            {"href": "https://example.invalid/order.json"},
            {"href": "https://example.invalid/order.json", "type": "application/json"},
            {"href": "http://169.254.169.254/latest/meta-data/"},
            {"href": "file:///etc/passwd"},
            {"href": ""},
            "https://example.invalid/order.json",
            "",
        ],
    )
    async def test_an_input_given_as_a_link_is_a_400_that_says_inline_only(self, rig: Rig, reference: Any) -> None:
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": reference}})
        body = problem(response, 400)
        assert "inline only" in body["detail"] and "not fetched" in body["detail"]
        assert "inputs.recipe" in body["detail"], "it says where the order goes"
        untouched(rig)

    async def test_the_address_of_a_link_is_never_asked_for_nor_repeated(self, rig: Rig) -> None:
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": {"href": "https://secret.invalid/x"}}})
        assert "secret.invalid" not in response.text
        untouched(rig)

    async def test_a_qualified_value_is_not_taken_either(self, rig: Rig) -> None:
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": {"value": order()}}})
        assert "inline only" in problem(response, 400)["detail"]
        untouched(rig)

    @pytest.mark.parametrize(
        ("document", "fragment"),
        [
            ({}, "holds the input"),
            ({"inputs": {}}, "holds the input"),
            ({"inputs": []}, "holds the input"),
            ({"inputs": {"other": {}}}, "holds the input"),
            ({"inputs": {"recipe": {}, "other": {}}}, "holds the input"),
            ({"inputs": {"aoiProvenance": {"source": "x"}}}, "holds the input"),
            ({"inputs": {"recipe": []}}, "a JSON object"),
            ({"inputs": {"recipe": 7}}, "a JSON object"),
            ({"inputs": {"recipe": None}}, "a JSON object"),
            ({"inputs": {"recipe": {}}, "subscriber": {"successUri": "https://example.invalid/hook"}}, "does not take"),
            ({"inputs": {"recipe": {}}, "callback": "x"}, "does not take"),
            ({"inputs": {"recipe": {}}, "response": "raw"}, "response is document"),
            ({"inputs": {"recipe": {}}, "response": None}, "response is document"),
            ({"inputs": {"recipe": {}}, "outputs": []}, "outputs names"),
            ({"inputs": {"recipe": {}}, "outputs": {"other": {}}}, "outputs names"),
            ({"inputs": {"recipe": {}}, "outputs": {"result": {"transmissionMode": "value"}}}, "by reference"),
            ({"inputs": {"recipe": {}}, "outputs": {"result": {"format": {"mediaType": "image/png"}}}}, "only transmissionMode"),
            ({"inputs": {"recipe": {}}, "outputs": {"result": "x"}}, "only transmissionMode"),
        ],
    )  # fmt: skip
    async def test_the_envelope_holds_what_the_platform_can_honour_and_nothing_else(
        self, rig: Rig, document: Any, fragment: str
    ) -> None:
        response = await rig.client.post(EXECUTION, json=document)
        assert fragment in problem(response, 400)["detail"]
        untouched(rig)

    @pytest.mark.parametrize(
        "raw",
        [
            b"",
            b"not json",
            b"[]",
            b'"text"',
            b"7",
            b"null",
            b'{"inputs": {"recipe": {}}, "inputs": {"recipe": {}}}',
            b'{"inputs": {"recipe": {"recipe_version": NaN}}}',
            b'{"inputs": {"recipe": {"recipe_version": 1e999}}}',
            b'{"inputs": {"recipe": {"recipe_version": 9007199254740993}}}',
            b"\xff\xfe",
            b'{"inputs": {"recipe": {"recipe_version": 1, "x": "\\ud800"}}}',
        ],
    )
    async def test_a_body_that_is_not_a_json_object_is_a_400(self, rig: Rig, raw: bytes) -> None:
        response = await rig.client.post(EXECUTION, content=raw, headers={"Content-Type": "application/json"})
        problem(response, 400)
        untouched(rig)

    async def test_a_refusal_of_the_json_does_not_repeat_what_was_sent(self, rig: Rig) -> None:
        raw = b'{"inputs": {"recipe": {"coordinates-47.123456": 1, "coordinates-47.123456": 2}}}'
        response = await rig.client.post(EXECUTION, content=raw, headers={"Content-Type": "application/json"})
        assert "duplicate key" in problem(response, 400)["detail"]

    async def test_a_recipe_that_already_has_addresses_is_not_an_order(self, rig: Rig) -> None:
        document = order()
        document["inputs"][0]["resolved"] = []
        document["recipe_id"] = "A" * 22
        response = await place(rig, document)
        problem(response, 400)
        untouched(rig)

    @pytest.mark.parametrize("content_type", ["text/plain", "application/x-www-form-urlencoded", "", "image/png"])
    async def test_a_body_that_is_not_json_by_its_type_is_a_415(self, rig: Rig, content_type: str) -> None:
        response = await rig.client.post(
            EXECUTION, content=json.dumps(envelope()), headers={"Content-Type": content_type}
        )
        problem(response, 415)
        untouched(rig)

    async def test_a_json_type_with_a_charset_is_fine(self, rig: Rig) -> None:
        response = await rig.client.post(
            EXECUTION, content=json.dumps(envelope()), headers={"Content-Type": "application/json; charset=utf-8"}
        )
        assert response.status_code == 201

    async def test_a_body_over_the_cap_is_a_413_whether_or_not_it_says_how_long_it_is(self, rig: Rig) -> None:
        big = b'{"inputs": {"recipe": {"x": "' + b"a" * MAX_BODY_BYTES + b'"}}}'
        sized = await rig.client.post(EXECUTION, content=big, headers={"Content-Type": "application/json"})
        problem(sized, 413)

        async def chunks():  # no Content-Length: the cap counts what arrives
            for start in range(0, len(big), 65536):
                yield big[start : start + 65536]

        streamed = await rig.client.post(EXECUTION, content=chunks(), headers={"Content-Type": "application/json"})
        problem(streamed, 413)
        untouched(rig)

    async def test_the_cap_is_the_size_of_an_aoi_file(self) -> None:
        from earthx.access.aoi_upload import MAX_UPLOAD_BYTES

        assert MAX_BODY_BYTES == MAX_UPLOAD_BYTES

    async def test_another_process_is_not_executed(self, rig: Rig) -> None:
        response = await rig.client.post("/processing/processes/other/execution", json=envelope())
        assert problem(response, 404)["type"].endswith("/no-such-process")
        untouched(rig)

    @pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
    async def test_the_execution_takes_post_only(self, rig: Rig, method: str) -> None:
        assert (await rig.client.request(method, EXECUTION)).status_code == 405

    async def test_there_is_no_synchronous_execution_and_no_job_list(self, rig: Rig) -> None:
        assert (await rig.client.get("/processing/jobs", follow_redirects=True)).status_code == 404
        assert (await rig.client.get(EXECUTION)).status_code == 405


class TestWhatTheOrderMayNotBe:
    """What `accept_order` turns away, as the API says it (M4-07b stages, one status each)."""

    async def refused(self, rig: Rig, document: dict[str, Any], status: int, stage: str) -> dict[str, Any]:
        response = await place(rig, document)
        body = problem(response, status)
        assert body["type"] == f"urn:earthx:order-refused:{stage}"
        assert (count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (0, 0)
        return body

    async def test_an_unknown_dataset_is_a_422(self, rig: Rig) -> None:
        await self.refused(rig, order("no-such-dataset"), 422, "dataset")

    async def test_an_unknown_operator_is_a_422(self, rig: Rig) -> None:
        step = {"op": "no_such_operator", "op_version": 1, "params": {}}
        await self.refused(rig, order(steps=[step]), 422, "order")

    async def test_an_operator_in_a_version_the_platform_does_not_run_is_a_422(self, rig: Rig) -> None:
        step = {**SCALE_STEP, "op_version": 99}
        await self.refused(rig, order(steps=[step]), 422, "order")

    async def test_parameters_the_operator_does_not_take_are_a_422(self, rig: Rig) -> None:
        step = {"op": "scale", "op_version": 1, "params": {"factor": "2", "extra": 1}}
        body = await self.refused(rig, order(steps=[step]), 422, "order")
        assert "parameters of step 0 (scale)" in body["detail"], "it says which step, and not what was sent"
        assert '"2"' not in body["detail"], "what was sent is not repeated"

    async def test_an_export_with_steps_is_refused(self, rig: Rig) -> None:
        await self.refused(rig, order(output=CROP), 422, "order")

    async def test_an_unknown_item_is_a_422_that_names_it(self, rig: Rig) -> None:
        body = await self.refused(rig, order(groups=(("NO_SUCH_ITEM",),)), 422, "items")
        assert "NO_SUCH_ITEM" in body["detail"]

    async def test_an_area_that_touches_no_item_is_a_422_and_does_not_repeat_it(self, rig: Rig) -> None:
        far = {
            "type": "Polygon",
            "coordinates": [[[100.123456, 10.0], [100.223456, 10.0], [100.223456, 10.1], [100.123456, 10.0]]],
        }
        body = await self.refused(rig, order(aoi=far), 422, "aoi")
        assert "100.123456" not in json.dumps(body)

    async def test_more_items_than_an_order_may_name_are_a_413(self, rig: Rig) -> None:
        # The guard of adr/0032 §10.3 (2000), no longer the 25 of M4-07b.
        ids = tuple(f"S2_{n}" for n in range(MAX_ORDER_ITEMS + 1))
        await self.refused(rig, order(groups=((*ids,),)), 413, "size")
        assert rig.source.calls == [], "no item was fetched for an order that is too big"

    async def test_an_unknown_band_is_a_422(self, rig: Rig) -> None:
        body = await self.refused(rig, order(assets=("no_such_asset",)), 422, "applicable")
        assert "no_such_asset" in body["detail"]

    async def test_an_unknown_asset_of_an_export_is_a_422(self, rig: Rig) -> None:
        await self.refused(rig, order(assets=("no_such_asset",), steps=[], output=CROP), 422, "resolve")

    async def test_a_dataset_whose_licence_does_not_reach_processing_is_a_403(self, rig: Rig) -> None:
        S2 = REGISTRY.get("sentinel-2-c1-l2a")
        from dataclasses import replace

        display = replace(S2, license=replace(S2.license, tier=LicenseTier.DISPLAY))
        registry = DatasetRegistry((display,))
        api = replace_api(rig.api, registry=registry)
        async with client_for(api) as client:
            response = await client.post(EXECUTION, json=envelope())
        assert problem(response, 403)["type"] == "urn:earthx:order-refused:license"

    async def test_several_groups_are_not_a_raster_job_and_do_not_wait_in_the_queue(self, rig: Rig) -> None:
        rig.source.items[("sentinel-2-c1-l2a", "S2_B")] = s2_item("S2_B", NEAR)
        response = await place(rig, order(groups=(("S2_A",), ("S2_B",))))
        body = problem(response, 422)
        assert body["type"] == "urn:earthx:order-refused:order" and "one group" in body["detail"]
        assert (count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (0, 0)

    async def test_an_item_of_the_source_that_points_elsewhere_is_a_502_without_the_address(self, rig: Rig) -> None:
        item = s2_item()
        item["assets"]["red"]["href"] = "https://evil.example.invalid/steal.tif"
        rig.source.items[("sentinel-2-c1-l2a", "S2_A")] = item
        response = await place(rig)
        problem(response, 502)
        assert "evil.example" not in response.text
        assert count(rig.db, "earthx_job") == 0

    async def test_a_refusal_never_repeats_the_area(self, rig: Rig) -> None:
        response = await place(rig, order(assets=("no_such_asset",)))
        assert "47.01" not in response.text and "9.01" not in response.text

    async def test_a_band_the_item_does_not_describe_is_a_422_and_not_in_the_queue(self, rig: Rig) -> None:
        # The check at acceptance cannot tell where an asset has no band description; the time limit of
        # the run is the first place that can, and it used to end as a 500.
        item = s2_item()
        item["assets"]["red"].pop("raster:bands")
        item["assets"]["red"]["gsd"] = 10  # the pixel size was in the band description; the estimate needs it
        rig.source.items[("sentinel-2-c1-l2a", "S2_A")] = item
        step = {"op": "band_math", "op_version": 2, "params": {"expression": "red_2 + 1", "name": "Plus"}}
        async with client_for(replace_api(rig.api, operators=REAL_OPERATORS)) as client:
            response = await client.post(EXECUTION, json=envelope(order(steps=[step], bands=["Plus"])))
        body = problem(response, 422)
        assert body["type"] == "urn:earthx:order-refused:applicable" and "red_2" in body["detail"]
        assert (count(rig.db, "earthx_recipe"), count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (0, 0, 0)


def replace_api(api: JobApi, **changes: Any) -> JobApi:
    from dataclasses import replace

    return replace(api, **changes)


def client_for(api: JobApi) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=build_app(api)), base_url="http://test")


class TestTheQueueIsNotThere:
    async def test_an_unreachable_database_is_a_503_that_names_nothing(self, rig: Rig) -> None:
        dead = ConnectionPool(
            conninfo="host=127.0.0.1 port=1 dbname=x user=x password=secret-password",
            min_size=0,
            max_size=1,
            timeout=1,
            open=False,
        )
        dead.open(wait=False)
        try:
            api = replace_api(rig.api, pool=dead, events=JobEvents(dead))
            async with client_for(api) as client:
                for method, path in (
                    ("GET", "/processing/jobs/" + "A" * 22),
                    ("DELETE", "/processing/jobs/" + "A" * 22),
                    ("POST", EXECUTION),
                ):
                    kwargs = {"json": envelope()} if method == "POST" else {}
                    response = await client.request(method, path, **kwargs)
                    assert response.status_code == 503, path
                    assert response.headers["retry-after"] == "5"
                    assert "secret-password" not in response.text and "127.0.0.1" not in response.text
        finally:
            dead.close()


class TestTheProgressHubIsNotThere:
    async def test_a_hub_that_cannot_reach_the_database_is_a_503_before_the_stream_starts(self, rig: Rig) -> None:
        dead = ConnectionPool(
            conninfo="host=127.0.0.1 port=1 dbname=x user=x password=secret-password",
            min_size=0,
            max_size=1,
            timeout=1,
            open=False,
        )
        dead.open(wait=False)
        job_id = await placed(rig)
        try:
            api = replace_api(rig.api, events=JobEvents(dead))
            async with client_for(api) as client:
                response = await client.get(f"/processing/jobs/{job_id}/events")
            assert response.status_code == 503 and response.headers["retry-after"] == "5"
            assert "secret-password" not in response.text
        finally:
            dead.close()


class TestStatus:
    async def test_the_states_of_a_job(self, rig: Rig) -> None:
        job_id = await placed(rig)
        url = f"/processing/jobs/{job_id}"
        waiting = (await rig.client.get(url)).json()
        assert (waiting["status"], waiting["progress"], waiting["message"]) == (
            "accepted",
            0,
            "The job is waiting for a worker.",
        )
        rig.db.execute("UPDATE public.earthx_run SET status = 'running', progress = 42, started_at = clock_timestamp()")
        running = (await rig.client.get(url)).json()
        assert (running["status"], running["progress"], running["message"]) == ("running", 42, "The job is running.")
        assert "started" in running and "finished" not in running
        finish(rig.db, job_id)
        done = (await rig.client.get(url)).json()
        assert (done["status"], done["progress"]) == ("successful", 100)
        assert done["finished"].startswith("2026-03-05T10:00:00")
        rels = {link["rel"] for link in done["links"]}
        assert "http://www.opengis.net/def/rel/ogc/1.0/results" in rels and "monitor" not in rels

    async def test_a_failed_job_names_the_kind_and_no_text_of_the_failure(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id, status="failed", kind="source_timeout")
        body = (await rig.client.get(f"/processing/jobs/{job_id}")).json()
        assert (body["status"], body["message"]) == ("failed", "The source did not answer in time")
        assert "result" not in json.dumps(body["links"])

    async def test_it_has_no_hash_no_run_no_area_no_address_and_no_result_id(self, rig: Rig) -> None:
        job_id = await placed(rig)
        result_id = finish(rig.db, job_id)
        text = (await rig.client.get(f"/processing/jobs/{job_id}")).text
        for forbidden in ("c1:", S2_HOST, result_id, "run_id", "cache_key", "hosts"):
            assert forbidden not in text
        assert not AOI_COORDINATE.search(text)

    @pytest.mark.parametrize("created", ["2026-10-30 17:19:09.012345+00", "2026-10-30 17:19:47.019999+00"])
    async def test_a_timestamp_that_contains_a_coordinate_of_the_area_is_not_the_area(
        self, rig: Rig, created: str
    ) -> None:
        """The seconds of ``created`` with a fraction of .01… read like the AOI's corner (9.01 N, 47.01 E) as plain text.

        The check above once looked for the substrings; one run in about 300 hit a clock reading like this and failed.
        """
        job_id = await placed(rig)
        finish(rig.db, job_id)
        rig.db.execute("UPDATE public.earthx_job SET created_at = %s WHERE job_id = %s", (created, job_id))
        text = (await rig.client.get(f"/processing/jobs/{job_id}")).text
        assert any(coordinate in text for coordinate in ("9.01", "47.01"))  # the old check would have failed here
        assert not AOI_COORDINATE.search(text)

    @pytest.mark.parametrize("leak", ['"bbox": [9.0, 47.0, 9.01, 47.01]', "POLYGON((9.01 47.01))", "[9.01,47.01]"])
    def test_the_check_still_finds_a_coordinate_that_stands_alone(self, leak: str) -> None:
        assert AOI_COORDINATE.search(leak)

    async def test_looking_at_a_job_changes_no_row(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)
        snapshot = """
            SELECT 'recipe', xmin::text, recipe_id FROM public.earthx_recipe
            UNION ALL SELECT 'run', xmin::text, run_id::text FROM public.earthx_run
            UNION ALL SELECT 'job', xmin::text, job_id FROM public.earthx_job
            ORDER BY 1, 3
        """
        before = rig.db.execute(snapshot).fetchall()
        for path in ("", "/results", "/results/result.tif", "/results/recipe.json"):
            await rig.client.get(f"/processing/jobs/{job_id}{path}")
        assert rig.db.execute(snapshot).fetchall() == before


NO_JOB_ROUTES = [
    ("GET", ""),
    ("DELETE", ""),
    ("GET", "/results"),
    ("GET", "/results/result.tif"),
    ("GET", "/results/mask.tif"),
    ("GET", "/results/recipe.json"),
    ("GET", "/events"),
    ("POST", "/restore"),
]
MALFORMED = [
    "short",
    "A" * 21,
    "A" * 23,
    "A" * 21 + "=",
    "A" * 21 + ".",
    "%2e%2e",
    "a b",
    "A" * 22 + "%00",
    "A" * 22 + "%0A",
    "é" * 22,
]


class TestAJobThatIsNotThere:
    """§8 point 9: a foreign, malformed, dismissed or expired identifier is a 404, whatever the route."""

    def check(self, response: httpx.Response) -> None:
        body = problem(response, 404)
        assert body["type"].endswith("/no-such-job")
        assert body["detail"] == "there is no such job"

    @pytest.mark.parametrize(("method", "tail"), NO_JOB_ROUTES)
    async def test_an_unknown_identifier(self, rig: Rig, method: str, tail: str) -> None:
        self.check(await rig.client.request(method, f"/processing/jobs/{'A' * 22}{tail}"))

    @pytest.mark.parametrize("bad", MALFORMED)
    @pytest.mark.parametrize(("method", "tail"), NO_JOB_ROUTES)
    async def test_a_malformed_identifier(self, rig: Rig, bad: str, method: str, tail: str) -> None:
        self.check(await rig.client.request(method, f"/processing/jobs/{bad}{tail}"))

    @pytest.mark.parametrize(("method", "tail"), NO_JOB_ROUTES)
    async def test_a_dismissed_job(self, rig: Rig, method: str, tail: str) -> None:
        job_id = await placed(rig)
        assert (await rig.client.delete(f"/processing/jobs/{job_id}")).status_code == 200
        self.check(await rig.client.request(method, f"/processing/jobs/{job_id}{tail}"))

    @pytest.mark.parametrize(("method", "tail"), [route for route in NO_JOB_ROUTES if "results/" not in route[1]])
    async def test_an_expired_job(self, rig: Rig, method: str, tail: str) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id, expires="-1 hour")
        self.check(await rig.client.request(method, f"/processing/jobs/{job_id}{tail}"))

    async def test_nobody_can_tell_never_from_dismissed_from_expired(self, rig: Rig) -> None:
        dismissed, expired = await placed(rig, order(assets=("red",))), await placed(rig)
        await rig.client.delete(f"/processing/jobs/{dismissed}")
        finish(rig.db, expired, expires="-1 hour")
        bodies = {
            (await rig.client.get(f"/processing/jobs/{job_id}")).text for job_id in ("A" * 22, dismissed, expired)
        }
        assert len(bodies) == 1

    async def test_a_name_the_job_does_not_have_is_a_404_for_a_job_that_exists(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)
        for name in (
            "other.tif",
            "RESULT.TIF",
            "..%2Fresult.tif",
            "result.tif%00",
            "recipe.json.bak",
            "citation.bib",
        ):
            response = await rig.client.get(f"/processing/jobs/{job_id}/results/{name}")
            assert response.status_code == 404, name


class TestResults:
    async def test_a_job_that_waits_or_runs_has_no_result_yet(self, rig: Rig) -> None:
        job_id = await placed(rig)
        for state in ("accepted", "running"):
            rig.db.execute("UPDATE public.earthx_run SET status = %s", (state,))
            response = await rig.client.get(f"/processing/jobs/{job_id}/results")
            assert problem(response, 404)["type"].endswith("/result-not-ready")
            link = await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif")
            assert problem(link, 404)["type"].endswith("/result-not-ready")

    @pytest.mark.parametrize("kind", sorted(_FAILURES))
    async def test_a_failed_job_answers_with_the_status_of_its_kind(self, rig: Rig, kind: str) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id, status="failed", kind=kind)
        for tail in ("/results", "/results/result.tif", "/results/recipe.json"):
            response = await rig.client.get(f"/processing/jobs/{job_id}{tail}")
            body = problem(response, _FAILURES[kind][0])
            assert body["type"] == f"urn:earthx:job-failed:{kind}" and body["title"] == _FAILURES[kind][1]
            assert body["detail"] == "the job failed; no result exists"

    def test_the_statuses_are_the_ones_the_plan_chose(self) -> None:
        expected = {
            422: {"recipe_invalid", "unsupported_recipe", "scaling_mismatch", "grid_mismatch", "aoi_outside_inputs",
                  "pass_slice_missing", "pass_slices_overlap", "pass_slices_misaligned", "pass_no_line_times"},
            502: {"source_4xx", "source_changed", "source_429", "source_5xx", "source_unreachable", "source_read_failed", "source_georeference",
                  "rejected"},
            504: {"source_timeout"},
            500: {"out_of_memory", "child_crashed", "runtime_exceeded", "upload_failed", "lease_lost", "cancelled", "unknown",
                  "disk_space"},
        }  # fmt: skip
        assert {code: {k for k, (c, _) in _FAILURES.items() if c == code} for code in expected} == expected

    @pytest.mark.parametrize("kind", ["weird", "", "source_timeout; drop table", None])
    async def test_a_kind_nobody_knows_is_a_500_named_unknown_and_not_repeated(
        self, rig: Rig, kind: str | None
    ) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id, status="failed", kind=kind)
        response = await rig.client.get(f"/processing/jobs/{job_id}/results")
        body = problem(response, 500)
        assert body["type"] == "urn:earthx:job-failed:unknown"
        if kind:
            assert kind not in response.text

    async def test_a_finished_job_has_links_to_api_and_never_to_the_store(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)
        response = await rig.client.get(f"/processing/jobs/{job_id}/results")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        body = response.json()
        assert list(body) == ["result", "mask", "recipe", "methods", "tiles"]
        base = f"/processing/jobs/{job_id}/results/"
        assert [body[key]["href"] for key in ("result", "mask", "recipe")] == [
            base + "result.tif",
            base + "mask.tif",
            base + "recipe.json",
        ]
        assert body["result"]["type"] == "image/tiff; application=geotiff; profile=cloud-optimized"
        assert (body["result"]["length"], body["result"]["width"], body["result"]["height"]) == (12345, 64, 48)
        assert body["result"]["properties"]["proj:code"] == "EPSG:32632"
        for forbidden in ("localhost:3900", "objectstore", "X-Amz", "earthx/results", "c1:", "9.01"):
            assert forbidden not in response.text

    async def test_the_result_id_is_in_the_tiles_link_and_nowhere_else(self, rig: Rig) -> None:
        """M4-13c-5: the tiler reads a result by its id alone, so the link that leads there names it."""
        job_id = await placed(rig)
        result_id = finish(rig.db, job_id)
        response = await rig.client.get(f"/processing/jobs/{job_id}/results")
        tiles = response.json()["tiles"]
        assert tiles == {
            "href": f"/results/{result_id}/WebMercatorQuad/tilejson.json",
            "type": "application/json",
            "title": "The result as map tiles (TileJSON), served by the tiler",
        }
        assert response.text.count(result_id) == 1

    async def test_the_tiles_link_is_absolute_under_the_configured_tiler(self, rig: Rig) -> None:
        """NM4-03: a client without the frontend's proxy finds the tiler; the base is configuration, not the request."""
        job_id = await placed(rig)
        result_id = finish(rig.db, job_id)
        tiler = "https://tiles.example.test"
        async with client_for(replace_api(rig.api, tiler_base=tiler)) as client:
            response = await client.get(f"/processing/jobs/{job_id}/results")
            forged = await client.get(
                f"/processing/jobs/{job_id}/results",
                headers={"Host": "evil.example", "X-Forwarded-Host": "evil.example", "Forwarded": "host=evil.example"},
            )
        expected = f"{tiler}/results/{result_id}/WebMercatorQuad/tilejson.json"
        assert response.json()["tiles"]["href"] == expected
        assert forged.json()["tiles"]["href"] == expected
        assert "evil.example" not in forged.text

    async def test_without_a_configured_tiler_the_link_stays_a_path(self, rig: Rig) -> None:
        job_id = await placed(rig)
        result_id = finish(rig.db, job_id)
        response = await rig.client.get(f"/processing/jobs/{job_id}/results", headers={"Host": "evil.example"})
        assert response.json()["tiles"]["href"] == f"/results/{result_id}/WebMercatorQuad/tilejson.json"
        assert "evil.example" not in response.text

    async def test_the_tiles_link_is_not_a_file_to_fetch_from_here(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)
        response = await rig.client.get(f"/processing/jobs/{job_id}/results/tilejson.json")
        assert response.status_code == 404

    async def test_the_links_name_what_the_store_holds_and_what_api_builds(self) -> None:
        assert LINK_NAMES == ("result.tif", "mask.tif", "export.zip", "result.zip", "recipe.json", "methods.txt")


def signed(response: httpx.Response) -> tuple[str, dict[str, list[str]]]:
    assert response.status_code == 303, response.text
    parts = urlsplit(response.headers["location"])
    return parts.path, parse_qs(parts.query)


class TestResultLinks:
    async def test_a_link_is_a_303_to_a_url_signed_just_now(self, rig: Rig) -> None:
        job_id = await placed(rig)
        result_id = finish(rig.db, job_id)
        response = await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif")
        path, query = signed(response)
        assert response.headers["cache-control"] == "no-store" and response.content == b""
        assert response.headers["location"].startswith("http://localhost:3900/earthx/results/")
        assert path == f"/earthx/results/{result_id}/result.tif"
        assert int(query["X-Amz-Expires"][0]) == 900
        assert "sentinel-2-c1-l2a_scale_20260601.tif" in query["response-content-disposition"][0]
        again = await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif")
        assert again.status_code == 303, "the link stays good, and each call signs afresh"

    async def test_the_mask_is_the_other_file_under_the_same_prefix(self, rig: Rig) -> None:
        job_id = await placed(rig)
        result_id = finish(rig.db, job_id)
        path, query = signed(await rig.client.get(f"/processing/jobs/{job_id}/results/mask.tif"))
        assert path == f"/earthx/results/{result_id}/mask.tif"
        assert "sentinel-2-c1-l2a_scale_20260601_mask.tif" in query["response-content-disposition"][0]

    async def test_the_url_never_lives_past_the_end_of_the_result(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id, expires="5 minutes")
        _, query = signed(await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif"))
        assert 290 <= int(query["X-Amz-Expires"][0]) <= 300

    @pytest.mark.parametrize("expires", ["59 seconds", "10 seconds", "0 seconds", "-1 second", "-6 days"])
    async def test_a_result_with_less_than_a_minute_left_or_none_is_a_410(self, rig: Rig, expires: str) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id, expires=expires)
        for tail in ("result.tif", "mask.tif", "recipe.json"):
            response = await rig.client.get(f"/processing/jobs/{job_id}/results/{tail}")
            body = problem(response, 410)
            assert body["type"] == "urn:earthx:gone" and response.headers["cache-control"] == "no-store"
            assert "location" not in response.headers

    @pytest.mark.parametrize("state", ["failed", "accepted", "running"])
    async def test_a_job_that_did_not_succeed_is_gone_at_the_end_of_its_life_not_failed_again(
        self, rig: Rig, state: str
    ) -> None:
        job_id = await placed(rig)
        if state == "failed":
            finish(rig.db, job_id, status="failed", kind="source_5xx", expires="-1 hour")
        else:
            rig.db.execute(
                "UPDATE public.earthx_run SET status = %s, expires_at = clock_timestamp() - interval '1 hour'", (state,)
            )
        for tail in ("result.tif", "mask.tif", "recipe.json"):
            response = await rig.client.get(f"/processing/jobs/{job_id}/results/{tail}")
            assert problem(response, 410)["type"] == "urn:earthx:gone"
        assert (await rig.client.get(f"/processing/jobs/{job_id}")).status_code == 404

    async def test_a_result_with_more_than_a_minute_left_is_still_linked(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id, expires="90 seconds")
        _, query = signed(await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif"))
        assert int(query["X-Amz-Expires"][0]) <= 90

    async def test_the_name_comes_from_dataset_operators_and_date_and_nothing_else(self, rig: Rig) -> None:
        plain = await placed(rig, order(steps=[]))
        scaled = await placed(rig)
        finish(rig.db, plain)
        finish(rig.db, scaled)
        for job_id, expected in (
            (plain, "sentinel-2-c1-l2a_export_20260601.tif"),
            (scaled, "sentinel-2-c1-l2a_scale_20260601.tif"),
        ):
            _, query = signed(await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif"))
            assert query["response-content-disposition"] == [f'attachment; filename="{expected}"']

    async def test_the_name_has_no_area_hash_job_or_result_identifier(self, rig: Rig) -> None:
        job_id = await placed(rig)
        result_id = finish(rig.db, job_id)
        response = await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif")
        disposition = signed(response)[1]["response-content-disposition"][0]
        for forbidden in (job_id, result_id, "c1:", "9.0", "47.0"):
            assert forbidden not in disposition

    async def test_a_link_is_a_hit_for_the_job_that_placed_it_only_by_its_own_identifier(self, rig: Rig) -> None:
        first = await placed(rig)
        finish(rig.db, first)
        second = (await place(rig)).json()["jobID"]
        a = signed(await rig.client.get(f"/processing/jobs/{first}/results/result.tif"))[0]
        b = signed(await rig.client.get(f"/processing/jobs/{second}/results/result.tif"))[0]
        assert a == b, "a cache hit serves the run's result"
        assert first not in a and second not in a, "and the prefix names neither job"


class TestRecipeJson:
    async def fetched(self, rig: Rig, job_id: str) -> tuple[httpx.Response, dict[str, Any]]:
        response = await rig.client.get(f"/processing/jobs/{job_id}/results/recipe.json")
        assert response.status_code == 200, response.text
        return response, json.loads(response.content)

    async def test_it_is_the_jobs_own_recipe_with_the_provenance_of_the_run(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)
        response, document = await self.fetched(rig, job_id)
        recipe_id = (await rig.client.get(f"/processing/jobs/{job_id}")).json()["recipeID"]
        assert response.headers["content-type"] == "application/json"
        assert response.headers["cache-control"] == "no-store"
        assert (
            response.headers["content-disposition"]
            == 'attachment; filename="sentinel-2-c1-l2a_scale_20260601_recipe.json"'
        )
        assert document["recipe_id"] == recipe_id
        assert document["steps"] == [SCALE_STEP | {"params": {"factor": 2.0, "label": None}}]
        assert document["inputs"][0]["groups"] == [["S2_A"]]
        provenance = document["provenance"]
        assert (provenance["execution"], provenance["kind"], provenance["self_attested"]) == ("cloud", "job", False)
        assert provenance["engine"] == RESULT["engine"] and provenance["scaling"] == RESULT["scaling"]
        assert provenance["finished"].startswith("2026-03-05T10:00:00")
        assert provenance["started"].startswith("2026-03-05T09:59:00")
        assert provenance["attribution"] and "2026" in provenance["attribution"][0]
        assert provenance["runner_version"] is None

    async def test_it_has_no_hash(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)
        text = (await self.fetched(rig, job_id))[0].text
        assert "c1:" not in text and not re.search(r"[0-9a-f]{64}", text)
        assert "hash" not in text.lower() and "cache_key" not in text

    async def test_it_is_written_the_way_the_crops_file_is(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)
        text = (await self.fetched(rig, job_id))[0].text
        assert text.endswith("\n") and text.startswith('{\n  "aoi"'), "two spaces, keys sorted"

    async def test_two_equal_orders_share_a_run_and_each_file_holds_its_own_recipe_id(self, rig: Rig) -> None:
        first = (await place(rig)).json()
        second = (await place(rig)).json()
        finish(rig.db, first["jobID"])
        one = (await self.fetched(rig, first["jobID"]))[1]
        two = (await self.fetched(rig, second["jobID"]))[1]
        assert one["recipe_id"] == first["recipeID"] and two["recipe_id"] == second["recipeID"]
        assert first["recipeID"] not in json.dumps(two) and second["recipeID"] not in json.dumps(one)

    async def test_a_cache_hit_shows_the_run_that_computed_it_and_still_its_own_recipe_id(self, rig: Rig) -> None:
        first = await placed(rig)
        finish(rig.db, first)
        second = (await place(rig)).json()
        document = (await self.fetched(rig, second["jobID"]))[1]
        assert document["recipe_id"] == second["recipeID"]
        assert document["provenance"]["finished"].startswith("2026-03-05T10:00:00")

    async def test_a_dataset_the_registry_no_longer_knows_still_gives_the_file_without_an_attribution(
        self, rig: Rig
    ) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)
        api = replace_api(rig.api, registry=DatasetRegistry((DEM,)))
        async with client_for(api) as client:
            response = await client.get(f"/processing/jobs/{job_id}/results/recipe.json")
        assert response.status_code == 200 and response.json()["provenance"]["attribution"] == []


class TestDismissing:
    async def test_a_waiting_job_is_dismissed_at_once_and_is_gone_afterwards(self, rig: Rig) -> None:
        job_id = await placed(rig)
        response = await rig.client.delete(f"/processing/jobs/{job_id}")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert (response.json()["status"], response.json()["jobID"]) == ("dismissed", job_id)
        assert rig.db.execute("SELECT status FROM public.earthx_run").fetchone() == ("dismissed",)
        assert (await rig.client.get(f"/processing/jobs/{job_id}")).status_code == 404
        assert (await rig.client.delete(f"/processing/jobs/{job_id}")).status_code == 404

    async def test_a_running_job_is_asked_to_stop(self, rig: Rig) -> None:
        job_id = await placed(rig)
        rig.db.execute("UPDATE public.earthx_run SET status = 'running'")
        assert (await rig.client.delete(f"/processing/jobs/{job_id}")).json()["status"] == "dismissed"
        assert rig.db.execute("SELECT status, cancel_requested FROM public.earthx_run").fetchone() == ("running", True)

    async def test_dismissing_one_of_two_equal_orders_lets_the_other_run(self, rig: Rig) -> None:
        first, second = await placed(rig), await placed(rig)
        rig.db.execute("UPDATE public.earthx_run SET status = 'running'")
        assert (await rig.client.delete(f"/processing/jobs/{first}")).status_code == 200
        assert rig.db.execute("SELECT cancel_requested FROM public.earthx_run").fetchone() == (False,)
        assert (await rig.client.get(f"/processing/jobs/{second}")).json()["status"] == "running"
        assert (await rig.client.delete(f"/processing/jobs/{second}")).status_code == 200
        assert rig.db.execute("SELECT cancel_requested FROM public.earthx_run").fetchone() == (True,)

    async def test_dismissing_a_finished_job_keeps_the_result_another_job_may_be_served_from(self, rig: Rig) -> None:
        """adr/0015 §13, decided with M4-08a F5: the result stays until it expires."""
        first = await placed(rig)
        result_id = finish(rig.db, first)
        second = (await place(rig)).json()["jobID"]
        assert (await rig.client.delete(f"/processing/jobs/{first}")).json()["status"] == "dismissed"
        assert rig.db.execute("SELECT status, result_id FROM public.earthx_run").fetchone() == ("successful", result_id)
        path, _ = signed(await rig.client.get(f"/processing/jobs/{second}/results/result.tif"))
        assert path == f"/earthx/results/{result_id}/result.tif"
        assert (await rig.client.get(f"/processing/jobs/{first}/results/result.tif")).status_code == 404

    async def test_nobody_dismisses_a_job_by_knowing_the_same_order(self, rig: Rig) -> None:
        mine, other = await placed(rig), await placed(rig)
        await rig.client.delete(f"/processing/jobs/{other}")
        assert (await rig.client.get(f"/processing/jobs/{mine}")).json()["status"] == "accepted"


class TestDeleting:
    """NM4-27: a finished job is deleted with a day to restore it; until then it is a 404 everywhere."""

    async def finished(self, rig: Rig, expires: str = "6 days") -> tuple[str, str]:
        job_id = await placed(rig)
        return job_id, finish(rig.db, job_id, expires=expires)

    async def test_it_answers_dismissed_with_the_end_of_the_term_as_expiry(self, rig: Rig) -> None:
        job_id, result_id = await self.finished(rig)
        response = await rig.client.delete(f"/processing/jobs/{job_id}")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        body = response.json()
        assert (body["status"], body["jobID"]) == ("dismissed", job_id)
        left = datetime.fromisoformat(body["expires"]) - datetime.now(UTC)
        assert timedelta(hours=23, minutes=58) < left <= timedelta(days=1)
        assert result_id not in response.text
        assert rig.db.execute("SELECT status, result_id FROM public.earthx_run").fetchone() == ("successful", result_id)

    async def test_the_term_ends_with_the_job_when_that_comes_first(self, rig: Rig) -> None:
        job_id, _ = await self.finished(rig, expires="5 hours")
        body = (await rig.client.delete(f"/processing/jobs/{job_id}")).json()
        left = datetime.fromisoformat(body["expires"]) - datetime.now(UTC)
        assert timedelta(hours=4, minutes=58) < left <= timedelta(hours=5)

    async def test_a_failed_job_is_deleted_too(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id, status="failed", kind="source_4xx")
        assert (await rig.client.delete(f"/processing/jobs/{job_id}")).json()["status"] == "dismissed"
        assert rig.db.execute("SELECT deleted_until IS NOT NULL FROM public.earthx_job").fetchone() == (True,)

    @pytest.mark.parametrize(("method", "tail"), [route for route in NO_JOB_ROUTES if route[1] != "/restore"])
    async def test_within_the_term_every_route_is_the_404_of_a_job_that_is_not_there(
        self, rig: Rig, method: str, tail: str
    ) -> None:
        job_id, _ = await self.finished(rig)
        await rig.client.delete(f"/processing/jobs/{job_id}")
        deleted = await rig.client.request(method, f"/processing/jobs/{job_id}{tail}")
        unknown = await rig.client.request(method, f"/processing/jobs/{'A' * 22}{tail}")
        assert problem(deleted, 404)["type"].endswith("/no-such-job")
        assert deleted.text == unknown.text and job_id not in deleted.text

    async def test_deleting_twice_is_a_404_the_second_time_and_keeps_the_term(self, rig: Rig) -> None:
        job_id, _ = await self.finished(rig)
        await rig.client.delete(f"/processing/jobs/{job_id}")
        term = rig.db.execute("SELECT deleted_until FROM public.earthx_job").fetchone()
        assert (await rig.client.delete(f"/processing/jobs/{job_id}")).status_code == 404
        assert rig.db.execute("SELECT deleted_until FROM public.earthx_job").fetchone() == term

    async def test_the_result_the_job_leaves_still_serves_another_job(self, rig: Rig) -> None:
        first, result_id = await self.finished(rig)
        second = (await place(rig)).json()["jobID"]
        await rig.client.delete(f"/processing/jobs/{first}")
        path, _ = signed(await rig.client.get(f"/processing/jobs/{second}/results/result.tif"))
        assert path == f"/earthx/results/{result_id}/result.tif"

    async def test_an_order_placed_while_the_job_is_deleted_is_computed_again(self, rig: Rig) -> None:
        first, _ = await self.finished(rig)
        await rig.client.delete(f"/processing/jobs/{first}")
        second = (await place(rig)).json()
        assert second["status"] == "accepted"
        assert count(rig.db, "earthx_run") == 2

    async def test_an_order_placed_after_a_restore_is_a_hit_again(self, rig: Rig) -> None:
        first, _ = await self.finished(rig)
        await rig.client.delete(f"/processing/jobs/{first}")
        await rig.client.post(f"/processing/jobs/{first}/restore")
        assert (await place(rig)).json()["status"] == "successful"
        assert count(rig.db, "earthx_run") == 1

    async def test_a_waiting_or_running_job_is_cancelled_as_before(self, rig: Rig) -> None:
        job_id = await placed(rig)
        await rig.client.delete(f"/processing/jobs/{job_id}")
        assert rig.db.execute("SELECT deleted_until FROM public.earthx_job").fetchone() == (None,)
        assert rig.db.execute("SELECT status FROM public.earthx_run").fetchone() == ("dismissed",)


class TestRestoring:
    async def deleted(self, rig: Rig, expires: str = "6 days") -> tuple[str, str]:
        job_id = await placed(rig)
        result_id = finish(rig.db, job_id, expires=expires)
        await rig.client.delete(f"/processing/jobs/{job_id}")
        return job_id, result_id

    async def test_within_the_term_the_job_is_back_with_its_first_expiry(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id, expires="6 days")
        before = (await rig.client.get(f"/processing/jobs/{job_id}")).json()
        await rig.client.delete(f"/processing/jobs/{job_id}")
        response = await rig.client.post(f"/processing/jobs/{job_id}/restore")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json() == before and response.json()["status"] == "successful"
        assert (await rig.client.get(f"/processing/jobs/{job_id}")).json() == before

    async def test_its_downloads_work_again(self, rig: Rig) -> None:
        job_id, result_id = await self.deleted(rig)
        assert (await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif")).status_code == 404
        await rig.client.post(f"/processing/jobs/{job_id}/restore")
        path, _ = signed(await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif"))
        assert path == f"/earthx/results/{result_id}/result.tif"
        assert (await rig.client.get(f"/processing/jobs/{job_id}/results")).status_code == 200

    async def test_after_the_term_it_is_the_404_of_a_job_that_is_not_there(self, rig: Rig) -> None:
        job_id, _ = await self.deleted(rig)
        rig.db.execute("UPDATE public.earthx_job SET deleted_until = clock_timestamp() - interval '1 second'")
        response = await rig.client.post(f"/processing/jobs/{job_id}/restore")
        assert problem(response, 404)["type"].endswith("/no-such-job")
        assert (await rig.client.get(f"/processing/jobs/{job_id}")).status_code == 404

    async def test_once_the_job_has_expired_it_is_a_404_whatever_the_term(self, rig: Rig) -> None:
        job_id, _ = await self.deleted(rig, expires="2 hours")
        rig.db.execute("UPDATE public.earthx_run SET expires_at = clock_timestamp() - interval '1 minute'")
        assert (await rig.client.post(f"/processing/jobs/{job_id}/restore")).status_code == 404

    async def test_a_dismissed_job_is_not_restored(self, rig: Rig) -> None:
        job_id = await placed(rig)
        await rig.client.delete(f"/processing/jobs/{job_id}")
        assert (await rig.client.post(f"/processing/jobs/{job_id}/restore")).status_code == 404
        assert rig.db.execute("SELECT dismissed FROM public.earthx_job").fetchone() == (True,)

    async def test_restoring_a_job_that_is_not_deleted_does_no_harm(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)
        first = await rig.client.post(f"/processing/jobs/{job_id}/restore")
        assert first.status_code == 200 and (await rig.client.post(f"/processing/jobs/{job_id}/restore")).json() == first.json()

    async def test_nobody_can_tell_the_cases_apart(self, rig: Rig) -> None:
        past, dismissed = await self.deleted(rig), await placed(rig, order(assets=("red",)))
        rig.db.execute("UPDATE public.earthx_job SET deleted_until = clock_timestamp() - interval '1 second'")
        await rig.client.delete(f"/processing/jobs/{dismissed}")
        bodies = {
            (await rig.client.post(f"/processing/jobs/{job_id}/restore")).text
            for job_id in ("A" * 22, past[0], dismissed)
        }
        assert len(bodies) == 1

    @pytest.mark.parametrize("bad", MALFORMED)
    async def test_a_malformed_identifier_is_a_404_and_touches_nothing(self, rig: Rig, bad: str) -> None:
        job_id, _ = await self.deleted(rig)
        term = rig.db.execute("SELECT deleted_until FROM public.earthx_job").fetchone()
        assert (await rig.client.post(f"/processing/jobs/{bad}/restore")).status_code == 404
        assert rig.db.execute("SELECT deleted_until FROM public.earthx_job").fetchone() == term

    @pytest.mark.parametrize("method", ["GET", "PUT", "PATCH", "DELETE"])
    async def test_it_takes_post_only(self, rig: Rig, method: str) -> None:
        job_id, _ = await self.deleted(rig)
        response = await rig.client.request(method, f"/processing/jobs/{job_id}/restore")
        assert response.status_code in (404, 405)
        assert rig.db.execute("SELECT deleted_until IS NOT NULL FROM public.earthx_job").fetchone() == (True,)

    async def test_a_body_changes_nothing(self, rig: Rig) -> None:
        job_id, _ = await self.deleted(rig)
        response = await rig.client.post(f"/processing/jobs/{job_id}/restore", json={"jobID": "A" * 22})
        assert response.status_code == 200 and response.json()["jobID"] == job_id

    async def test_an_unreachable_database_is_a_503_that_names_nothing(self, rig: Rig) -> None:
        job_id, _ = await self.deleted(rig)
        rig.pool.close()
        rig.api.pool.timeout = 0.2
        response = await rig.client.post(f"/processing/jobs/{job_id}/restore")
        assert response.status_code == 503 and job_id not in response.text


class TestWhatLogsAndHeadersCarry:
    async def lifecycle(self, rig: Rig) -> tuple[str, str]:
        job_id = (await place(rig, order(steps=[]))).json()["jobID"]
        result_id = finish(rig.db, job_id)
        for tail in ("", "/results", "/results/result.tif", "/results/mask.tif", "/results/recipe.json"):
            await rig.client.get(f"/processing/jobs/{job_id}{tail}")
        await rig.client.delete(f"/processing/jobs/{job_id}")
        await rig.client.get(f"/processing/jobs/{job_id}")
        await rig.client.post(f"/processing/jobs/{job_id}/restore")
        await rig.client.delete(f"/processing/jobs/{job_id}")
        await rig.client.post(f"/processing/jobs/{job_id}/restore")
        return job_id, result_id

    async def test_the_access_log_names_the_route_and_never_the_job(
        self, rig: Rig, access_log_lines: list[str]
    ) -> None:
        job_id, result_id = await self.lifecycle(rig)
        assert not [line for line in access_log_lines if job_id in line or result_id in line]
        paths = {json.loads(line)["path"] for line in access_log_lines}
        assert "/processing/jobs/{jobID}" in paths and "/processing/jobs/{jobID}/results/result.tif" in paths
        assert "/processing/jobs/{jobID}/results/recipe.json" in paths
        assert "/processing/jobs/{jobID}/restore" in paths

    async def test_the_access_log_hides_whatever_stands_where_an_identifier_would(
        self, rig: Rig, access_log_lines: list[str]
    ) -> None:
        await rig.client.get("/processing/jobs/not-an-identifier-but-secret")
        assert not [line for line in access_log_lines if "secret" in line]

    async def test_no_log_line_names_the_job_the_area_the_source_or_a_hash(
        self, rig: Rig, caplog: pytest.LogCaptureFixture
    ) -> None:
        # The platform's own loggers: production sets `botocore` and `httpx`, which write signatures
        # and full URLs at lower levels, to WARNING (earthx.logging, adr/0015 §9.2).
        with caplog.at_level(logging.DEBUG, logger="earthx"):
            job_id, result_id = await self.lifecycle(rig)
        text = "\n".join(own_log_text(record) for record in caplog.records)
        assert caplog.records
        for forbidden in (job_id, result_id, "9.01", "47.01", S2_HOST, "c1:", "1220S2_A", "secret"):
            assert forbidden not in text, forbidden

    async def test_a_placed_job_is_logged_by_its_recipe_not_its_job(
        self, rig: Rig, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="earthx.api.processing"):
            body = (await place(rig)).json()
        record = next(r for r in caplog.records if r.getMessage() == "job placed")
        assert record.order_recipe_id == body["recipeID"] and body["jobID"] not in own_log_text(record)

    @pytest.mark.parametrize(
        "path",
        [
            f"/processing/jobs/{'A' * 22}",
            f"/processing/jobs/{'A' * 22}/results",
            f"/processing/jobs/{'A' * 22}/results/result.tif",
        ],
    )
    async def test_every_answer_under_jobs_is_no_store_even_a_404(self, rig: Rig, path: str) -> None:
        assert (await rig.client.get(path)).headers["cache-control"] == "no-store"

    async def test_the_documents_that_need_no_job_may_be_cached(self, rig: Rig) -> None:
        assert "cache-control" not in (await rig.client.get("/processing/conformance")).headers


class TestOtherDatasets:
    async def test_the_dem_job_carries_the_dem_in_its_file_name(self, rig: Rig) -> None:
        rig.source.items[("cop-dem-glo-30", "DEM_N47_E009")] = dem_item()
        job_id = await placed(rig, order("cop-dem-glo-30", (("DEM_N47_E009",),), ("data",)))
        finish(rig.db, job_id)
        _, query = signed(await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif"))
        assert "cop-dem-glo-30_scale_run20260305.tif" in query["response-content-disposition"][0]


class TestTheDayInTheName:
    """Otto, 14.10.2026: the scenes' day of acquisition, else the day of the run marked ``run``."""

    async def test_a_sentinel_job_is_named_by_the_day_of_its_scene_not_the_day_of_its_run(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)  # the run ended on 2026-03-05, the scene is of 2026-06-01
        base = f"/processing/jobs/{job_id}/results"
        names = {}
        for link in ("result.tif", "mask.tif"):
            _, query = signed(await rig.client.get(f"{base}/{link}"))
            names[link] = query["response-content-disposition"][0]
        recipe = (await rig.client.get(f"{base}/recipe.json")).headers["content-disposition"]
        assert "sentinel-2-c1-l2a_scale_20260601.tif" in names["result.tif"]
        assert "sentinel-2-c1-l2a_scale_20260601_mask.tif" in names["mask.tif"]
        assert "sentinel-2-c1-l2a_scale_20260601_recipe.json" in recipe
        assert "run" not in recipe and "20260305" not in recipe

    async def test_a_dem_job_has_no_day_of_a_scene_and_is_named_by_its_run(self, rig: Rig) -> None:
        rig.source.items[("cop-dem-glo-30", "DEM_N47_E009")] = dem_item()
        job_id = await placed(rig, order("cop-dem-glo-30", (("DEM_N47_E009",),), ("data",)))
        finish(rig.db, job_id)
        _, query = signed(await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif"))
        assert "cop-dem-glo-30_scale_run20260305.tif" in query["response-content-disposition"][0]

    async def test_the_day_of_the_scenes_is_kept_with_the_job_in_the_queue(self, rig: Rig) -> None:
        first = await placed(rig)
        finish(rig.db, first)
        row = rig.db.execute("SELECT acquired_on FROM public.earthx_job WHERE job_id = %s", (first,)).fetchone()
        assert row is not None and str(row[0]) == "2026-06-01"

    async def test_a_job_from_before_the_day_was_kept_is_named_by_its_run(self, rig: Rig) -> None:
        job_id = await placed(rig)
        finish(rig.db, job_id)
        rig.db.execute("UPDATE public.earthx_job SET acquired_on = NULL WHERE job_id = %s", (job_id,))
        _, query = signed(await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif"))
        assert "sentinel-2-c1-l2a_scale_run20260305.tif" in query["response-content-disposition"][0]

    async def test_an_export_over_two_days_is_named_by_its_run(self, rig: Rig) -> None:
        later = s2_item("S2_B")
        later["properties"]["datetime"] = "2026-06-08T10:00:00Z"
        rig.source.items[("sentinel-2-c1-l2a", "S2_B")] = later
        job_id = await placed(rig, order(groups=(("S2_A",), ("S2_B",)), assets=("red",), steps=[], output=CROP))
        finish(rig.db, job_id, result=EXPORT_RESULT)
        _, query = signed(await rig.client.get(f"/processing/jobs/{job_id}/results/export.zip"))
        assert "sentinel-2-c1-l2a_export_run20260305.zip" in query["response-content-disposition"][0]


class TestWhatGoesWrongInside:
    """Failures that are the platform's, answered in the form of the API and without a text of the driver or the store."""

    async def test_a_store_that_cannot_sign_is_a_503_that_names_nothing(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(*args: Any, **kwargs: Any) -> str:
            raise StoreUnavailable("http://objectstore:3900 GKtestaccesskey0001 refused")

        monkeypatch.setattr("earthx.api.processing_route.signed_download", broken)
        job_id = await placed(rig)
        finish(rig.db, job_id)
        response = await rig.client.get(f"/processing/jobs/{job_id}/results/result.tif")
        problem(response, 503)
        assert response.headers["retry-after"] == "5"
        assert "objectstore" not in response.text and "GKtest" not in response.text

    async def test_a_queue_that_cannot_place_the_job_is_a_503(self, rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
        def busy(*args: Any, **kwargs: Any) -> str:
            raise RuntimeError("the queue could not place the order; try again")

        monkeypatch.setattr("earthx.api.processing_route.submit", busy)
        response = await place(rig)
        problem(response, 503)
        assert response.headers["retry-after"] == "5"

    async def test_a_recipe_id_that_is_taken_is_a_500_in_the_form_of_the_api_without_the_value(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def taken(*args: Any, **kwargs: Any) -> str:
            raise RecipeIdTaken("a recipe with this recipe_id exists")

        monkeypatch.setattr("earthx.api.processing_route.submit", taken)
        response = await place(rig)
        assert problem(response, 500)["detail"] == "the job could not be placed"
        assert response.headers["cache-control"] == "no-store"

    @pytest.mark.parametrize(
        "path",
        [
            "/processing/jobs/{id}/results/a/b",
            "/processing/jobs/{id}/results/result.tif/more",
            "/processing/jobs/{id}/x",
            "/processing/jobs//{id}",
            "/processing/jobs/a/b/c/d",
        ],
    )
    @pytest.mark.parametrize("method", ["GET", "DELETE"])
    async def test_a_path_under_jobs_that_is_no_route_is_the_same_404_as_a_job_that_is_not_there(
        self, rig: Rig, path: str, method: str
    ) -> None:
        job_id = await placed(rig)
        response = await rig.client.request(method, path.replace("{id}", job_id))
        assert problem(response, 404)["type"].endswith("/no-such-job")
        assert response.headers["cache-control"] == "no-store"
        assert job_id not in response.text

    async def test_the_wrong_method_on_a_route_is_still_a_405(self, rig: Rig) -> None:
        job_id = await placed(rig)
        assert (await rig.client.post(f"/processing/jobs/{job_id}")).status_code in (404, 405)
        assert (await rig.client.put(f"/processing/jobs/{job_id}")).status_code in (404, 405)


class TestTheNameOfADownload:
    """The name is built from the job's own recipe; a recipe of another shape must not break the link."""

    def status(self) -> Any:
        from earthx.jobs.submit import JobStatus

        created = datetime(2026, 1, 2, 3, 4, tzinfo=UTC)
        return JobStatus(
            job_id="A" * 22, recipe_id="B" * 22, status="successful", progress=100, created_at=created,
            started_at=None, finished_at=None, expires_at=created, error_kind=None, result_id="C" * 22, result={},
        )  # fmt: skip

    @pytest.mark.parametrize(
        "body", [None, {}, {"inputs": []}, {"inputs": [{}], "steps": []}, {"inputs": "x", "steps": 3}]
    )
    def test_a_recipe_of_another_shape_gives_the_plain_name_of_the_day(self, body: Any) -> None:
        from earthx.api.processing_route import _download_name

        assert _download_name(body, self.status(), ".tif") == "result_export_run20260102.tif"

    @pytest.mark.parametrize(
        ("suffix", "expected"),
        [(".tif", "d_scale_20250705.tif"), ("_mask.tif", "d_scale_20250705_mask.tif"), (".zip", "d_scale_20250705.zip"),
         ("_recipe.json", "d_scale_20250705_recipe.json")],
    )  # fmt: skip
    def test_the_day_of_the_scenes_is_the_day_in_every_name_whatever_day_the_run_ended(
        self, suffix: str, expected: str
    ) -> None:
        """Otto, 14.10.2026: the overpass, not the run — and no ``run`` in front of it."""
        from dataclasses import replace
        from datetime import date

        from earthx.api.processing_route import _download_name

        body = {"inputs": [{"dataset": "d"}], "steps": [{"op": "scale"}]}
        status = replace(
            self.status(), acquired_on=date(2025, 7, 5), finished_at=datetime(2026, 3, 5, 23, 30, tzinfo=UTC)
        )
        assert _download_name(body, status, suffix) == expected

    def test_without_a_day_of_the_scenes_the_day_of_the_run_comes_marked_run(self) -> None:
        """The DEM, scenes on several days and a job from before the day was kept: ``run20261014``."""
        from dataclasses import replace

        from earthx.api.processing_route import _download_name

        body = {"inputs": [{"dataset": "cop-dem-glo-30"}], "steps": [{"op": "reproject"}]}
        status = replace(self.status(), finished_at=datetime(2026, 10, 14, 8, 0, tzinfo=UTC))
        assert _download_name(body, status, ".zip") == "cop-dem-glo-30_reproject_run20261014.zip"

    def test_the_day_is_the_runs_end_in_utc_else_the_jobs_creation(self) -> None:
        from dataclasses import replace

        from earthx.api.processing_route import _download_name

        body = {"inputs": [{"dataset": "d"}], "steps": []}
        late = replace(self.status(), finished_at=datetime(2026, 3, 5, 23, 30, tzinfo=timezone(timedelta(hours=-5))))
        assert _download_name(body, late, ".tif") == "d_export_run20260306.tif"

    def test_a_dataset_name_that_the_store_would_refuse_is_cleaned_and_many_steps_are_counted(self) -> None:
        from earthx.api.processing_route import _download_name
        from earthx.objectstore.results import _check_filename

        body = {"inputs": [{"dataset": "we ird/na\u00efme" + "x" * 200}], "steps": [{"op": "a" * 30}, {"op": "b" * 30}]}
        name = _download_name(body, self.status(), "_recipe.json")
        _check_filename(name)  # the store's own rule
        assert "2-steps" in name and name.endswith("_run20260102_recipe.json")


# --- an export (M4-11a) ------------------------------------------------------------

EXPORT_RESULT = {
    "files": ["export.zip"],
    "members": ["red.tif", "red_mask.tif", "aoi.geojson", "recipe.json", "citation.bib", "ATTRIBUTION.txt"],
    "groups": 1,
    "assets": 1,
    "blocks": 3,
    "engine": RESULT["engine"],
    "scaling": [],
    "attribution": ["Contains modified Copernicus Sentinel data 2025"],
    "started": "2026-03-05T09:58:30+00:00",
    "finished": "2026-03-05T09:59:45+00:00",
    "methods": "Written by the export.",
    "bytes": 54321,
}


def export_order() -> dict[str, Any]:
    return order(assets=("red",), steps=[], output=CROP)


class TestAnExport:
    async def test_two_equal_exports_get_runs_of_their_own_with_their_side_files(self, rig: Rig) -> None:
        await placed(rig, export_order())
        await placed(rig, export_order())
        rows = rig.db.execute("SELECT cacheable, attachments FROM public.earthx_run ORDER BY run_id").fetchall()
        assert [cacheable for cacheable, _ in rows] == [False, False]
        for _, attachments in rows:
            assert set(attachments["files"]) == {"ATTRIBUTION.txt", "citation.bib", "aoi.geojson"}

    async def test_the_origin_of_a_place_aoi_goes_into_the_side_files(self, rig: Rig) -> None:
        response = await rig.client.post(
            EXECUTION, json={"inputs": {"recipe": export_order(), "aoiProvenance": PLACE}}
        )
        assert response.status_code == 201, response.text
        (attachments,) = rig.db.execute("SELECT attachments FROM public.earthx_run").fetchone()  # type: ignore[misc]
        assert "AOI geometry: © OpenStreetMap contributors" in attachments["files"]["ATTRIBUTION.txt"]
        assert json.loads(attachments["files"]["aoi.geojson"])["properties"] == PLACE
        (body,) = rig.db.execute("SELECT body FROM public.earthx_recipe").fetchone()  # type: ignore[misc]
        assert "properties" not in body["aoi"] and "OpenStreetMap" not in json.dumps(body)

    @pytest.mark.parametrize(
        "provenance",
        [
            {},
            {"other": "x"},
            {"source": ""},
            {"source": "x" * 201},
            {"source": "two\nlines"},
            {"source": " padded"},
            {"source": "right\u202eto left"},
            {"source": "zero\u200bwidth"},
            {"source": 7},
            "© OpenStreetMap",
            {"href": "https://example.invalid/provenance.json"},
            {"value": {"source": "x"}},
        ],
    )
    async def test_a_malformed_origin_is_a_400_and_nothing_is_fetched(self, rig: Rig, provenance: Any) -> None:
        response = await rig.client.post(
            EXECUTION, json={"inputs": {"recipe": export_order(), "aoiProvenance": provenance}}
        )
        problem(response, 400)
        untouched(rig)

    @pytest.mark.parametrize(
        ("document", "name"), [("export", "result"), ("export", "mask"), ("export", "bundle"), ("raster", "export")]
    )
    async def test_outputs_name_only_what_a_job_of_this_kind_has(self, rig: Rig, document: str, name: str) -> None:
        recipe = export_order() if document == "export" else order()
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": recipe}, "outputs": {name: {}}})
        assert "outputs names" in problem(response, 400)["detail"]
        untouched(rig)

    async def test_an_export_may_ask_for_its_own_outputs(self, rig: Rig) -> None:
        outputs = {"export": {"transmissionMode": "reference"}, "recipe": {}}
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": export_order()}, "outputs": outputs})
        assert response.status_code == 201, response.text

    @pytest.mark.parametrize(
        "style", [{}, {"band": "red"}, {"band": "red", "colormap": "nope", "range": [0, 1]}, "viridis", None]
    )
    async def test_a_style_that_is_none_is_a_400_and_nothing_is_placed(self, rig: Rig, style: Any) -> None:
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": export_order(), "exportStyle": style}})
        assert "exportStyle" in problem(response, 400)["detail"]
        untouched(rig)

    async def test_a_style_goes_with_an_export_only(self, rig: Rig) -> None:
        style = {"band": "red", "colormap": "magma", "range": [0, 0.3]}
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": order(), "exportStyle": style}})
        assert "go with an export" in problem(response, 400)["detail"]
        untouched(rig)
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": export_order(), "exportStyle": style}})
        assert response.status_code == 201, response.text

    @pytest.mark.parametrize("style_format", ["QML", "", None, 1, ["sld"]])
    async def test_a_style_file_that_is_none_is_a_400(self, rig: Rig, style_format: Any) -> None:
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": export_order(), "styleFormat": style_format}})
        assert "styleFormat" in problem(response, 400)["detail"]
        untouched(rig)

    async def test_the_style_file_goes_with_an_export_only(self, rig: Rig) -> None:
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": order(), "styleFormat": "sld"}})
        assert "go with an export" in problem(response, 400)["detail"]
        untouched(rig)

    async def test_a_lone_surrogate_in_the_origin_is_a_400(self, rig: Rig) -> None:
        """Valid JSON text, no UTF-8 form: it may not reach ATTRIBUTION.txt (review of M4-11a)."""
        body = json.dumps({"inputs": {"recipe": export_order(), "aoiProvenance": {"attribution": "SURROGATE"}}})
        raw = body.replace("SURROGATE", "a\\ud800b").encode("ascii")
        response = await rig.client.post(EXECUTION, content=raw, headers={"content-type": "application/json"})
        problem(response, 400)
        untouched(rig)

    async def test_an_origin_with_a_raster_order_without_an_area_is_a_400_that_says_why(self, rig: Rig) -> None:
        whole = order(steps=[])
        del whole["aoi"]
        response = await rig.client.post(EXECUTION, json={"inputs": {"recipe": whole, "aoiProvenance": PLACE}})
        body = problem(response, 400)
        assert body["type"].endswith(":order") and "without aoi" in body["detail"]
        untouched(rig)

    async def test_the_results_are_the_zip_and_the_recipe(self, rig: Rig) -> None:
        job_id = await placed(rig, export_order())
        finish(rig.db, job_id, result=EXPORT_RESULT)
        document = (await rig.client.get(f"/processing/jobs/{job_id}/results")).json()
        assert list(document) == ["export", "recipe", "methods"]
        assert document["export"]["type"] == "application/zip" and document["export"]["length"] == 54321

    async def test_the_zip_link_is_a_303_named_by_dataset_export_and_date(self, rig: Rig) -> None:
        job_id = await placed(rig, export_order())
        result_id = finish(rig.db, job_id, result=EXPORT_RESULT)
        path, query = signed(await rig.client.get(f"/processing/jobs/{job_id}/results/export.zip"))
        assert path == f"/earthx/results/{result_id}/export.zip"
        assert "sentinel-2-c1-l2a_export_20260601.zip" in query["response-content-disposition"][0]

    async def test_a_name_of_the_other_output_is_a_404_either_way(self, rig: Rig) -> None:
        export_job = await placed(rig, export_order())
        finish(rig.db, export_job, result=EXPORT_RESULT)
        raster_job = await placed(rig)
        finish(rig.db, raster_job)
        for job_id, name in ((export_job, "result.tif"), (export_job, "mask.tif"), (raster_job, "export.zip")):
            response = await rig.client.get(f"/processing/jobs/{job_id}/results/{name}")
            assert problem(response, 404)["type"] == "urn:earthx:no-such-result"

    async def test_the_recipe_link_carries_the_times_the_export_wrote_into_its_zip(self, rig: Rig) -> None:
        job_id = await placed(rig, export_order())
        finish(rig.db, job_id, result=EXPORT_RESULT)
        document = (await rig.client.get(f"/processing/jobs/{job_id}/results/recipe.json")).json()
        assert document["provenance"]["started"].startswith("2026-03-05T09:58:30")
        assert document["provenance"]["finished"].startswith("2026-03-05T09:59:45")
        assert document["output"]["kind"] == "crop" and set(document["inputs"][0]["footprints"]) == {"S2_A"}

    async def test_the_recipe_link_is_the_file_in_the_zip_whatever_the_registry_says_now(self, rig: Rig) -> None:
        """Accepted in one year, finished in the next: the link repeats the export's attribution (review, M4-11a)."""
        job_id = await placed(rig, export_order())
        finish(rig.db, job_id, result=EXPORT_RESULT)
        served = (await rig.client.get(f"/processing/jobs/{job_id}/results/recipe.json")).content
        (body,) = rig.db.execute(  # type: ignore[misc]
            "SELECT r.body FROM public.earthx_recipe r JOIN public.earthx_job j USING (recipe_id) WHERE j.job_id = %s",
            (job_id,),
        ).fetchone()
        written = job_recipe_document(
            body,
            attribution=EXPORT_RESULT["attribution"],
            result=EXPORT_RESULT,
            started=datetime.fromisoformat(EXPORT_RESULT["started"]),
            finished=datetime.fromisoformat(EXPORT_RESULT["finished"]),
            methods=EXPORT_RESULT["methods"],
        )
        assert served == written
        assert json.loads(served)["provenance"]["methods"] == "Written by the export."
        assert json.loads(served)["provenance"]["attribution"] == ["Contains modified Copernicus Sentinel data 2025"]


    async def test_the_methods_link_of_an_export_is_the_text_its_zip_holds_and_one_from_before_gets_a_text(
        self, rig: Rig
    ) -> None:
        """NM4-08: the export's own text is repeated, not written again from the registry as it is now."""
        job_id = await placed(rig, export_order())
        finish(rig.db, job_id, result=EXPORT_RESULT)
        link = await rig.client.get(f"/processing/jobs/{job_id}/results/methods.txt")
        assert link.text == "Written by the export.\n"
        older = await placed(rig, export_order())
        before = {name: value for name, value in EXPORT_RESULT.items() if name != "methods"}
        finish(rig.db, older, result=before)
        recipe = (await rig.client.get(f"/processing/jobs/{older}/results/recipe.json")).json()
        assert "cropped to the bounding box" in recipe["provenance"]["methods"]
        link = await rig.client.get(f"/processing/jobs/{older}/results/methods.txt")
        assert link.text == recipe["provenance"]["methods"] + "\n"


class TestAMosaic:
    """The scenes of one overpass as one job (M4-12a): placed, shared, bounded."""

    @staticmethod
    def overpass(rig: Rig, *ids: str, **properties: Any) -> None:
        bboxes = {"S2_A": NEAR, "S2_B": (9.0, 46.9, 9.2, 47.1), "S2_C": (9.1, 46.9, 9.3, 47.1)}
        for item_id in ids:
            rig.source.items[("sentinel-2-c1-l2a", item_id)] = scene(item_id, bboxes[item_id], **properties)

    @staticmethod
    def whole(*ids: str) -> dict[str, Any]:
        document = order(groups=(tuple(ids),), steps=[])
        del document["aoi"]
        return document

    async def test_whole_scenes_are_placed_in_the_order_the_core_reads_them(self, rig: Rig) -> None:
        self.overpass(rig, "S2_A", "S2_B", "S2_C")
        body = (await place(rig, self.whole("S2_C", "S2_A", "S2_B"))).json()
        stored = rig.db.execute("SELECT body FROM public.earthx_recipe WHERE recipe_id = %s", (body["recipeID"],))
        recipe = stored.fetchone()[0]
        assert recipe["inputs"][0]["groups"] == [["S2_A", "S2_B", "S2_C"]]
        assert recipe["aoi"]["type"] == "Polygon" and "recipe_id" in recipe
        assert body["skippedItems"] == []

    async def test_the_same_overpass_in_another_order_shares_the_run(self, rig: Rig) -> None:
        self.overpass(rig, "S2_A", "S2_B", "S2_C")
        first, second = await place(rig, self.whole("S2_A", "S2_B", "S2_C")), await place(
            rig, self.whole("S2_C", "S2_B", "S2_A")
        )
        assert first.status_code == second.status_code == 201
        assert first.json()["jobID"] != second.json()["jobID"]
        assert (count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (1, 2)

    async def test_one_scene_more_is_another_run(self, rig: Rig) -> None:
        self.overpass(rig, "S2_A", "S2_B", "S2_C")
        await place(rig, self.whole("S2_A", "S2_B"))
        await place(rig, self.whole("S2_A", "S2_B", "S2_C"))
        assert count(rig.db, "earthx_run") == 2

    async def test_scenes_of_two_overpasses_are_a_422_that_names_them_and_queues_nothing(self, rig: Rig) -> None:
        self.overpass(rig, "S2_A", "S2_B")
        self.overpass(rig, "S2_C", take="GS2A_other")
        response = await place(rig, self.whole("S2_A", "S2_B", "S2_C"))
        body = problem(response, 422)
        assert body["type"] == "urn:earthx:order-refused:items" and "S2_C" in body["detail"]
        assert (count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (0, 0)

    async def test_a_mosaic_over_the_cap_is_a_413_and_waits_for_nobody(self, rig: Rig) -> None:
        rig.source.items[("sentinel-2-c1-l2a", "S2_A")] = scene("S2_A", (0.0, 40.0, 10.0, 50.0))
        rig.source.items[("sentinel-2-c1-l2a", "S2_B")] = scene("S2_B", (10.0, 40.0, 20.0, 50.0))
        body = problem(await place(rig, self.whole("S2_A", "S2_B")), 413)
        assert body["type"] == "urn:earthx:order-refused:size" and "5000 MB" in body["detail"]
        assert (count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (0, 0)

    async def test_the_estimate_takes_whole_scenes_and_says_the_same(self, rig: Rig) -> None:
        self.overpass(rig, "S2_A", "S2_B")
        response = await rig.client.post(
            "/processing/processes/recipe/estimate", json=envelope(self.whole("S2_B", "S2_A"))
        )
        assert response.status_code == 200
        estimate = response.json()["estimate"]
        assert estimate["size"] > 0 and estimate["assets"] == 4
        assert (count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (0, 0)

    async def test_the_estimate_of_a_mosaic_over_the_cap_is_a_413_too(self, rig: Rig) -> None:
        rig.source.items[("sentinel-2-c1-l2a", "S2_A")] = scene("S2_A", (0.0, 40.0, 10.0, 50.0))
        rig.source.items[("sentinel-2-c1-l2a", "S2_B")] = scene("S2_B", (10.0, 40.0, 20.0, 50.0))
        response = await rig.client.post("/processing/processes/recipe/estimate", json=envelope(self.whole("S2_A", "S2_B")))
        assert problem(response, 413)["type"] == "urn:earthx:order-refused:size"


class TestAnOrderOnAGeographicGrid:
    """A DEM tile lies in EPSG:4326, in degrees (the fault found with M4-12a, fixed with M4-13b).

    The estimate once took ``gsd`` (metres) for the unit of the raster: ``processing.plan._input_meta``
    built the raster the first pass would read as a box of thousands of degrees, and the ``reproject``
    step sized its target grid from that (``test_plan.TestTheEstimateOnAGeographicGrid``). The estimate is
    run by the queue to set the time limit of a run (`jobs.submit`), so the order never got into the queue.
    """

    async def test_a_dem_order_with_a_reprojection_is_placed(self, rig: Rig) -> None:
        rig.source.items[("cop-dem-glo-30", "DEM_N47_E009")] = dem_item()
        step = {
            "op": "reproject",
            "op_version": 2,
            "params": {"crs": "EPSG:3035", "resolution": 30.0, "resampling": "bilinear"},
        }
        document = order("cop-dem-glo-30", (("DEM_N47_E009",),), ("data",), steps=[step])
        async with client_for(replace_api(rig.api, operators=REAL_OPERATORS)) as client:
            response = await client.post(EXECUTION, json=envelope(document))
        assert response.status_code == 201, response.status_code

    async def test_the_estimate_of_a_dem_order_with_a_reprojection_is_given(self, rig: Rig) -> None:
        rig.source.items[("cop-dem-glo-30", "DEM_N47_E009")] = dem_item()
        step = {
            "op": "reproject",
            "op_version": 2,
            "params": {"crs": "EPSG:3035", "resolution": 30.0, "resampling": "bilinear"},
        }
        document = order("cop-dem-glo-30", (("DEM_N47_E009",),), ("data",), steps=[step])
        async with client_for(replace_api(rig.api, operators=REAL_OPERATORS)) as client:
            response = await client.post("/processing/processes/recipe/estimate", json=envelope(document))
        assert response.status_code == 200, response.status_code


def _reprojection_of_a_dem(rig: Rig, *, gsd: bool = True) -> dict[str, Any]:
    item = dem_item()
    if not gsd:
        item["properties"].pop("gsd")
    rig.source.items[("cop-dem-glo-30", "DEM_N47_E009")] = item
    step = {"op": "reproject", "op_version": 2, "params": {"crs": "EPSG:3035", "resolution": 30.0, "resampling": "bilinear"}}
    return order("cop-dem-glo-30", (("DEM_N47_E009",),), ("data",), steps=[step])


class TestAnAssetWithoutAPixelSize:
    """No ``gsd``, no estimate: the answer says so (M4-25), a ``422``, and nothing is queued."""

    async def test_the_estimate_is_a_422_with_the_reason(self, rig: Rig) -> None:
        document = _reprojection_of_a_dem(rig, gsd=False)
        async with client_for(replace_api(rig.api, operators=REAL_OPERATORS)) as client:
            response = await client.post("/processing/processes/recipe/estimate", json=envelope(document))
        body = problem(response, 422)
        assert body["type"] == "urn:earthx:order-refused:scope"
        assert body["detail"] == "This scene does not state its pixel size, so the job cannot be estimated."

    async def test_the_acceptance_is_a_422_with_the_reason(self, rig: Rig) -> None:
        document = _reprojection_of_a_dem(rig, gsd=False)
        async with client_for(replace_api(rig.api, operators=REAL_OPERATORS)) as client:
            response = await client.post(EXECUTION, json=envelope(document))
        body = problem(response, 422)
        assert body["type"] == "urn:earthx:order-refused:scope"
        assert body["detail"] == "This scene does not state its pixel size, so the job cannot be estimated."
        assert (count(rig.db, "earthx_recipe"), count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (0, 0, 0)


class TestNoEstimateIsA500:
    """Whatever ``plan.estimate`` raises is a definite answer in each of its three places (M4-25).

    The places: the acceptance (``intake._accept``), the queue (``jobs.submit`` sets the time limit
    from it) and the estimate route. ``JobTooLarge`` is a ``413``; every other refusal of the plan a ``422``.
    """

    ERRORS = [
        (JobTooLarge("over the cap"), 413, "size"),
        (ExportTooLarge("over the cap"), 413, "size"),
        (UnsupportedRecipe("not run yet"), 422, "scope"),
        (AoiOutsideInputs("outside"), 422, "aoi"),
    ]

    @staticmethod
    def _raising(error: Exception):
        def estimate(*args: Any, **kwargs: Any) -> None:
            raise error

        return estimate

    @pytest.mark.parametrize(("error", "status", "stage"), ERRORS, ids=lambda value: type(value).__name__)
    @pytest.mark.parametrize("place_of_the_estimate", ["earthx.api.intake.estimate", "earthx.jobs.submit.estimate"])
    async def test_placing_an_order(
        self,
        rig: Rig,
        monkeypatch: pytest.MonkeyPatch,
        place_of_the_estimate: str,
        error: Exception,
        status: int,
        stage: str,
    ) -> None:
        monkeypatch.setattr(place_of_the_estimate, self._raising(error))
        response = await place(rig, order())
        assert problem(response, status)["type"] == f"urn:earthx:order-refused:{stage}"
        assert (count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (0, 0)

    @pytest.mark.parametrize(("error", "status", "stage"), ERRORS, ids=lambda value: type(value).__name__)
    async def test_the_estimate_route(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch, error: Exception, status: int, stage: str
    ) -> None:
        monkeypatch.setattr("earthx.api.processing_route.estimate", self._raising(error))
        response = await rig.client.post("/processing/processes/recipe/estimate", json=envelope(order()))
        assert problem(response, status)["type"] == f"urn:earthx:order-refused:{stage}"

    async def test_a_band_the_item_does_not_describe_is_a_422_in_both_places_the_queue_and_the_route(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("earthx.jobs.submit.estimate", self._raising(RecipeInvalid("no band red_9")))
        assert problem(await place(rig, order()), 422)["type"] == "urn:earthx:order-refused:applicable"
        monkeypatch.setattr("earthx.api.processing_route.estimate", self._raising(RecipeInvalid("no band red_9")))
        response = await rig.client.post("/processing/processes/recipe/estimate", json=envelope(order()))
        assert problem(response, 422)["type"] == "urn:earthx:order-refused:applicable"


class TestTheOriginOfTheAreaOfARasterJob:
    """M4-30 (Otto, 20.10.2026): kept with the job, never with the run, the recipe or the cache key."""

    @staticmethod
    async def post(rig: Rig, provenance: Any = None, document: dict[str, Any] | None = None) -> httpx.Response:
        inputs: dict[str, Any] = {"recipe": order() if document is None else document}
        if provenance is not None:
            inputs["aoiProvenance"] = provenance
        return await rig.client.post(EXECUTION, json={"inputs": inputs})

    async def test_it_is_taken_and_kept_with_the_job_only(self, rig: Rig) -> None:
        response = await self.post(rig, PLACE)
        assert response.status_code == 201, response.text
        job_id = response.json()["jobID"]
        (provenance,) = rig.db.execute(
            "SELECT aoi_provenance FROM public.earthx_job WHERE job_id = %s", (job_id,)
        ).fetchone()  # type: ignore[misc]
        assert provenance == PLACE
        (body,) = rig.db.execute("SELECT body FROM public.earthx_recipe").fetchone()  # type: ignore[misc]
        assert "properties" not in body["aoi"] and "OpenStreetMap" not in json.dumps(body)
        (run,) = rig.db.execute("SELECT to_jsonb(r) FROM public.earthx_run r").fetchone()  # type: ignore[misc]
        assert "OpenStreetMap" not in json.dumps(run), "not with the run"

    async def test_without_it_the_job_has_none(self, rig: Rig) -> None:
        job_id = (await self.post(rig)).json()["jobID"]
        row = rig.db.execute("SELECT aoi_provenance FROM public.earthx_job WHERE job_id = %s", (job_id,)).fetchone()
        assert row == (None,)

    async def test_equal_orders_with_and_without_it_share_one_run_and_each_job_keeps_its_own(self, rig: Rig) -> None:
        with_origin = (await self.post(rig, PLACE)).json()["jobID"]
        without = (await self.post(rig)).json()["jobID"]
        other = (await self.post(rig, {"source": "Somewhere"})).json()["jobID"]
        assert (count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (1, 3), "the cache key is the same"
        rows = dict(rig.db.execute("SELECT job_id, aoi_provenance FROM public.earthx_job").fetchall())
        assert rows == {with_origin: PLACE, without: None, other: {"source": "Somewhere"}}
        bodies = [row[0] for row in rig.db.execute("SELECT body - 'recipe_id' FROM public.earthx_recipe").fetchall()]
        assert len(bodies) == 3 and bodies[0] == bodies[1] == bodies[2], "the recipe, and with it the hash, is the same"

    @pytest.mark.parametrize("provenance", [{}, {"other": "x"}, {"source": "two\nlines"}, {"source": 7}, "OSM"])
    async def test_a_malformed_origin_is_a_400_and_nothing_is_fetched(self, rig: Rig, provenance: Any) -> None:
        response = await rig.client.post(
            EXECUTION, json={"inputs": {"recipe": order(), "aoiProvenance": provenance}}
        )
        problem(response, 400)
        untouched(rig)

    async def test_the_estimate_of_the_panel_needs_none(self, rig: Rig) -> None:
        response = await rig.client.post(
            "/processing/processes/recipe/estimate", json={"inputs": {"recipe": order()}}
        )
        assert response.status_code == 200


class TestAChainThatNamesABandNobodyHas:
    """"Review" (the estimate) and "Start" (the execution) turn away what the tile of the same chain turns away (M4-18b).

    The panel shows the steps before the refused one as a preview, from the answer of the tiler; the order itself
    must never reach the queue. Both routes run the same check and name the band (NM4-43c: the stock keeps every band
    a step does not replace, so the chain that failed when a step removed a band now fails for a band nobody has).
    """

    STEPS = [
        {"op": "band_math", "op_version": 2, "params": {"expression": "nir - red", "name": "Diff"}},
        {"op": "band_math", "op_version": 2, "params": {"expression": "Diff + swir", "name": "Out"}},
    ]

    @pytest.mark.parametrize("path", [EXECUTION, "/processing/processes/recipe/estimate"], ids=["start", "review"])
    async def test_the_order_is_a_422_that_names_the_band(self, rig: Rig, path: str) -> None:
        async with client_for(replace_api(rig.api, operators=REAL_OPERATORS)) as client:
            response = await client.post(path, json=envelope(order(steps=self.STEPS, bands=["Out"])))
        body = problem(response, 422)
        assert body["type"] == "urn:earthx:order-refused:applicable"
        assert "swir" in body["detail"]
        assert (count(rig.db, "earthx_recipe"), count(rig.db, "earthx_run"), count(rig.db, "earthx_job")) == (0, 0, 0)

    @pytest.mark.parametrize("path", [EXECUTION, "/processing/processes/recipe/estimate"], ids=["start", "review"])
    async def test_the_same_steps_over_a_band_the_data_has_are_accepted(self, rig: Rig, path: str) -> None:
        steps = [self.STEPS[0], {**self.STEPS[1], "params": {"expression": "Diff * 2", "name": "Out"}}]
        async with client_for(replace_api(rig.api, operators=REAL_OPERATORS)) as client:
            response = await client.post(path, json=envelope(order(steps=steps, bands=["Out"])))
        assert response.status_code in (200, 201), response.text
