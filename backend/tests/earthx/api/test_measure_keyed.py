"""The measuring tool of M5-47 (plan §4.2) runs every step against the fixtures and prints nothing but numbers.

The catalogue is the synthetic CDSE page, the store the S3 fixture with a GCP COG at two made-up addresses; the
``/vsicurl/`` way is left out, because GDAL would go to the real host. The key is a canary: it, the addresses, the host
of the store and the ETag must not reach the output, the JSON or a log line.
"""

from __future__ import annotations

import json
import logging
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import rasterio
import rasterio.shutil
from rasterio.errors import NotGeoreferencedWarning, RasterioIOError

from earthx.adapters import stac_api
from earthx.api import measure_keyed
from earthx.api.measure_keyed import (
    FILTER_GAP_S,
    CannotMeasure,
    Measurement,
    case_of,
    read_key_file,
    render,
    warning_kind,
)
from earthx.gateway import Gateway, Policy
from earthx.readers.credential import Credential
from earthx.readers.head_cache import header_layout
from earthx.readers.keyed_probe import ProbeAnswer
from tests.canaries import found_in
from tests.catalog.entries import REGISTRY
from tests.earthx.readers import mini_gcp
from tests.s3_fixture import S3Fixture

ENTRY = REGISTRY.get("sentinel-1-grd-cdse")
PROVIDER = REGISTRY.key_provider(ENTRY)
STORE = PROVIDER.check_host
CATALOGUE = "stac.dataspace.copernicus.eu"
PAGE = json.loads((Path(__file__).resolve().parents[2] / "fixtures" / "cdse" / "search_page.json").read_text("utf-8"))
KEY = "AKIAFANGWERTMESSUNG1"
SECRET = "fangwert/messung+secret000000000000000"
FILES = [f"s3://eodata/synthetic-{n}/measurement/scene-{n}-vv-cog.tiff" for n in (1, 2)]
RESOLVE = lambda host, port: ("93.184.216.34",)  # noqa: E731 - one fixed address for every host of the test


def cog(directory: Path, note_bytes: int = 0) -> bytes:
    """``mini_gcp`` as a COG; with a note in its header, a header longer than the opener's first request (Otto's run 2,
    21.12.2026: the head of a GRD COG of CDSE was never cached)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        plain = mini_gcp.build_mini_gcp(directory / "plain.tif")
        if note_bytes:
            with rasterio.open(plain, "r+") as dataset:
                dataset.update_tags(NOTE="n" * note_bytes)
        rasterio.shutil.copy(plain, directory / "scene.tif", driver="COG", BLOCKSIZE=32, COMPRESS="ZSTD")
    return (directory / "scene.tif").read_bytes()


@pytest.fixture(autouse=True)
def no_pause_of_an_earlier_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """The dialect's pause after a 429 holds for the process; a test of another module must not leave it here."""
    monkeypatch.setattr(stac_api, "_PAUSED_UNTIL", {})


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    return cog(tmp_path_factory.mktemp("measure"))


