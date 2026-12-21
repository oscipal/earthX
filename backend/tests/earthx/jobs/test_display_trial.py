"""The trial of the vector import for Otto's machine (A4 plan §14): bounded, writes nothing, names no address."""

from __future__ import annotations

import json
import multiprocessing
import threading
import time
from pathlib import Path

import psycopg
import pytest

from earthx.jobs import display_trial
from earthx.jobs.config import WorkerConfig
from earthx.jobs.display_import import DisplayImporter
from earthx.jobs.entry import ChildTarget
from tests.integration.listed_rows import insert_row


def _entry(db: psycopg.Connection, dataset_id: str, resources: list[dict], state: str = "published") -> None:
    insert_row(db, dataset_id, state=state)
    db.execute(
        "UPDATE public.earthx_listed_entry SET content = content || jsonb_build_object('earthx:distributions', %s::jsonb)"
        " WHERE dataset_id = %s", (json.dumps(resources), dataset_id))


@pytest.fixture
def entries(db: psycopg.Connection):
    db.execute("DELETE FROM public.earthx_listed_entry")
    _entry(db, "a", [{"format": "Shapefile", "href": "https://one.example.org/a.zip"}])
    _entry(db, "b", [{"format": "GeoJSON", "href": "https://one.example.org/b.geojson"}])
    _entry(db, "c", [{"format": "GPKG", "href": "https://two.example.org/c.gpkg"}])
    _entry(db, "d", [{"format": "WMS", "href": "https://three.example.org/wms"}])
    _entry(db, "e", [{"format": "GeoJSON", "href": "http://four.example.org/e.geojson"}])
    _entry(db, "f", [{"format": "KML", "href": "https://five.example.org/f.kml"}], state="link_hidden")
    yield
    db.execute("DELETE FROM public.earthx_listed_entry")


def test_one_published_https_file_per_host_at_most_the_limit(db: psycopg.Connection, entries: None) -> None:
    picked = display_trial.pick_sources(db, 10, "a4")
    assert sorted(host for host, _, _ in picked) == ["one.example.org", "two.example.org"]
    assert len(display_trial.pick_sources(db, 1, "a4")) == 1


def test_the_turns_of_a_host_are_kept_in_the_process() -> None:
    turns = display_trial.LocalTurns("one.example.org", spacing=0.2)
    turns.ask("one.example.org")
    assert turns.waiting and turns.step() and not turns.waiting
    turns.account("one.example.org", 2, False, None)
    turns.ask("one.example.org")
    assert not turns.step(), "the next request waits for the spacing"
    time.sleep(0.45)
    assert turns.step()
    turns.account("one.example.org", 1, False, None, crawl_delay=0.6)
    turns.ask("one.example.org")
    time.sleep(0.45)
    assert not turns.step(), "a Crawl-delay holds over the spacing"
    turns = display_trial.LocalTurns("one.example.org")
    turns.ask("xn--mnchen-3ya.example.org")
    assert turns.step(), "the host as the child spells it"
    with pytest.raises(ValueError):
        turns.ask("one.example.org")


@pytest.mark.parametrize("count", ["0", "51", "-3"])
def test_the_number_of_files_is_bounded(count: str) -> None:
    with pytest.raises(SystemExit):
        display_trial._parse_args(["--max-files", count])


def test_one_file_through_the_child_gives_numbers_and_no_address(tmp_path: Path) -> None:
    importer = DisplayImporter(
        WorkerConfig(workdir=tmp_path, terminate_grace_seconds=1.0), None, name="t",  # type: ignore[arg-type]
        context=multiprocessing.get_context("spawn"), stopping=threading.Event(), connect=lambda: None,  # type: ignore[arg-type,return-value]
        database_ok=lambda: None, target=ChildTarget("tests.earthx.jobs.display_targets", "succeed"),
    )
    outcome = display_trial._one(importer, tmp_path, "data.example.org", "https://data.example.org/secret/path.zip")
    assert outcome["code"] == "passed" and outcome["features"] == 3 and outcome["geometry"] == "polygon"
    assert (outcome["source_kb"], outcome["tiles_kb"], outcome["tiles"]) == (0.1, 0.0, 1) and "source_mb" not in outcome
    assert "example.org" not in json.dumps(outcome)
    assert list(tmp_path.iterdir()) == [], "nothing of the file stays"
    importer = DisplayImporter(
        WorkerConfig(workdir=tmp_path, terminate_grace_seconds=1.0), None, name="t",  # type: ignore[arg-type]
        context=multiprocessing.get_context("spawn"), stopping=threading.Event(), connect=lambda: None,  # type: ignore[arg-type,return-value]
        database_ok=lambda: None, target=ChildTarget("tests.earthx.jobs.display_targets", "note"),
    )
    assert display_trial._one(importer, tmp_path, "data.example.org", "https://data.example.org/x")["code"] == "zip_many"


# --- Feature services (A4b) ------------------------------------------------------------------------------------------


def test_a_trial_of_services_takes_its_services_from_the_drafts_only() -> None:
    with pytest.raises(SystemExit):
        display_trial._parse_args(["--profile", "vector-service"])
    args = display_trial._parse_args(["--profile", "vector-service", "--drafts", "/tmp/d.json"])
    assert args.profile == "vector-service" and args.max_files is None
    with pytest.raises(SystemExit):
        display_trial._parse_args(["--profile", "vector-elsewhere", "--max-files", "3"])


