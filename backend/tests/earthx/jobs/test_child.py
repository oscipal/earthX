"""The child process of one run (adr/0013 §5.3, §6.2, §8 point 11; plan M4-08a §3.5).

What the child loads, how it speaks over the pipe, and a real run of the core in it on a
synthetic scene, with the same two seams the core's own tests use.
"""

from __future__ import annotations

import json
import multiprocessing
import threading
import time
import warnings
import zipfile
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from rio_cogeo.cogeo import cog_validate

import earthx.jobs as jobs_package
from earthx.jobs import child
from earthx.processing import RunCancelled
from earthx.processing.operators import REGISTRY
from earthx.processing.recipe import job_recipe_document
from earthx.processing.source_turns import pace_reads
from earthx.processing.upgrade import recipe_of_any_version
from tests.earthx.jobs import child_targets
from tests.earthx.processing import sources
from tests.earthx.processing.recipes import CROP, resolved

FORBIDDEN = ("psycopg", "psycopg_pool", "asyncpg", "botocore", "boto3", "earthx.objectstore")
SIZE = 512


def _start(context: str, target: Callable[..., None], *args: Any) -> tuple[multiprocessing.process.BaseProcess, Any]:
    ctx = multiprocessing.get_context(context)
    parent, child = ctx.Pipe(duplex=True)
    process = ctx.Process(target=target, args=(*args, child))
    process.start()
    child.close()
    return process, parent


def _no_key_hosts() -> list[str]:
    """The addresses of a stub recipe: a host without a key, so the child waits for none (M5-48)."""
    return ["https://plain.example.invalid/a.tif"]


def _messages(process: multiprocessing.process.BaseProcess, parent: Any, timeout: float = 90) -> list[tuple]:
    """Everything the child sends until it closes its end; then the child is joined."""
    received = []
    while parent.poll(timeout):
        try:
            received.append(parent.recv())
        except EOFError:
            break
    process.join(timeout)
    assert not process.is_alive()
    return received


class TestWhatTheChildLoads:
    """The reverse of tests/earthx/processing/test_import_is_pure.py: not the core alone, but the child as `jobs` starts it."""

    def test_a_spawned_child_has_no_database_pool_object_store_or_supervisor(self) -> None:
        process, parent = _start("spawn", child_targets.probe_modules)
        (method, loaded), *rest = _messages(process, parent)
        assert rest == [] and method == "spawn"
        assert "earthx.jobs.child" in loaded and "earthx.processing.core" in loaded
        offenders = [name for name in loaded if name.split(".")[0] in FORBIDDEN or name.startswith(FORBIDDEN)]
        assert offenders == []
        assert "earthx.access.download" not in loaded, "the export uses access.crop_rules, never the crop (M4-11 F1)"
        supervisor = [
            name
            for name in loaded
            if name
            in {
                "earthx.jobs.worker",
                "earthx.jobs.queue",
                "earthx.jobs.submit",
                "earthx.jobs.cleanup",
                "earthx.jobs.main",
            }
        ]
        assert supervisor == []

    def test_the_child_of_a_pyramid_build_has_no_database_pool_or_object_store_either(self) -> None:
        """The same K3 for the second child (M5-30b part 8b-2): it reads items from the work directory and knows no database."""
        process, parent = _start("spawn", child_targets.probe_overview_modules)
        (method, loaded), *rest = _messages(process, parent)
        assert rest == [] and method == "spawn"
        assert "earthx.jobs.overview_child" in loaded and "earthx.processing.overview_build" in loaded
        offenders = [name for name in loaded if name.split(".")[0] in FORBIDDEN or name.startswith(FORBIDDEN)]
        assert offenders == []
        supervisor = [
            name
            for name in loaded
            if name
            in {
                "earthx.jobs.worker",
                "earthx.jobs.queue",
                "earthx.jobs.overviews",
                "earthx.jobs.overview_builder",
                "earthx.jobs.submit",
                "earthx.jobs.cleanup",
                "earthx.jobs.main",
            }
        ]
        assert supervisor == []

    def test_counter_sample_a_forked_child_inherits_the_database_driver(self) -> None:
        """M9 of adr/0013: `fork` carried psycopg into the child. If this stops seeing it, the check above proves nothing."""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)  # fork in a process with threads
            process, parent = _start("fork", child_targets.probe_modules)
            (method, loaded), *_ = _messages(process, parent)
        assert method == "fork"
        assert "psycopg" in loaded

    def test_the_package_imports_nothing_so_importing_the_child_does_not_load_the_supervisor(self) -> None:
        init = Path(jobs_package.__file__)
        assert [line for line in init.read_text().splitlines() if line.startswith(("import ", "from "))] == []


