"""Async tests in this tree run on asyncio, through the plugin `anyio` ships.

`anyio` comes with `httpx` and `starlette`, so this needs no new dependency.

The throwaway database of the queue (``jobs_database``) lives here, once for `jobs` and `api` together: a session
fixture that two conftests import is two fixtures to pytest, and an xdist worker that ran tests of both made the same
database twice (``DuplicateDatabase``). Its tests bring ``require_postgres_env`` from their own conftest.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql

from earthx.catalog.schema import apply_migrations
from tests.worker_database import worker_database_name


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def jobs_database(require_postgres_env: None) -> Iterator[str]:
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
