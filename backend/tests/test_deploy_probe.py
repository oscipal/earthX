"""The stack probe of M6-35 (docs/plans/m6/m6-35-lokale-gesamtprobe.md): its compose file, the proxy's wrapper of the
Caddyfile, the certificate script, the scripts it runs in Keycloak and scripts/stack-probe.ps1.

The probe runs only on Otto's computer (Docker, Windows PowerShell 5.1); the session has neither. What the files can
show is checked here: a project of its own with nothing of the local stack, ports only on the loopback, no way out for
its services, api started with the settings of the server and identity/config.py unchanged, a root whose key is never
written, client secrets never on a command line, and the order of the script (port 443 first, Auflage b).
"""

from __future__ import annotations

import _socket
import ast
import datetime
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import rasterio
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from earthx.access.crop_rules import asset_gsd, asset_pixel_size
from earthx.catalog.collection import to_stac_collection
from earthx.catalog.datasets import CATALOG_DIR, read_registry
from earthx.catalog.providers import load_providers
from earthx.catalog.registry import AccountPath, LicenseTier
from earthx.gateway.policy import PROBE_DELAY_ENV, probe_delay_from_env
from earthx.identity.config import from_environ as identity_config
from earthx.jobs.submit import MIN_RUNTIME_SECONDS
from earthx.objectstore.config import StoreConfig
from earthx.processing.overview_build import pyramid_hosts
from tests.canaries import spellings
from tests.test_local_check_script import ps7_findings

ROOT = Path(__file__).resolve().parents[2]
PROBE = ROOT / "deploy" / "probe"
COMPOSE_TEXT = (PROBE / "compose.yaml").read_text(encoding="utf-8")
COMPOSE = yaml.safe_load(COMPOSE_TEXT)
SERVICES = COMPOSE["services"]


class _ProdLoader(yaml.SafeLoader):
    """compose.prod.yaml with Compose's merge tags (`!reset`, `!override`) read as nothing: only images are read here."""


_ProdLoader.add_multi_constructor("!", lambda loader, suffix, node: None)
PROD = yaml.load((ROOT / "compose.prod.yaml").read_text(encoding="utf-8"), Loader=_ProdLoader)  # noqa: S506
AUTH_PROBE = yaml.safe_load((ROOT / "deploy" / "auth" / "compose.probe.yaml").read_text(encoding="utf-8"))
SCRIPT = ROOT / "scripts" / "stack-probe.ps1"
SCRIPT_TEXT = SCRIPT.read_text(encoding="utf-8")
CODE = "\n".join(
    line for line in re.sub(r"<#.*?#>", "", SCRIPT_TEXT, flags=re.DOTALL).splitlines() if not line.lstrip().startswith("#")
)
CLIENTS = ROOT / "deploy" / "auth" / "probe" / "clients.sh"
CHECK_ACCOUNT = ROOT / "deploy" / "auth" / "probe" / "check-account.sh"
SETUP = ROOT / "deploy" / "auth" / "probe" / "setup.sh"
ORIGIN = "https://earthx.localhost"
PROJECT = "earthx-stack-probe"


# --- the compose file ------------------------------------------------------------------------------------------------

def test_the_project_has_its_own_name_and_its_own_images() -> None:
    assert COMPOSE["name"] == PROJECT
    for name, service in SERVICES.items():
        image = service["image"]
        if image.startswith(PROJECT + "-"):
            assert image.endswith(":local"), name
        elif image.startswith("${"):
            assert name in ("auth", "proxy"), name
        else:
            assert image == AUTH_PROBE["services"][name]["image"], name
        assert "build" not in service, name


def test_keycloak_and_caddy_are_the_images_the_server_pins() -> None:
    # The script reads them from compose.prod.yaml (Set-Prod-Images) with these patterns, line by line.
    service = None
    found: dict[str, str] = {}
    for row in (ROOT / "compose.prod.yaml").read_text(encoding="utf-8").splitlines():
        if match := re.fullmatch(r"  ([a-z0-9-]+):\s*", row):
            service = match.group(1)
        elif (match := re.fullmatch(r"    image: (\S+@sha256:[0-9a-f]{64})\s*", row)) and service in ("auth", "proxy"):
            found[service] = match.group(1)
    assert found == {"auth": PROD["services"]["auth"]["image"], "proxy": PROD["services"]["proxy"]["image"]}
    assert "${EARTHX_PROBE_IMAGE_AUTH:?" in SERVICES["auth"]["image"]
    assert "${EARTHX_PROBE_IMAGE_PROXY:?" in SERVICES["proxy"]["image"]
    assert "$env:EARTHX_PROBE_IMAGE_AUTH = $images['auth']" in CODE
    assert "$env:EARTHX_PROBE_IMAGE_PROXY = $images['proxy']" in CODE


def test_no_value_comes_from_an_env_file() -> None:
    assert all("env_file" not in service for service in SERVICES.values())
    assert set(re.findall(r"\$\{([A-Z_]+)", COMPOSE_TEXT)) == {"EARTHX_PROBE_IMAGE_AUTH", "EARTHX_PROBE_IMAGE_PROXY"}


def test_ports_only_on_the_loopback_443_for_the_proxy_and_18026_for_mailpit() -> None:
    ports = {name: service.get("ports", []) for name, service in SERVICES.items() if service.get("ports")}
    assert ports == {"proxy": ["127.0.0.1:443:443"], "mailpit": ["127.0.0.1:18026:8025"]}
    # Mailpit of the probe of Keycloak alone stays on 18025: both can stand side by side.
    assert AUTH_PROBE["services"]["mailpit"]["ports"] == ["127.0.0.1:18025:8025"]


def test_only_the_proxy_and_mailpit_have_a_way_out() -> None:
    assert COMPOSE["networks"]["probe"] == {"internal": True}
    for name, service in SERVICES.items():
        if name in ("proxy", "mailpit"):
            assert service["networks"] == ["probe", "front"], name
        elif "network_mode" in service:
            assert service["network_mode"] == "none", name
        else:
            assert service["networks"] == ["probe"], name


def test_volumes_and_networks_stay_inside_the_project() -> None:
    assert set(COMPOSE["volumes"]) == {"postgres-data", "pgpass"}
    for kind in ("volumes", "networks"):
        for name, spec in COMPOSE[kind].items():
            assert not (spec or {}).get("external") and "name" not in (spec or {}), name
    for name, service in SERVICES.items():
        for mount in service.get("volumes", []):
            source = mount.split(":")[0]
            assert source in COMPOSE["volumes"] or source.startswith(("./", "../")), (name, mount)
    for spec in COMPOSE["secrets"].values():
        assert spec["file"].startswith("./probe-secrets/")


def test_the_steps_before_api_run_only_when_the_script_names_them() -> None:
    for name in ("secrets-init", "pgstac-migrate", "catalog-load"):
        assert SERVICES[name]["profiles"] == ["setup"], name
    assert [s for s, spec in SERVICES.items() if "profiles" not in spec] == ["postgres", "auth", "api", "proxy", "mailpit"]
    # The pass files with mode 0600, which libpq and asyncpg need; a bind mount from Windows shows wider rights.
    assert SERVICES["secrets-init"]["entrypoint"] == ["install", "-m", "0600", "/in/pgpass", "/in/identity_pgpass", "/out/"]


def _secret_targets(service: dict) -> set[str]:
    return {secret["target"] for secret in service.get("secrets", [])}


def _api_environ(tmp_path: Path) -> dict[str, str]:
    """The environment of api as the file gives it, with every file it names written as a throwaway value."""
    environ = {key: str(value) for key, value in SERVICES["api"]["environment"].items()}
    files = _secret_targets(SERVICES["api"]) | {"/run/pgpass/pgpass", "/run/pgpass/identity_pgpass"}
    for key, value in list(environ.items()):
        if key.endswith(("_FILE", "PASSFILE")):
            assert value in files, key
            local = tmp_path / value.strip("/").replace("/", "_")
            local.write_text("0123456789abcdef" * 4 + "\n", encoding="utf-8")
            environ[key] = str(local)
    return environ


def _ready_command(service: dict) -> str:
    test = service["healthcheck"]["test"]
    return test[1] if test[0] == "CMD-SHELL" else " ".join(test[1:])


@pytest.mark.parametrize("name, service", [
    ("deploy/probe/compose.yaml", SERVICES["postgres"]),
    ("deploy/auth/compose.probe.yaml", AUTH_PROBE["services"]["postgres"]),
    ("docker-compose.yml", yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["postgres"]),
])
def test_postgres_is_healthy_only_once_it_answers_over_tcp(name: str, service: dict) -> None:
    # On the first start the image's entrypoint runs a temporary server on the socket only; pg_isready without -h
    # called it ready, and the next exec hit "the database system is shutting down" (M6-35, first run on Otto's PC).
    command = _ready_command(service)
    assert command.startswith("pg_isready"), name
    assert re.search(r"(^| )-h 127\.0\.0\.1( |$)", command), f"{name}: {command}"


def test_the_server_keeps_the_healthcheck_of_docker_compose_yml() -> None:
    assert "healthcheck" not in PROD["services"]["postgres"]


def test_api_starts_in_the_stage_accounts_with_identity_config_as_it_is(tmp_path: Path) -> None:
    environ = _api_environ(tmp_path)
    config = identity_config(environ)
    assert config.enabled and config.signup_open
    assert config.public_url == ORIGIN
    assert config.issuer == f"{ORIGIN}/auth/realms/earthx"
    assert config.redirect_uri == f"{ORIGIN}/account/callback"
    assert config.smtp is None
    StoreConfig.from_environ(environ)


def test_a_port_in_the_public_address_is_still_refused() -> None:
    # The reason for port 443 (plan §1.2): the probe changes nothing of this rule.
    with pytest.raises(ValueError, match="EARTHX_PUBLIC_URL"):
        identity_config({**SERVICES["api"]["environment"], "EARTHX_PUBLIC_URL": f"{ORIGIN}:18443"})


def test_proxy_keycloak_and_api_name_the_same_origin() -> None:
    auth, proxy, api = (SERVICES[name]["environment"] for name in ("auth", "proxy", "api"))
    assert auth["KC_HOSTNAME"] == f"{ORIGIN}/auth"
    assert auth["PROBE_ORIGIN"] == ORIGIN == api["EARTHX_PUBLIC_URL"] == api["EARTHX_TILER_URL"]
    assert f"https://{auth['EARTHX_DOMAIN']}" == f"https://{proxy['EARTHX_DOMAIN']}" == ORIGIN
    assert proxy["EARTHX_ACCESS"] == api["EARTHX_ACCESS"] == "accounts"
    assert proxy["S3_PUBLIC_ENDPOINT"] == api["S3_PUBLIC_ENDPOINT"]
    assert api["EARTHX_IDP_INTERNAL_URL"] == "http://auth:8080/auth"


