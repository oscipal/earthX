"""The worker starts only with the results/ lifecycle rule (adr/0015 §7.3, F8; §12 point 8), the queue tables and a valid configuration."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
import yaml
from fastapi.testclient import TestClient
from moto import mock_aws

from earthx.jobs import main
from earthx.jobs.config import WorkerConfigError
from earthx.jobs.worker import Supervisor
from earthx.objectstore.errors import LifecycleMissing, StoreConfigError
from earthx.objectstore.results import Store

from ..objectstore.conftest import (
    ACCESS_KEY,
    BUCKET,
    DISPLAY_RULE,
    ENDPOINT,
    OVERVIEWS_RULE,
    REGION,
    RESULTS_RULE,
    SECRET_KEY,
    put_rules,
)

REPO = Path(__file__).resolve().parents[4]
CONFIG_VALUES = (ACCESS_KEY, SECRET_KEY, "objectstore", "localhost", BUCKET, REGION)


@pytest.fixture
def environment(
    store_env: dict[str, str], monkeypatch: pytest.MonkeyPatch, db: psycopg.Connection, tmp_path: Path
) -> Iterator[Store]:
    """The worker's compose environment in `os.environ`, a bucket in moto, no rule yet, and a database with the queue."""
    for name, value in store_env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("MOTO_S3_CUSTOM_ENDPOINTS", ENDPOINT)
    monkeypatch.setenv("WORKER_WORKDIR", str(tmp_path / "work"))
    monkeypatch.setenv("WORKER_POLL_SECONDS", "0.2")
    with mock_aws():
        store = Store.from_environ()
        store.s3._internal.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
        yield store


def _messages(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(record.getMessage() for record in caplog.records)


def _no_config_values(text: str) -> None:
    for value in CONFIG_VALUES:
        assert value not in text


def test_the_worker_starts_with_the_rule(environment: Store) -> None:
    put_rules(environment, [RESULTS_RULE, OVERVIEWS_RULE, DISPLAY_RULE])
    with TestClient(main.app) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "worker"}
        assert isinstance(main.app.state.store, Store)
        assert isinstance(main.app.state.supervisor, Supervisor)
        supervisor = main.app.state.supervisor
        assert supervisor.healthy()
    assert not supervisor.healthy(), "the supervisor stops with the app"
    assert main.app.state.supervisor is None


def test_the_supervisor_gets_the_pyramid_datasets_and_their_hosts_from_the_registry(environment: Store) -> None:
    from earthx.catalog.datasets import registry
    from earthx.catalog.registry import OverviewMode

    put_rules(environment, [RESULTS_RULE, OVERVIEWS_RULE, DISPLAY_RULE])
    with TestClient(main.app) as client:
        supervisor = main.app.state.supervisor
        pyramids = {
            entry.dataset_id for entry in registry() if entry.viewer and entry.viewer.overview is OverviewMode.PYRAMID
        }
        assert set(supervisor.pyramids) == pyramids and "cop-dem-glo-30" in pyramids
        assert supervisor.pyramids["cop-dem-glo-30"] == tuple(registry().get("cop-dem-glo-30").source.asset_hosts)
        assert "overview" in {thread.name for thread in supervisor._threads}
        assert client.get("/health").json() == {"status": "ok", "service": "worker"}


