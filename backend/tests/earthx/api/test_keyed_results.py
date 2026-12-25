"""The tiles of a result read with a key, for its owner alone, under ``/keyed/results/`` in `api` (M5-48 §2.10, J7).

The routes are those of the tiler's results, in the application ``api`` mounts at ``/keyed``; the store is the S3 of
`moto` with the files the supervisor uploads, and GDAL reads the local copies (``result_tiles.gdal_path``, as in
``test_result_tiles``). The session and the owner check are stand-ins; the SQL of the check is in ``test_keyed_queue``.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from earthx.api import result_tiles
from earthx.api.key_lock import NO_STORE
from earthx.api.keyed_results import ResultOwners
from earthx.api.keyed_tiles import KEYED_PREFIX, build_keyed_app
from earthx.api.result_tiles import ResultSources
from earthx.identity.sessions import SESSION_COOKIE
from earthx.objectstore.results import Store, new_result_id, upload_result
from tests.catalog.entries import REGISTRY

from ..objectstore.conftest import ENDPOINT, store, store_env  # noqa: F401 - fixtures
from .test_result_tiles import TILE, mask_files, result_file  # noqa: F401 - fixtures


class Accounts:
    async def session(self, session_id: str | None) -> Any:
        if not session_id or not session_id.startswith("session-"):
            return None
        return SimpleNamespace(account_id=session_id.removeprefix("session-"))


class Owners:
    """The owner check as the queue answers it: ``owned`` holds ``(account, result_id)``."""

    def __init__(self) -> None:
        self.owned: set[tuple[str, str]] = set()
        self.asked: list[tuple[str, str]] = []
        self.down = False

    async def owns(self, account: str, result_id: str) -> bool:
        self.asked.append((account, result_id))
        if self.down:
            raise psycopg.OperationalError("connection to server at db.internal failed")
        return (account, result_id) in self.owned


class Rig:
    def __init__(self, client: TestClient, app: FastAPI, owners: Owners, opened: list[str]) -> None:
        self.client, self.app, self.owners, self.opened = client, app, owners, opened

    def get(self, path: str, account: str | None = "a") -> httpx.Response:
        self.client.cookies.clear()
        if account is not None:
            self.client.cookies.set(SESSION_COOKIE, f"session-{account}")
        return self.client.get(f"{KEYED_PREFIX}{path}")


def tile(result_id: str) -> str:
    z, x, y = TILE
    return f"/results/{result_id}/tiles/WebMercatorQuad/{z}/{x}/{y}.png?rescale=-1,1"


@pytest.fixture
def rig(
    store: Store,  # noqa: F811
    result_file: Path,  # noqa: F811
    mask_files: dict[str, Path],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Rig]:
    opened: list[str] = []

    def local(url: str) -> str:
        opened.append(url)
        return str(mask_files["all"]) if url.split("?")[0].endswith("mask.tif") else str(result_file)

    monkeypatch.setattr(result_tiles, "gdal_path", local)
    keyed = build_keyed_app(REGISTRY)
    owners = Owners()
    keyed.state.earthx_gdal_options = {}
    keyed.state.earthx_accounts = Accounts()
    keyed.state.earthx_results = ResultSources(store, clock=lambda: 0.0, keyed=True)
    keyed.state.earthx_result_owners = owners
    parent = FastAPI()
    parent.mount(KEYED_PREFIX, keyed)
    with TestClient(parent, base_url="https://testserver") as client:
        yield Rig(client, keyed, owners, opened)


def _upload(store: Store, result_file: Path, mask: Path, keyed: str | None) -> str:  # noqa: F811
    result_id = new_result_id()
    upload_result(store, result_id, "result.tif", result_file, keyed=keyed)
    upload_result(store, result_id, "mask.tif", mask, keyed=keyed)
    return result_id


@pytest.fixture
def keyed_result(store: Store, result_file: Path, mask_files: dict[str, Path]) -> str:  # noqa: F811
    return _upload(store, result_file, mask_files["all"], "cdse")


def _private(response: httpx.Response) -> None:
    assert response.headers["cache-control"] == NO_STORE
    assert "Cookie" in response.headers.get("vary", "")


def test_the_owner_sees_the_tiles_tilejson_and_statistics(rig: Rig, keyed_result: str) -> None:
    rig.owners.owned.add(("a", keyed_result))
    for path in (tile(keyed_result), f"/results/{keyed_result}/WebMercatorQuad/tilejson.json",
                 f"/results/{keyed_result}/statistics"):
        response = rig.get(path)
        assert response.status_code == 200, path
        _private(response)
    tilejson = rig.get(f"/results/{keyed_result}/WebMercatorQuad/tilejson.json").json()
    assert tilejson["tiles"][0].startswith(f"https://testserver{KEYED_PREFIX}/results/{keyed_result}/tiles/")


@pytest.mark.parametrize("account", [None, "b"])
def test_without_a_session_or_for_another_account_it_is_no_result_and_nothing_is_read(
    rig: Rig, keyed_result: str, account: str | None
) -> None:
    rig.owners.owned.add(("a", keyed_result))
    response = rig.get(tile(keyed_result), account=account)
    assert response.status_code == 404
    assert response.json() == {"detail": "there is no such result"}
    _private(response)
    assert rig.opened == []
    assert rig.owners.asked == ([] if account is None else [("b", keyed_result)])


def test_an_unknown_result_and_a_malformed_one_answer_alike(rig: Rig) -> None:
    unknown = new_result_id()
    rig.owners.owned.add(("a", unknown))
    assert rig.get(tile(unknown)).status_code == 404, "owned in the queue, but not in the store"
    assert rig.get(tile("not-a-result")).status_code == 404
    assert ("a", "not-a-result") not in rig.owners.asked, "a malformed identifier asks nobody"


def test_a_result_read_without_a_key_is_the_tilers_and_not_served_here(
    rig: Rig, store: Store, result_file: Path, mask_files: dict[str, Path]  # noqa: F811
) -> None:
    plain = _upload(store, result_file, mask_files["all"], None)
    rig.owners.owned.add(("a", plain))
    assert rig.get(tile(plain)).status_code == 404
    assert rig.opened == []


def test_the_free_parameters_stay_refused(rig: Rig, keyed_result: str) -> None:
    rig.owners.owned.add(("a", keyed_result))
    assert rig.get(tile(keyed_result) + "&expression=b1*2").status_code == 400


def test_a_queue_that_cannot_be_reached_is_503_and_names_nothing(
    rig: Rig, keyed_result: str, caplog: pytest.LogCaptureFixture
) -> None:
    rig.owners.down = True
    response = rig.get(tile(keyed_result))
    assert response.status_code == 503
    assert "db.internal" not in response.text + caplog.text
    assert keyed_result not in caplog.text


def test_without_the_queue_or_accounts_every_result_is_no_result(rig: Rig, keyed_result: str) -> None:
    rig.owners.owned.add(("a", keyed_result))
    app = rig.app
    app.state.earthx_result_owners = None
    assert rig.get(tile(keyed_result)).status_code == 404
    app.state.earthx_result_owners, app.state.earthx_accounts = rig.owners, None
    assert rig.get(tile(keyed_result)).status_code == 404


class _Pool:
    def __init__(self, answers: list[bool]) -> None:
        self.answers, self.asked = answers, 0

    def connection(self) -> Any:
        pool = self

        class _Connection:
            def __enter__(self) -> Any:
                return self

            def __exit__(self, *exc: Any) -> None:
                return None

            def execute(self, sql: str, args: tuple[str, str]) -> Any:
                pool.asked += 1
                return SimpleNamespace(fetchone=lambda: (1,) if pool.answers.pop(0) else None)

        return _Connection()


@pytest.mark.anyio
async def test_a_yes_is_kept_a_minute_and_a_no_never() -> None:
    now = [0.0]
    pool = _Pool([False, True, False])
    owners = ResultOwners(pool, clock=lambda: now[0])  # type: ignore[arg-type]
    result_id = new_result_id()
    assert not await owners.owns("a", result_id)
    assert await owners.owns("a", result_id)
    assert await owners.owns("a", result_id) and pool.asked == 2, "the yes is kept"
    now[0] = 61.0
    assert not await owners.owns("a", result_id), "asked again after a minute: the job is gone"
    assert pool.asked == 3