def test_keycloak_and_api_read_the_same_client_secrets() -> None:
    auth, api = SERVICES["auth"], SERVICES["api"]
    by_source = {s["source"]: s["target"] for s in auth["secrets"]}
    api_by_source = {s["source"]: s["target"] for s in api["secrets"]}
    for source, env in (("idp-client", "EARTHX_IDP_CLIENT_SECRET_FILE"), ("idp-service", "EARTHX_IDP_SERVICE_SECRET_FILE")):
        assert by_source[source].startswith("/run/secrets/probe/")
        assert api_by_source[source] == api["environment"][env]
    assert {Path(by_source[s]).name for s in ("idp-client", "idp-service")} == {"client_secret", "service_secret"}


# --- the proxy -------------------------------------------------------------------------------------------------------

def test_the_proxy_runs_the_real_caddyfile_and_adds_only_the_certificate() -> None:
    proxy = SERVICES["proxy"]
    assert proxy["command"] == ["caddy", "run", "--config", "/etc/caddy/probe.Caddyfile", "--adapter", "caddyfile"]
    assert "../proxy/Caddyfile:/etc/caddy/Caddyfile:ro" in proxy["volumes"]
    assert "./probe.Caddyfile:/etc/caddy/probe.Caddyfile:ro" in proxy["volumes"]
    assert "./tls:/run/probe-tls:ro" in proxy["volumes"]
    lines = [line for line in (PROBE / "probe.Caddyfile").read_text(encoding="utf-8").splitlines() if line.strip()]
    code = [line for line in lines if not line.lstrip().startswith("#")]
    assert code == [
        "import /etc/caddy/Caddyfile",
        "https://{$EARTHX_DOMAIN}:9443 {",
        "\ttls /run/probe-tls/{$EARTHX_DOMAIN}.crt /run/probe-tls/{$EARTHX_DOMAIN}.key",
        "\trespond 404",
        "}",
    ]
    # The second site is on a port the probe does not publish.
    assert not any("9443" in port for port in proxy["ports"])


# --- the certificate (Auflage a) -------------------------------------------------------------------------------------

def _tls(out: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PROBE / "tls.py"), "--out", str(out), *args], capture_output=True, text=True, check=False
    )


def test_the_certificate_is_signed_by_a_root_whose_key_is_never_written(tmp_path: Path) -> None:
    result = _tls(tmp_path)
    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in tmp_path.iterdir()) == ["earthx.localhost.crt", "earthx.localhost.key", "root.crt"]
    root = x509.load_pem_x509_certificate((tmp_path / "root.crt").read_bytes())
    leaf = x509.load_pem_x509_certificate((tmp_path / "earthx.localhost.crt").read_bytes())
    key_text = (tmp_path / "earthx.localhost.key").read_bytes()
    key = serialization.load_pem_private_key(key_text, password=None)
    assert isinstance(key, ec.EllipticCurvePrivateKey)
    # The one private key written is the leaf's: nothing on disk can sign another certificate under this root.
    everything = b"".join(p.read_bytes() for p in tmp_path.iterdir())
    assert everything.count(b"PRIVATE KEY-----") == 2  # BEGIN and END of one key
    assert key.public_key().public_numbers() == leaf.public_key().public_numbers()
    assert root.public_key().public_numbers() != leaf.public_key().public_numbers()
    leaf.verify_directly_issued_by(root)
    assert (tmp_path / "earthx.localhost.key").stat().st_mode & 0o777 == 0o600
    assert "PRIVATE" not in result.stdout + result.stderr
    thumb = hashlib.sha1(root.public_bytes(serialization.Encoding.DER)).hexdigest().upper()  # noqa: S324
    assert result.stdout.splitlines()[0] == f"tls: root {thumb}"


def test_the_root_is_a_ca_for_earthx_localhost_alone_and_outlives_its_one_certificate(tmp_path: Path) -> None:
    assert _tls(tmp_path).returncode == 0
    root = x509.load_pem_x509_certificate((tmp_path / "root.crt").read_bytes())
    leaf = x509.load_pem_x509_certificate((tmp_path / "earthx.localhost.crt").read_bytes())
    constraints = root.extensions.get_extension_for_class(x509.NameConstraints)
    assert constraints.critical
    assert constraints.value.permitted_subtrees == [x509.DNSName("earthx.localhost")]
    assert constraints.value.excluded_subtrees is None
    basic = root.extensions.get_extension_for_class(x509.BasicConstraints).value
    assert basic.ca and basic.path_length == 0
    assert leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(
        x509.DNSName
    ) == ["earthx.localhost"]
    assert not leaf.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    days = (leaf.not_valid_after_utc - datetime.datetime.now(datetime.UTC)).days
    assert 363 <= days <= 365
    assert root.not_valid_after_utc > leaf.not_valid_after_utc


def test_it_refuses_a_folder_that_already_holds_a_certificate(tmp_path: Path) -> None:
    (tmp_path / "root.crt").write_text("old")
    result = _tls(tmp_path)
    assert result.returncode == 2 and "already holds" in result.stderr
    assert (tmp_path / "root.crt").read_text() == "old"


@pytest.mark.parametrize("args", [["--name", "localhost"], ["--name", "earthx.localhost:443"], ["--days", "0"], ["--days", "398"]])
def test_it_refuses_wrong_input_and_writes_nothing(tmp_path: Path, args: list[str]) -> None:
    assert _tls(tmp_path, *args).returncode == 2
    assert list(tmp_path.iterdir()) == []


def test_it_refuses_a_folder_that_is_not_there(tmp_path: Path) -> None:
    assert _tls(tmp_path / "missing").returncode == 2


# --- the scripts in Keycloak -----------------------------------------------------------------------------------------

CLIENT_VALUE = "c" * 64
SERVICE_VALUE = "5" * 64


@pytest.fixture
def kc(tmp_path: Path) -> Path:
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "client_secret").write_text(CLIENT_VALUE + "\n")
    (secrets / "service_secret").write_text(SERVICE_VALUE)
    (tmp_path / "admin").write_text("a" * 48)
    stub = tmp_path / "kcadm.sh"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$*" >> "$OUT/args"\n'
        'case "$1 $2" in\n'
        '  "get clients") echo 0d5c1f3e-1111-4222-8333-944455566677 ;;\n'
        '  "update clients/"*) cat >> "$OUT/stdin"; echo >> "$OUT/stdin" ;;\n'
        "esac\n"
    )
    stub.chmod(0o755)
    return tmp_path


def _clients(kc: Path) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": os.environ["PATH"], "OUT": str(kc), "PROBE_KCADM": str(kc / "kcadm.sh"),
        "PROBE_KCADM_CONFIG": str(kc / "kcadm.config"), "PROBE_CLIENT_SECRETS": str(kc / "secrets"),
        "PROBE_ADMIN_PASSWORD_FILE": str(kc / "admin"),
    }
    return subprocess.run(["bash", str(CLIENTS)], capture_output=True, text=True, env=env, check=False)


def test_clients_sets_both_secrets_through_stdin_only(kc: Path) -> None:
    result = _clients(kc)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "ok      client earthx-api: secret of the probe set",
        "ok      client earthx-admin-api: secret of the probe set",
    ]
    args = (kc / "args").read_text()
    assert CLIENT_VALUE not in args and SERVICE_VALUE not in args
    assert "-q clientId=earthx-api" in args and "-q clientId=earthx-admin-api" in args
    assert (kc / "stdin").read_text().splitlines() == [f'{{"secret":"{CLIENT_VALUE}"}}', f'{{"secret":"{SERVICE_VALUE}"}}']


@pytest.mark.parametrize("value", ["", "short", "not hex " * 8])
def test_clients_refuses_an_unusable_secret_and_names_no_value(kc: Path, value: str) -> None:
    (kc / "secrets" / "service_secret").write_text(value)
    result = _clients(kc)
    assert result.returncode == 1
    assert "service_secret: want 32 or more of 0-9a-f" in result.stderr
    assert CLIENT_VALUE not in result.stdout + result.stderr


def test_clients_stops_without_the_file(kc: Path) -> None:
    (kc / "secrets" / "client_secret").unlink()
    result = _clients(kc)
    assert result.returncode == 1 and "client_secret: missing" in result.stderr
    assert not (kc / "stdin").exists()


CHECK_VALUE = "e" * 64


@pytest.fixture
def account(tmp_path: Path) -> Path:
    (tmp_path / "check_password").write_text(CHECK_VALUE)
    (tmp_path / "admin").write_text("a" * 48)
    stub = tmp_path / "kcadm.sh"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$*" >> "$OUT/args"\n'
        'case "$1 $2" in\n'
        '  "get users") printf "%s" "$OLD" ;;\n'
        '  "create users") cat >> "$OUT/stdin"; echo 7d5c1f3e-1111-4222-8333-944455566677 ;;\n'
        "esac\n"
    )
    stub.chmod(0o755)
    return tmp_path


def _check_account(account: Path, old: str = "") -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": os.environ["PATH"], "OUT": str(account), "OLD": old, "PROBE_KCADM": str(account / "kcadm.sh"),
        "PROBE_KCADM_CONFIG": str(account / "kcadm.config"),
        "PROBE_CHECK_PASSWORD_FILE": str(account / "check_password"), "PROBE_ADMIN_PASSWORD_FILE": str(account / "admin"),
    }
    return subprocess.run(["bash", str(CHECK_ACCOUNT)], capture_output=True, text=True, env=env, check=False)


def test_the_account_of_the_check_is_confirmed_and_gets_its_password_through_stdin_only(account: Path) -> None:
    result = _check_account(account)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "ok      account pruef@probe.invalid: created for the check of GET /account\n"
    assert CHECK_VALUE not in (account / "args").read_text() + result.stdout + result.stderr
    (body,) = (account / "stdin").read_text().splitlines()
    assert json.loads(body) == {
        "username": "pruef@probe.invalid", "email": "pruef@probe.invalid", "emailVerified": True, "enabled": True,
        "credentials": [{"type": "password", "value": CHECK_VALUE, "temporary": False}],
    }


def test_an_account_left_from_an_earlier_check_is_deleted_first(account: Path) -> None:
    old = "0d5c1f3e-1111-4222-8333-944455566677"
    assert _check_account(account, old).returncode == 0
    calls = (account / "args").read_text().splitlines()
    deleted = [i for i, call in enumerate(calls) if call.startswith(f"delete users/{old} -r earthx")]
    created = [i for i, call in enumerate(calls) if call.startswith("create users -r earthx -f - -i")]
    assert deleted and created and deleted[0] < created[0]


