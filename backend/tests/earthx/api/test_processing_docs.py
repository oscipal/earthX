"""The documents of the job API that need no job (M4-08b; adr/0014 §9, §15d).

The API follows the form of OGC API – Processes and claims no conformance (Otto, F4): the
tests keep that claim honest in both directions — nothing declared, and nothing said that
the platform does not do.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from earthx.api.processing_docs import FORM_NOTE, OUTPUTS, order_schema
from earthx.api.processing_route import router
from earthx.catalog.registry import DatasetRegistry, LicenseTier
from earthx.processing.errors import RecipeInvalid
from earthx.processing.operators import REGISTRY as REAL_OPERATORS
from earthx.processing.operators import OperatorRegistry, Tier
from earthx.processing.recipe import parse_request
from tests.catalog.entries import COP_DEM_GLO_30, ESA_WORLDCOVER_2021, REGISTRY
from tests.catalog.synthetic_zarr import SYNTHETIC_ZARR
from tests.earthx.api.conftest import build_app
from tests.earthx.api.test_intake import SCALE_STEP, order
from tests.earthx.processing.testops import COARSEN, OPERATORS, SCALE

pytestmark = pytest.mark.anyio

S2 = REGISTRY.get("sentinel-2-c1-l2a")


def problem(response: httpx.Response) -> dict[str, Any]:
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert set(body) == {"type", "title", "status", "detail"}
    assert body["status"] == response.status_code
    return body


class TestLandingPage:
    async def test_it_links_the_api_description_the_conformance_and_the_processes(
        self, docs_client: httpx.AsyncClient
    ) -> None:
        response = await docs_client.get("/processing/")
        assert response.status_code == 200
        links = {link["rel"]: link["href"] for link in response.json()["links"]}
        assert links["self"] == "/processing/"
        assert links["service-desc"] == "/processing/api"
        assert links["http://www.opengis.net/def/rel/ogc/1.0/conformance"] == "/processing/conformance"
        assert links["http://www.opengis.net/def/rel/ogc/1.0/processes"] == "/processing/processes"

    async def test_it_says_in_words_that_no_conformance_is_claimed(self, docs_client: httpx.AsyncClient) -> None:
        text = (await docs_client.get("/processing/")).json()["description"]
        assert "follows the form of OGC API – Processes, no conformance claimed" in text
        assert FORM_NOTE in text

    async def test_the_links_follow_the_root_path_of_a_proxy(self, docs_client: httpx.AsyncClient) -> None:
        app = build_app(None)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, root_path="/earthx"), base_url="http://test"
        ) as client:
            links = (await client.get("/processing/")).json()["links"]
        assert {link["href"] for link in links} == {
            "/earthx/processing/",
            "/earthx/processing/api",
            "/earthx/processing/conformance",
            "/earthx/processing/processes",
        }


class TestConformance:
    """F4: no class is declared, because the platform does not take an input by reference (B8)."""

    async def test_the_list_is_empty(self, docs_client: httpx.AsyncClient) -> None:
        response = await docs_client.get("/processing/conformance")
        assert response.status_code == 200
        assert response.json() == {"conformsTo": []}

    async def test_not_even_json_or_dismiss_is_declared(self, docs_client: httpx.AsyncClient) -> None:
        text = (await docs_client.get("/processing/conformance")).text
        assert "/conf/" not in text and "ogcapi-processes" not in text and "dismiss" not in text


class TestApiDescription:
    async def test_it_describes_the_routes_under_the_prefix_and_no_others(self, docs_client: httpx.AsyncClient) -> None:
        response = await docs_client.get("/processing/api")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/vnd.oai.openapi+json")
        schema = response.json()
        assert schema["openapi"].startswith("3.1")
        assert FORM_NOTE in schema["info"]["description"]
        paths = set(schema["paths"])
        assert {
            "/processing/",
            "/processing/conformance",
            "/processing/processes",
            "/processing/processes/{process_id}",
            "/processing/processes/{process_id}/execution",
            "/processing/processes/{process_id}/estimate",
            "/processing/jobs/{jobID}",
            "/processing/jobs/{jobID}/results",
            "/processing/jobs/{jobID}/results/{name}",
            "/processing/jobs/{jobID}/events",
            "/processing/jobs/{jobID}/restore",
        } <= paths
        assert "/processing/api" not in paths, "the description does not describe itself"

    async def test_the_job_list_is_there_only_with_accounts(self, docs_client: httpx.AsyncClient) -> None:
        """Described since M6-17b PR 2, answered only under the stage ``accounts`` (test_processing_owner.py)."""
        paths = (await docs_client.get("/processing/api")).json()["paths"]
        assert set(paths["/processing/jobs"]) == {"get"}
        assert (await docs_client.get("/processing/jobs", follow_redirects=True)).status_code == 404

    async def test_it_does_not_describe_what_outside_the_prefix_does(self) -> None:
        app = build_app(None)

        @app.get("/elsewhere")
        def elsewhere() -> dict:
            return {}

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            assert "/elsewhere" not in (await client.get("/processing/api")).json()["paths"]


class TestProcesses:
    async def test_the_list_holds_one_process(self, docs_client: httpx.AsyncClient) -> None:
        body = (await docs_client.get("/processing/processes")).json()
        assert [entry["id"] for entry in body["processes"]] == ["recipe"]
        entry = body["processes"][0]
        assert entry["jobControlOptions"] == ["async-execute", "dismiss"]
        assert entry["outputTransmission"] == ["reference"]
        assert FORM_NOTE in entry["description"]

    @pytest.mark.parametrize("limit", ["1", "10", "10000"])
    async def test_a_limit_in_range_is_taken(self, docs_client: httpx.AsyncClient, limit: str) -> None:
        assert (await docs_client.get("/processing/processes", params={"limit": limit})).status_code == 200

    @pytest.mark.parametrize("limit", ["0", "-1", "10001", "x", "", "1.5", "1e3"])
    async def test_a_limit_out_of_range_is_a_400_of_this_apis_own_form(
        self, docs_client: httpx.AsyncClient, limit: str
    ) -> None:
        response = await docs_client.get("/processing/processes", params={"limit": limit})
        assert response.status_code == 400
        assert problem(response)["type"] == "about:blank"

    async def test_the_description_has_the_order_and_the_origin_of_an_aoi_as_inputs_and_its_outputs(
        self, docs_client: httpx.AsyncClient
    ) -> None:
        body = (await docs_client.get("/processing/processes/recipe")).json()
        assert list(body["inputs"]) == ["recipe", "aoiProvenance", "exportStyle", "styleFormat"]
        assert body["inputs"]["styleFormat"]["schema"]["enum"] == ["qml", "sld", "none"]
        style = body["inputs"]["exportStyle"]
        assert (style["minOccurs"], style["maxOccurs"]) == (0, 1) and "export only" in style["description"]
        assert body["inputs"]["recipe"]["minOccurs"] == body["inputs"]["recipe"]["maxOccurs"] == 1
        origin = body["inputs"]["aoiProvenance"]
        assert (origin["minOccurs"], origin["maxOccurs"]) == (0, 1)
        assert set(origin["schema"]["properties"]) == {"attribution", "license", "source"}
        assert origin["schema"]["additionalProperties"] is False
        assert list(body["outputs"]) == list(OUTPUTS)
        assert FORM_NOTE in body["description"]
        assert "refused" in body["inputs"]["recipe"]["description"], "an input by reference is named as refused"

    async def test_another_process_is_a_404_of_the_ogc_kind(self, docs_client: httpx.AsyncClient) -> None:
        response = await docs_client.get("/processing/processes/other")
        assert response.status_code == 404
        assert problem(response)["type"].endswith("/no-such-process")


class TestOrderSchema:
    """K8: the panel reads this; it is built from the models the order is validated with."""

    def test_it_is_json_schema_2020_12(self) -> None:
        assert order_schema(OPERATORS)["$schema"] == "https://json-schema.org/draft/2020-12/schema"

    def test_the_steps_are_a_union_over_the_operators_in_one_version_each(self) -> None:
        schema = order_schema(OPERATORS)
        refs = [entry["$ref"] for entry in schema["properties"]["steps"]["items"]["oneOf"]]
        # The test registry holds the real operators too, and its own two (testops).
        assert refs == [
            "#/$defs/step_band_math_v2",
            "#/$defs/step_coarsen_v1",
            "#/$defs/step_mask_v2",
            "#/$defs/step_mask_values_v1",
            "#/$defs/step_normalize_v4",
            "#/$defs/step_reproject_v4",
            "#/$defs/step_sar_db_v1",
            "#/$defs/step_scale_v1",
            "#/$defs/step_terrain_v1",
        ]
        step = schema["$defs"]["step_scale_v1"]
        assert step["properties"]["op"] == {"const": "scale"}
        assert step["properties"]["op_version"] == {"const": 1}
        assert set(step["properties"]["params"]["properties"]) == {"factor", "label"}
        assert step["additionalProperties"] is False
        assert schema["properties"]["steps"]["items"]["discriminator"] == {"propertyName": "op"}

    def test_an_operator_that_does_not_run_as_a_job_is_not_offered(self) -> None:
        pixel_only = replace(SCALE, tiers=frozenset({Tier.T1}))
        names = {
            key for key in order_schema(OperatorRegistry([pixel_only, COARSEN]))["$defs"] if key.startswith("step_")
        }
        assert names == {"step_coarsen_v1"}

    def test_the_real_registry_offers_reproject(self) -> None:
        schema = order_schema(REAL_OPERATORS)
        assert "step_reproject_v4" in schema["$defs"]
        params = schema["$defs"]["step_reproject_v4"]["properties"]["params"]
        assert set(params["required"]) == {"crs", "resolution", "resampling"}

    @staticmethod
    def _methods(config=None) -> list[str]:
        params = order_schema(REAL_OPERATORS, config)["$defs"]["step_reproject_v4"]["properties"]["params"]
        return [choice["const"] for choice in params["properties"]["resampling"]["oneOf"]]

    def test_a_dataset_without_interpolation_is_offered_the_picking_methods_only(self) -> None:
        """M5-07: what a class map cannot run is not offered; intake would refuse it all the same."""
        assert self._methods(ESA_WORLDCOVER_2021) == ["nearest", "mode"]

    def test_a_dataset_with_interpolation_and_no_dataset_are_offered_every_method(self) -> None:
        every = self._methods()
        assert {"nearest", "mode", "bilinear", "lanczos"} <= set(every)
        assert self._methods(COP_DEM_GLO_30) == every
        # Counter-check: the narrowing follows the flag, not the dataset.
        without = replace(COP_DEM_GLO_30, capabilities=replace(COP_DEM_GLO_30.capabilities, interpolation=False))
        assert self._methods(without) == ["nearest", "mode"]

    def test_only_the_highest_version_of_an_operator_is_offered(self) -> None:
        """Versions 2 and 3 of reproject are still accepted, but not listed (M4-24, Otto 20.10.2026; NM4-43b)."""
        assert ("reproject", 2) in REAL_OPERATORS and ("reproject", 3) in REAL_OPERATORS
        schema = order_schema(REAL_OPERATORS)
        steps = sorted(key for key in schema["$defs"] if key.startswith("step_"))
        assert steps == [
            "step_band_math_v2",
            "step_mask_v2",
            "step_mask_values_v1",
            "step_normalize_v4",
            "step_reproject_v4",
            "step_sar_db_v1",
            "step_terrain_v1",
        ]
        assert schema["properties"]["steps"]["items"]["discriminator"] == {"propertyName": "op"}

    def test_an_older_version_alone_is_offered(self) -> None:
        older = replace(SCALE, op_version=1)
        newer = replace(SCALE, op_version=2)
        names = {key for key in order_schema(OperatorRegistry([older, newer]))["$defs"] if key.startswith("step_")}
        assert names == {"step_scale_v2"}
        names = {key for key in order_schema(OperatorRegistry([older]))["$defs"] if key.startswith("step_")}
        assert names == {"step_scale_v1"}

    def test_every_reference_resolves_and_nothing_stays_unused(self) -> None:
        for registry in (OPERATORS, REAL_OPERATORS):
            schema = order_schema(registry)
            text = json.dumps(schema)
            refs = set(re.findall(r'"\$ref": "#/\$defs/([^"]+)"', text))
            assert refs == set(schema["$defs"])

    def test_it_limits_what_the_intake_limits(self) -> None:
        schema = order_schema(OPERATORS)
        assert schema["properties"]["inputs"]["maxItems"] == 1
        assert "maxItems" not in schema["$defs"]["InputRequest"]["properties"]["assets"]
        assert schema["properties"]["steps"]["maxItems"] == 16

    def test_a_job_has_a_raster_output_and_no_crop(self) -> None:
        schema = order_schema(OPERATORS)
        assert schema["properties"]["output"] == {"$ref": "#/$defs/RasterOutput"}
        assert "CropOutput" not in schema["$defs"]

    def test_it_asks_for_what_the_order_models_ask_for(self) -> None:
        schema = order_schema(OPERATORS)
        assert set(schema["required"]) == {"recipe_version", "inputs", "steps", "output"}
        assert "aoi" in schema["properties"]  # optional: left out, the order asks for the whole scenes (M4-12)
        assert schema["additionalProperties"] is False
        parse_request(json.dumps(order()), OPERATORS)  # the order the schema is for is one the intake reads

    def test_for_a_dataset_it_offers_what_applies_and_fixes_the_dataset(self) -> None:
        schema = order_schema(OPERATORS, S2)
        assert schema["$defs"]["InputRequest"]["properties"]["dataset"] == {"const": S2.dataset_id, "title": "Dataset"}
        assert "step_scale_v1" in schema["$defs"]

    def test_for_a_dataset_that_does_not_reach_processing_no_step_is_offered(self) -> None:
        display = replace(S2, license=replace(S2.license, tier=LicenseTier.DISPLAY))
        schema = order_schema(OPERATORS, display)
        assert schema["properties"]["steps"] == {"type": "array", "title": "Steps", "maxItems": 0}
        assert not [key for key in schema["$defs"] if key.startswith("step_")]

    def test_it_is_built_fresh_so_a_dataset_filter_never_changes_the_other(self) -> None:
        full = order_schema(OPERATORS)
        order_schema(OPERATORS, S2)
        assert order_schema(OPERATORS) == full


class TestWhatThePanelReads:
    """M4-13a: the schema says which steps can be a tile, and how the variables of a Zarr asset are named."""

    def test_every_step_names_its_tiers_and_kind_as_the_operator_has_them(self) -> None:
        schema = order_schema(REAL_OPERATORS)
        listed = [(key, operator) for key, operator in REAL_OPERATORS.items() if operator.listed]
        latest = {op: max(version for (name, version), _ in listed if name == op) for (op, _), _ in listed}
        for (op, version), operator in sorted(listed):
            if version != latest[op]:
                continue  # accepted, not offered
            definition = schema["$defs"][f"step_{operator.op}_v{operator.op_version}"]
            assert definition["x-earthx-tiers"] == sorted(tier.value for tier in operator.tiers)
            assert definition["x-earthx-kind"] == operator.kind

    def test_the_real_operators_are_what_the_planner_expects(self) -> None:
        schema = order_schema(REAL_OPERATORS)
        assert schema["$defs"]["step_band_math_v2"]["x-earthx-tiers"] == ["T1", "T2"]
        assert schema["$defs"]["step_band_math_v2"]["x-earthx-kind"] == "pixel"
        assert schema["$defs"]["step_reproject_v4"]["x-earthx-tiers"] == ["T2"]
        assert schema["$defs"]["step_reproject_v4"]["x-earthx-kind"] == "grid"
        assert schema["$defs"]["step_terrain_v1"]["x-earthx-tiers"] == ["T1", "T2"]
        assert schema["$defs"]["step_terrain_v1"]["x-earthx-kind"] == "focal"
        assert schema["$defs"]["step_terrain_v1"]["x-earthx-passes-values"] is False

    def test_each_step_says_whether_it_writes_only_values_it_read(self) -> None:
        """Otto, 11.11.2026: the output types the panel offers follow from the registry, through the description (M5-28)."""
        definitions = order_schema(REAL_OPERATORS)["$defs"]
        said = {name: definition["x-earthx-passes-values"] for name, definition in definitions.items() if name.startswith("step_")}
        assert said["step_band_math_v2"] is False and said["step_normalize_v4"] is False
        assert said["step_mask_v2"] is True and said["step_mask_values_v1"] is True
        assert said["step_reproject_v4"] == {"param": "resampling", "in": ["mode", "nearest"]}
        for operator in REAL_OPERATORS.values():
            definition = definitions.get(f"step_{operator.op}_v{operator.op_version}")
            if definition is not None:
                assert definition["x-earthx-passes-values"] == operator.passes_values.annotation()

    def test_the_rule_of_a_parameter_answers_as_the_core_asks_it(self) -> None:
        from types import SimpleNamespace

        from earthx.processing.operators.base import MAKES_VALUES, PASSES_VALUES, PassesValues

        picking = PassesValues(param="resampling", values=frozenset({"nearest", "mode"}))
        assert picking(SimpleNamespace(resampling="nearest")) and not picking(SimpleNamespace(resampling="bilinear"))
        assert PASSES_VALUES(SimpleNamespace()) and not MAKES_VALUES(SimpleNamespace())
        assert (PASSES_VALUES.annotation(), MAKES_VALUES.annotation()) == (True, False)

    def test_the_newest_version_of_the_bands_steps_is_offered_and_the_older_ones_are_accepted_only(self) -> None:
        """NM4-43e: the panel builds the stock of bands (version 2); NM4-71: it builds version 4 of `normalize` (adr/0020 §11, §13)."""
        steps = order_schema(REAL_OPERATORS)["properties"]["steps"]["items"]["oneOf"]
        offered = sorted(entry["$ref"].rsplit("/", 1)[1] for entry in steps)
        assert offered == [
            "step_band_math_v2",
            "step_mask_v2",
            "step_mask_values_v1",
            "step_normalize_v4",
            "step_reproject_v4",
            "step_sar_db_v1",
            "step_terrain_v1",
        ]
        for op in ("band_math", "mask"):
            assert REAL_OPERATORS.operator(op, 2).stock and REAL_OPERATORS.operator(op, 2).listed
        assert REAL_OPERATORS.operator("normalize", 4).stock and REAL_OPERATORS.operator("normalize", 4).listed
        for version in (2, 3):  # accepted: the tile, old recipes and "⚙" on a result send version 3
            assert REAL_OPERATORS.operator("normalize", version).stock
            assert not REAL_OPERATORS.operator("normalize", version).listed
        for op in ("band_math", "mask", "normalize"):
            assert not REAL_OPERATORS.operator(op, 1).stock and not REAL_OPERATORS.operator(op, 1).listed

    def test_mask_by_value_is_offered_next_to_the_mask_by_class(self) -> None:
        """DS-06b: the panel builds the form of the operator, so the process description lists it; the mask has its new title."""
        assert REAL_OPERATORS.operator("mask_values", 1).stock and REAL_OPERATORS.operator("mask_values", 1).listed
        assert REAL_OPERATORS.operator("mask", 2).title == "Mask by class"
        definitions = order_schema(REAL_OPERATORS)["$defs"]
        assert definitions["step_mask_values_v1"]["title"] == "Mask by value"
        assert definitions["step_mask_values_v1"]["x-earthx-tiers"] == ["T1", "T2"]
        assert definitions["step_mask_values_v1"]["x-earthx-kind"] == "pixel"
        params = definitions["step_mask_values_v1"]["properties"]["params"]
        assert set(params["required"]) == {"band", "condition", "values"}

    def test_the_dem_is_offered_the_mask_by_value_and_not_the_one_by_class(self) -> None:
        from tests.catalog.entries import COP_DEM_GLO_30

        offered = {key for key in order_schema(REAL_OPERATORS, COP_DEM_GLO_30)["$defs"] if key.startswith("step_")}
        assert "step_mask_values_v1" in offered and "step_mask_v2" not in offered

    def test_align_says_what_it_does_in_a_tooltip_of_its_own_words(self) -> None:
        """Review of #250: the panel shows this text as the tooltip of "Align"; it says what a grid on whole multiples gives."""
        align = order_schema(REAL_OPERATORS)["$defs"]["step_reproject_v4"]["properties"]["params"]["properties"]["align"]
        text = align["description"]
        assert "whole multiples of the resolution" in text and "line up pixel by pixel" in text
        assert "one pixel further out" in text

    def test_the_output_names_its_bands_and_an_order_for_a_raster_names_no_assets(self) -> None:
        schema = order_schema(REAL_OPERATORS)
        output = schema["$defs"]["RasterOutput"]
        assert "bands" in output["required"] and output["properties"]["bands"]["minItems"] == 1
        assert schema["properties"]["recipe_version"]["type"] == "integer"
        assert "assets" not in schema["$defs"]["InputRequest"].get("required", [])

    def test_an_order_cannot_use_the_annotations_as_parameters(self) -> None:
        step = {**SCALE_STEP, "x-earthx-tiers": ["T1"]}
        with pytest.raises(RecipeInvalid):
            parse_request(json.dumps(order(steps=[step])), OPERATORS)

    def test_the_separator_of_a_zarr_dataset_is_in_the_schema_of_its_assets(self) -> None:
        assets = order_schema(OPERATORS, SYNTHETIC_ZARR)["$defs"]["InputRequest"]["properties"]["assets"]
        assert assets["x-earthx-variable-separator"] == SYNTHETIC_ZARR.zarr.variable_separator != ""

    def test_a_cog_dataset_has_no_separator_and_nothing_is_guessed(self) -> None:
        for dataset in ("sentinel-2-c1-l2a", "cop-dem-glo-30"):
            assets = order_schema(OPERATORS, REGISTRY.get(dataset))["$defs"]["InputRequest"]["properties"]["assets"]
            assert "x-earthx-variable-separator" not in assets

    def test_without_a_dataset_there_is_no_separator(self) -> None:
        assets = order_schema(OPERATORS)["$defs"]["InputRequest"]["properties"]["assets"]
        assert "x-earthx-variable-separator" not in assets

    def test_the_separator_of_a_dataset_never_changes_the_schema_of_another(self) -> None:
        order_schema(OPERATORS, SYNTHETIC_ZARR)
        assets = order_schema(OPERATORS, S2)["$defs"]["InputRequest"]["properties"]["assets"]
        assert "x-earthx-variable-separator" not in assets


