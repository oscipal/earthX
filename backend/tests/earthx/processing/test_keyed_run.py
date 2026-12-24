"""A run of the worker core on files that lie on a key host, read with the run's key (M5-48 plan §2.3, §2.4, §4).

The two synthetic slices of `test_export_radar` lie in the S3 fixture at the key host of the CDSE entry, which verifies
every signature with botocore; the core reads them through the gateway of the run (:func:`run_key_for`) and writes the
same files as from a host without a key. Without the key, with another key or with one the fixture refuses, the run
fails before it writes a result, and the key is in no file of the work directory and no log line.
"""

from __future__ import annotations

import json
import logging
import zipfile
from pathlib import Path
from typing import Any

import pytest

from earthx.processing import failure_kind, run
from earthx.processing.errors import CredentialMissing, UnsupportedRecipe
from earthx.processing.keyed import credential_for, key_provider_of, run_key_for
from earthx.readers.keyed import KeyedReadFailed
from tests.canaries import found_in
from tests.catalog.entries import REGISTRY
from tests.earthx.processing import test_export_radar as radar
from tests.earthx.processing.testops import OPERATORS
from tests.s3_fixture import S3Fixture

PROVIDER = REGISTRY.key_provider(REGISTRY.get("sentinel-1-grd-cdse"))
STORE = PROVIDER.check_host
KEY_ID = "AKIAFANGWERTJOBRUN01"
SECRET = "fangwert/job-run+secret0000000000000000"
VALUES = {"access_key_id": KEY_ID, "secret_access_key": SECRET}
CANARIES = (KEY_ID, SECRET)
PUBLIC = ("93.184.216.34",)


def _keyed_url(name: str) -> str:
    return f"https://{STORE}/eodata/{name}.tif"


def keyed_recipe(aoi: dict[str, Any]) -> Any:
    recipe = radar.recipe(radar.items(), aoi)
    data = recipe.model_dump(mode="json")
    for entry in data["inputs"][0]["resolved"]:
        entry["asset"]["href"] = _keyed_url(entry["asset"]["item_id"])
    return type(recipe).model_validate_json(json.dumps(data))


@pytest.fixture
def s3(slices: dict[str, Path]) -> S3Fixture:
    fixture = S3Fixture(region=PROVIDER.s3_region, secrets={KEY_ID: SECRET})
    for name, path in slices.items():
        fixture.put(STORE, f"/eodata/{name}.tif", path.read_bytes(), KEY_ID)
    return fixture


slices = radar.slices
served = radar.served


def _export(recipe: Any, workdir: Path, key: Any) -> Any:
    workdir.mkdir(parents=True, exist_ok=True)
    crop = radar.crop_zip(radar.items(), radar.ACROSS)
    return run(
        recipe, workdir=workdir, progress=lambda done, total: None, operators=OPERATORS,
        attachments=radar.attachments(crop), key=key,
    )  # fmt: skip


def _members(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist() if name.endswith(".tif")}


def test_the_run_reads_with_its_key_what_it_reads_without_one(
    s3: S3Fixture, served: None, tmp_path: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    aoi = radar.ACROSS
    plain = _export(radar.recipe(radar.items(), aoi), tmp_path / "plain", None)
    recipe = keyed_recipe(aoi)
    assert key_provider_of(recipe.hrefs()) == "cdse"
    with run_key_for("cdse", VALUES, recipe.hrefs(), transport=s3.transport(), resolve=lambda host, port: PUBLIC) as key:
        keyed = _export(recipe, tmp_path / "keyed", key)
    assert _members(keyed.path) == _members(plain.path) and _members(keyed.path)
    signed = [seen for seen in s3.seen if seen.status in (200, 206)]
    assert signed and {seen.key_id for seen in signed} == {KEY_ID}
    files = b"".join(path.read_bytes() for path in (tmp_path / "keyed").rglob("*") if path.is_file())
    assert not found_in(files.decode("latin-1"), CANARIES)
    logs = "\n".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records)
    assert not found_in(logs + "".join(capfd.readouterr()), CANARIES)
    assert "secret" not in repr(key).lower() and KEY_ID not in repr(key)
    assert _provenance(keyed.path)["access"] == {"via": "user_key", "provider": "cdse"}
    assert "access" not in _provenance(plain.path), "a run without a key writes the file it wrote before"