@pytest.mark.parametrize("value", ["", "short", "not hex " * 8])
def test_the_check_account_refuses_an_unusable_password_and_creates_nothing(account: Path, value: str) -> None:
    (account / "check_password").write_text(value)
    result = _check_account(account)
    assert result.returncode == 1 and "check_password file: want 32 or more of 0-9a-f" in result.stderr
    assert not (account / "args").exists()


def test_an_old_account_with_an_odd_id_stops_the_script(account: Path) -> None:
    result = _check_account(account, "../realms")
    assert result.returncode == 1 and "unexpected answer" in result.stderr
    assert not (account / "stdin").exists()


def test_keycloak_of_the_probe_reads_the_password_of_the_check_from_its_own_file() -> None:
    mounts = {m["source"]: m["target"] for m in SERVICES["auth"]["secrets"]}
    assert mounts["check-account"] == "/run/secrets/probe/check_password"
    assert COMPOSE["secrets"]["check-account"] == {"file": "./probe-secrets/check_password"}
    assert "check-account" not in str(SERVICES["api"]["secrets"])


def test_setup_keeps_the_origin_of_the_probe_of_keycloak_alone() -> None:
    text = SETUP.read_text(encoding="utf-8")
    assert "ORIGIN=${PROBE_ORIGIN:-http://localhost:18080}" in text
    assert 'expect "client earthx-api redirectUris" "$redirects" "https://${EARTHX_DOMAIN:?}/account/callback"' in text
    # The probe of Keycloak alone sets no PROBE_ORIGIN and still expects what its realm imports.
    assert "PROBE_ORIGIN" not in AUTH_PROBE["services"]["auth"]["environment"]
    assert AUTH_PROBE["services"]["auth"]["environment"]["EARTHX_DOMAIN"] == "localhost:18080"


# --- scripts/stack-probe.ps1 -----------------------------------------------------------------------------------------

def test_the_script_is_ascii_and_needs_nothing_from_powershell_7() -> None:
    assert SCRIPT.read_bytes().isascii()
    assert ps7_findings(CODE) == []
    assert "Read-Host" not in CODE


def test_start_checks_port_443_before_anything_else() -> None:
    check = CODE.index("$users = @(Port-Users | Sort-Object -Unique)")
    first_other = min(CODE.index(word) for word in ("New-Item", "Run @(", "Must @(", "Remove-Item", "Copy-Item"))
    assert check < first_other
    assert "Nichts gebaut, nichts gestartet." in CODE
    assert "Get-NetTCPConnection -LocalPort 443 -State Listen" in CODE
    assert "Get-Process -Id $item.OwningProcess" in CODE


def test_start_signs_in_with_the_check_account_and_wants_account_200_before_otto_starts() -> None:
    start = CODE.index("function Start-Probe")
    order = [CODE.index(step, start) for step in (
        "'/probe/clients.sh'", "'/probe/check-account.sh'", "Check-Account $probe (Join-Path $secrets 'check_password')",
        "$urls = @(",
    )]
    assert order == sorted(order)
    check = CODE[CODE.index("function Check-Account"):CODE.index("function Start-Probe")]
    assert '"$Origin/account/login?return_to=/account"' in check
    # The password goes to curl from its file, never as a value on the command line.
    assert "\"password@$PasswordFile\"" in check and "Get-Content" not in check and "ReadAllText($PasswordFile" not in check
    assert "$action.StartsWith(\"$Origin/auth/\")" in check
    assert "(erwartet 200 mit der Adresse des Pruefkontos)" in check
    assert "'-X', 'DELETE', '-H', 'Content-Type: application/json'" in check and "(erwartet 204)" in check
    assert "'check_password'" in CODE[start:]


_NATIVE_ARGS = re.compile(r"\b(?:Run|Must|Fetch)\b|\$dc\b|=\s*@\(")
_SINGLE = re.compile(r"'(?:[^']|'')*'")
_DOUBLE = re.compile(r'"(?:[^"`]|`.)*"')


def quotes_in_native_arguments(code: str) -> list[str]:
    """Lines that hand a native program an argument with a " inside (Windows PowerShell 5.1 drops those quotes)."""
    found = []
    for line in code.splitlines():
        if not _NATIVE_ARGS.search(line):
            continue
        singles = [m.group() for m in _SINGLE.finditer(line)]
        rest = _SINGLE.sub("''", line)
        doubles = [m.group() for m in _DOUBLE.finditer(rest)]
        if any('"' in literal for literal in singles) or any('`"' in d or '""' in d[1:-1] for d in doubles):
            found.append(line.strip())
    return found


@pytest.mark.parametrize("line", [
    "Run @('docker', 'ps', '--format', '{{.Label \"com.docker.compose.project.config_files\"}}')",
    "Must @('docker', 'inspect', '--format', \"{{index .Config.Labels `\"x`\"}}\", $id) 'inspect'",
    "Fetch @('-H', 'X-Probe: \"a\"', \"$Origin/\")",
    "$cookies = @('-H', '\"x\"')",
])
def test_a_quote_inside_a_native_argument_is_found(line: str) -> None:
    assert quotes_in_native_arguments(line) == [line]


def test_no_native_call_of_the_script_hands_over_a_quote_inside_an_argument() -> None:
    assert quotes_in_native_arguments(CODE) == []
    assert "'--format', '{{json .Config.Labels}}'" in CODE


def test_the_end_checks_only_with_the_files_of_the_project_and_else_says_fehler() -> None:
    end = CODE[CODE.index("function Project-Files"):CODE.index("switch ($Action)")]
    assert "Run @('docker', 'ps', '-aq', '--filter', \"label=com.docker.compose.project=$Project\")" in end
    assert ".'com.docker.compose.project.config_files'" in end
    # docker ps failing is not "nothing there"; only no container at all lets the end clean up without a FEHLER.
    assert "Containers = -1" in end
    assert "if ($found.Containers -eq 0) { throw 'Kein Container des Projekts; es wird nur aufgeraeumt.' }" in end
    assert "if ($found.Containers -eq 0) { Write-Host $_.Exception.Message } else { Line $false $_.Exception.Message }" in end
    for why in ("nicht lesbar", "verschiedene Dateien", "Dateien des Projekts fehlen"):
        assert why in end


def test_compose_only_ever_for_the_project_of_the_probe() -> None:
    assert re.search(r"^\$Project = 'earthx-stack-probe'$", CODE, re.MULTILINE)
    calls = re.findall(r"'compose', (.{0,40})", CODE)
    assert calls and all(call.startswith("'-p', $Project") for call in calls), calls
    assert CODE.count("@('docker', 'compose', '-p', $Project) + @($files | ForEach-Object { '-f'; $_ })") == 3
    for step in re.findall(r"'run', '--rm'[^)]*", CODE):
        if "'--network'" not in step:
            assert "'--no-deps'" in step, step


def test_an_overlay_is_a_plain_name_beside_the_base_and_the_end_finds_it_by_the_label() -> None:
    assert "[ValidatePattern('^[a-z0-9][a-z0-9-]*$')]\n    [string[]]$Overlay = @()" in CODE
    assert '$extra = Join-Path $deploy "probe\\compose.$name.yaml"' in CODE
    assert "-split ','" in CODE and "com.docker.compose.project.config_files" in CODE


def test_images_built_and_removed_only_under_the_prefix_of_the_probe() -> None:
    tags = re.findall(r"'-t', \"([^\"]+)\"", CODE)
    assert tags and all(tag.startswith("${ImagePrefix}") for tag in tags), tags
    assert "$ImagePrefix = 'earthx-stack-probe-'" in CODE
    assert "Where-Object { $_ -like \"$ImagePrefix*\" }" in CODE


def test_it_writes_outside_out_only_the_folder_of_the_certificate() -> None:
    assert "$CaDir = Join-Path $OutRoot 'probe-ca'" in CODE
    assert "if ((Split-Path -Leaf $OutRoot) -ne 'earthx-ausgaben')" in CODE
    for target in re.findall(r"Remove-Item -LiteralPath (\$\w+)", CODE):
        assert target in ("$new", "$CaDir", "$probe"), target


def test_the_root_goes_into_and_out_of_the_store_of_the_user_only() -> None:
    stores = re.findall(r"'certutil', ('-\w+'), '(-\w+)', 'Root'", CODE)
    assert sorted(stores) == [("'-user'", "-addstore"), ("'-user'", "-delstore")]
    assert "LocalMachine" not in CODE
    assert "$RootSubject = 'CN=EarthX stack probe root*'" in CODE


KEYS = yaml.safe_load((PROBE / "compose.keys.yaml").read_text(encoding="utf-8"))


def test_the_overlay_keys_adds_silo_and_its_steps_and_changes_only_the_first_step_catalog_load_and_api() -> None:
    assert set(KEYS) == {"services", "volumes", "secrets"}
    services = KEYS["services"]
    assert set(services) == {
        "secrets-init", "prepare-keys", "catalog-load", "s3", "setup-keys", "step-revoke", "step-renew", "age-keys", "load-keyed",
        "store", "setup-store", "api", "worker", "socket-stranger", "store-results", "check-keys",
    }
    assert set(services["secrets-init"]) == {"entrypoint"}
    assert services["catalog-load"] == {"volumes": ["../../catalog-keys:/app/catalog:ro"]}
    assert services["api"] == {
        "environment": {
            "EARTHX_USER_KEYS_FILE": "/run/pgpass/user_keys",
            "EARTHX_GATEWAY_PROBE_HOSTS": "data.probe.invalid",
            "EARTHX_GATEWAY_PROBE_CA_FILE": "/run/probe-s3/public.crt",
            # M5-48: the store of the probe in place of the values of the base, and the socket of the keys of runs.
            "S3_ENDPOINT": "http://store.probe.invalid:9000",
            "EARTHX_KEY_SOCKET_DIR": "/run/earthx/keys",
        },
        "volumes": [
            "../../catalog-keys:/app/catalog:ro", "s3-trust:/run/probe-s3:ro", "key-socket:/run/earthx/keys", "./keys:/probe/keys:ro",
        ],
        "depends_on": {"s3": {"condition": "service_started"}, "store": {"condition": "service_started"}},
    }
    assert "${" not in (PROBE / "compose.keys.yaml").read_text(encoding="utf-8")
    # The volume the key lands in is the one api already mounts read-only.
    assert "pgpass:/run/pgpass:ro" in SERVICES["api"]["volumes"]


