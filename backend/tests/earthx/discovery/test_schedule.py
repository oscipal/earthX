"""The schedule of the `harvester` without a database: what is due, for which entry, and the switch (M5-24 plan §3.5,
§3.6, §3.7, §3.9). The passes against Postgres are in ``tests/integration/test_schedule.py``.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from earthx.catalog.registry import ItemHolding, OverviewMode, UpdateCadence
from earthx.catalog.schedule_runs import TaskRun
from earthx.discovery import main as harvester
from earthx.discovery import schedule
from earthx.discovery.schedule import (
    HEALTH,
    TaskOutcome,
    due_tasks,
    is_due,
    materialize_every,
    materialize_task,
)
from tests.catalog.entries import REGISTRY

NOW = datetime(2026, 11, 28, 6, 15, tzinfo=UTC)
REPO = Path(__file__).resolve().parents[4]


def _run(days_ago: int, outcome: str | None = "ok", *, hours: int = 0) -> TaskRun:
    return TaskRun("t", NOW - timedelta(days=days_ago, hours=hours), outcome)


# --- the cadence per entry (plan §3.7) -----------------------------------------------------------------------------------


def test_every_entry_of_the_registry_has_the_schedule_of_the_plan():
    assert {config.dataset_id: materialize_every(config) for config in REGISTRY} == {
        "cop-dem-glo-30": 28,
        "esa-worldcover-2020": 28,
        "esa-worldcover-2021": 28,
        "swissalti3d": 28,
        "bev-als-dgm": 28,
        "meteoswiss-daily-1km": 1,
        "meteoswiss-daily-precip-1km": 1,
        "sentinel-1-grd": None,
        "sentinel-1-grd-cdse": None,
        "sentinel-2-c1-l2a": None,
    }


def test_every_materialized_entry_is_run_by_the_schedule():
    """A materialized entry the schedule never runs would keep its items for good; none does today (plan §3.7)."""
    materialized = [config for config in REGISTRY if config.source.item_holding is ItemHolding.MATERIALIZED]
    assert materialized and all(materialize_every(config) is not None for config in materialized)


def test_the_cadence_decides_before_the_pyramid_and_weekly_is_seven_days():
    cop = REGISTRY.get("cop-dem-glo-30")
    weekly = replace(cop, updates=replace(cop.updates, cadence=UpdateCadence.WEEKLY))
    assert materialize_every(weekly) == 7


def test_a_static_entry_without_a_pyramid_and_a_federated_one_are_never_run():
    alti = REGISTRY.get("swissalti3d")
    static = replace(alti, updates=replace(alti.updates, cadence=UpdateCadence.NONE))
    assert static.viewer.overview is not OverviewMode.PYRAMID
    assert materialize_every(static) is None
    s2 = REGISTRY.get("sentinel-2-c1-l2a")
    assert materialize_every(replace(s2, updates=replace(s2.updates, cadence=UpdateCadence.DAILY))) is None


# --- due (plan §3.5) -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("last", "every", "due"),
    [
        (None, 28, True),
        (_run(0, hours=6), 1, False),  # started today (UTC): at most once a day
        (_run(0, "failed"), 1, False),
        (_run(1), 1, True),
        (_run(27), 28, False),
        (_run(28), 28, True),
        (_run(6, "failed"), 28, False),  # a failure waits min(every, 7) days
        (_run(7, "failed"), 28, True),
        (_run(1, "failed"), 1, True),
        (_run(7, None), 28, True),  # cut off counts as failed
        (_run(3, None), 28, False),
    ],
)
def test_due(last, every, due):
    assert is_due(last, every, NOW) is due


def test_a_day_is_a_day_of_utc_not_of_the_local_clock():
    late = TaskRun("t", datetime(2026, 11, 27, 23, 30, tzinfo=UTC), "ok")
    assert is_due(late, 1, datetime(2026, 11, 28, 0, 30, tzinfo=UTC))
    zurich = timezone(timedelta(hours=1))
    early = TaskRun("t", datetime(2026, 11, 28, 0, 30, tzinfo=zurich), "ok")  # 23:30 UTC of the day before
    assert is_due(early, 1, datetime(2026, 11, 28, 1, 0, tzinfo=UTC))


def test_the_first_pass_has_everything_due_the_health_check_first():
    tasks = [task for task, _ in due_tasks(REGISTRY, {}, NOW)]
    assert tasks[0] == HEALTH
    assert tasks[1:] == sorted(
        materialize_task(config.dataset_id) for config in REGISTRY if materialize_every(config) is not None
    )


def test_a_pass_after_a_good_one_the_next_day_has_only_the_daily_tasks():
    yesterday = {task: TaskRun(task, NOW - timedelta(days=1), "ok") for task, _ in due_tasks(REGISTRY, {}, NOW)}
    assert [task for task, _ in due_tasks(REGISTRY, yesterday, NOW)] == [
        HEALTH,
        "materialize:meteoswiss-daily-1km",
        "materialize:meteoswiss-daily-precip-1km",
    ]


def test_a_failed_run_of_an_entry_with_a_pyramid_is_tried_again_the_next_day():
    """The pyramid lapses 30 days after its last confirmation (adr/0032 §5.3): a red run on day 28 must not wait 7."""
    failed = TaskRun("materialize:cop-dem-glo-30", NOW - timedelta(days=1), "failed")
    alti = TaskRun("materialize:swissalti3d", NOW - timedelta(days=1), "failed")
    last = {task: TaskRun(task, NOW, "ok") for task, _ in due_tasks(REGISTRY, {}, NOW)}
    last.update({failed.task: failed, alti.task: alti, HEALTH: TaskRun(HEALTH, NOW, "ok")})
    due = [task for task, _ in due_tasks(REGISTRY, last, NOW + timedelta(hours=1))]
    assert "materialize:cop-dem-glo-30" in due and "materialize:swissalti3d" not in due


def test_the_summary_of_a_pass():
    assert schedule.summary(None) == "schedule: another pass holds the schedule, nothing run"
    assert schedule.summary([]) == "schedule: nothing due"
    outcomes = [TaskOutcome(HEALTH, True, ""), TaskOutcome("materialize:swissalti3d", False, "failed: X")]
    assert schedule.summary(outcomes) == "schedule: 2 tasks run, 1 failed (materialize:swissalti3d)"


def test_an_error_is_named_by_class_status_and_a_message_without_an_address():
    class Upstream(Exception):
        status_code = 503

    assert schedule._named(Upstream("busy")) == "Upstream 503: busy"
    assert schedule._named(ValueError("see https://example.org/tile.tif")) == "ValueError"
    assert schedule._named(RuntimeError()) == "RuntimeError"


# --- the command ---------------------------------------------------------------------------------------------------------


def test_the_command_prints_each_task_and_writes_its_json(monkeypatch, tmp_path, capsys):
    async def fake_tick(*, now):
        return [TaskOutcome(HEALTH, True, "health: 9 checked, 9 passed, 0 failed, 0 skipped")]

    monkeypatch.setattr(schedule, "tick", fake_tick)
    assert schedule.main(["--json", str(tmp_path / "takt.json")]) == 0
    out = capsys.readouterr().out
    assert out.splitlines() == [
        "health: ok",
        "  health: 9 checked, 9 passed, 0 failed, 0 skipped",
        "schedule: 1 tasks run, 0 failed",
    ]
    assert yaml.safe_load((tmp_path / "takt.json").read_text())["tasks"][0]["task"] == HEALTH


def test_the_command_ends_with_1_when_a_task_failed_and_with_0_when_another_pass_holds_it(monkeypatch, capsys):
    async def failing(*, now):
        return [TaskOutcome("materialize:swissalti3d", False, "failed: UpstreamShapeError")]

    async def held(*, now):
        return None

    monkeypatch.setattr(schedule, "tick", failing)
    assert schedule.main([]) == 1
    monkeypatch.setattr(schedule, "tick", held)
    assert schedule.main([]) == 0
    assert capsys.readouterr().out.endswith("another pass holds the schedule, nothing run\n")


def test_the_command_without_a_database_says_so_and_ends_with_1(monkeypatch, capsys):
    monkeypatch.setenv("EARTHX_USER_AGENT", "not a user agent\n")
    assert schedule.main([]) == 1
    assert capsys.readouterr().err.startswith("schedule failed: ValueError")


# --- the switch (plan §3.6) ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("value", "on"), [("", False), ("off", False), ("on", True), (" on ", True)])
def test_the_switch(value, on):
    assert harvester.schedule_on({harvester.SWITCH_ENV: value}) is on
    assert harvester.schedule_on({}) is False


@pytest.mark.parametrize("value", ["ON", "true", "1", "yes", "of"])
def test_another_value_of_the_switch_stops_the_start(value):
    with pytest.raises(ValueError, match="on or off"):
        harvester.schedule_on({harvester.SWITCH_ENV: value})


def test_switched_on_a_bad_user_agent_stops_the_start(monkeypatch):
    import importlib

    monkeypatch.setenv(harvester.SWITCH_ENV, "on")
    monkeypatch.setenv("EARTHX_USER_AGENT", "bad\nagent")
    with pytest.raises(ValueError, match="EARTHX_USER_AGENT"):
        importlib.reload(harvester)
    monkeypatch.delenv(harvester.SWITCH_ENV)
    monkeypatch.delenv("EARTHX_USER_AGENT")
    importlib.reload(harvester)


def test_switched_off_the_harvester_runs_nothing(monkeypatch):
    called = []
    monkeypatch.setattr(harvester, "_pulse", lambda stop: called.append(stop))
    monkeypatch.setattr(harvester.app.state, "schedule_on", False)
    with TestClient(harvester.app) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "harvester", "schedule": "off"}
    assert called == []


def test_switched_on_the_harvester_runs_a_pass_at_once_and_stops_with_the_process(monkeypatch):
    passes = threading.Event()

    async def fake_tick():
        passes.set()
        return [TaskOutcome(HEALTH, True, "")]

    monkeypatch.setattr(harvester.schedule, "tick", fake_tick)
    monkeypatch.setattr(harvester.app.state, "schedule_on", True)
    with TestClient(harvester.app) as client:
        assert passes.wait(5)
        assert client.get("/health").json()["schedule"] == "on"
    pulses = [thread for thread in threading.enumerate() if thread.name == "earthx-schedule"]
    for thread in pulses:
        thread.join(5)
    assert not any(thread.is_alive() for thread in pulses)


def test_a_failing_pass_is_logged_by_its_class_and_the_pulse_goes_on(monkeypatch, caplog):
    stop = threading.Event()

    async def failing():
        stop.set()
        raise RuntimeError("see https://example.org/secret")

    monkeypatch.setattr(harvester.schedule, "tick", failing)
    harvester._pulse(stop)
    assert "schedule pass failed: RuntimeError" in caplog.text
    assert "example.org" not in caplog.text


# --- compose -------------------------------------------------------------------------------------------------------------


SERVICES = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))["services"]


def test_compose_hands_the_harvester_its_switch_off_by_default_and_its_database():
    env = SERVICES["harvester"]["environment"]
    assert env["EARTHX_HARVESTER_SCHEDULE"] == "${EARTHX_HARVESTER_SCHEDULE:-off}"
    assert {"PGHOST", "PGUSER", "PGPASSWORD", "PGDATABASE", "EARTHX_USER_AGENT"} <= set(env)
    assert "profiles" not in SERVICES["harvester"]
    assert SERVICES["harvester"]["depends_on"]["catalog-load"] == {"condition": "service_completed_successfully"}


def test_compose_runs_one_pass_only_in_the_profile_harvest():
    tick = SERVICES["harvest-tick"]
    assert tick["profiles"] == ["harvest"]
    assert tick["entrypoint"] == ["python", "-m", "earthx.discovery.schedule"]
    assert not [name for name in tick["environment"] if name.startswith("S3_")]


def test_the_example_environment_names_the_switch_empty():
    lines = (REPO / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "EARTHX_HARVESTER_SCHEDULE=" in lines
