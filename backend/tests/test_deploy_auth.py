"""Keycloak in operation (M6-17a, docs/plans/m6/m6-17a-idp-betrieb.md; adr/0043): the files under `deploy/auth/`.

The scripts run with stand-ins for `kc.sh` and `psql`; Keycloak itself runs only in the probe (plan §5). The realm and
the theme are read as files.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AUTH = ROOT / "deploy" / "auth"
START = AUTH / "start.sh"
DB = AUTH / "db.sh"

DB_VALUE = "d" * 40
ADMIN_VALUE = "a" * 48


def _stub(path: Path, body: str) -> Path:
    path.write_text("#!/usr/bin/env bash\n" + body)
    path.chmod(0o755)
    return path


# --- start.sh -----------------------------------------------------------------------------------------------------

@pytest.fixture
def box(tmp_path: Path) -> Path:
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "auth-db-password").write_text(DB_VALUE + "\n")
    (secrets / "auth-admin-password").write_text(ADMIN_VALUE + "\n")
    _stub(tmp_path / "kc.sh", 'printf "%s\\n" "$@" > "$OUT/args"; env > "$OUT/env"\n')
    return tmp_path


def _start(box: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ["PATH"], "OUT": str(box), "EARTHX_AUTH_SECRETS": str(box / "secrets"),
           "EARTHX_AUTH_CONF_DIR": str(box / "conf"), "EARTHX_AUTH_KC": str(box / "kc.sh")}
    return subprocess.run(["bash", str(START), *args], capture_output=True, text=True, env=env, check=False)


def test_start_hands_both_passwords_to_keycloak_in_a_file_only_it_reads(box: Path) -> None:
    result = _start(box, "--optimized-not-used")
    assert result.returncode == 0, result.stderr
    conf = box / "conf" / "keycloak.conf"
    assert conf.read_text() == f"db-password={DB_VALUE}\nbootstrap-admin-password={ADMIN_VALUE}\n"
    assert conf.stat().st_mode & 0o777 == 0o600
    assert (box / "args").read_text().splitlines() == [
        "start", f"--config-file={conf}", "--import-realm", "--optimized-not-used",
    ]
    seen = (box / "args").read_text() + (box / "env").read_text() + result.stdout + result.stderr
    assert DB_VALUE not in seen and ADMIN_VALUE not in seen


@pytest.mark.parametrize(("name", "value", "message"), [
    ("auth-db-password", None, "auth-db-password: missing"),
    ("auth-admin-password", None, "auth-admin-password: missing"),
    ("auth-db-password", "", "auth-db-password: want 32 or more"),
    ("auth-admin-password", "short0123", "auth-admin-password: want 32 or more"),
    ("auth-db-password", "Z" * 40, "auth-db-password: want 32 or more"),
    ("auth-db-password", "d" * 40 + "\nsecond-line", "auth-db-password: want 32 or more"),
])
def test_start_stops_before_keycloak_on_a_missing_or_malformed_secret(
    box: Path, name: str, value: str | None, message: str,
) -> None:
    path = box / "secrets" / name
    if value is None:
        path.unlink()
    else:
        path.write_text(value)
    result = _start(box)
    assert result.returncode == 1
    assert message in result.stderr
    assert not (box / "args").exists(), "kc.sh must not start"
    if value:
        assert value not in result.stderr


# --- db.sh --------------------------------------------------------------------------------------------------------

@pytest.fixture
def db_box(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _stub(bin_dir / "psql", 'printf "%s\\n" "$@" > "$OUT/args"; cat > "$OUT/sql"; env > "$OUT/env"\n')
    (tmp_path / "password").write_text(DB_VALUE + "\n")
    return tmp_path


def _db(db_box: Path, **env: str) -> subprocess.CompletedProcess[str]:
    base = {"PATH": f"{db_box / 'bin'}:{os.environ['PATH']}", "OUT": str(db_box), "POSTGRES_USER": "platform_owner",
            "POSTGRES_DB": "platform", "EARTHX_AUTH_DB_PASSWORD_FILE": str(db_box / "password")}
    return subprocess.run(["bash", "-s"], stdin=DB.open(), capture_output=True, text=True, env={**base, **env},
                          check=False)


def test_db_gives_keycloak_its_role_and_database_and_reads_the_password_itself(db_box: Path) -> None:
    result = _db(db_box)
    assert result.returncode == 0, result.stderr
    args = (db_box / "args").read_text().splitlines()
    assert args == ["-X", "-q", "-v", "ON_ERROR_STOP=1", "-v", "platform=platform"]
    env = (db_box / "env").read_text()
    assert "PGUSER=platform_owner" in env and "PGDATABASE=platform" in env
    sql = (db_box / "sql").read_text()
    for needle in (
        "\\set VERBOSITY sqlstate",
        "SET log_min_error_statement = panic;",
        "SET log_statement = 'none';",
        "CREATE ROLE keycloak;",
        "ALTER ROLE keycloak LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;",
        '\\set value `cat "$EARTHX_AUTH_DB_PASSWORD_FILE"`',
        "CREATE DATABASE keycloak OWNER keycloak;",
        "REVOKE ALL ON DATABASE keycloak FROM PUBLIC;",
        'REVOKE CONNECT ON DATABASE :"platform" FROM PUBLIC;',
    ):
        assert needle in sql, needle
    # The settings that keep the value out of the server's log come before it is read.
    assert sql.index("log_min_error_statement") < sql.index("\\set value")
    assert sql.index("\\set value") < sql.index("\\unset value")
    seen = "\n".join(args) + sql + env + result.stdout + result.stderr
    assert DB_VALUE not in seen


@pytest.mark.parametrize(("change", "message"), [
    ({"EARTHX_AUTH_DB_PASSWORD_FILE": "/nonexistent/password"}, "password file of the role keycloak is missing"),
    ({"POSTGRES_DB": "keycloak"}, "may not be named keycloak"),
    ({"POSTGRES_USER": ""}, "POSTGRES_USER"),
])
def test_db_stops_before_psql_on_wrong_input(db_box: Path, change: dict[str, str], message: str) -> None:
    result = _db(db_box, **change)
    assert result.returncode != 0
    assert message in result.stderr
    assert not (db_box / "args").exists()


@pytest.mark.parametrize("value", ["", "short0123", "Z" * 40, "d" * 40 + "\nmore"])
def test_db_refuses_a_malformed_password_without_showing_it(db_box: Path, value: str) -> None:
    (db_box / "password").write_text(value)
    result = _db(db_box)
    assert result.returncode == 1
    assert "want 32 or more of 0-9a-f" in result.stderr
    assert not (db_box / "args").exists()
    if value:
        assert value not in result.stderr