def test_nothing_of_the_probe_reaches_cdse_by_itself() -> None:
    """Auflage Otto 23.12.2026 (M5-47 PR 2): the probe keeps ``cdse`` in its catalogue, but no service of it harvests or
    tiles, none but the proxy and Mailpit has a way out, and no file of it names a host of CDSE. Only a key typed in the
    browser leads there, and through the closed network not even that; what api asks by itself says
    ``tests/integration/test_probe_asks_no_cdse.py``. Since M5-48 (J12 = 1) the overlay keys runs jobs: worker asks by
    itself only for the pyramids of the entries with one, and no entry read with a key has one."""
    services = {**SERVICES, **KEYS["services"]}
    for name, service in services.items():
        command = " ".join(str(part) for part in (service.get("command") or []) + (service.get("entrypoint") or []))
        assert not re.search(r"earthx\.(api\.tiler|discovery|harvest)|harvest-cycle", command), name
    assert "tiler" not in services and "worker" not in SERVICES
    assert KEYS["services"]["worker"]["command"][:2] == ["uvicorn", "earthx.jobs.main:app"]
    registry = read_registry(CATALOG_DIR)
    asking = set(pyramid_hosts(registry))
    assert asking and not asking & {config.dataset_id for config in registry if config.access.account_provider}
    cdse = set(load_providers(CATALOG_DIR / "providers.yaml")["cdse"].key_hosts)
    assert cdse and not cdse & {host for hosts in pyramid_hosts(registry).values() for host in hosts}
    for path in PROBE.rglob("*"):
        if path.is_file() and path.suffix in {".yaml", ".py", ".sh", ".psd1", ".Caddyfile", ".json"}:
            assert "dataspace.copernicus.eu" not in path.read_text(encoding="utf-8"), path.name


def test_the_steps_of_the_overlay_keys_run_only_by_name_and_reach_no_source() -> None:
    services = KEYS["services"]
    prepare, check, age, load = services["prepare-keys"], services["check-keys"], services["age-keys"], services["load-keyed"]
    for step in (prepare, check, age, load):
        assert step["image"] == "earthx-stack-probe-search:local"
    for name in ("prepare-keys", "check-keys", "age-keys", "load-keyed", "setup-keys", "step-revoke", "step-renew"):
        assert services[name]["profiles"] == ["setup"], name
        assert "ports" not in services[name] and "env_file" not in services[name], name
    assert prepare["network_mode"] == "none"
    assert prepare["command"] == ["python", "/probe/keys/prepare.py", "/app/catalog", "/out", "/s3-certs", "/s3-trust", "/scene"]
    assert prepare["volumes"] == [
        "./keys:/probe/keys:ro", "../../catalog-keys:/out", "s3-certs:/s3-certs", "s3-trust:/s3-trust", "keyed-scene:/scene",
    ]
    # load-keyed reads the copy of the catalogue and the item, and writes the database of the probe on its network only.
    assert load["command"] == ["python", "/probe/keys/load.py", "/scene/item.json"]
    assert load["networks"] == ["probe"] and load["environment"]["PGPASSFILE"] == "/run/pgpass/pgpass"
    assert load["environment"]["PYTHONPATH"] == "/app"
    assert load["volumes"] == [
        "pgpass:/run/pgpass:ro", "./keys:/probe/keys:ro", "../../catalog-keys:/app/catalog:ro", "keyed-scene:/scene:ro",
    ]
    # check-keys and age-keys read and write the database of the probe on its internal network only.
    for step in (check, age):
        assert step["networks"] == ["probe"]
        assert step["volumes"] == ["pgpass:/run/pgpass:ro", "./keys:/probe/keys:ro"]
        assert step["environment"]["PGPASSFILE"] == "/run/pgpass/pgpass"
    assert check["command"] == ["python", "/probe/keys/check.py", "/probe-logs/logs.txt"]
    assert age["command"] == ["python", "/probe/keys/age.py"]


SILO = "pgsty/silo@sha256:e4c99e238f95c277084ff4ea3d1767cda5cd53739d1405d86f5bb6cfa5022d8f"


def test_silo_is_the_image_of_the_wal_check_by_digest_and_the_end_removes_exactly_that_one() -> None:
    wal = yaml.safe_load((ROOT / "deploy" / "pgbackrest" / "compose.check.yaml").read_text(encoding="utf-8"))
    assert wal["services"]["s3"]["image"] == SILO
    silo = {name for name, service in KEYS["services"].items() if service.get("image") == SILO}
    assert silo == {"s3", "setup-keys", "step-revoke", "step-renew", "store", "setup-store"}
    images = {service.get("image") for service in KEYS["services"].values()} - {None}
    assert images == {SILO, "earthx-stack-probe-search:local", "earthx-stack-probe-worker:local"}
    # F7 with Otto's extension of 19.12.2026 names this digest; the script removes it and nothing else from outside.
    assert SILO in (ROOT / "docs" / "lokale-pruefung.md").read_text(encoding="utf-8")
    assert f"$PulledImages = @('{SILO}')" in CODE
    assert "foreach ($image in Pulled-Images) { Run @('docker', 'image', 'rm', $image) }" in CODE
    assert "Images per Digest $pulled" in CODE
    assert re.findall(r"'image', 'rm', (\$\w+)", CODE) == ["$image", "$image", "$image"]


def test_silo_sits_in_the_internal_network_alone_under_a_name_that_cannot_exist() -> None:
    s3 = KEYS["services"]["s3"]
    assert s3["networks"] == {"probe": {"aliases": ["data.probe.invalid"]}}
    assert COMPOSE["networks"]["probe"] == {"internal": True}
    assert "ports" not in s3 and "profiles" not in s3 and "env_file" not in s3
    assert s3["command"] == ["server", "/data", "--address", ":443", "--certs-dir", "/certs"]
    assert s3["volumes"] == ["s3-data:/data", "s3-certs:/certs:ro"]
    for name in ("setup-keys", "step-revoke", "step-renew"):
        assert KEYS["services"][name]["networks"] == ["probe"], name
    assert KEYS["services"]["step-renew"]["command"] == ["renew"]
    for name in ("s3", "setup-keys", "step-revoke", "step-renew"):
        assert KEYS["services"][name]["secrets"] == [
            {"source": "s3-root-user", "target": "/run/secrets/access_key"},
            {"source": "s3-root-key", "target": "/run/secrets/secret_key"},
        ], name
    assert KEYS["secrets"] == {
        "s3-root-user": {"file": "./probe-secrets/s3_root_user"},
        "s3-root-key": {"file": "./probe-secrets/s3_root_key"},
    }
    assert KEYS["volumes"] == {"s3-certs": {}, "s3-trust": {}, "s3-data": {}, "keyed-scene": {}, "store-data": {}, "key-socket": {}}
    assert "'s3_root_user', 's3_root_key')) {" in CODE


def test_only_silo_and_prepare_see_the_key_of_the_certificate_and_api_trusts_its_certificate_alone() -> None:
    mounting = {
        name for name, service in KEYS["services"].items()
        for mount in service.get("volumes", []) if mount.startswith("s3-certs:")
    }
    assert mounting == {"prepare-keys", "s3"}
    trusting = {
        name for name, service in KEYS["services"].items()
        for mount in service.get("volumes", []) if mount.startswith("s3-trust:")
    }
    assert trusting == {"prepare-keys", "setup-keys", "step-revoke", "step-renew", "api", "worker"}
    assert all(
        mount.endswith(":ro") for name in trusting - {"prepare-keys"} for mount in KEYS["services"][name]["volumes"]
        if mount.startswith("s3-trust:")
    )
    # mc trusts the certificate of the probe through its folder of CAs; nothing is skipped.
    assert "s3-trust:/tmp/.mc/certs/CAs:ro" in KEYS["services"]["setup-keys"]["volumes"]
    assert "--insecure" not in (PROBE / "keys" / "s3.sh").read_text(encoding="utf-8")


@pytest.mark.parametrize("path", ["compose.yaml", "auth/compose.probe.yaml", "pgbackrest/compose.check.yaml"])
def test_the_switches_of_gateway_stand_in_the_overlay_keys_alone(path: str) -> None:
    folder = PROBE if path == "compose.yaml" else ROOT / "deploy"
    text = (folder / path).read_text(encoding="utf-8")
    assert "EARTHX_GATEWAY_PROBE" not in text
    # api and, since M5-48, worker, which reads the scene in the child of a run; the delay in worker alone (J-K4).
    assert (PROBE / "compose.keys.yaml").read_text(encoding="utf-8").count("EARTHX_GATEWAY_PROBE_") == 5
    switched = {name for name, service in KEYS["services"].items() if "EARTHX_GATEWAY_PROBE_HOSTS" in (service.get("environment") or {})}
    assert switched == {"api", "worker"}
    delayed = {name for name, service in KEYS["services"].items() if PROBE_DELAY_ENV in (service.get("environment") or {})}
    assert delayed == {"worker"}


def test_a_job_of_the_probe_runs_a_minute_or_more_and_stays_within_its_limit() -> None:
    """Gesamtprobe #620, J-K4: a job on the scene of the probe reads in 2 to 5 rounds of requests (measured on the
    scene of prepare.py), so with the delay it runs at least a minute, and "Remove key" reaches it while it reads; with
    5 rounds it still ends long before the least limit of a run."""
    delay = probe_delay_from_env(KEYS["services"]["worker"]["environment"])
    assert 2 * delay >= 60 and 5 * delay < MIN_RUNTIME_SECONDS / 2


STEPS = PROBE / "keys" / "steps.psd1"


def _steps() -> dict[str, list[str]]:
    """deploy/probe/keys/steps.psd1, a hashtable of string lists: read here as the script reads it, as data."""
    text = "\n".join(line for line in STEPS.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))
    body = re.fullmatch(r"\s*@\{(.*)\}\s*", text, re.DOTALL)
    assert body, "steps.psd1 is one hashtable"
    found = {}
    for name, entries in re.findall(r"^\s*([a-z][a-z0-9-]*)\s*=\s*@\(([^)]*)\)\s*$", body.group(1), re.MULTILINE):
        found[name] = re.findall(r"'([^']*)'", entries)
    assert len(found) == len([line for line in body.group(1).splitlines() if line.strip()])
    return found


