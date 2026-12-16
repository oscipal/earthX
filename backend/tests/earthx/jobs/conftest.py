"""Fixtures for the queue and the worker: a real Postgres of their own, and the object store double.

The queue tests need rows that really are committed (several connections, several
processes), which the rollback fixture of the T-C tests cannot give. So the session
creates a throwaway database next to the run's own, applies the migrations to
it, and drops it at the end. `PGDATABASE` points at it for every test, so a spawned
child and `psycopg.connect()` with no arguments find it too.

Like the T-C tests this never skips: a missing or non-local Postgres fails with a
message that says what to set (adr/0002 §2, tests/integration/conftest.py).
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql

from earthx.catalog.schema import apply_migrations
from tests.integration.conftest import _postgres_env, require_postgres_env  # noqa: F401 - fixtures
from tests.worker_database import worker_database_name

from ..objectstore.conftest import store, store_env  # noqa: F401 - fixtures


@pytest.fixture(scope="session")
def jobs_database(require_postgres_env: None) -> Iterator[str]:  # noqa: F811 - the fixture it needs
    # Named after the run's own database, so a run that finds it left behind drops it (tests/worker_database.py).
    name = worker_database_name(os.environ["PGDATABASE"], "jobs")
    try:
        admin = psycopg.connect(autocommit=True)
    except psycopg.OperationalError as error:
        pytest.fail(f"Postgres is configured but not reachable: {error}", pytrace=False)
    try:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        with psycopg.connect(dbname=name) as connection:
            apply_migrations(connection)
        yield name
    finally:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        admin.close()


@pytest.fixture
def db(jobs_database: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[psycopg.Connection]:
    """An autocommit connection to the throwaway database, with empty queue tables."""
    monkeypatch.setenv("PGDATABASE", jobs_database)
    connection = psycopg.connect(autocommit=True)
    reset(connection)
    try:
        yield connection
    finally:
        reset(connection)
        connection.close()


def reset(connection: psycopg.Connection) -> None:
    connection.execute(
        "TRUNCATE public.earthx_job, public.earthx_run, public.earthx_recipe, public.earthx_permalink, public.earthx_bundle, "
        "public.earthx_stats_cache, public.earthx_search_cache, public.earthx_geocode_cache, public.earthx_mosaic_selection, public.earthx_overview, public.earthx_overview_request, "
        "public.earthx_overview_upkeep, public.earthx_overview_omitted, public.earthx_overview_host, public.earthx_materialize_runs, "
        "public.earthx_source_host, public.earthx_source_lease, public.earthx_display_import, public.earthx_display_convert, "
        "public.earthx_egress RESTART IDENTITY"
    )
    connection.execute("UPDATE public.earthx_job_limits SET global_cap = 4, host_cap = 2")
    connection.execute(
        "UPDATE public.earthx_account_limits SET running = 1, waiting = 3, daily_slot_seconds = 3600, "
        "window_slot_seconds = 36000, window_days = 30, result_bytes = 10000000000, egress_bytes = 50000000000, "
        "permalinks = 50"
    )
