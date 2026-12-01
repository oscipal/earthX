"""Where `api` takes the password of Postgres from (M6-06, adr/0042 §6.3; plan docs/plans/m6/m6-06-secrets.md §2).

Locally and in CI PGPASSWORD is set and nothing changes. On the server only PGPASSFILE is: the DSN of pgstac's pool then
has no password and asyncpg reads the file. With neither, the start stops with a message that names both variables.
The connection through the file is tested against a real database in tests/integration/test_api_password_file.py.
"""

from __future__ import annotations

from urllib.parse import urlsplit

import pytest

from earthx.api.main import postgres_settings

CONNECTION = {"PGHOST": "postgres", "PGPORT": "5432", "PGUSER": "earthx", "PGDATABASE": "earthx"}
VALUE = "0d6f3c2a9b8e7d1c"


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name, value in CONNECTION.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("PGPASSWORD", raising=False)
    monkeypatch.delenv("PGPASSFILE", raising=False)
    return monkeypatch


def test_a_set_password_goes_into_the_dsn_as_before(env: pytest.MonkeyPatch) -> None:
    env.setenv("PGPASSWORD", VALUE)
    assert urlsplit(postgres_settings().connection_string).password == VALUE


def test_the_password_wins_over_the_file_like_in_libpq(env: pytest.MonkeyPatch) -> None:
    env.setenv("PGPASSWORD", VALUE)
    env.setenv("PGPASSFILE", "/run/secrets/pgpass")
    assert urlsplit(postgres_settings().connection_string).password == VALUE


def test_with_the_file_only_the_dsn_carries_no_password(env: pytest.MonkeyPatch) -> None:
    env.setenv("PGPASSFILE", "/run/secrets/pgpass")
    dsn = urlsplit(postgres_settings().connection_string)
    assert not dsn.password
    assert (dsn.username, dsn.hostname, dsn.port, dsn.path) == ("earthx", "postgres", 5432, "/earthx")


@pytest.mark.parametrize("passfile", [None, ""], ids=["unset", "empty"])
def test_without_password_and_file_the_start_stops(env: pytest.MonkeyPatch, passfile: str | None) -> None:
    if passfile is not None:
        env.setenv("PGPASSFILE", passfile)
    with pytest.raises(RuntimeError, match="PGPASSWORD.*PGPASSFILE"):
        postgres_settings()