class TestPeak:
    def test_the_peak_is_vmhwm_of_this_process_in_mb(self) -> None:
        """Measured in a process of its own: in a worker the mark holds what earlier tests peaked at (NM4-23 follow-up)."""
        process, parent = _start("spawn", child_targets.measure_high_water)
        (measured, *rest) = _messages(process, parent)
        assert rest == []
        before, with_block, after = measured
        assert before > 10
        assert with_block >= before + 100
        assert after >= before + 100, "a high-water mark does not fall"


def _scene(tmp_path: Path) -> Path:
    return sources.build_band_cog(tmp_path / "scene.tif", sources.ramp(SIZE, SIZE, 1200))


def _recipe_json(href: str | None = None) -> str:
    entry = resolved("ITEM_BIG", "big", href=href or sources.url("big"))
    data = {
        "recipe_version": 1,
        "inputs": [
            {"name": "s2", "dataset": "synthetic", "groups": [["ITEM_BIG"]], "assets": ["big"], "resolved": [entry]}
        ],
        "aoi": sources.whole(SIZE, SIZE),
        "steps": [],
        "output": {"kind": "raster", "format": "cog", "dtype": "float32"},
    }
    return json.dumps(data)


def _run_real_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recipe: str, *, cancel: bool = False
) -> tuple[list[tuple], Path]:
    workdir = tmp_path / "run"
    workdir.mkdir()
    (workdir / "recipe.json").write_text(recipe)
    monkeypatch.setenv("CHILD_COG", str(_scene(tmp_path)))
    process, parent = _start("spawn", child_targets.end_to_end, str(workdir))
    if cancel:
        parent.send("cancel")
    return _messages(process, parent), workdir