def test_the_worker_does_not_start_with_a_pyramid_entry_it_could_never_build(
    environment: Store, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    put_rules(environment, [RESULTS_RULE, OVERVIEWS_RULE, DISPLAY_RULE])
    monkeypatch.setattr(main, "pyramid_hosts", lambda: (_ for _ in ()).throw(ValueError("odd-dem: a pyramid needs a level")))
    caplog.set_level(logging.ERROR)
    with pytest.raises(ValueError, match="odd-dem"), TestClient(main.app):
        pass
    assert "worker not started: odd-dem" in _messages(caplog)


def test_the_health_answer_is_503_while_the_supervisor_is_not_healthy(
    environment: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    put_rules(environment, [RESULTS_RULE, OVERVIEWS_RULE, DISPLAY_RULE])
    with TestClient(main.app) as client:
        monkeypatch.setattr(main.app.state.supervisor, "healthy", lambda: False)
        response = client.get("/health")
        assert response.status_code == 503
        assert response.json() == {"status": "unavailable", "service": "worker"}


def test_without_a_supervisor_the_health_answer_is_what_it_always_was() -> None:
    """An app whose lifespan did not run (the access-log test) has nothing to ask."""
    fresh = TestClient(main.app)
    assert fresh.get("/health").json() == {"status": "ok", "service": "worker"}


def test_the_worker_does_not_start_without_the_queue_tables(
    environment: Store, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    put_rules(environment, [RESULTS_RULE, OVERVIEWS_RULE, DISPLAY_RULE])
    monkeypatch.setenv("PGDATABASE", "template1")
    with pytest.raises(RuntimeError, match="migration 006"), TestClient(main.app):
        pass
    assert "worker not started" in _messages(caplog) and "migration 006" in _messages(caplog)


def test_the_worker_does_not_start_when_the_database_is_unreachable_and_logs_only_the_class(
    environment: Store, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    put_rules(environment, [RESULTS_RULE, OVERVIEWS_RULE, DISPLAY_RULE])
    monkeypatch.setenv("PGHOST", "127.0.0.1")
    monkeypatch.setenv("PGPORT", "1")
    with pytest.raises(psycopg.OperationalError), TestClient(main.app):
        pass
    logged = _messages(caplog)
    assert "the database is not reachable (OperationalError)" in logged
    assert "127.0.0.1" not in logged and "port 1" not in logged


@pytest.mark.parametrize(
    ("variable", "value", "message"),
    [
        ("WORKER_SLOTS", "0", "WORKER_SLOTS must be at least 1"),
        ("WORKER_SLOTS", "many", "WORKER_SLOTS is not a number"),
        ("WORKER_POLL_SECONDS", "soon", "WORKER_POLL_SECONDS is not a number"),
        ("WORKER_LEASE_SECONDS", "-5", "WORKER_LEASE_SECONDS must be a finite number greater than 0"),
    ],
)
def test_the_worker_does_not_start_with_a_bad_setting_and_names_the_variable_not_the_value(
    environment: Store,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    variable: str,
    value: str,
    message: str,
) -> None:
    put_rules(environment, [RESULTS_RULE, OVERVIEWS_RULE, DISPLAY_RULE])
    monkeypatch.setenv(variable, value)
    with pytest.raises(WorkerConfigError, match=message), TestClient(main.app):
        pass
    assert f"={value}" not in _messages(caplog) and f" {value}" not in _messages(caplog).replace(message, "")


@pytest.mark.parametrize(
    "rules",
    [
        [],
        [{**RESULTS_RULE, "Status": "Disabled"}, OVERVIEWS_RULE, DISPLAY_RULE],
        [{**RESULTS_RULE, "Expiration": {"Days": 30}}, OVERVIEWS_RULE, DISPLAY_RULE],
    ],
    ids=["no-rule", "disabled", "30-days"],
)
def test_the_worker_does_not_start_without_the_rule(
    environment: Store, rules: list[dict], caplog: pytest.LogCaptureFixture
) -> None:
    if rules:
        put_rules(environment, rules)
    with pytest.raises(LifecycleMissing), TestClient(main.app):
        pass
    logged = _messages(caplog)
    assert "worker not started" in logged and "results/" in logged
    _no_config_values(logged)


@pytest.mark.parametrize(
    "rules",
    [
        [RESULTS_RULE, DISPLAY_RULE],
        [RESULTS_RULE, {**OVERVIEWS_RULE, "Status": "Disabled"}, DISPLAY_RULE],
        [RESULTS_RULE, {**OVERVIEWS_RULE, "Expiration": {"Days": 30}}, DISPLAY_RULE],
        [RESULTS_RULE, {**OVERVIEWS_RULE, "Expiration": {"Days": 7}}, DISPLAY_RULE],
        [RESULTS_RULE, {**OVERVIEWS_RULE, "Filter": {"Prefix": "overview/"}}, DISPLAY_RULE],
    ],
    ids=["only-results", "disabled", "30-days", "7-days", "other-prefix"],
)
def test_the_worker_does_not_start_without_the_rule_for_overviews(
    environment: Store, rules: list[dict], caplog: pytest.LogCaptureFixture
) -> None:
    put_rules(environment, rules)
    with pytest.raises(LifecycleMissing), TestClient(main.app):
        pass
    logged = _messages(caplog)
    assert "worker not started" in logged and "overviews/" in logged
    _no_config_values(logged)


@pytest.mark.parametrize(
    "rules",
    [
        [RESULTS_RULE, OVERVIEWS_RULE],
        [RESULTS_RULE, OVERVIEWS_RULE, {**DISPLAY_RULE, "Status": "Disabled"}],
        [RESULTS_RULE, OVERVIEWS_RULE, {**DISPLAY_RULE, "Expiration": {"Days": 30}}],
        [RESULTS_RULE, OVERVIEWS_RULE, {**DISPLAY_RULE, "Filter": {"Prefix": "displays/"}}],
    ],
    ids=["no-display-rule", "disabled", "30-days", "other-prefix"],
)
def test_the_worker_does_not_start_without_the_rule_for_display(
    environment: Store, rules: list[dict], caplog: pytest.LogCaptureFixture
) -> None:
    """adr/0039 §5.2 (A4): the files of the display way have the same net under their 30 days as a pyramid."""
    put_rules(environment, rules)
    with pytest.raises(LifecycleMissing), TestClient(main.app):
        pass
    logged = _messages(caplog)
    assert "worker not started" in logged and "display/" in logged
    _no_config_values(logged)


def test_the_worker_does_not_start_without_configuration(
    environment: Store, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("S3_SECRET_KEY_FILE")
    with pytest.raises(StoreConfigError, match="S3_SECRET_KEY"), TestClient(main.app):
        pass
    _no_config_values(_messages(caplog))


TOOLS_MISSING = "vector imports of the display way are off"


@pytest.mark.parametrize("tools", [True, False], ids=["tools", "no-tools"])
def test_switched_off_writes_exactly_one_warning_without_values(
    environment: Store, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, tools: bool
) -> None:
    """The missing import tools (A4 F1) have their own warning, counted apart from the switched-off check."""
    monkeypatch.setenv("S3_LIFECYCLE_CHECK", "off")
    monkeypatch.setattr(main, "tools_present", lambda: tools)

    def must_not_run(store: Store) -> bool:
        raise AssertionError("the rule is read although the check is off")

    monkeypatch.setattr(main, "lifecycle_ok", must_not_run)
    with caplog.at_level(logging.WARNING), TestClient(main.app) as client:
        assert client.get("/health").status_code == 200
    warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    check = [message for message in warnings if "S3_LIFECYCLE_CHECK" in message]
    missing = [message for message in warnings if message.startswith(TOOLS_MISSING)]
    assert len(check) == 1
    assert len(missing) == (0 if tools else 1)
    assert len(warnings) == len(check) + len(missing), warnings
    _no_config_values(_messages(caplog))


def _compose() -> str:
    return (REPO / "docker-compose.yml").read_text(encoding="utf-8")


def test_compose_never_switches_the_check_off() -> None:
    """Auflage F8: not in the file at all, so no service can inherit it."""
    assert "S3_LIFECYCLE_CHECK" not in _compose()
    for name, service in yaml.safe_load(_compose())["services"].items():
        environment = service.get("environment") or {}
        names = environment if isinstance(environment, dict) else [entry.split("=")[0] for entry in environment]
        assert "S3_LIFECYCLE_CHECK" not in names, name


def test_a_bad_user_agent_stops_the_start_without_its_value(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """M5-18 §3.1: checked before anything else, so no store or database is needed to see it."""
    monkeypatch.setenv("EARTHX_USER_AGENT", "EarthX/0.1\r\nX-Injected: 1")
    with caplog.at_level(logging.ERROR), pytest.raises(ValueError), TestClient(main.app):
        pass
    assert "EARTHX_USER_AGENT" in _messages(caplog)
    assert "X-Injected" not in _messages(caplog)