def test_the_drafts_give_at_most_ten_services_one_per_host(tmp_path: Path) -> None:
    drafts = [{"host": f"h{i % 12}.example.org", "format": "wfs", "pages": 1, "href": f"https://h{i % 12}.example.org/w"}
              for i in range(30)]
    path = tmp_path / "d.json"
    path.write_text(json.dumps(drafts))
    picked = display_trial.read_drafts(path)
    assert len(picked) == display_trial.MAX_SERVICES == 10
    assert len({host for host, *_ in picked}) == 10


@pytest.mark.parametrize("text", ["{}", "[1]", '[{"host": "a.example.org", "format": "wfs"}]',
                                  '[{"host": "", "format": "wfs", "href": "https://a.example.org"}]', "nope"])
def test_drafts_that_are_no_list_of_services_are_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "d.json"
    path.write_text(text)
    with pytest.raises(ValueError):
        display_trial.read_drafts(path)


def test_a_service_goes_through_the_child_with_its_profile_page_by_page(tmp_path: Path) -> None:
    importer = DisplayImporter(
        WorkerConfig(workdir=tmp_path, terminate_grace_seconds=1.0), None, name="t",  # type: ignore[arg-type]
        context=multiprocessing.get_context("spawn"), stopping=threading.Event(), connect=lambda: None,  # type: ignore[arg-type,return-value]
        database_ok=lambda: None, target=ChildTarget("tests.earthx.jobs.display_targets", "service_pages"),
    )
    href = "https://wfs.example.org/wfs?SERVICE=WFS&REQUEST=GetFeature&TYPENAMES=secret"
    outcome = display_trial._one(importer, tmp_path, "wfs.example.org", href, "vector-service")
    assert outcome["code"] == "passed", outcome
    assert "secret" not in json.dumps(outcome) and "example.org" not in json.dumps(outcome)
    assert display_trial._one(importer, tmp_path, "wfs.example.org", href)["code"] == "tool_missing"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("outcome", "paging"), [
    ({"code": "passed", "detail": ["pages:4", "read:3500", "matched:3500"]}, "complete"),
    ({"code": "check_empty", "detail": ["pages:4", "read:3500", "matched:3500", "dropped:2"]}, "complete"),
    ({"code": "passed", "detail": ["pages:3", "read:2400"]}, "complete_no_count"),
    ({"code": "paging_unstable", "detail": ["pages:5", "read:4900", "matched:5000"]}, "gap"),
    ({"code": "passed", "detail": ["pages:5", "read:4900", "matched:5000"]}, "gap"),
    ({"code": "paging_unstable", "detail": ["pages:2", "read:1500", "matched:5000", "dup:3"]}, "duplicates"),
    ({"code": "truncated", "detail": ["pages:3", "read:3000"]}, "truncated"),
    ({"code": "time_limit", "detail": [], "seconds": 1800.0}, "time_limit"),
    ({"code": "http_503", "detail": []}, "other"),
    ({"code": "passed", "detail": ["pages:x", "read:", "matched:99999999999999"]}, "complete_no_count"),
    ({"code": "too_many"}, "too_many"),
    ({"code": "no_features", "detail": []}, "other"),
])
def test_the_pages_of_a_service_are_whole_or_named_by_what_broke_them(outcome: dict, paging: str) -> None:
    assert display_trial.paging_of(outcome) == paging


def test_the_sum_of_the_paging_counts_each_kind_and_the_dropped_objects() -> None:
    files = [{"paging": "complete", "detail": ["dropped:5"]}, {"paging": "complete", "detail": []},
             {"paging": "gap", "detail": ["dropped:2"]}, {"paging": "time_limit"}]
    assert display_trial.paging_line(files) == (
        "Paging je Dienst: complete 2, gap 1, time_limit 1; verworfen (ohne Geometrie): 7 Objekte in 2 Diensten")


def test_a_draft_of_a_block_hands_its_labels_to_the_job_and_a_type_without_pages_counts_apart(tmp_path: Path) -> None:
    drafts = [{"host": "a.example.org", "format": "wfs", "pages": 4, "href": "https://a.example.org/w",
               "types": {"bsp:a": "A"}}, {"host": "b.example.org", "format": "wfs", "pages": 1,
                                          "href": "https://b.example.org/w", "types": ["x"]}]
    path = tmp_path / "d.json"
    path.write_text(json.dumps(drafts))
    assert [types for *_, types in display_trial.read_drafts(path)] == [{"bsp:a": "A"}, None]
    seen: list[dict] = []

    class _Importer:
        def child(self, workdir: Path, beat: object, turns: object) -> dict:
            seen.append(json.loads((workdir / "job.json").read_text()))
            raise display_trial.Failed("format_error", ("head:json", "json:exception"))

    outcome = display_trial._one(_Importer(), tmp_path, "a.example.org", "https://a.example.org/w",  # type: ignore[arg-type]
                                 "vector-service", {"bsp:a": "A"})
    assert seen[0]["types"] == {"bsp:a": "A"} and seen[0]["max_pages"] == display_trial.MAX_PAGES
    assert outcome["code"] == "format_error" and display_trial.paging_of(outcome) == "other"
    assert display_trial.paging_of({"code": "paging_missing", "detail": ["matched:9000"]}) == "paging_missing"


def test_the_line_of_a_block_names_its_features_and_pages_per_type_by_place() -> None:
    outcome = {"host": "a.example.org", "format": "wfs", "code": "passed", "seconds": 2.5, "types": 3,
               "type_features": [10, 0, 2500], "type_pages": [1, 1, 2], "detail": [], "paging": "complete"}
    assert display_trial.outcome_line(1, 4, outcome) == (
        "  1/4 a.example.org wfs: passed (seconds 2.5, types 3, type_features 10 0 2500, type_pages 1 1 2, "
        "paging complete)")