class TestTheReportOfADoneRun:
    def test_it_carries_the_resampled_mark_the_panel_reads_from_the_job(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Plan M4-09, Otto's condition on F2: a result that had a coarser asset read onto a finer grid says so."""
        (tmp_path / "result.tif").write_bytes(b"x")
        (tmp_path / "recipe.json").write_text("{}")
        for resampled in (True, False):
            result = SimpleNamespace(
                properties={},
                scaling=(),
                blocks=1,
                valid_pixels=1,
                engine={},
                meta=SimpleNamespace(width=1, height=1, bands=(object(),), resampled=resampled),
                path=tmp_path / "result.tif",
            )
            sent: list[Any] = []
            conn = SimpleNamespace(send=sent.append, poll=lambda: False, close=lambda: None)
            monkeypatch.setattr(child, "recipe_of_any_version", lambda raw, registry: SimpleNamespace(output=None, hrefs=_no_key_hosts))
            monkeypatch.setattr(child, "run", lambda recipe, _result=result, **_: _result)
            monkeypatch.setattr(child, "worker_environment", nullcontext)
            child._run(tmp_path, conn)
            assert sent[-1][0] == "done" and sent[-1][1]["resampled"] is resampled


class TestARealRun:
    def test_the_child_runs_the_recipe_and_leaves_result_and_mask(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        messages, workdir = _run_real_child(tmp_path, monkeypatch, _recipe_json())
        kinds = [message[0] for message in messages]
        assert kinds[-1] == "done" and kinds.count("done") == 1 and set(kinds[:-1]) == {"progress"}
        done = messages[-1][1]
        assert (workdir / "result.tif").is_file() and (workdir / "mask.tif").is_file()
        assert cog_validate(str(workdir / "result.tif"))[0]
        assert (done["width"], done["height"], done["bands"]) == (SIZE, SIZE, 1)
        assert done["bytes"] == (workdir / "result.tif").stat().st_size
        assert done["blocks"] >= 1 and done["valid_pixels"] > 0
        assert done["resampled"] is False

    def test_progress_counts_blocks_and_carries_the_peak(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        messages, _ = _run_real_child(tmp_path, monkeypatch, _recipe_json())
        progress = [message for message in messages if message[0] == "progress"]
        assert progress and [(m[1], m[2]) for m in progress][-1][0] == progress[-1][2]
        assert all(m[3] > 0 for m in progress)

    def test_the_peak_of_the_whole_child_stays_under_the_limit_of_m4_07a(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """M4-07a F11: 500 MB per child, measured as VmHWM and as in the image, without boto3."""
        messages, _ = _run_real_child(tmp_path, monkeypatch, _recipe_json())
        peak = messages[-1][1]["peak_mb"]
        assert 100 < peak < 500, peak

    def test_what_the_child_reports_about_the_result_names_no_address_and_no_coordinate(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        messages, _ = _run_real_child(tmp_path, monkeypatch, _recipe_json())
        text = json.dumps(messages[-1][1])
        assert sources.HOST not in text and "https://" not in text and "ITEM_BIG" not in text
        assert "coordinates" not in text

    def test_a_cancel_message_stops_the_run_at_the_next_block_and_removes_the_files(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        messages, workdir = _run_real_child(tmp_path, monkeypatch, _recipe_json(), cancel=True)
        assert messages[-1] == ("failed", "cancelled", {"error": "RunCancelled"})
        assert sorted(path.name for path in workdir.iterdir()) == ["recipe.json"]


class TestEveryFailureIsNamedAndNothingElseLeaves:
    def test_a_recipe_that_does_not_validate(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        messages, _ = _run_real_child(tmp_path, monkeypatch, json.dumps({"recipe_version": 2}))
        assert [message[:2] for message in messages] == [("failed", "recipe_invalid")]

    def test_text_that_is_not_json(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        messages, _ = _run_real_child(tmp_path, monkeypatch, "not json {")
        assert [message[:2] for message in messages] == [("failed", "recipe_invalid")]

    def test_an_address_the_gateway_refuses(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        messages, _ = _run_real_child(tmp_path, monkeypatch, _recipe_json("https://127.0.0.1/ITEM_BIG/big.tif"))
        assert [message[:2] for message in messages] == [("failed", "rejected")]

    def test_a_missing_recipe_file_is_unknown_and_gives_no_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        workdir = tmp_path / "empty"
        workdir.mkdir()
        monkeypatch.setenv("CHILD_COG", str(_scene(tmp_path)))
        process, parent = _start("spawn", child_targets.end_to_end, str(workdir))
        assert _messages(process, parent) == [("failed", "unknown", {"error": "FileNotFoundError"})]

    def test_a_memory_error_is_named_out_of_memory(self, tmp_path: Path) -> None:
        process, parent = _start("spawn", child_targets.run_out_of_memory, str(tmp_path))
        assert _messages(process, parent) == [("progress", 1, 2, 1.0), ("failed", "out_of_memory", {"error": "MemoryError"})]
        assert process.exitcode == 0, "the child reported it and ended by itself; nothing was killed"


# --- an export (M4-11a) ------------------------------------------------------------


def _export_json(groups: list[list[str]]) -> str:
    items = [item for group in groups for item in group]
    entries = [resolved(item, "big", href=sources.url(item.lower()), scale=None, offset=None) for item in items]
    aoi = sources.whole(SIZE, SIZE)
    data = {
        "recipe_version": 1,
        "inputs": [
            {
                "name": "input", "dataset": "synthetic", "groups": groups, "assets": ["big"], "resolved": entries,
                "footprints": {item: aoi for item in items},
            }
        ],
        "aoi": aoi,
        "steps": [],
        "output": dict(CROP),
        "recipe_id": "E" * 22,
    }  # fmt: skip
    return json.dumps(data)


ATTACHMENTS = {
    "files": {"ATTRIBUTION.txt": "Synthetic\n", "citation.bib": "@misc{synthetic}\n", "aoi.geojson": "{}"},
    "attribution": ["Synthetic"],
}


class TestTheRunChildNamesAReadThatBrokeAndNoOtherWay:
    def test_a_block_that_could_not_be_read_is_named_with_the_class_of_the_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from rasterio.errors import RasterioIOError

        def broken(workdir: Path, conn: Any) -> None:
            raise RasterioIOError("Read failed. See previous exception for details.")

        monkeypatch.setattr(child, "_run", broken)
        parent, end = multiprocessing.Pipe()
        child.run_child(str(tmp_path), end)
        assert parent.recv() == ("failed", "source_read_failed", {"error": "RasterioIOError"})


class TestARealExport:
    def _run(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, attachments: bool = True):
        workdir = tmp_path / "run"
        workdir.mkdir()
        (workdir / "recipe.json").write_text(_export_json([["ITEM_A", "ITEM_B"], ["ITEM_C"]]))
        if attachments:
            (workdir / "attachments.json").write_text(json.dumps(ATTACHMENTS))
        monkeypatch.setenv("CHILD_COG", str(_scene(tmp_path)))
        process, parent = _start("spawn", child_targets.end_to_end, str(workdir))
        return _messages(process, parent), workdir

    def test_the_child_leaves_export_zip_and_names_it(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        messages, workdir = self._run(tmp_path, monkeypatch)
        kind, done = messages[-1]
        assert kind == "done"
        assert done["files"] == ["export.zip"] and done["groups"] == 2 and done["assets"] == 1
        assert sorted(path.name for path in workdir.iterdir()) == ["attachments.json", "export.zip", "recipe.json"]
        with zipfile.ZipFile(workdir / "export.zip") as archive:
            assert archive.namelist() == done["members"]
            assert archive.read("ATTRIBUTION.txt") == b"Synthetic\n"
            assert json.loads(archive.read("recipe.json"))["recipe_id"] == "E" * 22
            in_zip = archive.read("recipe.json")
        body = recipe_of_any_version((workdir / "recipe.json").read_bytes(), REGISTRY).model_dump(mode="json")
        served = job_recipe_document(
            body,
            attribution=done["attribution"],
            result=done,
            started=datetime.fromisoformat(done["started"]),
            finished=datetime.fromisoformat(done["finished"]),
            methods=done["methods"],
        )
        assert in_zip == served, "the link of api and the file in the ZIP are one file (K4)"
        assert done["bytes"] == (workdir / "export.zip").stat().st_size
        assert 0 < done["peak_mb"] < 500

    def test_what_it_reports_names_no_address_and_no_coordinate(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        messages, _ = self._run(tmp_path, monkeypatch)
        text = json.dumps(messages[-1][1])
        assert sources.HOST not in text and "https://" not in text and "coordinates" not in text
        assert "ITEM_A" not in text

    def test_without_its_attachments_it_fails_and_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        messages, workdir = self._run(tmp_path, monkeypatch, attachments=False)
        assert [message[:2] for message in messages] == [("failed", "unknown")]
        assert sorted(path.name for path in workdir.iterdir()) == ["recipe.json"]


# --- the turns of its reads (M6-26) --------------------------------------------------


@pytest.fixture(autouse=True)
def _no_turns_left() -> Iterator[None]:
    """A run in the process of pytest leaves its ended turns set, as the child does; the next test starts without."""
    yield
    pace_reads(None)


class _Pipe:
    def __init__(self, *answers: Any, broken: bool = False) -> None:
        self.sent: list[Any] = []
        self._answers = list(answers)
        self._broken = broken

    def send(self, message: Any) -> None:
        if self._broken:
            raise BrokenPipeError()
        self.sent.append(message)

    def poll(self, timeout: float = 0.0) -> bool:
        return bool(self._answers)

    def recv(self) -> Any:
        return self._answers.pop(0)


class TestTheTurnsOfItsReads:
    def test_a_read_asks_for_its_turn_and_goes_on_the_answer(self) -> None:
        pipe = _Pipe(("go",))
        turns = child.RunTurns(pipe)
        turns.wait("data.geo.admin.ch")
        turns.account("data.geo.admin.ch", 3, failed=True, retry_after=None, kind="refused")
        assert pipe.sent == [("pace", "data.geo.admin.ch"), ("account", "data.geo.admin.ch", 3, True, None, "refused")]

    def test_a_cancel_while_it_waits_ends_the_run_and_every_read_after_it(self) -> None:
        """Review S1: Zarr's other keys go on in their threads; none asks for a turn after the cancel."""
        pipe = _Pipe("cancel")
        turns = child.RunTurns(pipe)
        with pytest.raises(RunCancelled):
            turns.wait("data.geo.admin.ch")
        with pytest.raises(RunCancelled):
            turns.wait("data.geo.admin.ch")
        assert pipe.sent == [("pace", "data.geo.admin.ch")]

    def test_a_read_waiting_when_the_run_ends_stops_waiting(self) -> None:
        pipe = _Pipe()
        turns = child.RunTurns(pipe)
        ended = threading.Timer(0.3, turns.end)
        ended.start()
        with pytest.raises(RunCancelled):
            turns.wait("data.geo.admin.ch")
        assert pipe.sent == [("pace", "data.geo.admin.ch")]

    def test_reads_in_several_threads_ask_one_at_a_time(self) -> None:
        class Answering(_Pipe):
            def __init__(self) -> None:
                super().__init__()
                self.open = 0
                self.most = 0

            def send(self, message: Any) -> None:
                super().send(message)
                if message[0] == "pace":
                    self.open += 1
                    self.most = max(self.most, self.open)
                    self._answers.append(("go",))

            def recv(self) -> Any:
                time.sleep(0.01)
                self.open -= 1
                return super().recv()

        pipe = Answering()
        turns = child.RunTurns(pipe)
        threads = [threading.Thread(target=turns.wait, args=("data.geo.admin.ch",)) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        assert pipe.most == 1 and [m[0] for m in pipe.sent] == ["pace"] * 8

    def test_an_account_to_a_supervisor_that_is_gone_hides_no_error_and_ends_the_turns(self) -> None:
        turns = child.RunTurns(_Pipe(broken=True))
        turns.account("data.geo.admin.ch", 1, failed=True)
        with pytest.raises(RunCancelled):
            turns.wait("data.geo.admin.ch")

    def test_another_answer_is_an_error(self) -> None:
        with pytest.raises(RuntimeError):
            child.RunTurns(_Pipe(("progress",))).wait("data.geo.admin.ch")

    @pytest.mark.parametrize(
        ("host", "paces"),
        [
            ("data.geo.admin.ch", True),
            ("e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com", True),
            ("results.example.invalid", False),
            (sources.HOST, False),
        ],
    )
    def test_only_a_source_with_a_line_takes_turns(self, host: str, paces: bool) -> None:
        assert child.RunTurns(_Pipe()).paces(host) is paces

    def test_its_read_timeout_is_the_lines(self) -> None:
        turns = child.RunTurns(_Pipe())
        assert turns.timeout_s("data.bev.gv.at") == 30
        assert turns.timeout_s("data.geo.admin.ch") is None

    def test_the_turns_are_ended_when_the_run_ends(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A read Zarr still has under way after the run failed asks for no turn and reads nothing (review S1)."""
        from earthx.readers import limits

        (tmp_path / "recipe.json").write_text("{}")
        monkeypatch.setattr(child, "recipe_of_any_version", lambda raw, registry: SimpleNamespace(output=None, hrefs=_no_key_hosts))
        monkeypatch.setattr(child, "worker_environment", nullcontext)

        def failing(recipe: Any, **_: Any) -> None:
            assert isinstance(limits.paced_reads(), child.RunTurns)
            raise ValueError("a run that fails")

        monkeypatch.setattr(child, "run", failing)
        pipe = _Pipe()
        with pytest.raises(ValueError):
            child._run(tmp_path, pipe)
        turns = limits.paced_reads()
        assert isinstance(turns, child.RunTurns)
        with pytest.raises(RunCancelled):
            turns.wait("data.geo.admin.ch")
        assert pipe.sent == []
