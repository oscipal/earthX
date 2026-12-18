"""The child process of a raster copy or direct read (A14; :mod:`earthx.jobs.raster_child`).

The core runs in this process with a fake fetch and a fake read in place, so that no address is opened; the child as a
process of its own runs only up to the refusal of an address that ``gateway`` never lets pass (a loopback one).
"""

from __future__ import annotations

import json
import multiprocessing
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from earthx.jobs import raster_child
from earthx.jobs.display_convert import MAX_DIRECT_REQUESTS
from earthx.jobs.display_import import DisplayImporter, Failed
from earthx.jobs.raster_child import run_child
from earthx.processing import raster_convert
from earthx.processing.raster_convert import RasterFailed, gateway_open
from earthx.readers.cog import AssetPath, local_path
from tests.earthx.jobs import raster_targets

FORBIDDEN = ("psycopg", "psycopg_pool", "asyncpg", "botocore", "boto3", "earthx.objectstore")
SUPERVISOR = {"earthx.jobs.worker", "earthx.jobs.queue", "earthx.jobs.display_import", "earthx.jobs.cleanup", "earthx.jobs.main"}


class Pipe:
    """The end of the pipe the child holds: what it sends is kept, and the supervisor's answer to a turn is ``go``."""

    def __init__(self) -> None:
        self.sent: list[tuple] = []
        self.closed = False

    def send(self, message: tuple) -> None:
        self.sent.append(message)

    def recv(self) -> tuple:
        return ("go",)

    def poll(self, timeout: float = 0) -> bool:
        return False

    def close(self) -> None:
        self.closed = True


def _raster(path: Path) -> Path:
    rows, cols = np.mgrid[0:700, 0:800]
    array = ((np.sin(cols / 100) + np.cos(rows / 80) + 2) * 1000).astype("uint16")
    with rasterio.open(path, "w", driver="GTiff", height=700, width=800, count=1, dtype="uint16", crs="EPSG:32632",
                       transform=from_origin(500000, 5500000, 10, 10)) as out:
        out.write(array, 1)
    return path


def _workdir(tmp_path: Path, **job: Any) -> Path:
    workdir = tmp_path / "work"
    workdir.mkdir()
    values = {"dataset_id": "entry-a", "source": "https://data.example.org/a.tif", "mode": "convert", "format": "geotiff",
              "max_bytes": 2 * 1024**3, "room_limited": False, **job}
    (workdir / "job.json").write_text(json.dumps(values))
    return workdir


def _copying(source: Path):
    def make(pacer: Any):
        def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, None]:
            pacer.wait("data.example.org")
            target.write_bytes(source.read_bytes())
            pacer.account("data.example.org", 2)
            return target.stat().st_size, None

        return fetch

    return make


