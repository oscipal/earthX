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