def _provenance(path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(path) as archive:
        [name] = [name for name in archive.namelist() if name.endswith("recipe.json")]
        return json.loads(archive.read(name))["provenance"]


def test_a_run_on_a_key_host_without_its_key_fails_before_it_reads(s3: S3Fixture, served: None, tmp_path: Path) -> None:
    with pytest.raises(CredentialMissing) as failed:
        _export(keyed_recipe(radar.ACROSS), tmp_path, None)
    assert failure_kind(failed.value) == "credential_missing" and s3.seen == []


@pytest.mark.parametrize(
    ("secrets", "kind"),
    [({"AKIAFANGWERTOTHER001": "x" * 40}, "credential_unknown"), ({KEY_ID: "y" * 40}, "credential_rejected")],
)
def test_a_refused_key_fails_the_run_by_its_kind(
    slices: dict[str, Path], served: None, tmp_path: Path, secrets: dict[str, str], kind: str
) -> None:
    fixture = S3Fixture(region=PROVIDER.s3_region, secrets=secrets)
    for name, path in slices.items():
        fixture.put(STORE, f"/eodata/{name}.tif", path.read_bytes(), *secrets)
    recipe = keyed_recipe(radar.ACROSS)
    with run_key_for("cdse", VALUES, recipe.hrefs(), transport=fixture.transport(), resolve=lambda h, p: PUBLIC) as key:
        with pytest.raises(KeyedReadFailed) as failed:
            _export(recipe, tmp_path, key)
    assert failure_kind(failed.value) == kind
    assert not found_in(repr(failed.value) + str(failed.value), CANARIES)


@pytest.mark.parametrize(
    "values",
    [{}, {"access_key_id": KEY_ID}, {"access_key_id": KEY_ID, "secret_access_key": 7}, "not a mapping"],
)
def test_values_that_are_no_key_of_the_kind_are_none(values: Any) -> None:
    with pytest.raises(CredentialMissing):
        credential_for("cdse", values)


def test_a_provider_that_is_not_listed_has_no_key() -> None:
    with pytest.raises(CredentialMissing):
        credential_for("nobody", VALUES)


def test_a_run_without_a_key_host_needs_no_key() -> None:
    assert key_provider_of(["https://plain.example.invalid/a.tif"]) is None


def test_a_run_on_the_key_hosts_of_two_providers_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    from earthx.processing import keyed

    lines = {STORE: "cdse", "other.example.invalid": "other"}
    monkeypatch.setattr(
        keyed, "host_line", lambda host: type("Line", (), {"credential": lines.get(host)})() if host in lines else None
    )
    with pytest.raises(UnsupportedRecipe):
        key_provider_of([_keyed_url("a"), "https://other.example.invalid/b.tif"])


def test_the_recipe_json_of_a_keyed_job_names_the_provider_and_no_other_changes() -> None:
    """§2.9: `api` writes the same provenance for the link as the export for its ZIP; without a key, the old bytes."""
    from earthx.processing.recipe import job_recipe_document

    body = {"recipe_id": "r", "inputs": []}
    plain = job_recipe_document(body, attribution=["A"], result={}, started=None, finished=None)
    keyed = job_recipe_document(body, attribution=["A"], result={}, started=None, finished=None, keyed="cdse")
    assert b'"access"' not in plain and b"user_key" not in plain
    document = json.loads(keyed)
    assert document["provenance"]["access"] == {"provider": "cdse", "via": "user_key"}
    del document["provenance"]["access"]
    assert document == json.loads(plain)
