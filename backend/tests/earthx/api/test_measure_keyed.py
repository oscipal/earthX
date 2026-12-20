"""The measuring tool of M5-47 (plan §4.2) runs every step against the fixtures and prints nothing but numbers.

The catalogue is the synthetic CDSE page, the store the S3 fixture with a GCP COG at two made-up addresses; the
``/vsicurl/`` way is left out, because GDAL would go to the real host. The key is a canary: it, the addresses, the host
of the store and the ETag must not reach the output, the JSON or a log line.
"""

from __future__ import annotations

import json
import logging
import warnings
from pathlib import Path

import httpx
import pytest
import rasterio
import rasterio.shutil
from rasterio.errors import NotGeoreferencedWarning

from earthx.api import measure_keyed
from earthx.api.measure_keyed import CannotMeasure, Measurement, read_key_file, render
from earthx.gateway import Gateway, Policy
from earthx.readers.credential import Credential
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


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    directory = tmp_path_factory.mktemp("measure")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        plain = mini_gcp.build_mini_gcp(directory / "plain.tif")
        rasterio.shutil.copy(plain, directory / "scene.tif", driver="COG", BLOCKSIZE=32, COMPRESS="ZSTD")
    return (directory / "scene.tif").read_bytes()


class Sources(httpx.AsyncBaseTransport):
    def __init__(self, s3: S3Fixture) -> None:
        self._s3 = s3.transport()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.headers["host"] == CATALOGUE:
            return httpx.Response(200, json=PAGE)
        return await self._s3.handle_async_request(request)


def test_every_step_runs_and_the_output_names_nothing_but_numbers(
    scene: bytes, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    s3 = S3Fixture(region=PROVIDER.s3_region, secrets={KEY: SECRET})
    for href in FILES:
        s3.put(STORE, "/" + href.removeprefix("s3://"), scene, KEY)
    s3.put(STORE, "/" + PROVIDER.check_object, b"<manifest/>", KEY)

    async def no_sleep(_: float) -> None:
        return None

    def build(policy: Policy) -> Gateway:
        return Gateway(policy, transport=Sources(s3), resolve=lambda host, port: ("93.184.216.34",), sleep=no_sleep)

    credential = Credential("cdse", "s3", {"access_key_id": KEY, "secret_access_key": SECRET})
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        results = Measurement(
            REGISTRY, credential, FILES, build_gateway=build, ways=("opener_cold", "opener_head"),
            resolve=lambda host, port: ("93.184.216.34",),
        ).run()

    assert set(results) == {"check", "head", "etag", "tiles", "tps", "redirects", "filter", "stretch", "parallel"}
    assert not [(name, value) for name, value in results.items() if isinstance(value, dict) and "failed" in value]
    assert results["check"]["state"] == "valid"
    assert results["etag"] == {"right": "206", "wrong": "412"}
    assert all(row["head_bytes"] and row["gcps"] == len(mini_gcp.gcps()) for row in results["head"])
    assert {row["way"] for row in results["tiles"]} == {"opener_cold", "opener_head"}
    assert len(results["tiles"]) == len(FILES) * 2 * (1 + 5)
    assert all(row["requests"] >= 1 and row["kib"] >= 0 for row in results["tiles"])
    assert results["redirects"]["redirected"] == 0 and results["redirects"]["other_hosts"] == 0
    assert [row["at_once"] for row in results["parallel"]] == list(range(1, 9))
    assert results["filter"]["without"] and results["filter"]["ascending_only"]

    text = render(results) + json.dumps(results) + caplog.text
    etags = {seen.headers.get("if-match") for seen in s3.seen} - {None}
    assert found_in(text, (KEY, SECRET, STORE, "synthetic-1", "scene-2", *etags)) == []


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