@pytest.fixture(scope="module")
def long_scene(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    return cog(tmp_path_factory.mktemp("measure-long"), 40_000)


class Sources(httpx.AsyncBaseTransport):
    """The catalogue answers ``catalogue`` (the synthetic page by default), the store is the S3 fixture; ``refuse``
    answers a request of the store instead, if it gives an answer."""

    def __init__(
        self,
        s3: S3Fixture,
        *,
        catalogue: httpx.Response | None = None,
        refuse: Callable[[httpx.Request], httpx.Response | None] = lambda request: None,
        searches: list[dict[str, Any]] | None = None,
    ) -> None:
        self._s3 = s3.transport()
        self._catalogue = catalogue
        self._refuse = refuse
        self._searches = searches

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.headers["host"] == CATALOGUE:
            if self._searches is not None and request.method == "POST":
                self._searches.append(json.loads(request.content))
            if self._catalogue is not None:
                return httpx.Response(self._catalogue.status_code, content=self._catalogue.content)
            return httpx.Response(200, json=PAGE)
        refused = self._refuse(request)
        return refused if refused is not None else await self._s3.handle_async_request(request)


def measure(
    scene: bytes, *, sleeps: list[float] | None = None, **sources: Any
) -> tuple[dict[str, Any], S3Fixture]:
    s3 = S3Fixture(region=PROVIDER.s3_region, secrets={KEY: SECRET})
    for href in FILES:
        s3.put(STORE, "/" + href.removeprefix("s3://"), scene, KEY)
    s3.put(STORE, "/" + PROVIDER.check_object, b"<manifest/>", KEY)

    async def no_sleep(_: float) -> None:
        return None

    def build(policy: Policy) -> Gateway:
        return Gateway(policy, transport=Sources(s3, **sources), resolve=RESOLVE, sleep=no_sleep)

    credential = Credential("cdse", "s3", {"access_key_id": KEY, "secret_access_key": SECRET})
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        results = Measurement(
            REGISTRY, credential, FILES, build_gateway=build, ways=("opener_cold", "opener_head"), resolve=RESOLVE,
            sleep=(sleeps if sleeps is not None else []).append,
        ).run()
    return results, s3


def names_nothing(results: dict[str, Any], s3: S3Fixture, caplog: pytest.LogCaptureFixture) -> None:
    text = render(results) + json.dumps(results) + caplog.text
    etags = {seen.headers.get("if-match") for seen in s3.seen} - {None}
    assert found_in(text, (KEY, SECRET, STORE, "synthetic-1", "scene-2", *etags)) == []


def test_every_step_runs_and_the_output_names_nothing_but_numbers(
    scene: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    results, s3 = measure(scene)

    assert set(results) == {
        "check", "head", "etag", "tiles", "tps", "redirects", "filter", "stretch", "parallel", "gdal_warnings",
    }
    assert not [(name, value) for name, value in results.items() if isinstance(value, dict) and "failed" in value]
    assert results["check"]["state"] == "valid"
    assert results["etag"] == {"right": "206", "wrong": "412 PreconditionFailed"}
    for row in results["head"]:
        assert row["gcps"] == len(mini_gcp.gcps()) and row["answer"] == "206" and row["etag"] is True
        assert row["header"] == "found" and row["head_bytes"] == row["header_bytes"] > 0
        assert row["file_mb"] == round(len(scene) / 2**20, 1)
    assert {row["way"] for row in results["tiles"]} == {"opener_cold", "opener_head"}
    assert len(results["tiles"]) == len(FILES) * 2 * (1 + 5)
    assert all(row["requests"] >= 1 and row["kib"] >= 0 and "failed" not in row for row in results["tiles"])
    assert results["redirects"]["redirected"] == 0 and results["redirects"]["other_hosts"] == 0
    assert [row["at_once"] for row in results["parallel"]["at_once"]] == list(range(1, 9))
    # The scene is a few KiB: a range behind its end is 416, the first one is read.
    assert results["parallel"]["at_once"][0]["outcomes"] == {"206": 1}
    for row in results["parallel"]["at_once"] + results["parallel"]["one_after_another"]:
        assert set(row["outcomes"]) <= {"206", "416 InvalidRange"} and row["cases"].get("ok", 0) >= 1
    assert [row["kib"] for row in results["parallel"]["one_after_another"]] == [16, 4096]
    assert results["filter"]["without"] == {"items": len(PAGE["features"])}
    assert set(results["filter"]) == {"without", *(f.property for f in ENTRY.search_filters)}
    for search_filter in ENTRY.search_filters:
        row = results["filter"][search_filter.property]
        assert row["condition"] and row["items"] == len(PAGE["features"]) and 0 <= row["matching"] <= row["items"]
    names_nothing(results, s3, caplog)


class TestRunTwo:
    """Otto's run 2 (21.12.2026): no head cached, the tiles a bare ``RasterioIOError``, ``parallel`` almost only ``403``,
    ``filter`` a bare ``UpstreamError`` and 150 lines of one GDAL warning."""

    def test_a_header_longer_than_the_first_request_is_cached_whole(
        self, long_scene: bytes, caplog: pytest.LogCaptureFixture
    ) -> None:
        results, s3 = measure(long_scene)
        end = header_layout(long_scene).end
        assert end is not None and end > 16 * 1024
        assert all(row["head_bytes"] == row["header_bytes"] == end for row in results["head"])
        assert results["etag"] == {"right": "206", "wrong": "412 PreconditionFailed"}
        names_nothing(results, s3, caplog)

    def test_refusals_of_the_store_are_told_apart_by_their_code_and_name_nothing(
        self, scene: bytes, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Ranges of 4 MiB are refused: an S3 code says whose refusal it is; the message (with the canaries) stays out."""
        caplog.set_level(logging.DEBUG)
        codes = iter(["AccessDenied", "SignatureDoesNotMatch", "SlowDown"] * 20)

        def refuse(request: httpx.Request) -> httpx.Response | None:
            start, _, end = request.headers.get("range", "bytes=0-0").removeprefix("bytes=").partition("-")
            if int(end) - int(start) + 1 < 4 * 1024 * 1024:
                return None
            body = f"<Error><Code>{next(codes)}</Code><Message>{KEY} {SECRET} {STORE}</Message></Error>"
            return httpx.Response(403, content=body.encode())

        results, s3 = measure(scene, refuse=refuse)
        rows = results["parallel"]["at_once"]
        seen = {label for row in rows for label in row["outcomes"]}
        assert seen == {"403 AccessDenied", "403 SignatureDoesNotMatch", "403 SlowDown"}
        assert {case for row in rows for case in row["cases"]} == {"denied", "signature", "limit"}
        small, large = results["parallel"]["one_after_another"]
        assert small["cases"].get("ok", 0) >= 1 and not {"denied", "signature", "limit"} & set(small["cases"])
        assert "ok" not in large["cases"]
        names_nothing(results, s3, caplog)

    def test_a_tile_gdal_cannot_read_names_the_status_and_nothing_of_the_text(self) -> None:
        from earthx.api.measure_keyed import _kind

        error = RasterioIOError(f"/vsicurl/https://{STORE}/eodata/{KEY}.tiff: HTTP response code: 403 {SECRET}")
        assert _kind(error) == "RasterioIOError 403"
        assert _kind(RasterioIOError(f"{STORE} {KEY}")) == "RasterioIOError"

    def test_the_comparison_way_asks_the_size_with_the_get_it_is_signed_for(self, scene: bytes) -> None:
        credential = Credential("cdse", "s3", {"access_key_id": KEY, "secret_access_key": SECRET})
        _, options = Measurement(REGISTRY, credential, FILES, resolve=RESOLVE)._vsicurl(0)
        assert options["CPL_VSIL_CURL_USE_HEAD"] == "NO"
        assert found_in(options["GDAL_HTTP_HEADERS"], (SECRET,)) == []

    def test_a_refused_search_names_its_status_and_the_word_of_the_source_and_waits_its_turn(
        self, scene: bytes, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG)
        waf = httpx.Response(429, json={"error": "WAF", "message": f"Rate limit exceeded {KEY} {STORE}"})
        sleeps: list[float] = []
        results, s3 = measure(scene, catalogue=waf, sleeps=sleeps)
        without = results["filter"]["without"]
        assert without["status"] == 429 and without["failed"] == "UpstreamError"
        assert without["before"] == {"failed": "UpstreamError", "status": 429, "error": "WAF"}
        assert FILTER_GAP_S in sleeps and 31.0 in sleeps
        names_nothing(results, s3, caplog)

    def test_gdal_warnings_are_counted_per_step_and_never_printed(
        self, scene: bytes, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG)
        results, s3 = measure(scene)
        assert "tiles" not in results["gdal_warnings"] or "unsupported option" not in results["gdal_warnings"]["tiles"]
        assert "does not support option" not in caplog.text
        names_nothing(results, s3, caplog)

    def test_the_splines_own_warning_is_not_counted_and_fails_nothing(self, scene: bytes) -> None:
        """H28 = 1: run 4 counted 1106 of it in ``tiles``; it is the sign that the spline was handed over."""
        results, _ = measure(scene)
        assert all(not any("SRC_METHOD" in kind for kind in kinds) for kinds in results["gdal_warnings"].values())
        assert all(
            not (isinstance(results[step], dict) and results[step].get("failed") == "gdal_option")
            for step in ("head", "etag", "tiles", "tps", "stretch")
        )

    def test_another_option_gdal_refuses_fails_its_step(self, scene: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "earthx.readers.cog.warp_options", lambda georeferencing: {"SRC_METHOD": "GCP_TPS", "NOT_AN_OPTION": "1"}
        )
        results, _ = measure(scene)
        assert results["tiles"] == {"failed": "gdal_option"}
        assert results["gdal_warnings"]["tiles"]["unsupported option"] > 0
        assert all("NOT_AN_OPTION" not in kind for kinds in results["gdal_warnings"].values() for kind in kinds)


class TestTheFilterStep:
    """Run 3 (21.12.2026): the query extension answered 400; every search filter goes as CQL2 JSON and is checked."""

    def test_each_search_filter_is_asked_alone_as_cql2_json(self, scene: bytes) -> None:
        bodies: list[dict[str, Any]] = []
        measure(scene, searches=bodies)
        assert len(bodies) == 1 + len(ENTRY.search_filters)
        assert "filter" not in bodies[0] and all("query" not in body for body in bodies)
        assert all(body["filter-lang"] == "cql2-json" for body in bodies[1:])

    def test_a_value_some_but_not_all_items_have_is_chosen_and_a_range_is_its_lower_half(self) -> None:
        from earthx.api.measure_keyed import _probe_condition

        items = [{"properties": {"sat:orbit_state": state}} for state in ("ascending", "descending", "descending")]
        orbit = next(f for f in ENTRY.search_filters if f.property == "sat:orbit_state")
        assert _probe_condition(orbit, items).values == ("ascending",)
        relative = next(f for f in ENTRY.search_filters if f.property == "sat:relative_orbit")
        condition = _probe_condition(relative, [])
        assert (condition.minimum, condition.maximum) == (1.0, 88)


class TestTheCases:
    @pytest.mark.parametrize(
        ("answer", "case"),
        [
            (ProbeAnswer(206), "ok"),
            (ProbeAnswer(403, code="SignatureDoesNotMatch"), "signature"),
            (ProbeAnswer(403, code="RequestTimeTooSkewed"), "signature"),
            (ProbeAnswer(503, code="SlowDown"), "limit"),
            (ProbeAnswer(429), "limit"),
            (ProbeAnswer(403, code="AccessDenied"), "denied"),
            (ProbeAnswer(403), "other"),
            (ProbeAnswer(None, kind="UpstreamTimeout"), "no_answer"),
        ],
    )
    def test_each_answer_has_one_case(self, answer: ProbeAnswer, case: str) -> None:
        assert case_of(answer) == case

    @pytest.mark.parametrize(
        ("message", "kind"),
        [
            ("CPLE_NotSupported in warp options does not support option SRC_METHOD", None),
            ("CPLE_NotSupported:warp options does not support option SRC_METHOD", None),
            ("CPLE_NotSupported in warp options does not support option NOT_AN_OPTION", "unsupported option"),
            (f"CPLE_AppDefined in /vsicurl/https://{STORE}/{KEY}", "CPLE_AppDefined"),
            (f"something about {STORE}", "other"),
        ],
    )
    def test_a_warning_is_its_code_or_a_fixed_label(self, message: str, kind: str | None) -> None:
        assert warning_kind(message) == kind


class TestTheKeyFile:
    @staticmethod
    def _elsewhere(tmp_path: Path) -> Path:
        work = tmp_path / "work"
        work.mkdir()
        return work

    def _write(self, tmp_path: Path, data: object) -> Path:
        path = tmp_path / "key.json"
        path.write_text(json.dumps(data), "utf-8")
        return path

    def test_a_good_file_gives_the_key_and_the_files(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(self._elsewhere(tmp_path))
        values, files = read_key_file(self._write(tmp_path, {"access_key_id": KEY, "secret_access_key": SECRET, "files": FILES}))
        assert values == {"access_key_id": KEY, "secret_access_key": SECRET} and files == FILES

    @pytest.mark.parametrize(
        "data",
        [
            {"access_key_id": KEY, "secret_access_key": SECRET},
            {"access_key_id": KEY, "secret_access_key": SECRET, "files": FILES[:1]},
            {"access_key_id": KEY, "secret_access_key": SECRET, "files": FILES * 2},
            {"access_key_id": KEY, "secret_access_key": SECRET, "files": FILES, "extra": 1},
            [KEY, SECRET],
        ],
        ids=["no-files", "one-file", "four-files", "extra-field", "not-an-object"],
    )
    def test_a_wrong_file_is_refused_without_its_values(self, tmp_path: Path, data: object) -> None:
        with pytest.raises(CannotMeasure) as caught:
            read_key_file(self._write(tmp_path, data))
        assert found_in(str(caught.value), (KEY, SECRET)) == []

    def test_a_file_in_the_working_directory_is_refused(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        with pytest.raises(CannotMeasure, match="inside the working directory"):
            read_key_file(self._write(tmp_path, {}))

    def test_main_names_only_the_kind_of_a_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(self._elsewhere(tmp_path))
        monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX-test/0.1 (+https://example.invalid)")
        path = tmp_path / "key.json"
        path.write_text("{" + KEY + SECRET, "utf-8")
        assert measure_keyed.main(["--key", str(path)]) == 1
        out = capsys.readouterr()
        assert "cannot be read as JSON" in out.err and found_in(out.out + out.err, (KEY, SECRET)) == []


class TestAStopNamesItsStep:
    """Otto, 20.12.2026: the block stopped with a bare ``ValueError``. A stop now names its step; an own error keeps its
    text where that text is fixed (naming a field or a variable), any other error is its kind alone."""

    UA_VALUE = "fangwert-agent/1.0 (fangwert@example.invalid)"

    def _key_file(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, data: object) -> Path:
        work = tmp_path / "work"
        work.mkdir()
        monkeypatch.chdir(work)
        path = tmp_path / "key.json"
        path.write_text(json.dumps(data), "utf-8")
        return path

    def _run(self, path: Path, capsys: pytest.CaptureFixture[str]) -> str:
        assert measure_keyed.main(["--key", str(path)]) == 1
        out = capsys.readouterr()
        return out.out + out.err

    def _good(self) -> dict[str, object]:
        return {"access_key_id": KEY, "secret_access_key": SECRET, "files": FILES}

    def test_a_bad_user_agent_names_the_step_and_the_variable_not_its_value(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("EARTHX_USER_AGENT", self.UA_VALUE)
        text = self._run(self._key_file(tmp_path, monkeypatch, self._good()), capsys)
        assert "measure failed at user_agent: ValueError: EARTHX_USER_AGENT:" in text
        assert found_in(text, (self.UA_VALUE, "fangwert", KEY, SECRET)) == []

    @pytest.mark.parametrize("value", [None, 12, "", f" {SECRET}", {"value": SECRET}], ids=repr)
    def test_a_key_value_that_is_no_text_stops_at_the_key_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], value: object
    ) -> None:
        monkeypatch.delenv("EARTHX_USER_AGENT", raising=False)
        data = {**self._good(), "secret_access_key": value}
        text = self._run(self._key_file(tmp_path, monkeypatch, data), capsys)
        assert "measure failed at key_file: CannotMeasure: secret_access_key is text" in text
        assert found_in(text, (KEY, SECRET)) == []

    def test_a_foreign_error_is_its_kind_and_step_alone(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.delenv("EARTHX_USER_AGENT", raising=False)

        def broken() -> None:
            raise ValueError(f"{SECRET} {KEY} {FILES[0]} {STORE}")

        monkeypatch.setattr(measure_keyed, "dataset_registry", broken)
        text = self._run(self._key_file(tmp_path, monkeypatch, self._good()), capsys)
        assert text.strip().splitlines()[-1] == "measure failed at registry: ValueError"
        assert found_in(text, (KEY, SECRET, FILES[0], STORE, "synthetic")) == []

    def test_a_file_outside_the_store_stops_at_the_rewrite_without_its_address(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.delenv("EARTHX_USER_AGENT", raising=False)
        elsewhere = ["https://fangwert.example.invalid/a-vv-cog.tiff", "s3://other-bucket/fangwert-vv-cog.tiff"]
        text = self._run(self._key_file(tmp_path, monkeypatch, {**self._good(), "files": elsewhere}), capsys)
        assert "measure failed at rewrite: CannotMeasure:" in text
        assert found_in(text, ("fangwert", "other-bucket", KEY, SECRET)) == []

    def test_the_files_of_the_entry_pass_every_step_before_the_gateway(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The shape of Otto's file: two `s3://eodata/…/measurement/…-vv-cog.tiff`, default User-Agent, the released
        registry without a database. The run itself is stopped at the gateway, so nothing goes out."""
        monkeypatch.delenv("EARTHX_USER_AGENT", raising=False)

        def no_run(self: Measurement) -> dict[str, object]:
            raise StopIteration

        monkeypatch.setattr(Measurement, "run", no_run)
        text = self._run(self._key_file(tmp_path, monkeypatch, self._good()), capsys)
        assert text.strip().splitlines()[-1] == "measure failed: StopIteration"
