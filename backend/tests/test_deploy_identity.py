"""deploy/identity/db.sh: the login of the role earthx_identity (M6-17b, docs/plans/m6/m6-17b-konten-backend.md §3.1)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DB = REPO / "deploy" / "identity" / "db.sh"
RELEASE = REPO / "deploy" / "release.sh"
DB_VALUE = "a7" * 32


def _stub(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env bash\n" + body)
    path.chmod(0o755)


@pytest.fixture
def box(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _stub(bin_dir / "psql", 'printf "%s\\n" "$@" > "$OUT/args"; cat > "$OUT/sql"; env > "$OUT/env"\n')
    (tmp_path / "password").write_text(DB_VALUE + "\n")
    return tmp_path


def _db(box: Path, **env: str) -> subprocess.CompletedProcess[str]:
    base = {"PATH": f"{box / 'bin'}:{os.environ['PATH']}", "OUT": str(box), "POSTGRES_USER": "platform_owner",
            "POSTGRES_DB": "platform", "EARTHX_IDENTITY_DB_PASSWORD_FILE": str(box / "password")}
    return subprocess.run(["bash", "-s"], stdin=DB.open(), capture_output=True, text=True, env={**base, **env},
                          check=False)


def test_it_gives_the_role_its_login_and_reads_the_password_itself(box: Path) -> None:
    result = _db(box)
    assert result.returncode == 0, result.stderr
    args = (box / "args").read_text().splitlines()
    assert args == ["-X", "-q", "-v", "ON_ERROR_STOP=1", "-v", "platform=platform"]
    env = (box / "env").read_text()
    assert "PGUSER=platform_owner" in env and "PGDATABASE=platform" in env
    sql = (box / "sql").read_text()
    for needle in (
        "\\set VERBOSITY sqlstate",
        "SET log_min_error_statement = panic;",
        "SET log_statement = 'none';",
        "CREATE ROLE earthx_identity;",
        "ALTER ROLE earthx_identity LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;",
        '\\set value `cat "$EARTHX_IDENTITY_DB_PASSWORD_FILE"`',
        'GRANT CONNECT ON DATABASE :"platform" TO earthx_identity;',
    ):
        assert needle in sql, needle
    assert sql.index("log_min_error_statement") < sql.index("\\set value") < sql.index("\\unset value")
    seen = "\n".join(args) + sql + env + result.stdout + result.stderr
    assert DB_VALUE not in seen


def test_it_grants_nothing_on_the_schema_and_creates_no_database(box: Path) -> None:
    """The rights on identity come from migration 051 alone; the role reads nothing else (A5 = 1)."""
    assert _db(box).returncode == 0
    sql = (box / "sql").read_text()
    assert "SCHEMA" not in sql and "DATABASE earthx_identity" not in sql and "CREATE DATABASE" not in sql
    assert sql.count("GRANT") == 1


@pytest.mark.parametrize(("change", "message"), [
    ({"EARTHX_IDENTITY_DB_PASSWORD_FILE": "/nonexistent/password"}, "password file of the role earthx_identity is missing"),
    ({"POSTGRES_USER": ""}, "POSTGRES_USER"),
    ({"POSTGRES_DB": ""}, "POSTGRES_DB"),
])
def test_it_stops_before_psql_on_wrong_input(box: Path, change: dict[str, str], message: str) -> None:
    result = _db(box, **change)
    assert result.returncode != 0
    assert message in result.stderr
    assert not (box / "args").exists()


@pytest.mark.parametrize("value", ["", "short0123", "Z" * 40, "d" * 40 + "\nmore", "'; DROP ROLE x; --" * 3])
def test_it_refuses_a_malformed_password_without_showing_it(box: Path, value: str) -> None:
    (box / "password").write_text(value)
    result = _db(box)
    assert result.returncode == 1
    assert "want 32 or more of 0-9a-f" in result.stderr
    assert not (box / "args").exists()
    if value:
        assert value not in result.stderr


def test_the_release_runs_it_before_the_migrations_when_identity_is_defined() -> None:
    script = RELEASE.read_text(encoding="utf-8")
    call = 'quiet dc exec -T postgres bash -s <"$CHECKOUT/deploy/identity/db.sh"'
    assert call in script
    assert script.index('deploy/auth/db.sh" ||') < script.index(call) < script.index("dc run --rm pgstac-migrate")