class TestProcessPerDataset:
    async def test_the_filter_names_the_dataset(self, docs_client: httpx.AsyncClient) -> None:
        body = (await docs_client.get("/processing/processes/recipe", params={"dataset": S2.dataset_id})).json()
        assert body["inputs"]["recipe"]["schema"]["$defs"]["InputRequest"]["properties"]["dataset"]["const"] == (
            S2.dataset_id
        )

    async def test_an_unknown_dataset_is_a_400_that_names_it(self, docs_client: httpx.AsyncClient) -> None:
        response = await docs_client.get("/processing/processes/recipe", params={"dataset": "no-such-dataset"})
        assert response.status_code == 400
        assert "no-such-dataset" in problem(response)["detail"]

    async def test_a_long_unknown_name_is_cut_in_the_answer(self, docs_client: httpx.AsyncClient) -> None:
        response = await docs_client.get("/processing/processes/recipe", params={"dataset": "x" * 500})
        assert response.status_code == 400
        assert len(problem(response)["detail"]) < 200


class TestWithoutAQueue:
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("GET", "/processing/jobs/" + "A" * 22),
            ("DELETE", "/processing/jobs/" + "A" * 22),
            ("POST", "/processing/jobs/" + "A" * 22 + "/restore"),
            ("GET", "/processing/jobs/" + "A" * 22 + "/results"),
            ("GET", "/processing/jobs/" + "A" * 22 + "/results/result.tif"),
            ("GET", "/processing/jobs/" + "A" * 22 + "/events"),
        ],
    )
    async def test_the_job_routes_say_so_with_a_503(
        self, docs_client: httpx.AsyncClient, method: str, path: str
    ) -> None:
        response = await docs_client.request(method, path)
        assert response.status_code == 503
        assert problem(response)["detail"] == "the job API is not available"

    async def test_placing_a_job_says_so_too(self, docs_client: httpx.AsyncClient) -> None:
        response = await docs_client.post("/processing/processes/recipe/execution", json={"inputs": {}})
        assert response.status_code == 503

    async def test_estimating_an_order_says_so_too(self, docs_client: httpx.AsyncClient) -> None:
        response = await docs_client.post("/processing/processes/recipe/estimate", json={"inputs": {}})
        assert response.status_code == 503


class TestTheRealApp:
    def test_api_main_mounts_the_router_and_hands_it_the_operators(self) -> None:
        from earthx.api.main import build_app as build_api

        app: FastAPI = build_api(DatasetRegistry((S2,)), operators=OPERATORS)
        assert app.state.earthx_operators is OPERATORS
        assert app.state.earthx_job_api is None, "set by the lifespan, once the pools are open"
        # This FastAPI keeps an included router as one route that holds the router itself.
        assert any(getattr(route, "original_router", None) is router for route in app.routes)