def test_the_steps_of_the_overlay_keys_name_only_its_services() -> None:
    assert STEPS.read_bytes().isascii()
    steps = _steps()
    assert steps == {
        "images": ["worker"],
        "logs": ["worker"],
        "start": [
            "run setup-keys", "run setup-store", "run load-keyed", "up worker", "exec api socket_check.py",
            "exec worker socket_check.py", "run socket-stranger", "mounts key-socket api,worker",
        ],
        "revoke": ["run step-revoke", "run age-keys"],
        "outage": ["stop s3", "run age-keys"],
        "restore": ["start s3"],
        "renew": ["run step-renew", "run age-keys"],
        "age": ["run age-keys"],
        # M5-48 J-K5: the secret changes and the check of the last ten minutes stands, so the next order is placed.
        "reject": ["run step-renew"],
        "results": ["run store-results"],
    }
    services = KEYS["services"]
    # The targets of backend/Dockerfile the start builds; the services whose logs the end reads.
    assert re.search(r"^FROM app AS worker$", (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8"), re.MULTILINE)
    assert services["worker"]["image"] == "earthx-stack-probe-worker:local" and "profiles" not in services["worker"]
    for name, entries in steps.items():
        if name in ("images", "logs"):
            continue
        for entry in entries:
            if match := re.fullmatch(r"(run|stop|start|up) ([a-z0-9][a-z0-9-]*)", entry):
                verb, service = match.groups()
                # A step runs once and only by name; stop, start and up touch a service of the project, never a step.
                assert ("profiles" in services[service]) == (verb == "run"), entry
            elif match := re.fullmatch(r"exec ([a-z0-9][a-z0-9-]*) ([a-z0-9_]+\.py)", entry):
                service, script = match.groups()
                assert "./keys:/probe/keys:ro" in services[service]["volumes"] and (PROBE / "keys" / script).is_file(), entry
            else:
                volume, users = re.fullmatch(r"mounts ([a-z0-9][a-z0-9-]*) ([a-z0-9,-]+)", entry).groups()
                assert volume in KEYS["volumes"], entry


def test_the_script_runs_the_steps_of_an_overlay_from_its_file_as_data() -> None:
    assert "[ValidateSet('ca', 'ca-remove', 'start', 'step', 'end')]" in CODE
    assert "[ValidatePattern('^[a-z][a-z0-9-]*$')]\n    [string]$Step" in CODE
    assert "Import-PowerShellDataFile -LiteralPath $path" in CODE
    assert "if ($entry -match '^(run|stop|start|up) ([a-z0-9][a-z0-9-]*)$') {" in CODE
    assert "if ($verb -eq 'run') { $command = @('run', '--rm', '--no-deps', $service) }" in CODE
    assert "elseif ($verb -eq 'up') { $command = @('up', '-d', '--no-deps', '--wait', '--wait-timeout', '300', $service) }" in CODE
    # exec runs a script of the overlay's own folder, nothing else; any other entry stops the script.
    assert "$command = @('exec', '-T', $Matches[1], 'python', \"/probe/$OverlayName/$($Matches[2])\", $Matches[1])" in CODE
    assert "throw \"steps.psd1 (${What}): Eintrag nicht lesbar: $entry\"" in CODE
    start = CODE[CODE.index("function Start-Probe"):CODE.index("function Project-Files")]
    # The steps of the start run once api, auth, proxy and Silo are up, before the checks of the start.
    assert start.index("'up', '-d', '--wait', '--wait-timeout', '600'") < start.index("'start') \"Overlay $name, start\"")
    assert start.index("'start') \"Overlay $name, start\"") < start.index("'/probe/setup.sh'")
    step = CODE[CODE.index("function Step-Probe"):CODE.index("function End-Probe")]
    assert "if ($Step -eq 'start') { throw" in step
    assert "if (@('images', 'logs') -contains $Step) { throw" in step
    assert "$found = Project-Files" in step and "if ($found.Why) { throw" in step
    assert "if ($done -eq 0) { throw" in step
    assert "'step' { Step-Probe }" in CODE


def test_the_overlay_keys_keeps_the_pass_files_and_adds_a_key_api_reads(tmp_path: Path) -> None:
    shell, flag, command = KEYS["services"]["secrets-init"]["entrypoint"]
    assert (shell, flag) == ("sh", "-c")
    assert command.startswith(" ".join(SERVICES["secrets-init"]["entrypoint"]) + " && ")
    inside, out = tmp_path / "in", tmp_path / "out"
    inside.mkdir()
    out.mkdir()
    for name in ("pgpass", "identity_pgpass"):
        (inside / name).write_text("postgres:5432:earthx:earthx:x\n", encoding="utf-8")
    local = command.replace("/in/", f"{inside}/").replace("/out/", f"{out}/").replace("python ", f"{sys.executable} ")
    subprocess.run(["sh", "-c", local], check=True, timeout=30)
    for name in ("pgpass", "identity_pgpass", "user_keys"):
        assert (out / name).stat().st_mode & 0o777 == 0o600, name
    environ = _api_environ(tmp_path) | {"EARTHX_USER_KEYS_FILE": str(out / "user_keys")}
    keys = identity_config(environ).user_keys
    assert keys is not None and keys.current == 1 and set(keys.keys) == {1}


def _keys_script(name: str):  # noqa: ANN202 - a module loaded from deploy/probe/keys
    spec = importlib.util.spec_from_file_location(f"probe_keys_{name}", PROBE / "keys" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    # No __pycache__ beside the files of deploy/ (test_deploy_setup reads every file there).
    # check.py imports store.py from beside it, as `python /probe/keys/check.py` finds it.
    writes, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    sys.path.insert(0, str(PROBE / "keys"))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(PROBE / "keys"))
        sys.modules.pop("store", None)
        sys.dont_write_bytecode = writes
    return module


def test_prepare_adds_the_provider_probe_its_host_and_one_keyed_dataset(tmp_path: Path) -> None:
    copy = tmp_path / "catalog"
    assert _keys_script("prepare").main(
        [str(CATALOG_DIR), str(copy), str(tmp_path / "certs"), str(tmp_path / "trust"), str(tmp_path / "scene")]
    ) == 0
    registry = read_registry(copy)
    entry = registry.get("probe-keyed")
    provider = registry.key_provider(entry)
    assert provider is not None and provider.provider_id == "probe" and provider.title == "Probe Space Agency"
    assert provider.fields == ("access_key_id", "secret_access_key", "expires_on")
    released = load_providers(CATALOG_DIR / "providers.yaml")
    assert set(registry.providers) == {"probe", *released}
    assert all(registry.providers[name] == provider for name, provider in released.items())
    assert entry.access.account_paths == (AccountPath.W3,) and entry.license.tier is LicenseTier.PROCESSING
    assert registry.host_limits["data.probe.invalid"].credential == "probe"
    access = to_stac_collection(entry, provider=provider)["earthx:access"]
    assert access["provider"]["id"] == "probe" and access["account_paths"] == ["W3"]
    # Every host of the synthetic provider is one that cannot exist; the released catalogue stays as it is.
    assert all(host.endswith(".probe.invalid") for host in provider.key_hosts)
    assert "probe" not in released and "probe.invalid" not in (CATALOG_DIR / "hosts.yaml").read_text(encoding="utf-8")
    assert not (CATALOG_DIR / "datasets" / "probe-keyed.yaml").exists()


def test_the_scene_of_the_probe_states_its_pixels_as_cdse_does_and_the_estimate_sizes_it(tmp_path: Path) -> None:
    """As CDSE's GRD (M5-47 S1-S6): ground control points, no gsd, no CRS, no spacing, only ``proj:shape``. The estimate
    sizes the pixels from footprint and shape (M5-48, Otto 25.12.2026), the way a real scene takes."""
    _keys_script("prepare").scene(tmp_path)
    item = json.loads((tmp_path / "item.json").read_text(encoding="utf-8"))
    asset = item["assets"]["data"]
    assert "gsd" not in asset and not [key for key in item["properties"] if key == "gsd" or key.startswith(("sar:", "proj:"))]
    assert asset["proj:code"] is None and asset["proj:shape"] == [2048, 2048]
    assert asset_gsd(item, "data") is None
    # About 1° by 1° on 2048 by 2048 pixels near the equator: some 50 m.
    assert 40 <= asset_pixel_size(item, "data") <= 60
    with rasterio.open(tmp_path / "scene.tif") as scene:
        assert scene.crs is None and scene.gcps[0] and (scene.height, scene.width) == tuple(asset["proj:shape"])


@pytest.mark.parametrize(
    ("providers", "hosts"),
    [
        ("providers:\n  probe: {}\n", "hosts: {}\n"),
        ("providers: {}\n", "hosts:\n  data.probe.invalid:\n    connections: 1\n"),
        ("providers: {}\n", "hosts:\n  catalogue.probe.invalid:\n    connections: 1\n"),
    ],
)
def test_prepare_refuses_a_catalogue_that_already_names_the_probe(tmp_path: Path, providers: str, hosts: str) -> None:
    source = tmp_path / "image"
    source.mkdir()
    (source / "providers.yaml").write_text(providers, encoding="utf-8")
    (source / "hosts.yaml").write_text(hosts, encoding="utf-8")
    with pytest.raises(SystemExit, match="already names probe"):
        _keys_script("prepare").main(
            [str(source), str(tmp_path / "copy"), str(tmp_path / "certs"), str(tmp_path / "trust"), str(tmp_path / "scene")]
        )
    assert not (tmp_path / "certs").exists() and not (tmp_path / "trust").exists() and not (tmp_path / "scene").exists()


@pytest.mark.parametrize("count", [0, 2, 4, 6])
def test_prepare_wants_five_folders(tmp_path: Path, count: int) -> None:
    assert _keys_script("prepare").main([str(tmp_path / f"x{n}") for n in range(count)]) == 2
    assert list(tmp_path.iterdir()) == []


def test_prepare_writes_the_certificate_of_silo_and_its_trust_without_the_key(tmp_path: Path) -> None:
    certs, trust = tmp_path / "certs", tmp_path / "trust"
    _keys_script("prepare").certificate(certs, trust)
    assert sorted(p.name for p in certs.iterdir()) == ["private.key", "public.crt"]
    assert [p.name for p in trust.iterdir()] == ["public.crt"]
    assert (trust / "public.crt").read_bytes() == (certs / "public.crt").read_bytes()
    cert = x509.load_pem_x509_certificate((trust / "public.crt").read_bytes())
    names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    assert names == ["data.probe.invalid"]
    assert cert.not_valid_after_utc - cert.not_valid_before_utc <= datetime.timedelta(days=30, minutes=5)
    key = serialization.load_pem_private_key((certs / "private.key").read_bytes(), password=None)
    assert key.public_key().public_numbers() == cert.public_key().public_numbers()
    assert b"PRIVATE KEY" not in (trust / "public.crt").read_bytes()


def test_the_check_of_the_probe_spells_canaries_as_the_tests_do() -> None:
    check = _keys_script("check")
    assert check.CANARIES[:3] == ("AKIAPROBEFANGWERT001", "probe-fangwert-secret-0000-0000", "probe-fangwert-secret 0000-0000")
    # The users of Silo are canaries of the check as well: a key api checks must not show in its logs either.
    script = (PROBE / "keys" / "s3.sh").read_text(encoding="utf-8")
    users = re.search(r"^USERS=\((.*)\)$", script, re.MULTILINE).group(1).split()
    secrets = re.search(r"^SECRETS=\((.*)\)$", script, re.MULTILINE).group(1).split()
    assert set(users) | set(secrets) <= set(check.CANARIES)
    renewed = re.search(r"^RENEWED=(.*)$", script, re.MULTILINE).group(1)
    assert set(users) | set(secrets) | {renewed} <= set(check.CANARIES)
    assert len(set(check.CANARIES)) == len(check.CANARIES) == 11
    for canary in check.CANARIES:
        assert check.spellings(canary) == spellings(canary)
    assert check.hits("nothing here") == 0
    assert check.hits(f"x {hashlib.sha256(check.CANARIES[1].encode()).hexdigest()} y") == 1
    assert check.hits("AKIAprobeFANGWERT001") >= 1


def _checked(state: str, reason: str) -> str:
    return "api-1  | " + json.dumps({"message": "key checked", "provider": "probe", "key_check": reason, "key_state": state})


# What api logs over the browser steps J-K1 to J-K8 (M5-48 plan §3), as `docker compose logs` writes it.
GOOD_LOGS = "\n".join([
    "api-1  | " + json.dumps({"message": "a switch of the stack probe is on", "gateway_probe_switch": "EARTHX_GATEWAY_PROBE_HOSTS"}),
    "api-1  | " + json.dumps({"message": "a switch of the stack probe is on", "gateway_probe_switch": "EARTHX_GATEWAY_PROBE_CA_FILE"}),
    "worker-1  | " + json.dumps({"message": "a switch of the stack probe is on", "gateway_probe_switch": "EARTHX_GATEWAY_PROBE_DELAY_MS"}),
    _checked("valid", "ok"),
    _checked("valid", "ok"),
    _checked("invalid", "signature"),
    _checked("unknown", "invalid_key_id"),
    "worker-1  | " + json.dumps({"message": "run ended", "run": 7, "attempt": 1, "outcome": "failed"}),
    "proxy-1  | not json {",
]) + "\n"


class _CleanDatabase:
    def __enter__(self):  # noqa: ANN204
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def execute(self, _sql: str):  # noqa: ANN202
        return self

    def fetchone(self) -> tuple[int]:
        return (0,)


def _clean(check, monkeypatch) -> None:  # noqa: ANN001 - the module of check.py
    monkeypatch.setattr(check.psycopg, "connect", lambda: _CleanDatabase())
    monkeypatch.setattr(check, "database_hits", lambda _conn: 0)
    monkeypatch.setattr(check, "store_hits", lambda: (0, 12))


@pytest.mark.parametrize("canary", ["AKIAPROBEFANGWERT001", "probe-fangwert-secret 0000-0000", "AKIAPROBEGUELTIG0001",
                                    "probe-gueltig-secret-0000-0010"])
def test_the_check_of_the_probe_fails_on_a_canary_in_the_logs(tmp_path: Path, canary: str, monkeypatch, capsys) -> None:
    check = _keys_script("check")
    logs = tmp_path / "logs.txt"
    logs.write_text(GOOD_LOGS + f'{{"message": "PUT /keys/probe", "body": "{canary}"}}\n', encoding="utf-8")
    _clean(check, monkeypatch)
    assert check.main([str(logs)]) == 1
    out = capsys.readouterr().out
    assert "FEHLER check-keys: logs api+auth+proxy+worker: Fangwerte" in out
    assert canary.lower() not in out.lower()
    logs.write_text(GOOD_LOGS, encoding="utf-8")
    assert check.main([str(logs)]) == 0
    assert "FEHLER" not in capsys.readouterr().out


@pytest.mark.parametrize("change, said", [
    # Silo could not be reached, or another state showed.
    (lambda logs: logs + _checked("unavailable", "unreachable") + "\n", "unavailable/* 1"),
    # The renewed secret was taken: the job of J-K5 read on, and the key stayed valid.
    (lambda logs: logs.replace(_checked("invalid", "signature"), _checked("valid", "ok")), "valid/ok 3"),
    # The unknown key of J-K6 was refused as a wrong signature instead of stored unconfirmed, or stored twice.
    (lambda logs: logs.replace(_checked("unknown", "invalid_key_id"), _checked("invalid", "signature")), "invalid/signature 2"),
    (lambda logs: logs + _checked("unknown", "invalid_key_id") + "\n", "unknown/invalid_key_id 2"),
    # The key of J-K5 was never stored again.
    (lambda logs: logs.replace(_checked("valid", "ok") + "\n", "", 1), "valid/ok 1"),
    # The switches were off: Silo was never asked.
    (lambda logs: "\n".join(line for line in logs.splitlines() if "key checked" not in line), "Pruefungen von api: keine"),
    (lambda logs: logs.replace("EARTHX_GATEWAY_PROBE_CA_FILE", "OTHER"),
     "Warnung der Schalter der Probe: EARTHX_GATEWAY_PROBE_DELAY_MS, EARTHX_GATEWAY_PROBE_HOSTS, OTHER"),
    # The jobs read without the delay: J-K4 could not reach a job while it read.
    (lambda logs: logs.replace("EARTHX_GATEWAY_PROBE_DELAY_MS", "EARTHX_GATEWAY_PROBE_HOSTS"),
     "Warnung der Schalter der Probe: EARTHX_GATEWAY_PROBE_CA_FILE, EARTHX_GATEWAY_PROBE_HOSTS"),
])
def test_the_check_of_the_probe_counts_what_api_asked_of_silo(tmp_path: Path, change, said: str, monkeypatch, capsys) -> None:
    check = _keys_script("check")
    logs = tmp_path / "logs.txt"
    logs.write_text(change(GOOD_LOGS), encoding="utf-8")
    _clean(check, monkeypatch)
    assert check.main([str(logs)]) == 1
    out = capsys.readouterr().out
    assert said in out and "FEHLER check-keys:" in out


def test_the_check_of_the_probe_lets_an_order_or_reload_after_ten_minutes_ask_again(tmp_path: Path, monkeypatch, capsys) -> None:
    check = _keys_script("check")
    logs = tmp_path / "logs.txt"
    logs.write_text(GOOD_LOGS + _checked("valid", "ok") + "\n" + _checked("invalid", "signature") + "\n", encoding="utf-8")
    _clean(check, monkeypatch)
    assert check.main([str(logs)]) == 0
    out = capsys.readouterr().out
    assert "ok check-keys: Pruefungen von api: invalid/signature 2, unknown/invalid_key_id 1, valid/ok 3" in out
    assert "(erwartet invalid/signature mind. 1, unknown/invalid_key_id 1, valid/ok mind. 2)" in out


@pytest.mark.parametrize("table, said", [
    ("public.earthx_job", "Jobs: 1"),
    ("owner IS NOT NULL", "Laeufe eines Kontos: 1"),
    ("key_ticket_sha", "offene Tickets: 1"),
    ("identity.user_key", "identity.user_key: 1 Zeilen"),
])
def test_the_check_of_the_probe_wants_nothing_of_the_account_after_its_deletion(
    tmp_path: Path, table: str, said: str, monkeypatch, capsys,
) -> None:
    check = _keys_script("check")
    logs = tmp_path / "logs.txt"
    logs.write_text(GOOD_LOGS, encoding="utf-8")
    _clean(check, monkeypatch)

    class Left(_CleanDatabase):
        found = 0

        def execute(self, sql: str):  # noqa: ANN202
            self.found = 1 if table in sql else 0
            return self

        def fetchone(self) -> tuple[int]:
            return (self.found,)

    monkeypatch.setattr(check.psycopg, "connect", lambda: Left())
    assert check.main([str(logs)]) == 1
    assert f"FEHLER check-keys: {said} (nach J-K8: 0)" in capsys.readouterr().out


def test_the_check_of_the_probe_searches_every_object_of_the_store(tmp_path: Path, monkeypatch, capsys) -> None:
    check = _keys_script("check")
    secret = "probe-gueltig-secret-0000-0001"
    found = [
        ("results/r/result.tif", {"keyed": "probe"}, b"II*\x00 nothing"),
        ("results/r/recipe.json", {}, b"{}"),
        ("results/s/export.zip", {"note": secret}, b"PK"),
        ("results/t/result.tif", {}, b"\xff" + hashlib.sha256(secret.encode()).hexdigest().encode() + b"\xfe"),
    ]
    monkeypatch.setattr(check.store, "client", lambda: None)
    monkeypatch.setattr(check.store, "objects", lambda _s3: iter(found))
    assert check.store_hits() == (2, 4)
    logs = tmp_path / "logs.txt"
    logs.write_text(GOOD_LOGS, encoding="utf-8")
    monkeypatch.setattr(check.psycopg, "connect", lambda: _CleanDatabase())
    monkeypatch.setattr(check, "database_hits", lambda _conn: 0)
    assert check.main([str(logs)]) == 1
    out = capsys.readouterr().out
    assert "FEHLER check-keys: Objektspeicher der Probe: Fangwerte 2 Treffer in 4 Objekten" in out
    assert secret not in out

    def unreachable(_s3):  # noqa: ANN001, ANN202
        raise OSError("http://store.probe.invalid:9000 refused")

    monkeypatch.setattr(check.store, "objects", unreachable)
    assert check.main([str(logs)]) == 1
    out = capsys.readouterr().out
    assert "FEHLER check-keys: Objektspeicher der Probe nicht lesbar (OSError)" in out
    assert "store.probe.invalid" not in out


def test_the_check_of_the_probe_says_fehler_without_the_logs(tmp_path: Path, monkeypatch, capsys) -> None:
    check = _keys_script("check")
    _clean(check, monkeypatch)
    assert check.main([str(tmp_path / "missing.txt")]) == 1
    assert "FEHLER check-keys: logs api+auth+proxy+worker: Datei nicht lesbar" in capsys.readouterr().out
    assert check.main([]) == 2


def test_age_moves_the_times_of_every_key_back_and_touches_nothing_else(monkeypatch, capsys) -> None:
    age = _keys_script("age")
    said = []

    class Database(_CleanDatabase):
        rowcount = 2

        def execute(self, sql: str, params: tuple = ()):  # noqa: ANN202
            said.append((sql, params))
            return self

    monkeypatch.setattr(age.psycopg, "connect", lambda: Database())
    assert age.main([]) == 0
    [(sql, params)] = said
    assert sql.startswith("UPDATE identity.user_key SET checked_at = now() - %s::interval, check_tried_at = now() - %s::interval")
    # Since M5-47 the first rejection too (steps renew and age): a null one stays null.
    assert "rejected_since = rejected_since - %s::interval" in sql
    assert params == ("7 hours", "7 hours", "7 hours")
    assert "rejections" not in sql.replace("rejected_since", "") and "stored_at" not in sql and "sealed" not in sql and "DELETE" not in sql
    assert capsys.readouterr().out == "ok age-keys: 2 Key(s) um 7 h gealtert\n"
    assert age.main(["x"]) == 2


def test_the_script_of_silo_is_valid_bash_and_says_only_fixed_words() -> None:
    script = PROBE / "keys" / "s3.sh"
    subprocess.run(["bash", "-n", str(script)], check=True, timeout=30)
    text = script.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env bash\n") and "set -euo pipefail" in text
    # The root user and password go from the secret files into the environment of mc, never onto a command line.
    assert 'MC_HOST_root="https://$(cat /run/secrets/access_key):$(cat /run/secrets/secret_key)@data.probe.invalid"' in text
    for line in re.findall(r"^\s*echo (.*)$", text, re.MULTILINE):
        assert "$" not in line, line
    assert json.loads((PROBE / "keys" / "read-policy.json").read_text(encoding="utf-8")) == {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": ["arn:aws:s3:::probe-keyed/*"]}],
    }


def test_the_script_runs_the_steps_of_an_overlay_only_where_it_brings_them() -> None:
    assert "$steps = @('secrets-init', 'pgstac-migrate')" in CODE
    assert 'if (Test-Path -LiteralPath (Join-Path $deploy "probe\\$name\\prepare.py")) { $steps += "prepare-$name" }' in CODE
    assert "$steps += 'catalog-load'" in CODE
    end = CODE[CODE.index("function End-Probe"):CODE.index("switch ($Action)")]
    # The check of an overlay runs before down -v, with the logs mounted read-only.
    assert end.index("check-$name") < end.index("'down', '-v'")
    assert "\"${logFile}:/probe-logs/logs.txt:ro\", \"check-$name\"" in end
    assert "'^compose\\.([a-z0-9][a-z0-9-]*)\\.yaml$'" in end


_IMPORTS_EARTHX = re.compile(r"^\s*(?:from|import)\s+earthx\b", re.MULTILINE)


def _probe_scripts() -> list[tuple[str, str, dict, Path]]:
    """Every service of the probe and its overlays that starts a script of deploy/probe by its path: (file, service,
    definition, the script on the host). The script is found through the bind mount that puts it under /probe."""
    found = []
    for compose in sorted(PROBE.glob("compose*.yaml")):
        services = yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]
        for name, service in services.items():
            command = service.get("command")
            if not isinstance(command, list) or len(command) < 2 or command[0] != "python" or not command[1].startswith("/probe/"):
                continue
            script = None
            for volume in service.get("volumes", []):
                source, target = volume.split(":")[:2]
                if source.startswith(".") and command[1].startswith(target.rstrip("/") + "/"):
                    script = (PROBE / source / command[1][len(target.rstrip("/")) + 1:]).resolve()
            assert script is not None and script.is_file(), (compose.name, name, command[1])
            found.append((compose.name, name, service, script))
    return found


def test_a_script_of_the_probe_that_imports_earthx_is_started_with_the_package_on_its_path() -> None:
    """A script started as `python /probe/...py` finds only what lies beside it; earthx lies in /app, the WORKDIR of the
    image, and is not installed (Gesamtprobe #608, 23.12.2026: `load-keyed` stopped with ModuleNotFoundError)."""
    dockerfile = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "WORKDIR /app" in dockerfile and "COPY earthx ./earthx" in dockerfile
    scripts = _probe_scripts()
    assert {name for _, name, _, _ in scripts} >= {"prepare-keys", "age-keys", "load-keyed", "check-keys"}
    importing = set()
    for compose, name, service, script in scripts:
        environment = service.get("environment") or {}
        if _IMPORTS_EARTHX.search(script.read_text(encoding="utf-8")):
            importing.add(name)
            assert service["image"].endswith("-search:local"), (compose, name)
            assert environment.get("PYTHONPATH") == "/app", (compose, name)
        else:
            assert "PYTHONPATH" not in environment, (compose, name)
    assert importing == {"load-keyed"}


def test_the_check_of_the_package_path_finds_a_script_that_imports_earthx_without_it() -> None:
    """The counter-sample: the pattern sees both forms of the import, and not a word in a comment or a string."""
    assert _IMPORTS_EARTHX.search("import json\nfrom earthx.catalog.datasets import registry\n")
    assert _IMPORTS_EARTHX.search("import earthx.catalog\n")
    assert not _IMPORTS_EARTHX.search("# from earthx import nothing here? no: a comment\nprint('import earthx')\n")


def _lock_names(lock: Path) -> set[str]:
    names = set()
    for line in lock.read_text(encoding="utf-8").splitlines():
        found = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==", line)
        if found:
            names.add(re.sub(r"[-_.]+", "-", found.group(1)).lower())
    return names


def _image_modules() -> set[str]:
    """What ``python`` imports in every stage of the image (backend/Dockerfile): the standard library and the top-level
    modules of the packages in requirements.lock, which the stage ``app`` installs and the others build on."""
    import importlib.metadata

    locked = _lock_names(ROOT / "backend" / "requirements.lock")
    modules = set(sys.stdlib_module_names)
    for module, distributions in importlib.metadata.packages_distributions().items():
        if any(re.sub(r"[-_.]+", "-", name).lower() in locked for name in distributions):
            modules.add(module)
    return modules


def _imported(script: Path) -> set[str]:
    """The top-level modules a script imports, those of the scripts beside it it imports included (as check.py does
    store.py); the scripts beside it are no modules of the image."""
    seen: set[Path] = set()
    found: set[str] = set()
    todo = [script]
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.add(current)
        for node in ast.walk(ast.parse(current.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                beside = current.parent / f"{top}.py"
                if beside.is_file():
                    todo.append(beside)
                elif top != "__future__":
                    found.add(top)
    return found


def _missing(script: Path, environment: dict, modules: set[str]) -> set[str]:
    # earthx lies in /app, the WORKDIR, and is found only with the path (see the test above).
    available = modules | ({"earthx"} if environment.get("PYTHONPATH") == "/app" else set())
    return _imported(script) - available


def _exec_scripts() -> list[tuple[str, Path, dict]]:
    """The scripts the steps of an overlay start in a running service (``exec <service> <file>`` in steps.psd1): the
    service, the script and the environment of the service in the base and the overlay."""
    found = []
    base = yaml.safe_load((PROBE / "compose.yaml").read_text(encoding="utf-8"))["services"]
    for steps in sorted(PROBE.glob("*/steps.psd1")):
        overlay = yaml.safe_load((PROBE / f"compose.{steps.parent.name}.yaml").read_text(encoding="utf-8"))["services"]
        for service, file in re.findall(r"'exec ([a-z0-9-]+) ([A-Za-z0-9_.-]+\.py)'", steps.read_text(encoding="utf-8")):
            image = (overlay.get(service) or {}).get("image") or base[service]["image"]
            environment = {**(base.get(service, {}).get("environment") or {}), **((overlay.get(service) or {}).get("environment") or {})}
            found.append((f"{service} ({image})", steps.parent / file, environment))
    return found


def test_every_import_of_a_script_of_the_probe_is_in_the_image_that_starts_it() -> None:
    """Gesamtprobe #620, 26.12.2026: ``store-results`` stopped with ``No module named 'boto3'``. Every script a service
    of the probe or a step of an overlay starts imports only what the image of that service carries."""
    modules = _image_modules()
    assert {"botocore", "psycopg", "rasterio", "yaml", "numpy", "json", "socket"} <= modules
    assert "boto3" not in modules and "moto" not in modules and "pytest" not in modules
    started = [(f"{compose} {name}", script, service.get("environment") or {}, service["image"]) for compose, name, service, script in _probe_scripts()]
    started += [(name, script, environment, name) for name, script, environment in _exec_scripts()]
    assert {name.split(" ")[0] for name, *_ in started} >= {"compose.keys.yaml", "api", "worker"}
    for name, script, environment, image in started:
        # Only images built from backend/Dockerfile run a script of the probe; each stage builds on `app`.
        assert "earthx-stack-probe-" in image and image.split(":")[0].rsplit("-", 1)[-1] in ("search", "worker"), name
        assert not _missing(script, environment, modules), (name, script.name, _missing(script, environment, modules))


def test_the_check_of_the_imports_finds_boto3_and_follows_a_script_beside(tmp_path: Path) -> None:
    """The counter-sample: boto3 beside botocore is missing, through a script beside too; earthx only with its path."""
    modules = _image_modules()
    (tmp_path / "helper.py").write_text("import boto3\nfrom botocore.config import Config\n", encoding="utf-8")
    (tmp_path / "main.py").write_text("from __future__ import annotations\nimport json\nimport helper\nfrom earthx.catalog import datasets\n", encoding="utf-8")
    assert _missing(tmp_path / "main.py", {}, modules) == {"boto3", "earthx"}
    assert _missing(tmp_path / "main.py", {"PYTHONPATH": "/app"}, modules) == {"boto3"}
    (tmp_path / "helper.py").write_text("import botocore.session\n", encoding="utf-8")
    assert _missing(tmp_path / "main.py", {"PYTHONPATH": "/app"}, modules) == set()


# --- M5-48: the socket of the keys of runs and the store of the probe -------------------------------------------------

def test_api_and_worker_alone_mount_the_socket_and_a_stranger_only_to_be_refused() -> None:
    """KLAERUNGEN B8, Nachtrag Otto 23.12.2026, and the step of Otto 24.12.2026: the volume of the socket in api and worker,
    and in the step `socket-stranger`, a user that is neither, without a network; no service has a port for it."""
    services = {**SERVICES, **KEYS["services"]}
    mounting = {name for name, service in services.items() for mount in service.get("volumes", []) if mount.startswith("key-socket:")}
    assert mounting == {"api", "worker", "socket-stranger"}
    stranger = KEYS["services"]["socket-stranger"]
    assert stranger["user"] == "65534:65534" and stranger["network_mode"] == "none" and stranger["profiles"] == ["setup"]
    assert stranger["command"] == ["python", "/probe/keys/socket_check.py", "stranger"]
    assert "key-socket:/run/earthx/keys:ro" in stranger["volumes"]
    for name in ("api", "worker"):
        assert KEYS["services"][name]["environment"]["EARTHX_KEY_SOCKET_DIR"] == "/run/earthx/keys", name
        assert "ports" not in KEYS["services"][name], name
    assert "mkdir -p -m 0770 /run/earthx/keys" in (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")


def test_worker_runs_as_on_the_stack_with_the_store_and_the_settings_of_api() -> None:
    worker, api = KEYS["services"]["worker"], {**SERVICES["api"]["environment"], **KEYS["services"]["api"]["environment"]}
    environment = worker["environment"]
    assert worker["networks"] == ["probe"] and "ports" not in worker and "profiles" not in worker
    for name in ("S3_ENDPOINT", "S3_PUBLIC_ENDPOINT", "S3_REGION", "S3_BUCKET", "S3_ACCESS_KEY_FILE", "S3_SECRET_KEY_FILE",
                 "EARTHX_GATEWAY_PROBE_HOSTS", "EARTHX_GATEWAY_PROBE_CA_FILE", "EARTHX_PROFILE", "PGPASSFILE"):
        assert environment[name] == api[name], name
    # No lifecycle rules in the store of an hour; the check of them is the switch of adr/0015 §9.3, logged once.
    assert environment["S3_LIFECYCLE_CHECK"] == "off"
    assert StoreConfig.from_environ({**environment, "S3_ACCESS_KEY_FILE": __file__, "S3_SECRET_KEY_FILE": __file__}).lifecycle_check == "off"
    assert worker["secrets"] == SERVICES["api"]["secrets"][:2]
    assert worker["volumes"][:2] == ["pgpass:/run/pgpass:ro", "../../catalog-keys:/app/catalog:ro"]
    assert worker["depends_on"] == {"api": {"condition": "service_healthy"}, "store": {"condition": "service_started"}}


def test_the_store_is_a_second_silo_in_the_network_of_the_probe_with_the_values_api_already_has() -> None:
    store, setup = KEYS["services"]["store"], KEYS["services"]["setup-store"]
    assert store["networks"] == {"probe": {"aliases": ["store.probe.invalid"]}} and "ports" not in store
    assert store["command"] == ["server", "/data", "--address", ":9000"]
    root = [{"source": "s3-access-key", "target": "/run/secrets/access_key"}, {"source": "s3-secret-key", "target": "/run/secrets/secret_key"}]
    assert store["secrets"] == setup["secrets"] == root
    assert {"s3-access-key", "s3-secret-key"} <= set(COMPOSE["secrets"])
    assert setup["command"] == ["store"] and setup["networks"] == ["probe"] and setup["volumes"] == ["./keys:/probe/keys:ro"]
    script = (PROBE / "keys" / "s3.sh").read_text(encoding="utf-8")
    assert 'MC_HOST_store="http://$(cat /run/secrets/access_key):$(cat /run/secrets/secret_key)@store.probe.invalid:9000"' in script
    assert "mc mb --ignore-existing store/earthx-probe" in script
    # The signed links keep the address of the base: no new port (docs/lokale-pruefung.md, only 443 and 18026).
    assert "S3_PUBLIC_ENDPOINT" not in KEYS["services"]["api"]["environment"]
    assert "ports" not in json.dumps(KEYS) and "proxy" not in KEYS["services"]
    for name in ("store-results", "check-keys"):
        assert KEYS["services"][name]["secrets"] == [
            {"source": "s3-access-key", "target": "/run/secrets/store/access_key"},
            {"source": "s3-secret-key", "target": "/run/secrets/store/secret_key"},
        ], name
    assert KEYS["services"]["store-results"]["command"] == ["python", "/probe/keys/store.py", "results"]


def _socket_folder(tmp_path: Path, folder_mode: int = 0o770, socket_mode: int = 0o660) -> Path:
    import socket

    folder = tmp_path / "keys"
    folder.mkdir()
    bound = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    bound.bind(str(folder / "api-host.sock"))
    bound.close()
    os.chmod(folder / "api-host.sock", socket_mode)
    os.chmod(folder, folder_mode)
    return folder


def test_the_socket_check_passes_a_folder_and_socket_open_to_their_owner_alone(tmp_path: Path) -> None:
    check = _keys_script("socket_check")
    folder = _socket_folder(tmp_path)
    for service in ("api", "worker"):
        lines = check.inside(service, folder)
        assert all(good for good, _ in lines), lines
    assert any("worker darf den Socket erreichen" in said for _, said in check.inside("worker", folder))


@pytest.mark.parametrize("folder_mode, socket_mode, said", [
    (0o775, 0o660, "Ordner 0775 (erwartet 0770)"),
    (0o777, 0o660, "Ordner 0777 (erwartet 0770)"),
    (0o770, 0o666, "Socket 0666 (erwartet 0660)"),
    (0o770, 0o600, "Socket 0600 (erwartet 0660)"),
])
def test_the_socket_check_fails_on_rights_wider_or_narrower_than_planned(
    tmp_path: Path, folder_mode: int, socket_mode: int, said: str,
) -> None:
    check = _keys_script("socket_check")
    lines = check.inside("api", _socket_folder(tmp_path, folder_mode, socket_mode))
    assert (False, said) in lines


def test_the_socket_check_fails_on_a_missing_folder_or_a_file_beside_the_socket(tmp_path: Path) -> None:
    check = _keys_script("socket_check")
    assert check.inside("api", tmp_path / "missing") == [(False, "Ordner fehlt (FileNotFoundError)")]
    folder = _socket_folder(tmp_path)
    os.chmod(folder, 0o770)
    (folder / "key.txt").write_text("x", encoding="utf-8")
    assert (False, "im Ordner 1 Socket(s), 1 anderes (erwartet 1, 0)") in check.inside("api", folder)


def test_the_socket_check_of_a_stranger_wants_to_be_refused(tmp_path: Path, monkeypatch, capsys) -> None:
    check = _keys_script("socket_check")
    folder = _socket_folder(tmp_path)
    if os.geteuid() == 0:
        # As root here every folder opens: the refusal the container gives a stranger is played.
        def refused(*_: object) -> None:
            raise PermissionError

        monkeypatch.setattr(check.os, "listdir", refused)
        monkeypatch.setattr(check.socket.socket, "connect", refused)
        monkeypatch.setattr(check.os, "geteuid", lambda: 65534)
        monkeypatch.setattr(check.os, "getegid", lambda: 65534)
    else:
        # The kernel refuses here: a socket path is not the network the guard of the tests keeps out (tests/conftest.py).
        monkeypatch.setattr(check.socket.socket, "connect", _socket.socket.connect)
        os.chmod(folder, 0o000)
    try:
        lines = check.stranger(folder)
    finally:
        os.chmod(folder, 0o770)
    assert lines == [(True, "fremder Nutzer kann den Ordner nicht lesen"), (True, "fremder Nutzer erreicht keinen Socket im Ordner")]


def test_the_socket_check_of_a_stranger_fails_where_it_gets_in(tmp_path: Path, monkeypatch) -> None:
    check = _keys_script("socket_check")
    folder = _socket_folder(tmp_path)
    monkeypatch.setattr(check.os, "listdir", lambda _folder: ["api-host.sock"])
    monkeypatch.setattr(check.socket.socket, "connect", lambda self, _path: None)
    monkeypatch.setattr(check.os, "geteuid", lambda: 0)
    lines = check.stranger(folder)
    assert (False, "fremder Nutzer liest den Ordner") in lines
    assert (False, "fremder Nutzer erreicht einen Socket") in lines
    assert (False, "laeuft als root, ist also kein fremder Nutzer") in lines


def test_the_socket_check_wants_one_of_its_three_names(capsys) -> None:
    check = _keys_script("socket_check")
    for argv in ([], ["proxy"], ["api", "worker"]):
        assert check.main(argv) == 2
    # Named so that it never stands in for the module socket of the standard library beside it.
    assert not (PROBE / "keys" / "socket.py").exists()


def _zip(*names: str) -> bytes:
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "x")
    return buffer.getvalue()


def test_the_results_of_the_store_are_marked_and_the_export_holds_the_attribution() -> None:
    store = _keys_script("store")
    marked = {"keyed": "probe"}
    found = [
        ("results/a/result.tif", marked, b"II*"), ("results/a/recipe.json", marked, b"{}"),
        ("results/b/export.zip", marked, _zip("ATTRIBUTION.txt", "scene.tif")),
    ]
    assert all(good for good, _ in store.results(iter(found)))
    assert store.results(iter(found))[0] == (True, "2 Ergebnisse mit 3 Dateien (erwartet mindestens 2: J-K1 und J-K2)")


@pytest.mark.parametrize("found, said", [
    ([("results/a/result.tif", {"keyed": "probe"}, b"")], "1 Ergebnisse mit 1 Dateien"),
    ([("results/a/result.tif", {}, b""), ("results/b/export.zip", {"keyed": "probe"}, _zip("ATTRIBUTION.txt"))],
     "1 von 2 Dateien als gelesen"),
    ([("results/a/result.tif", {"keyed": "cdse"}, b""), ("results/b/export.zip", {"keyed": "probe"}, _zip("ATTRIBUTION.txt"))],
     "1 von 2 Dateien als gelesen"),
    ([("results/a/result.tif", {"keyed": "probe"}, b""), ("results/b/export.zip", {"keyed": "probe"}, _zip("scene.tif"))],
     "0 von 1 export.zip"),
    ([("results/a/result.tif", {"keyed": "probe"}, b""), ("results/b/export.zip", {"keyed": "probe"}, b"not a zip")],
     "0 von 1 export.zip"),
    ([("results/a/result.tif", {"keyed": "probe"}, b""), ("results/b/result.tif", {"keyed": "probe"}, b"")], "0 von 0 export.zip"),
])
def test_the_results_of_the_store_say_fehler_where_one_is_missing_unmarked_or_without_attribution(found, said: str) -> None:
    store = _keys_script("store")
    failing = [text for good, text in store.results(iter(found)) if not good]
    assert any(text.startswith(said) for text in failing), failing


def test_the_results_step_reads_the_store_with_botocore_alone(tmp_path: Path, monkeypatch, capsys) -> None:
    """Gesamtprobe #620, 26.12.2026: ``store-results`` stopped with ModuleNotFoundError, boto3 is in no stage of the
    image. Through moto, which answers inside botocore: the client lists, reads in part and sees the user metadata."""
    from moto import mock_aws

    store = _keys_script("store")
    (tmp_path / "access_key").write_text("probe-store-access\n", encoding="utf-8")
    (tmp_path / "secret_key").write_text("probe-store-secret\n", encoding="utf-8")
    monkeypatch.setattr(store, "SECRETS", tmp_path)
    monkeypatch.setenv("MOTO_S3_CUSTOM_ENDPOINTS", store.ENDPOINT)
    with mock_aws():
        s3 = store.client()
        s3.create_bucket(Bucket=store.BUCKET, CreateBucketConfiguration={"LocationConstraint": "probe"})
        for key, body in (("results/a/result.tif", b"II*"), ("results/b/export.zip", _zip("ATTRIBUTION.txt"))):
            s3.put_object(Bucket=store.BUCKET, Key=key, Body=body, Metadata={"keyed": "probe"})
        s3.put_object(Bucket=store.BUCKET, Key="overviews/x.tif", Body=b"other")
        assert store.main(["results"]) == 0
    out = capsys.readouterr().out
    assert out.count("ok store:") == 3 and "FEHLER" not in out and "probe-store" not in out


def test_the_results_step_names_no_address_and_wants_its_one_word(monkeypatch, capsys) -> None:
    store = _keys_script("store")
    assert store.main([]) == 2 and store.main(["other"]) == 2

    def unreachable():  # noqa: ANN202
        raise OSError("http://store.probe.invalid:9000 refused")

    monkeypatch.setattr(store, "client", unreachable)
    assert store.main(["results"]) == 1
    out = capsys.readouterr().out
    assert out == "FEHLER store: Objektspeicher nicht lesbar (OSError)\n"