def test_a_copy_speaks_the_messages_of_a_vector_import(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(raster_child, "gateway_fetch", _copying(_raster(tmp_path / "in.tif")))
    conn, workdir = Pipe(), _workdir(tmp_path)
    raster_child._run(workdir, conn)
    assert conn.sent[0] == ("pace", "data.example.org")
    assert conn.sent[1] == ("account", "data.example.org", 2, False, None, None, None, None)
    progress = [message for message in conn.sent if message[0] == "progress"]
    assert progress and all(message[1:3] == (0, 1) and message[3] >= 0 for message in progress)
    (_, info) = conn.sent[-1]
    assert conn.sent[-1][0] == "done" and set(info) == {"outcome", "peak_mb"} and info["outcome"] == "passed"
    assert conn.closed and (workdir / "data.tif").exists() and (workdir / "result.json").exists()


def test_a_direct_read_goes_through_the_read_in_place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = _raster(tmp_path / "in.tif")
    opened: list[str] = []

    def factory(pacer: Any):
        @contextmanager
        def open_remote(url: str) -> Iterator[AssetPath]:
            opened.append(url)
            pacer.wait("data.example.org")
            yield local_path(source.parent, source.name, dataset_id="raster", item_id="file", asset="data")
            pacer.account("data.example.org", 4)

        return open_remote

    monkeypatch.setattr(raster_child, "gateway_open", factory)
    conn, workdir = Pipe(), _workdir(tmp_path, mode="direct", format="cog")
    raster_child._run(workdir, conn)
    assert opened == ["https://data.example.org/a.tif"] and conn.sent[-1][0] == "done"
    assert conn.sent[0] == ("pace", "data.example.org")
    assert conn.sent[-2] == ("account", "data.example.org", 4, False, None, None, None, None)
    assert sorted(path.name for path in workdir.iterdir()) == ["job.json", "result.json"]


def test_a_direct_read_of_many_requests_is_one_message_the_raster_thread_takes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 4-band COG read in place makes about 130 requests in one turn: one ``account``, which the raster thread takes
    (``MAX_DIRECT_REQUESTS``) and the limit of a vector import refuses."""

    @contextmanager
    def counted() -> Iterator[Any]:
        yield SimpleNamespace(take=lambda: (250, 0))

    def run_convert(workdir: Path, *, fetch: Any, open_remote: Any, beat: Any) -> dict[str, Any]:
        with open_remote("https://data.example.org/a.tif"):
            pass
        return {"outcome": "passed", "peak_mb": 0.0}

    monkeypatch.setattr(raster_convert, "counting_gdal_lines", lambda **kwargs: counted())
    monkeypatch.setattr(raster_child, "run_convert", run_convert)
    monkeypatch.setattr(raster_child, "gateway_open", lambda pacer: gateway_open(pacer, resolve=lambda host, port: ("93.184.216.34",)))
    conn = Pipe()
    raster_child._run(_workdir(tmp_path, mode="direct", format="cog"), conn)
    accounts = [message for message in conn.sent if message[0] == "account"]
    assert [message[2] for message in accounts] == [250]
    # The turn names the key of the address GDAL connects to (M6-26 §2.5), and only the key.
    assert [message for message in conn.sent if message[0] == "pace"] == [("pace", "data.example.org", "addr:93.184.216.34")]

    class Turns:
        def __init__(self) -> None:
            self.accounted: list[int] = []

        def ask(self, host: str, *, address: str | None = None, until: float | None = None) -> None: ...

        def account(
            self, host: str, requests: int, failed: bool, retry_after: float | None, kind: str | None = None, *,
            address_failed: bool | None = None, crawl_delay: float | None = None,
        ) -> None:
            self.accounted.append(requests)

    class Process:
        def kill(self) -> None:
            raise AssertionError("the supervisor killed the child")

    turns = Turns()
    for message in conn.sent:
        DisplayImporter._read(message, turns, Process(), MAX_DIRECT_REQUESTS)  # type: ignore[arg-type]
    assert turns.accounted == [250]
    with pytest.raises(Failed):
        DisplayImporter._read(accounts[0], Turns(), SimpleNamespace(kill=lambda: None))  # type: ignore[arg-type]


def test_a_refusal_goes_over_the_pipe_as_its_code_and_detail(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refusing(pacer: Any):
        def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, None]:
            raise RasterFailed("robots", ("rule:disallow", "group:ours"))

        return fetch

    monkeypatch.setattr(raster_child, "gateway_fetch", refusing)
    conn = Pipe()
    raster_child._run(_workdir(tmp_path), conn)
    assert conn.sent == [("failed", "robots", ["rule:disallow", "group:ours"])] and conn.closed


def test_a_failed_check_is_done_with_its_outcome(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    flat = tmp_path / "flat.tif"
    with rasterio.open(flat, "w", driver="GTiff", height=600, width=600, count=1, dtype="uint8", crs="EPSG:32632",
                       transform=from_origin(500000, 5500000, 10, 10)) as out:
        out.write(np.full((1, 600, 600), 9, dtype="uint8"))
    monkeypatch.setattr(raster_child, "gateway_fetch", _copying(flat))
    conn = Pipe()
    raster_child._run(_workdir(tmp_path), conn)
    assert conn.sent[-1][0] == "done" and conn.sent[-1][1]["outcome"] == "failed"


def test_an_unforeseen_error_leaves_the_child_as_a_named_failure_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("https://data.example.org/secret-name.tif exploded")

    monkeypatch.setattr(raster_child, "run_convert", broken)
    monkeypatch.setattr("os.setpgrp", lambda: None)
    conn = Pipe()
    run_child(str(_workdir(tmp_path)), conn)
    assert len(conn.sent) == 1 and conn.sent[0][0] == "failed" and conn.closed
    assert "secret-name" not in repr(conn.sent)


def test_the_child_as_a_process_ends_with_a_code_and_never_opens_an_address_the_gateway_refuses(tmp_path: Path) -> None:
    workdir = _workdir(tmp_path, source="https://localhost/a.tif")
    context = multiprocessing.get_context("spawn")
    parent, child = context.Pipe(duplex=True)
    process = context.Process(target=run_child, args=(str(workdir), child))
    process.start()
    child.close()
    received = []
    while parent.poll(60):
        try:
            received.append(parent.recv())
        except EOFError:
            break
    process.join(60)
    assert process.exitcode == 0
    assert received == [("failed", "address", [])], "no turn is asked for a host the gateway never reaches"


def test_a_spawned_child_has_no_database_pool_object_store_or_supervisor() -> None:
    context = multiprocessing.get_context("spawn")
    parent, child = context.Pipe(duplex=True)
    process = context.Process(target=raster_targets.probe_modules, args=(child,))
    process.start()
    child.close()
    method, loaded = parent.recv()
    process.join(60)
    assert method == "spawn" and "earthx.processing.raster_convert" in loaded and "earthx.jobs.raster_child" in loaded
    assert [name for name in loaded if name.split(".")[0] in FORBIDDEN or name.startswith(FORBIDDEN)] == []
    assert SUPERVISOR.isdisjoint(loaded)
