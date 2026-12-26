"""The check of the secrets before a start (M6-06, `deploy/check-secrets.sh`; docs/plans/m6/m6-06-secrets.md §5, §8).

Each test builds a throwaway secrets directory with fixed values in `tmp_path`, breaks one thing and runs the script
with the user of the test as owner. No server, no Docker. Every run also checks that neither stdout nor stderr carries
a value, a part of one or a hash.
"""

from __future__ import annotations

import hashlib
import os
import pwd
import re
import shutil
import string
import subprocess
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "deploy" / "check-secrets.sh"
SETUP = REPO / "deploy" / "setup.sh"
PROD = REPO / "compose.prod.yaml"
EXAMPLE = REPO / ".env.prod.example"
ME = pwd.getpwuid(os.getuid()).pw_name
BCRYPT_ALPHABET = "./ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
# A run sees no variable of the CI or the session that could stand in for a setting.
CLEAN_ENV = {"PATH": os.environ["PATH"], "LANG": "C.UTF-8"}


def _script_array(name: str) -> list[str]:
    match = re.search(rf"^{name}=\((.*?)\)", SCRIPT.read_text(encoding="utf-8"), re.S | re.M)
    assert match, name
    return match.group(1).split()


@dataclass
class Secrets:
    """A valid secrets directory; `values` holds every value written, for the check of the output."""

    root: Path
    values: dict[str, str] = field(default_factory=dict)
    settings: dict[str, str] = field(default_factory=dict)

    @property
    def env_file(self) -> Path:
        return self.root / "compose.env"

    def write(self, rel: str, value: str, mode: int = 0o600, newline: str = "\n") -> None:
        path = self.root / rel
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.write_text(value + newline, encoding="utf-8")
        path.chmod(mode)
        self.values[rel] = value

    def write_settings(self, extra: str = "") -> None:
        lines = [f"{name}={value}" for name, value in self.settings.items()]
        self.env_file.write_text("# settings of the test\n" + "\n".join(lines) + "\n" + extra, encoding="utf-8")
        self.env_file.chmod(0o640)

    def run(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["bash", str(SCRIPT), "--dir", str(self.root), "--owner", ME, *args],
            capture_output=True,
            text=True,
            env={**CLEAN_ENV, **(env or {})},
            check=False,
        )
        _assert_no_value_in(result.stdout + result.stderr, self.values.values())
        return result


def _assert_no_value_in(output: str, values: object) -> None:
    assert "$2a$" not in output and "$2b$" not in output and "$2y$" not in output, "a bcrypt hash in the output"
    for value in values:  # type: ignore[attr-defined]
        # Comment lines of an age identity are no secret; the fixed prefixes of age's keys and of a URL are form.
        lines = [line for line in value.splitlines() if not line.startswith("#")]
        for word in re.split(r"[\s:]+", "\n".join(lines)):
            word = re.sub(r"^(AGE-SECRET-KEY-1|age1|SCW|//)", "", word)
            if len(word) < 6 or word in ("postgres", "earthx", "earthx_identity"):
                continue
            for start in range(len(word) - 5):
                assert word[start : start + 6] not in output, "a part of a value in the output"


# The words check-secrets.sh takes for a placeholder, read from the script so both stay the same.
PLACEHOLDER = re.compile(re.search(r"\[\[ \$lower =~ (\S+) \]\]", SCRIPT.read_text(encoding="utf-8")).group(1))


HEX = string.hexdigits[:10] + "abcdef"
URLSAFE = string.ascii_letters + string.digits + "_-"
BECH32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _value(label: str, alphabet: str, length: int) -> str:
    """A value of `length` characters of `alphabet`, fixed by `label`.

    The values were drawn at random, and a drawn value that the form check of check-secrets.sh does not take failed
    a run now and then (M6). The same label gives the same value in every run; the alphabets are those the script
    accepts, and `test_the_values_of_the_fixture_are_no_placeholder` holds each of them against the placeholder words.
    """
    stream = b""
    counter = 0
    while len(stream) < length:
        stream += hashlib.sha256(f"{label}/{counter}".encode()).digest()
        counter += 1
    return "".join(alphabet[byte % len(alphabet)] for byte in stream[:length])


def _bcrypt(label: str = "proxy") -> str:
    return "$2a$14$" + _value(f"bcrypt/{label}", BCRYPT_ALPHABET, 53)


def _age_pair(label: str = "backup") -> tuple[str, str]:
    """A recipient and an identity in age's form; the script checks the form, the backup checks that they match."""
    recipient = "age1" + _value(f"age-recipient/{label}", BECH32, 58)
    identity = "AGE-SECRET-KEY-1" + _value(f"age-identity/{label}", BECH32.upper(), 58)
    return recipient, identity


def _uuid(label: str) -> str:
    return str(uuid.UUID(_value(f"uuid/{label}", HEX, 32)))


@pytest.fixture
def box(tmp_path: Path) -> Secrets:
    root = tmp_path / "secrets"
    root.mkdir(mode=0o700)
    root.chmod(0o700)
    box = Secrets(root)
    password = _value("postgres/password", HEX, 64)
    box.write("postgres/password", password)
    box.write("postgres/pgpass", f"postgres:5432:earthx:earthx:{password}")
    for process in ("s3-api", "s3-tiler", "s3-jobs"):
        box.write(f"{process}/access_key", _value(f"{process}/access_key", HEX.upper(), 20))
        box.write(f"{process}/secret_key", _value(f"{process}/secret_key", URLSAFE, 40))
    box.write("proxy/basic_auth", f"otto {_bcrypt()}")
    box.write("geocode/cache_key", _value("geocode/cache_key", HEX, 64))
    box.write("backup/s3_access_key", "SCW" + _value("backup/s3_access_key", HEX.upper(), 17))
    box.write("backup/s3_secret_key", _uuid("backup/s3_secret_key"))
    recipient, identity = _age_pair()
    box.write("backup/age_recipient", recipient)
    box.write("backup/age_identity", f"# created: 2026-12-01T00:00:00Z\n# public key: {recipient}\n{identity}")
    for name in ("backup", "watch_critical", "watch_warning"):
        host = _value(f"monitoring/{name}/host", HEX, 8)
        box.write(f"monitoring/{name}_heartbeat_url", f"https://hc{host}.invalid/p/{_uuid(f'monitoring/{name}')}")
    box.write("monitoring/restore_test_heartbeat_url", "")
    box.write("monitoring/harvest_heartbeat_url", "")
    box.write("monitoring/ntfy_topic", _value("monitoring/ntfy_topic", URLSAFE, 40))
    box.write("monitoring/beszel_hub_key", "")
    box.write("github-app/private_key.pem", "")
    box.write("auth/db_password", _value("auth/db_password", HEX, 64))
    box.write("auth/admin_password", _value("auth/admin_password", HEX, 64))
    box.write("auth/client_secret", "")
    box.write("auth/service_secret", "")
    box.write("auth-vault/earthx_smtp__password", "", newline="")
    identity_password = _value("identity/db_password", HEX, 64)
    box.write("identity/db_password", identity_password)
    box.write("identity/pgpass", f"postgres:5432:earthx:earthx_identity:{identity_password}")
    box.write("identity/smtp_password", "")
    # M5-45: the users' keys are off until the instance key S29 is made.
    box.write("identity/user_keys", "")
    # M6-23: the WAL archive is off until the go-live, its files empty.
    for rel in ("wal/s3_access_key", "wal/s3_secret_key", "wal/cipher_pass", "monitoring/wal_heartbeat_url"):
        box.write(rel, "")
    box.settings = {
        "POSTGRES_USER": "earthx",
        "POSTGRES_DB": "earthx",
        "POSTGRES_PASSWORD": "",
        "EARTHX_SECRETS_DIR": str(root),
        "EARTHX_DOMAIN": "platform.invalid",
        "EARTHX_ACME_CA": "https://acme-staging-v02.api.letsencrypt.org/directory",
        "EARTHX_PUBLIC_NAME": "Plat.form-Name",
        "EARTHX_CRAWLER_AGENT": "Platform_Crawler",
        "EARTHX_CONTACT": "crawler@platform.invalid",
        "EARTHX_SERVER_NAME": "srv1.platform.invalid",
        "S3_BUCKET": "bucket-of-the-test",
        "EARTHX_BACKUP_BUCKET": "backup-of-the-test",
        "EARTHX_BACKUP_REGION": "fr-par",
        **{
            f"EARTHX_IMAGE_{kind}": f"ghcr.io/owner/{kind.lower()}@sha256:{_value(f'image/{kind}', HEX, 64)}"
            for kind in ("POSTGRES", "APP", "WORKER", "SEARCH", "FRONTEND")
        },
    }
    box.write_settings()
    return box


def _fails(result: subprocess.CompletedProcess[str]) -> list[str]:
    return [line[6:] for line in result.stdout.splitlines() if line.startswith("FAIL  ")]


# --- a valid directory ------------------------------------------------------------------------------------------

def test_the_values_of_the_fixture_are_no_placeholder_and_never_change(box: Secrets) -> None:
    assert PLACEHOLDER.search("abcxxxxdef") and PLACEHOLDER.search("a-dummy-b") and PLACEHOLDER.search("<value>")
    for rel, value in box.values.items():
        assert not PLACEHOLDER.search(value.lower()), rel
    assert _value("a", HEX, 64) == _value("a", HEX, 64) != _value("b", HEX, 64)
    assert len(_value("a", HEX, 100)) == 100


def test_a_valid_directory_passes(box: Secrets) -> None:
    result = box.run()
    assert result.returncode == 0, result.stdout
    assert _fails(result) == []
    assert re.search(r"^check-secrets: all \d+ checks passed$", result.stdout, re.M)
    assert result.stderr == ""


def test_an_empty_heartbeat_is_off_and_an_identity_may_hold_the_old_key_too(box: Secrets) -> None:
    box.write("monitoring/backup_heartbeat_url", "")
    old = _age_pair("old")[1]
    box.write("backup/age_identity", box.values["backup/age_identity"] + f"\n# until the last old backup expires\n{old}")
    result = box.run()
    assert result.returncode == 0, result.stdout
    assert "ok    monitoring/backup_heartbeat_url: empty, off" in result.stdout.splitlines()
    assert "ok    backup/age_identity: 2 key(s)" in result.stdout.splitlines()


def test_the_files_of_the_monitoring_may_be_empty(box: Secrets) -> None:
    for rel in ("watch_critical_heartbeat_url", "watch_warning_heartbeat_url", "harvest_heartbeat_url", "ntfy_topic"):
        box.write(f"monitoring/{rel}", "")
    result = box.run()
    assert result.returncode == 0, result.stdout
    assert "ok    monitoring/ntfy_topic: empty, off" in result.stdout.splitlines()
    assert "ok    monitoring/watch_critical_heartbeat_url: empty, off" in result.stdout.splitlines()


def test_a_key_of_the_hub_passes_with_and_without_a_comment(box: Secrets) -> None:
    key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + _value("beszel/key", string.ascii_letters + string.digits, 48)
    for line in (key, f"{key} from-the-hub"):
        box.write("monitoring/beszel_hub_key", line)
        result = box.run()
        assert result.returncode == 0, result.stdout
        assert "ok    monitoring/beszel_hub_key: form" in result.stdout.splitlines()


def _app_key() -> str:
    key = subprocess.run(["openssl", "genrsa", "-traditional", "2048"], capture_output=True, text=True, check=True)
    return key.stdout.strip()


def test_the_app_of_the_harvest_run_is_off_or_complete(box: Secrets) -> None:
    result = box.run()
    assert "ok    github-app/private_key.pem: empty, off" in result.stdout.splitlines()
    assert "ok    settings: EARTHX_HARVEST_APP_CLIENT_ID empty, off" in result.stdout.splitlines()
    box.write("github-app/private_key.pem", _app_key())
    box.settings["EARTHX_HARVEST_APP_CLIENT_ID"] = "Iv23li" + _value("settings/EARTHX_HARVEST_APP_CLIENT_ID", HEX, 14)
    box.write_settings()
    result = box.run()
    assert result.returncode == 0, result.stdout
    assert "ok    github-app/private_key.pem: form" in result.stdout.splitlines()
    assert "ok    settings: EARTHX_HARVEST_APP_CLIENT_ID form" in result.stdout.splitlines()
    assert "PRIVATE KEY" not in result.stdout.replace("github-app/private_key.pem", "")


@pytest.mark.parametrize("key,client,message", [
    ("pem", "", "EARTHX_HARVEST_APP_CLIENT_ID is missing for the key of the App"),
    ("", "Iv23liabcdef12", "EARTHX_HARVEST_APP_CLIENT_ID is set, but github-app/private_key.pem is empty or not valid"),
    ("pem", "Iv23 li", "EARTHX_HARVEST_APP_CLIENT_ID is not a client ID"),
    ("pem", "1234567", "EARTHX_HARVEST_APP_CLIENT_ID is not a client ID"),
    ("-----BEGIN CERTIFICATE-----\nMIIBqz\n-----END CERTIFICATE-----", "Iv23liabcdef12", "want the private key of the App"),
    ("ghp_" + "a" * 36, "Iv23liabcdef12", "want the private key of the App"),
    ("crlf", "Iv23liabcdef12", "want the private key of the App"),
])
def test_a_half_or_wrong_app_is_refused(box: Secrets, key: str, client: str, message: str) -> None:
    if key == "pem":
        key = _app_key()
    elif key == "crlf":
        key = _app_key().replace("\n", "\r\n")
    box.write("github-app/private_key.pem", key)
    if client:
        box.settings["EARTHX_HARVEST_APP_CLIENT_ID"] = client
    box.write_settings()
    result = box.run()
    assert result.returncode == 1
    assert any(message in line for line in _fails(result)), result.stdout


SMTP_KEY = "auth-vault/earthx_smtp__password"


def _relay(box: Secrets) -> None:
    box.write(SMTP_KEY, _value(SMTP_KEY, URLSAFE, 40), newline="")
    box.settings.update(EARTHX_SMTP_HOST="smtp.relay.invalid", EARTHX_SMTP_USER=_uuid("smtp/user"),
                        EARTHX_MAIL_FROM="noreply@platform.invalid")
    box.write_settings()


def test_keycloak_runs_without_mail_and_client_secrets_until_they_are_set(box: Secrets) -> None:
    result = box.run()
    assert result.returncode == 0, result.stdout
    lines = result.stdout.splitlines()
    for rel in (SMTP_KEY, "auth/client_secret", "auth/service_secret"):
        assert f"ok    {rel}: empty, off" in lines
    assert "ok    auth/db_password: form" in lines and "ok    auth/admin_password: form" in lines


def test_the_relay_passes_with_host_user_sender_and_key(box: Secrets) -> None:
    _relay(box)
    for sender in ("noreply@platform.invalid", "noreply@mail.platform.invalid"):
        box.settings["EARTHX_MAIL_FROM"] = sender
        box.write_settings()
        result = box.run()
        assert result.returncode == 0, result.stdout
        assert "ok    settings: the relay of Keycloak's mails" in result.stdout.splitlines()


def test_the_client_secrets_pass_as_keycloak_shows_them(box: Secrets) -> None:
    box.write("auth/client_secret", _value("auth/client_secret", string.ascii_letters + string.digits, 32))
    box.write("auth/service_secret", _value("auth/service_secret", string.ascii_letters + string.digits, 32))
    result = box.run()
    assert result.returncode == 0, result.stdout
    assert "ok    auth/client_secret: form" in result.stdout.splitlines()


@pytest.mark.parametrize(("change", "message"), [
    ({"EARTHX_SMTP_HOST": None}, "settings: EARTHX_SMTP_HOST, EARTHX_SMTP_USER, EARTHX_MAIL_FROM and"),
    ({"EARTHX_MAIL_FROM": None}, "settings: EARTHX_SMTP_HOST, EARTHX_SMTP_USER, EARTHX_MAIL_FROM and"),
    ({"key": ""}, "settings: EARTHX_SMTP_HOST, EARTHX_SMTP_USER, EARTHX_MAIL_FROM and"),
    ({"key": "newline"}, f"{SMTP_KEY}: newline at the end"),
    ({"EARTHX_SMTP_HOST": "Relay_Host"}, "settings: EARTHX_SMTP_HOST: want the lower-case host name"),
    ({"EARTHX_SMTP_HOST": "relay.invalid;reboot"}, "settings: EARTHX_SMTP_HOST: want the lower-case host name"),
    ({"EARTHX_SMTP_USER": "two words"}, "settings: EARTHX_SMTP_USER: want one word"),
    ({"EARTHX_MAIL_FROM": "noreply"}, "settings: EARTHX_MAIL_FROM: want one mail address"),
    ({"EARTHX_MAIL_FROM": "noreply@other.invalid"}, "settings: EARTHX_MAIL_FROM: want an address of EARTHX_DOMAIN"),
    ({"EARTHX_MAIL_FROM": "noreply@notplatform.invalid"}, "settings: EARTHX_MAIL_FROM: want an address of EARTHX_DOMAIN"),
], ids=["no-host", "no-sender", "no-key", "key-newline", "host-case", "host-shell", "user-space", "sender-form",
        "sender-other-domain", "sender-suffix-only"])
def test_a_half_or_wrong_relay_is_refused(box: Secrets, change: dict[str, str | None], message: str) -> None:
    _relay(box)
    key = change.pop("key", None)
    if key == "":
        box.write(SMTP_KEY, "", newline="")
    elif key == "newline":
        box.write(SMTP_KEY, _value(SMTP_KEY, URLSAFE, 40), newline="\n")
    _settings(**change)(box)
    result = box.run()
    assert result.returncode == 1, result.stdout
    assert any(line.startswith(message) for line in _fails(result)), _fails(result)


@pytest.mark.parametrize(("rel", "value", "message"), [
    ("auth/db_password", "abc123", "auth/db_password: want at least 32 characters of 0-9a-f"),
    ("auth/admin_password", "G" * 40, "auth/admin_password: want at least 32 characters of 0-9a-f"),
    ("auth/db_password", "", "auth/db_password: empty"),
    ("auth/admin_password", "", "auth/admin_password: empty"),
    ("auth/client_secret", "short", "auth/client_secret: want at least 32"),
    ("auth/service_secret", "a b" * 20, "auth/service_secret: want at least 32"),
])
def test_a_wrong_secret_of_keycloak_is_refused(box: Secrets, rel: str, value: str, message: str) -> None:
    box.write(rel, value)
    result = box.run()
    assert result.returncode == 1
    assert any(line.startswith(message) for line in _fails(result)), _fails(result)


def test_the_role_keycloak_has_a_password_of_its_own(box: Secrets) -> None:
    box.write("auth/db_password", box.values["postgres/password"])
    result = box.run()
    assert result.returncode == 1
    assert "auth/db_password equals postgres/password; the role keycloak has its own" in _fails(result)


def test_the_files_of_keycloak_and_identity_are_mounted() -> None:
    clients = _script_array("CLIENT_FILES")
    assert clients == ["auth/client_secret", "auth/service_secret"]
    mounted = set(_script_array("SECRET_FILES"))
    assert {"auth/db_password", "auth/admin_password", SMTP_KEY, *clients} <= mounted
    assert {"identity/db_password", "identity/pgpass", "identity/smtp_password", "identity/user_keys"} <= mounted


# --- the instance key of the users' keys (S29, M5-45, docs/plans/m5/m5-45-keys-am-konto.md §3) -------------------

USER_KEYS = "identity/user_keys"


def test_without_the_instance_key_the_users_keys_are_off(box: Secrets) -> None:
    result = box.run()
    assert result.returncode == 0, result.stdout
    assert f"ok    {USER_KEYS}: empty, off" in result.stdout.splitlines()


def test_the_instance_key_with_one_version_and_during_a_rotation(box: Secrets) -> None:
    one = f"1 {_value('user_keys/1', HEX, 64)}"
    two = f"2 {_value('user_keys/2', HEX, 64)}"
    for content, count in ((one, 1), (f"{one}\n{two}", 2)):
        box.write(USER_KEYS, content)
        result = box.run()
        assert result.returncode == 0, result.stdout
        assert f"ok    {USER_KEYS}: {count} version(s)" in result.stdout.splitlines()
        _assert_no_value_in(result.stdout, [content])


@pytest.mark.parametrize(
    "lines",
    [
        ["{a}"],
        ["0 {a}"],
        ["10000 {a}"],
        ["1 {a}x"],
        ["1 {A}"],
        ["1  {a}"],
        ["1 {a}", "1 {b}"],
        ["1 {a}", "2 {a}"],
        ["1 {a}", "2 {b}", "3 {c}", "4 {d}"],
    ],
)
def test_an_instance_key_of_another_form_fails_without_its_value(box: Secrets, lines: list[str]) -> None:
    keys = {name: _value(f"user_keys/{name}", HEX, 64) for name in "abcd"}
    content = "\n".join(line.format(**keys, A=keys["a"].upper()) for line in lines)
    box.write(USER_KEYS, content)
    result = box.run()
    assert result.returncode == 1
    assert _fails(result) == [
        f"{USER_KEYS}: want 1 to 3 lines '<version 1-9999> <64 characters of 0-9a-f>', each version and key once"
    ]
    for key in keys.values():
        assert key not in result.stdout and key.upper() not in result.stdout


# --- the accounts (M6-17b, docs/plans/m6/m6-17b-konten-backend.md §3.5) --------------------------------------------

IDENTITY_SMTP_KEY = "identity/smtp_password"


def _clients(box: Secrets) -> None:
    for rel in ("auth/client_secret", "auth/service_secret"):
        box.write(rel, _value(rel, string.ascii_letters + string.digits, 32))


def test_identity_starts_locked_with_its_role_and_without_mail(box: Secrets) -> None:
    result = box.run()
    assert result.returncode == 0, result.stdout
    lines = result.stdout.splitlines()
    assert "ok    settings: EARTHX_ACCESS locked" in lines
    assert "ok    identity/db_password: form" in lines
    assert "ok    identity/pgpass: agrees with identity/db_password and the settings" in lines
    assert f"ok    {IDENTITY_SMTP_KEY}: empty, off" in lines


def test_accounts_pass_with_the_client_secrets_and_lists_of_subjects(box: Secrets) -> None:
    _clients(box)
    _wal(box)
    box.settings.update(EARTHX_ACCESS="accounts", EARTHX_ACCOUNTS=f"{_uuid('a')},{_uuid('b')}",
                        EARTHX_OPERATORS=_uuid("a"), EARTHX_SIGNUP="open", EARTHX_TERMS_VERSION="2027-01")
    box.write_settings()
    result = box.run()
    assert result.returncode == 0, result.stdout
    lines = result.stdout.splitlines()
    for line in ("settings: EARTHX_ACCESS accounts", "settings: EARTHX_ACCOUNTS form", "settings: EARTHX_OPERATORS form",
                 "settings: EARTHX_SIGNUP open", "settings: EARTHX_TERMS_VERSION form"):
        assert f"ok    {line}" in lines


# --- the WAL archive (M6-23, S26-S28, W10 = 1) -------------------------------------------------------------------

WAL_FILES = ("wal/s3_access_key", "wal/s3_secret_key", "wal/cipher_pass")
WAL_PASS = string.ascii_letters + string.digits + "+/"


def _wal(box: Secrets) -> None:
    box.write("wal/s3_access_key", "SCW" + _value("wal/s3_access_key", HEX.upper(), 17))
    box.write("wal/s3_secret_key", _uuid("wal/s3_secret_key"))
    box.write("wal/cipher_pass", _value("wal/cipher_pass", WAL_PASS, 64))
    box.settings.update(EARTHX_WAL_ARCHIVE="on", EARTHX_WAL_BUCKET="wal-of-the-test")
    box.write_settings()


def test_the_wal_archive_is_off_with_empty_files_and_on_with_its_key_passphrase_and_bucket(box: Secrets) -> None:
    result = box.run()
    assert result.returncode == 0, result.stdout
    lines = result.stdout.splitlines()
    assert "ok    settings: EARTHX_WAL_ARCHIVE off" in lines
    for rel in (*WAL_FILES, "monitoring/wal_heartbeat_url"):
        assert f"ok    {rel}: empty, off" in lines
    _wal(box)
    host = _value("monitoring/wal/host", HEX, 8)
    box.write("monitoring/wal_heartbeat_url", f"https://hc{host}.invalid/p/{_uuid('monitoring/wal')}")
    result = box.run()
    assert result.returncode == 0, result.stdout
    lines = result.stdout.splitlines()
    for line in ("settings: EARTHX_WAL_ARCHIVE on", "wal/s3_access_key: form", "wal/s3_secret_key: form",
                 "wal/cipher_pass: form", "monitoring/wal_heartbeat_url: form"):
        assert f"ok    {line}" in lines


@pytest.mark.parametrize("change,message", [
    ({"wal/cipher_pass": ""}, "settings: EARTHX_WAL_ARCHIVE=on needs wal/cipher_pass"),
    ({"wal/s3_access_key": ""}, "settings: EARTHX_WAL_ARCHIVE=on needs wal/s3_access_key"),
    ({"wal/cipher_pass": "short+pass/" * 3}, "wal/cipher_pass: want at least 64 of A-Z a-z 0-9 + / = (openssl rand -base64 48)"),
    ({"wal/cipher_pass": _value("pass/space", WAL_PASS, 40) + " " + _value("pass/2", WAL_PASS, 40)},
     "wal/cipher_pass: want at least 64 of A-Z a-z 0-9 + / = (openssl rand -base64 48)"),
    ({"wal/s3_secret_key": "a;b" * 8}, "wal/s3_secret_key: want at least 16 characters of A-Z a-z 0-9 + / = . _ -"),
    ({"EARTHX_WAL_BUCKET": ""}, "settings: EARTHX_WAL_ARCHIVE=on needs EARTHX_WAL_BUCKET, a bucket name (3-63 of a-z 0-9 . -)"),
    ({"EARTHX_WAL_BUCKET": "Wal_Bucket"}, "settings: EARTHX_WAL_ARCHIVE=on needs EARTHX_WAL_BUCKET, a bucket name (3-63 of a-z 0-9 . -)"),
    ({"EARTHX_WAL_BUCKET": "backup-of-the-test"},
     "settings: EARTHX_WAL_BUCKET is the bucket of the dump or of the platform; the archive has its own (W3 = 1)"),
    ({"EARTHX_WAL_BUCKET": "bucket-of-the-test"},
     "settings: EARTHX_WAL_BUCKET is the bucket of the dump or of the platform; the archive has its own (W3 = 1)"),
    ({"EARTHX_WAL_ARCHIVE": "yes"}, "settings: EARTHX_WAL_ARCHIVE: want on or off"),
], ids=["no-passphrase", "no-key", "short-passphrase", "space", "bad-key", "no-bucket", "bad-bucket", "dump-bucket",
        "platform-bucket", "other-switch"])
def test_the_wal_archive_on_fails_without_a_valid_key_passphrase_or_bucket(
    box: Secrets, change: dict[str, str], message: str
) -> None:
    _wal(box)
    for name, value in change.items():
        if "/" in name:
            box.write(name, value)
        else:
            box.settings[name] = value
    box.write_settings()
    result = box.run()
    assert result.returncode == 1
    assert message in _fails(result), result.stdout


@pytest.mark.parametrize("other", ["backup/s3_access_key", "s3-api/access_key", "s3-jobs/access_key"])
def test_the_wal_archive_has_its_own_key(box: Secrets, other: str) -> None:
    _wal(box)
    box.write(other, box.values["wal/s3_access_key"])
    result = box.run()
    assert result.returncode == 1
    assert f"wal/s3_access_key equals {other}; the WAL archive has its own key (application earthx-wal)" in _fails(result)


def test_signup_opens_only_with_the_wal_archive(box: Secrets) -> None:
    box.settings["EARTHX_SIGNUP"] = "open"
    box.write_settings()
    result = box.run()
    assert result.returncode == 1
    assert _fails(result) == ["settings: EARTHX_SIGNUP=open needs EARTHX_WAL_ARCHIVE=on (adr/0043 §5.2, I11)"]
    box.settings["EARTHX_WAL_ARCHIVE"] = "off"
    box.write_settings()
    assert _fails(box.run()) == ["settings: EARTHX_SIGNUP=open needs EARTHX_WAL_ARCHIVE=on (adr/0043 §5.2, I11)"]
    _wal(box)
    result = box.run()
    assert result.returncode == 0, result.stdout
    assert "ok    settings: EARTHX_SIGNUP open" in result.stdout.splitlines()


def test_identity_mails_with_an_account_of_its_own_at_the_relay(box: Secrets) -> None:
    _relay(box)
    box.write(IDENTITY_SMTP_KEY, _value(IDENTITY_SMTP_KEY, URLSAFE, 40))
    box.settings["EARTHX_IDENTITY_SMTP_USER"] = _uuid("identity/smtp/user")
    box.write_settings()
    result = box.run()
    assert result.returncode == 0, result.stdout
    assert "ok    settings: identity's account at the relay" in result.stdout.splitlines()


@pytest.mark.parametrize(("change", "message"), [
    ({"EARTHX_ACCESS": "public"}, "settings: EARTHX_ACCESS: want locked or accounts"),
    ({"EARTHX_ACCESS": "Accounts"}, "settings: EARTHX_ACCESS: want locked or accounts"),
    ({"EARTHX_ACCESS": "accounts"}, "settings: EARTHX_ACCESS=accounts needs auth/client_secret"),
    ({"EARTHX_SIGNUP": "yes"}, "settings: EARTHX_SIGNUP: want open or empty"),
    ({"EARTHX_TERMS_VERSION": "2027 01"}, "settings: EARTHX_TERMS_VERSION: want 1 to 32"),
    ({"EARTHX_TERMS_VERSION": "v" * 33}, "settings: EARTHX_TERMS_VERSION: want 1 to 32"),
    ({"EARTHX_ACCOUNTS": "otto"}, "settings: EARTHX_ACCOUNTS: want sub values"),
    ({"EARTHX_ACCOUNTS": "someone@platform.invalid"}, "settings: EARTHX_ACCOUNTS: want sub values"),
    ({"EARTHX_OPERATORS": "00000000-0000-0000-0000-000000000000, 00000000-0000-0000-0000-000000000001"},
     "settings: EARTHX_OPERATORS: want sub values"),
    ({"EARTHX_OPERATORS": "00000000-0000-0000-0000-00000000000A"}, "settings: EARTHX_OPERATORS: want sub values"),
], ids=["public", "case", "no-clients", "signup", "terms-space", "terms-long", "name", "address", "space", "upper-case"])
def test_a_wrong_setting_of_the_accounts_is_refused(box: Secrets, change: dict[str, str], message: str) -> None:
    _settings(**change)(box)
    result = box.run()
    assert result.returncode == 1, result.stdout
    assert any(line.startswith(message) for line in _fails(result)), _fails(result)


@pytest.mark.parametrize(("rel", "value", "message"), [
    ("identity/db_password", "abc123", "identity/db_password: want at least 32 characters of 0-9a-f"),
    ("identity/db_password", "", "identity/db_password: empty"),
    ("identity/pgpass", "", "identity/pgpass: empty"),
    ("identity/pgpass", "postgres:5432:earthx:earthx_identity", "identity/pgpass: want postgres:5432"),
    ("identity/pgpass", "db:5432:earthx:earthx_identity:" + "0" * 64, "identity/pgpass: host and port"),
    ("identity/pgpass", "postgres:5432:other:earthx_identity:" + "0" * 64, "identity/pgpass: database differs"),
    ("identity/pgpass", "postgres:5432:earthx:earthx:" + "0" * 64, "identity/pgpass: user must be earthx_identity"),
    ("identity/pgpass", "postgres:5432:earthx:earthx_identity:" + "0" * 64, "identity/pgpass: password differs"),
])
def test_a_wrong_secret_of_identity_is_refused(box: Secrets, rel: str, value: str, message: str) -> None:
    box.write(rel, value)
    result = box.run()
    assert result.returncode == 1
    assert any(line.startswith(message) for line in _fails(result)), _fails(result)


@pytest.mark.parametrize("other", ["postgres/password", "auth/db_password"])
def test_the_role_earthx_identity_has_a_password_of_its_own(box: Secrets, other: str) -> None:
    box.write("identity/db_password", box.values[other])
    box.write("identity/pgpass", f"postgres:5432:earthx:earthx_identity:{box.values[other]}")
    result = box.run()
    assert result.returncode == 1
    assert f"identity/db_password equals {other}; the role earthx_identity has its own" in _fails(result)


@pytest.mark.parametrize(("change", "message"), [
    ({"user": None}, "settings: EARTHX_IDENTITY_SMTP_USER and identity/smtp_password come together"),
    ({"key": ""}, "settings: EARTHX_IDENTITY_SMTP_USER and identity/smtp_password come together"),
    ({"relay": None}, "settings: EARTHX_IDENTITY_SMTP_USER needs the relay of Keycloak"),
    ({"user": "two words"}, "settings: EARTHX_IDENTITY_SMTP_USER: want one word"),
    ({"user": "keycloak"}, "settings: EARTHX_IDENTITY_SMTP_USER equals EARTHX_SMTP_USER"),
    ({"key": "keycloak"}, f"{IDENTITY_SMTP_KEY} equals the key of Keycloak's account"),
], ids=["no-user", "no-key", "no-relay", "user-space", "same-user", "same-key"])
def test_a_half_or_shared_account_of_identity_at_the_relay_is_refused(
    box: Secrets, change: dict[str, str | None], message: str
) -> None:
    _relay(box)
    box.write(IDENTITY_SMTP_KEY, _value(IDENTITY_SMTP_KEY, URLSAFE, 40))
    box.settings["EARTHX_IDENTITY_SMTP_USER"] = _uuid("identity/smtp/user")
    if "relay" in change:
        for name in ("EARTHX_SMTP_HOST", "EARTHX_SMTP_USER", "EARTHX_MAIL_FROM"):
            box.settings.pop(name)
        box.write(SMTP_KEY, "", newline="")
    if "user" in change:
        user = change["user"]
        if user is None:
            box.settings.pop("EARTHX_IDENTITY_SMTP_USER")
        else:
            box.settings["EARTHX_IDENTITY_SMTP_USER"] = box.settings["EARTHX_SMTP_USER"] if user == "keycloak" else user
    if "key" in change:
        key = change["key"]
        box.write(IDENTITY_SMTP_KEY, box.values[SMTP_KEY] if key == "keycloak" else "")
    box.write_settings()
    result = box.run()
    assert result.returncode == 1, result.stdout
    assert any(line.startswith(message) for line in _fails(result)), _fails(result)


def test_the_display_name_may_hold_a_dot_and_a_hyphen_the_token_may_not(box: Secrets) -> None:
    """M6-11: the page shows the name; robots.txt groups are matched against the token, whose characters RFC 9309
    §2.2.1 limits to A-Z, a-z, `_` and `-`."""
    for token in ("Crawler", "a_b-C", "-", "x" * 32):
        box.settings["EARTHX_CRAWLER_AGENT"] = token
        box.write_settings()
        result = box.run()
        assert result.returncode == 0, (token, result.stdout)
        assert "ok    settings: EARTHX_CRAWLER_AGENT form" in result.stdout.splitlines()
    box.settings["EARTHX_PUBLIC_NAME"] = "Name.with-dot"
    box.settings["EARTHX_CRAWLER_AGENT"] = "Name.with-dot"
    box.write_settings()
    result = box.run()
    assert result.returncode == 1
    assert "ok    settings: EARTHX_PUBLIC_NAME form" in result.stdout.splitlines()
    assert [line for line in _fails(result) if "EARTHX_CRAWLER_AGENT" in line] == [
        "settings: EARTHX_CRAWLER_AGENT: a dot is not allowed in a robots.txt token "
        "(RFC 9309 §2.2.1: only A-Z a-z _ -); the display name is EARTHX_PUBLIC_NAME"
    ]


def test_the_former_tokens_are_optional_and_checked_like_the_token(box: Secrets) -> None:
    """M6-32: empty until the first switch on the server; then tokens like EARTHX_CRAWLER_AGENT, comma separated."""
    result = box.run()
    assert result.returncode == 0, result.stdout
    assert "ok    settings: EARTHX_CRAWLER_AGENT_FORMER empty, off" in result.stdout.splitlines()
    for former in ("Old", "Old_one,Older-one", " Old , Older ", ",".join("T" + "x" * i for i in range(8))):
        box.settings["EARTHX_CRAWLER_AGENT_FORMER"] = former
        box.write_settings()
        result = box.run()
        assert result.returncode == 0, (former, result.stdout)
        assert "ok    settings: EARTHX_CRAWLER_AGENT_FORMER form" in result.stdout.splitlines()


def test_the_token_of_the_local_runs_is_the_gateways() -> None:
    """check-secrets.sh names the token the gateway adds by itself (M6-32); a new default must change both."""
    from earthx.gateway.policy import DEFAULT_USER_AGENT, product_token

    token = product_token(DEFAULT_USER_AGENT).lower()
    script = SCRIPT.read_text(encoding="utf-8")
    assert f'seen=",${{crawler,,}},{token},"' in script and f"${{agent,,}} == {token} ]]" in script


def test_a_bad_former_token_is_never_repeated(box: Secrets) -> None:
    box.settings["EARTHX_CRAWLER_AGENT_FORMER"] = "Secretlike,Other.Value9"
    box.write_settings()
    result = box.run()
    assert result.returncode == 1
    assert "Secretlike" not in result.stdout + result.stderr and "Value9" not in result.stdout + result.stderr


def test_a_bad_form_names_the_setting_never_its_value(box: Secrets) -> None:
    box.settings["EARTHX_CRAWLER_AGENT"] = "Secretlike/Value.9"
    box.write_settings()
    result = box.run()
    assert "Secretlike" not in result.stdout + result.stderr


def test_the_settings_may_be_0600_too(box: Secrets) -> None:
    box.env_file.chmod(0o600)
    assert box.run().returncode == 0


def test_the_environment_wins_over_the_file_as_in_compose(box: Secrets) -> None:
    """deploy/release.sh (M6-07) may pass the images as variables."""
    image = box.settings.pop("EARTHX_IMAGE_APP")
    box.settings["S3_BUCKET"] = ""
    box.write_settings()
    assert box.run(env={"EARTHX_IMAGE_APP": image, "S3_BUCKET": "bucket"}).returncode == 0


def test_a_missing_directory_stops_at_once(tmp_path: Path) -> None:
    box = Secrets(tmp_path / "nowhere")
    result = box.run()
    assert result.returncode == 1
    assert _fails(result) == ["secrets dir: missing or not a directory"]


# --- one thing broken each --------------------------------------------------------------------------------------

def _rewrite(rel: str, value: str, mode: int = 0o600) -> Callable[[Secrets], None]:
    return lambda box: box.write(rel, value, mode)


def _chmod(rel: str, mode: int) -> Callable[[Secrets], None]:
    return lambda box: (box.root / rel).chmod(mode)


def _settings(**changes: str | None) -> Callable[[Secrets], None]:
    def apply(box: Secrets) -> None:
        for name, value in changes.items():
            if value is None:
                box.settings.pop(name, None)
            else:
                box.settings[name] = value
        box.write_settings()

    return apply


def _remove(rel: str) -> Callable[[Secrets], None]:
    return lambda box: (box.root / rel).unlink()


def _link(rel: str) -> Callable[[Secrets], None]:
    def apply(box: Secrets) -> None:
        path = box.root / rel
        target = box.root.parent / "elsewhere"
        target.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        target.chmod(0o600)
        path.unlink()
        path.symlink_to(target)

    return apply


def _value_of(rel: str, into: str) -> Callable[[Secrets], None]:
    """A harmless name in the settings, but the value of a secret."""
    return lambda box: box.write_settings(f"{into}={box.values[rel]}\n")


def _shared_key(box: Secrets) -> None:
    box.write("s3-tiler/access_key", box.values["s3-api/access_key"])


def _pgpass(**fields: str) -> Callable[[Secrets], None]:
    def apply(box: Secrets) -> None:
        parts = dict(zip(("host", "port", "db", "user", "password"), box.values["postgres/pgpass"].split(":"), strict=True))
        parts.update(fields)
        box.write("postgres/pgpass", ":".join(parts.values()))

    return apply


BROKEN: dict[str, tuple[Callable[[Secrets], None], str]] = {
    "file missing": (_remove("s3-tiler/secret_key"), "s3-tiler/secret_key: missing or not a regular file"),
    "file is a link": (_link("s3-jobs/access_key"), "s3-jobs/access_key: missing or not a regular file"),
    "file empty": (_rewrite("s3-api/secret_key", ""), "s3-api/secret_key: empty"),
    "only spaces": (_rewrite("s3-api/secret_key", "   \t "), "s3-api/secret_key: empty"),
    "two lines": (_rewrite("s3-jobs/secret_key", "a" * 20 + "\n" + "b" * 20), "s3-jobs/secret_key: more than one line"),
    "carriage return": (
        _rewrite("s3-jobs/secret_key", "c" * 20 + "\r"),
        "s3-jobs/secret_key: carriage return (written on Windows?)",
    ),
    "space at the end": (_rewrite("s3-api/access_key", "AKEY1234 "), "s3-api/access_key: space at the start or end"),
    "placeholder": (_rewrite("s3-api/secret_key", "changeme-changeme-12"), "s3-api/secret_key: looks like a placeholder"),
    "placeholder in brackets": (_rewrite("s3-jobs/access_key", "<tbd-zq9w7k>"), "s3-jobs/access_key: looks like a placeholder"),
    "pgpass 0644": (_chmod("postgres/pgpass", 0o644), "postgres/pgpass: mode 0644, want 0600"),
    "pgpass 0640, refused by libpq": (_chmod("postgres/pgpass", 0o640), "postgres/pgpass: mode 0640, want 0600"),
    "basic auth 0640": (_chmod("proxy/basic_auth", 0o640), "proxy/basic_auth: mode 0640, want 0600"),
    "directory 0755": (_chmod(".", 0o755), "secrets dir: mode 0755, want 0700"),
    "subdirectory 0750": (_chmod("postgres", 0o750), "postgres/: mode 0750, want 0700"),
    "settings 0644": (lambda box: box.env_file.chmod(0o644), "settings: mode 0644, want 0640 or 0600"),
    "password not hex": (
        lambda box: (_rewrite("postgres/password", "ABCDEF" + "g" * 40)(box), _pgpass(password="ABCDEF" + "g" * 40)(box)),
        "postgres/password: want at least 32 characters of 0-9a-f (openssl rand -hex 32)",
    ),
    "password short": (
        lambda box: (_rewrite("postgres/password", "abc123")(box), _pgpass(password="abc123")(box)),
        "postgres/password: want at least 32 characters of 0-9a-f (openssl rand -hex 32)",
    ),
    "pgpass with another password": (
        _pgpass(password=_value("other/password", HEX, 64)),
        "postgres/pgpass: password differs from postgres/password",
    ),
    "pgpass with another user": (_pgpass(user="someone"), "postgres/pgpass: user differs from POSTGRES_USER"),
    "pgpass with another database": (_pgpass(db="other"), "postgres/pgpass: database differs from POSTGRES_DB"),
    "pgpass with another host": (_pgpass(host="localhost"), "postgres/pgpass: host and port must be postgres:5432"),
    "pgpass is the bare password": (
        lambda box: box.write("postgres/pgpass", box.values["postgres/password"]),
        "postgres/pgpass: want postgres:5432:<db>:<user>:<password>",
    ),
    "geocode key short": (
        _rewrite("geocode/cache_key", _value("geocode/short", HEX, 62)),
        "geocode/cache_key: want 64 characters of 0-9a-f (openssl rand -hex 32)",
    ),
    "geocode key in upper case": (
        _rewrite("geocode/cache_key", _value("geocode/upper", HEX, 64).upper()),
        "geocode/cache_key: want 64 characters of 0-9a-f (openssl rand -hex 32)",
    ),
    "geocode key missing": (_remove("geocode/cache_key"), "geocode/cache_key: missing or not a regular file"),
    "short access key": (_rewrite("s3-tiler/access_key", "ab12"), "s3-tiler/access_key: want at least 8 characters"),
    "secret key with a space inside": (
        _rewrite("s3-tiler/secret_key", "abcdefgh ijklmnopqr"),
        "s3-tiler/secret_key: want at least 16 characters",
    ),
    "two processes, one key": (_shared_key, "s3-api and s3-tiler share the same access_key; each process has its own key"),
    "basic auth in clear text": (
        _rewrite("proxy/basic_auth", "otto hunter2hunter2"),
        "proxy/basic_auth: want '<user> <bcrypt hash>' from caddy hash-password",
    ),
    "setting empty": (_settings(S3_BUCKET=""), "settings: S3_BUCKET is missing or empty"),
    "setting missing": (_settings(EARTHX_DOMAIN=None), "settings: EARTHX_DOMAIN is missing or empty"),
    "secret key in the settings": (
        _settings(S3_SECRET_KEY="abcdefghijklmnopqrstuv"),
        "settings: S3_SECRET_KEY has a value; secrets belong in files under the secrets dir",
    ),
    "token in the settings": (
        _settings(GITHUB_TOKEN="ghtokenvalue123"),
        "settings: GITHUB_TOKEN has a value; secrets belong in files under the secrets dir",
    ),
    "PGPASSWORD in the settings": (
        _settings(PGPASSWORD="abcdefabcdef"),
        "settings: PGPASSWORD has a value; secrets belong in files under the secrets dir",
    ),
    "access key id in the settings": (
        _settings(AWS_ACCESS_KEY_ID="AKIDVALUE12"),
        "settings: AWS_ACCESS_KEY_ID has a value; secrets belong in files under the secrets dir",
    ),
    "value of a secret under another name": (
        _value_of("s3-jobs/secret_key", "NOTE"),
        "settings: contain the value of s3-jobs/secret_key",
    ),
    "hash in the settings": (_settings(LOCK=_bcrypt("settings")), "settings: LOCK holds a key or a hash"),
    "private key in the settings": (
        _settings(APP="-----BEGIN PRIVATE KEY-----abc"),
        "settings: APP holds a key or a hash",
    ),
    "postgres password with a value": (
        _settings(POSTGRES_PASSWORD="abcdef"),
        "settings: POSTGRES_PASSWORD must be there and empty (the password lies in postgres/password)",
    ),
    "postgres password not listed": (
        _settings(POSTGRES_PASSWORD=None),
        "settings: POSTGRES_PASSWORD must be there and empty (the password lies in postgres/password)",
    ),
    "another secrets dir": (
        _settings(EARTHX_SECRETS_DIR="/etc/earthx/other"),
        "settings: EARTHX_SECRETS_DIR is not the checked directory",
    ),
    "line without a name": (lambda box: box.write_settings("just text\n"), "settings: line 20 is not NAME=value"),
    "display name with a slash": (_settings(EARTHX_PUBLIC_NAME="Plat/form"), "settings: EARTHX_PUBLIC_NAME: want a letter"),
    "name with a space": (_settings(EARTHX_PUBLIC_NAME="Plat form"), "settings: EARTHX_PUBLIC_NAME: want a letter"),
    "name with an at sign": (_settings(EARTHX_PUBLIC_NAME="Plat@form"), "settings: EARTHX_PUBLIC_NAME: want a letter"),
    "token with a dot, as a display name would have": (
        _settings(EARTHX_CRAWLER_AGENT="Plat.form"),
        "settings: EARTHX_CRAWLER_AGENT: a dot is not allowed",
    ),
    "token that is the display name": (
        _settings(EARTHX_CRAWLER_AGENT="Plat.form-Name"),
        "settings: EARTHX_CRAWLER_AGENT: a dot is not allowed",
    ),
    "token with a digit": (_settings(EARTHX_CRAWLER_AGENT="Plat2form"), "settings: EARTHX_CRAWLER_AGENT: want 1 to 32"),
    "token with a slash": (_settings(EARTHX_CRAWLER_AGENT="Plat/form"), "settings: EARTHX_CRAWLER_AGENT: want 1 to 32"),
    "token with a space": (_settings(EARTHX_CRAWLER_AGENT="Plat form"), "settings: EARTHX_CRAWLER_AGENT: want 1 to 32"),
    "token with an at sign": (_settings(EARTHX_CRAWLER_AGENT="Plat@form"), "settings: EARTHX_CRAWLER_AGENT: want 1 to 32"),
    "token with a colon": (_settings(EARTHX_CRAWLER_AGENT="Plat:form"), "settings: EARTHX_CRAWLER_AGENT: want 1 to 32"),
    "token too long for the User-Agent": (
        _settings(EARTHX_CRAWLER_AGENT="a" * 33),
        "settings: EARTHX_CRAWLER_AGENT: want 1 to 32",
    ),
    "token missing": (_settings(EARTHX_CRAWLER_AGENT=None), "settings: EARTHX_CRAWLER_AGENT is missing or empty"),
    "token empty": (_settings(EARTHX_CRAWLER_AGENT=""), "settings: EARTHX_CRAWLER_AGENT is missing or empty"),
    "former token with a dot": (
        _settings(EARTHX_CRAWLER_AGENT_FORMER="Old.one"),
        "settings: EARTHX_CRAWLER_AGENT_FORMER: want tokens of 1 to 32",
    ),
    "former token with a digit": (_settings(EARTHX_CRAWLER_AGENT_FORMER="Old2"), "settings: EARTHX_CRAWLER_AGENT_FORMER: want tokens"),
    "former token with a slash": (_settings(EARTHX_CRAWLER_AGENT_FORMER="Old/1"), "settings: EARTHX_CRAWLER_AGENT_FORMER: want tokens"),
    "former token with a space inside": (
        _settings(EARTHX_CRAWLER_AGENT_FORMER="Old one"),
        "settings: EARTHX_CRAWLER_AGENT_FORMER: want tokens",
    ),
    "former token star": (_settings(EARTHX_CRAWLER_AGENT_FORMER="*"), "settings: EARTHX_CRAWLER_AGENT_FORMER: want tokens"),
    "former tokens with an empty element": (
        _settings(EARTHX_CRAWLER_AGENT_FORMER="Old,,Older"),
        "settings: EARTHX_CRAWLER_AGENT_FORMER: want tokens",
    ),
    "former tokens with a trailing comma": (
        _settings(EARTHX_CRAWLER_AGENT_FORMER="Old,"),
        "settings: EARTHX_CRAWLER_AGENT_FORMER: want tokens",
    ),
    "former token too long": (
        _settings(EARTHX_CRAWLER_AGENT_FORMER="a" * 33),
        "settings: EARTHX_CRAWLER_AGENT_FORMER: want tokens",
    ),
    "nine former tokens": (
        _settings(EARTHX_CRAWLER_AGENT_FORMER=",".join("T" + "x" * i for i in range(9))),
        "settings: EARTHX_CRAWLER_AGENT_FORMER: want at most 8 tokens",
    ),
    "a former token twice": (
        _settings(EARTHX_CRAWLER_AGENT_FORMER="Old, OLD"),
        "settings: EARTHX_CRAWLER_AGENT_FORMER: names a token twice",
    ),
    "the token of the local runs as a former one": (
        _settings(EARTHX_CRAWLER_AGENT_FORMER="Old,EARTHX"),
        "settings: EARTHX_CRAWLER_AGENT_FORMER: names the token of the local runs",
    ),
    "the current token as a former one": (
        _settings(EARTHX_CRAWLER_AGENT_FORMER="Old,platform_crawler"),
        "settings: EARTHX_CRAWLER_AGENT_FORMER: names the current EARTHX_CRAWLER_AGENT",
    ),
    "the crawler's agent is no secret, but a name with TOKEN still is one": (
        _settings(EARTHX_CRAWLER_TOKEN="Platform_Crawler"),
        "settings: EARTHX_CRAWLER_TOKEN has a value; secrets belong in files under the secrets dir",
    ),
    "contact without an at sign": (_settings(EARTHX_CONTACT="crawler"), "settings: EARTHX_CONTACT: want one mail address"),
    "contact with two addresses": (
        _settings(EARTHX_CONTACT="a@platform.invalid,b@platform.invalid"),
        "settings: EARTHX_CONTACT: want one mail address",
    ),
    "server name is the domain, a CDN would split reverse and forward DNS": (
        _settings(EARTHX_SERVER_NAME="platform.invalid"),
        "settings: EARTHX_SERVER_NAME: want a lower-case name under EARTHX_DOMAIN",
    ),
    "server name under another domain": (
        _settings(EARTHX_SERVER_NAME="srv1.other.invalid"),
        "settings: EARTHX_SERVER_NAME: want a lower-case name under EARTHX_DOMAIN",
    ),
    "server name that only ends like the domain": (
        _settings(EARTHX_SERVER_NAME="myplatform.invalid"),
        "settings: EARTHX_SERVER_NAME: want a lower-case name under EARTHX_DOMAIN",
    ),
    "public name missing": (_settings(EARTHX_PUBLIC_NAME=None), "settings: EARTHX_PUBLIC_NAME is missing or empty"),
    "settings missing": (lambda box: box.env_file.unlink(), "settings: "),
    # M6-08: the backup.
    "backup key missing": (_remove("backup/s3_secret_key"), "backup/s3_secret_key: missing or not a regular file"),
    "backup key empty": (_rewrite("backup/s3_access_key", ""), "backup/s3_access_key: empty"),
    "backup key 0644": (_chmod("backup/s3_secret_key", 0o644), "backup/s3_secret_key: mode 0644, want 0600"),
    "backup dir 0755": (_chmod("backup", 0o755), "backup/: mode 0755, want 0700"),
    "backup key short": (_rewrite("backup/s3_access_key", "SCW1234"), "backup/s3_access_key: want at least 16 characters"),
    "backup key is a key of hetzner": (
        lambda box: box.write("backup/s3_secret_key", box.values["s3-jobs/secret_key"]),
        "backup/s3_secret_key equals s3-jobs/secret_key; the backup has its own key at another provider",
    ),
    "identity missing": (_remove("backup/age_identity"), "backup/age_identity: missing or not a regular file"),
    "identity empty": (_rewrite("backup/age_identity", ""), "backup/age_identity: empty"),
    "identity is the recipient": (
        lambda box: box.write("backup/age_identity", box.values["backup/age_recipient"]),
        "backup/age_identity: want lines AGE-SECRET-KEY-1",
    ),
    "identity with a stray line": (
        lambda box: box.write("backup/age_identity", box.values["backup/age_identity"] + "\nsomething else"),
        "backup/age_identity: want lines AGE-SECRET-KEY-1",
    ),
    "recipient is the identity": (
        lambda box: box.write("backup/age_recipient", box.values["backup/age_identity"].splitlines()[-1]),
        "backup/age_recipient: want one line age1",
    ),
    "recipient on two lines": (
        lambda box: box.write("backup/age_recipient", box.values["backup/age_recipient"] + "\n" + _age_pair("second")[0]),
        "backup/age_recipient: more than one line",
    ),
    "recipient 0640": (_chmod("backup/age_recipient", 0o640), "backup/age_recipient: mode 0640, want 0600"),
    "heartbeat file missing": (
        _remove("monitoring/restore_test_heartbeat_url"),
        "monitoring/restore_test_heartbeat_url: missing or not a regular file",
    ),
    "heartbeat over http": (
        _rewrite("monitoring/backup_heartbeat_url", "http://hc.invalid/p/abcdefgh"),
        "monitoring/backup_heartbeat_url: want one https:// URL or an empty file (off)",
    ),
    "heartbeat 0644": (_chmod("monitoring/backup_heartbeat_url", 0o644), "monitoring/backup_heartbeat_url: mode 0644"),
    "watch heartbeat missing": (
        _remove("monitoring/watch_warning_heartbeat_url"),
        "monitoring/watch_warning_heartbeat_url: missing or not a regular file",
    ),
    "watch heartbeat over http": (
        _rewrite("monitoring/watch_critical_heartbeat_url", "http://hc.invalid/p/abcdefgh"),
        "monitoring/watch_critical_heartbeat_url: want one https:// URL or an empty file (off)",
    ),
    "harvest heartbeat with a space": (
        _rewrite("monitoring/harvest_heartbeat_url", "https://hc.invalid/p/ab cd"),
        "monitoring/harvest_heartbeat_url: want one https:// URL",
    ),
    "two heartbeats on one check": (
        lambda box: box.write("monitoring/watch_warning_heartbeat_url", box.values["monitoring/watch_critical_heartbeat_url"]),
        "monitoring/watch_warning_heartbeat_url: the same URL as monitoring/watch_critical_heartbeat_url",
    ),
    "ntfy topic too short": (_rewrite("monitoring/ntfy_topic", "platform-alarms"), "monitoring/ntfy_topic: want 32 to 64"),
    "ntfy topic with a slash": (
        _rewrite("monitoring/ntfy_topic", "a" * 31 + "/b"),
        "monitoring/ntfy_topic: want 32 to 64",
    ),
    "ntfy topic too long": (_rewrite("monitoring/ntfy_topic", "a" * 65), "monitoring/ntfy_topic: want 32 to 64"),
    "ntfy topic 0644": (_chmod("monitoring/ntfy_topic", 0o644), "monitoring/ntfy_topic: mode 0644"),
    "ntfy topic missing": (_remove("monitoring/ntfy_topic"), "monitoring/ntfy_topic: missing or not a regular file"),
    "hub key missing": (_remove("monitoring/beszel_hub_key"), "monitoring/beszel_hub_key: missing or not a regular file"),
    "hub key of another type": (
        _rewrite("monitoring/beszel_hub_key", "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQ hub"),
        "monitoring/beszel_hub_key: want the one line of the hub's public key",
    ),
    "hub key cut short": (
        _rewrite("monitoring/beszel_hub_key", "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI"),
        "monitoring/beszel_hub_key: want the one line of the hub's public key",
    ),
    "backup bucket missing": (_settings(EARTHX_BACKUP_BUCKET=None), "settings: EARTHX_BACKUP_BUCKET is missing or empty"),
    "backup bucket not a name": (
        _settings(EARTHX_BACKUP_BUCKET="Backup_Of_Otto"),
        "settings: EARTHX_BACKUP_BUCKET is not a bucket name",
    ),
    "backup bucket is the platform's": (
        _settings(EARTHX_BACKUP_BUCKET="bucket-of-the-test"),
        "settings: the backup bucket is the bucket of the platform",
    ),
    "backup region unknown": (
        _settings(EARTHX_BACKUP_REGION="eu-central-1"),
        "settings: EARTHX_BACKUP_REGION is not fr-par, nl-ams or pl-waw",
    ),
}


@pytest.mark.parametrize("name", sorted(BROKEN))
def test_each_broken_thing_is_reported_and_fails(box: Secrets, name: str) -> None:
    breaking, message = BROKEN[name]
    breaking(box)
    result = box.run()
    assert result.returncode == 1, result.stdout
    assert any(line.startswith(message) for line in _fails(result)), _fails(result)
    assert re.search(r"^check-secrets: \d+ problem\(s\) in \d+ checks$", result.stdout, re.M)


def test_another_owner_is_reported(box: Secrets) -> None:
    result = subprocess.run(
        ["bash", str(SCRIPT), "--dir", str(box.root), "--owner", "someone-else"],
        capture_output=True,
        text=True,
        env=CLEAN_ENV,
        check=False,
    )
    _assert_no_value_in(result.stdout + result.stderr, box.values.values())
    assert result.returncode == 1
    assert f"secrets dir: owner {ME}, want someone-else" in _fails(result)
    assert f"postgres/pgpass: owner {ME}, want someone-else" in _fails(result)


def test_postgres_password_in_the_environment_fails(box: Secrets) -> None:
    result = box.run(env={"POSTGRES_PASSWORD": "abcdef"})
    assert result.returncode == 1
    assert _fails(result) == ["settings: POSTGRES_PASSWORD must be there and empty (the password lies in postgres/password)"]


@pytest.mark.parametrize("args", [["--nonsense"], ["--dir"], ["--owner"], ["--env-file"], ["--dir", ""]])
def test_wrong_arguments_check_nothing(box: Secrets, args: list[str]) -> None:
    result = subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=CLEAN_ENV, check=False)
    assert result.returncode == 2
    assert "ok " not in result.stdout and "FAIL" not in result.stdout


# --- the script beside compose.prod.yaml, .env.prod.example and setup.sh ----------------------------------------

def test_it_checks_every_file_compose_mounts() -> None:
    mounted = sorted(re.findall(r"^    file: \$\{EARTHX_SECRETS_DIR:\?[^}]+\}/(\S+)$", PROD.read_text(encoding="utf-8"), re.M))
    assert len(mounted) == len(re.findall(r"^  [a-z0-9-]+:\n    file: ", PROD.read_text(encoding="utf-8"), re.M))
    assert sorted(_script_array("SECRET_FILES")) == mounted


MONITORING_FILES = {
    "monitoring/watch_critical_heartbeat_url",
    "monitoring/watch_warning_heartbeat_url",
    "monitoring/harvest_heartbeat_url",
    "monitoring/ntfy_topic",
    "monitoring/beszel_hub_key",
}


def test_the_files_of_the_host_are_the_ones_the_backup_reads_and_none_compose_mounts() -> None:
    host = _script_array("HOST_FILES")
    assert not set(host) & set(_script_array("SECRET_FILES"))
    backup = (REPO / "deploy" / "backup" / "earthx-backup.sh").read_text(encoding="utf-8")
    wal = (REPO / "deploy" / "backup" / "earthx-wal.sh").read_text(encoding="utf-8")
    read = set(re.findall(r"\b((?:backup|monitoring)/[a-z0-9_]+)\b", backup + wal))
    # The rest are the files of the watcher, the harvest heartbeat and Beszel (M6-09), checked against them below,
    # and the key of the harvest run's App (M6-10).
    assert read == set(host) - MONITORING_FILES - {"github-app/private_key.pem"}
    harvest = (REPO / "deploy" / "harvest-cycle.sh").read_text(encoding="utf-8")
    assert "github-app/private_key.pem" in harvest and "EARTHX_HARVEST_APP_CLIENT_ID" in harvest
    settings = set(re.findall(r"setting (EARTHX_[A-Z_]+)", backup))
    assert settings == set(_script_array("HOST_SETTINGS"))


def test_the_files_of_the_host_include_every_one_the_watcher_reads() -> None:
    host = set(_script_array("HOST_FILES"))
    monitoring = REPO / "deploy" / "monitoring"
    watch = (monitoring / "watch.sh").read_text(encoding="utf-8")
    names = set(re.findall(r"^signal (watch_[a-z]+) ", watch, re.M)) | {"harvest"}
    assert names == {"watch_critical", "watch_warning", "harvest"}
    assert {f"monitoring/{name}_heartbeat_url" for name in names} <= host
    assert {f"monitoring/{name}_heartbeat_url" for name in names} | {"monitoring/ntfy_topic", "monitoring/beszel_hub_key"} == MONITORING_FILES
    assert "monitoring/ntfy_topic" in host and "$SECRETS/monitoring/ntfy_topic" in watch
    assert "monitoring/beszel_hub_key" in host and "$SECRETS/monitoring/beszel_hub_key" in watch
    assert "/monitoring/beszel_hub_key" in (monitoring / "compose.yaml").read_text(encoding="utf-8")
    assert "monitoring/${name}_heartbeat_url" in (monitoring / "heartbeat.sh").read_text(encoding="utf-8")
    heartbeats = re.search(r"^HEARTBEATS=\((.*)\)$", SCRIPT.read_text(encoding="utf-8"), re.M)
    assert heartbeats and {f"monitoring/{name}_heartbeat_url" for name in heartbeats.group(1).split()} == {
        rel for rel in host if rel.endswith("_heartbeat_url")
    }


def test_it_checks_every_setting_compose_requires() -> None:
    required = set(re.findall(r"\$\{([A-Z][A-Z0-9_]*):\?", PROD.read_text(encoding="utf-8")))
    assert set(_script_array("SETTINGS")) == required | {"POSTGRES_USER", "POSTGRES_DB"}


def test_the_example_names_every_setting_and_holds_no_value() -> None:
    lines = [line for line in EXAMPLE.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    pairs = [line.split("=", 1) for line in lines]
    assert all(len(pair) == 2 for pair in pairs), "only NAME= lines and comments"
    assert [value for _, value in pairs if value] == [], "no example values in the repo"
    assert {name for name, _ in pairs} == (
        set(_script_array("SETTINGS")) | set(_script_array("HOST_SETTINGS")) | set(_script_array("OPTIONAL_SETTINGS"))
        | {"POSTGRES_PASSWORD"}
    )


def test_git_ignores_the_link_and_keeps_the_example() -> None:
    if shutil.which("git") is None or not (REPO / ".git").exists():
        pytest.skip("no git checkout")
    assert subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=REPO, check=False).returncode == 0
    assert subprocess.run(["git", "check-ignore", "-q", ".env.prod.example"], cwd=REPO, check=False).returncode == 1


def test_setup_links_each_checkout_to_the_settings_and_the_defaults_agree() -> None:
    setup = SETUP.read_text(encoding="utf-8")
    script = SCRIPT.read_text(encoding="utf-8")
    assert "SECRETS_DIR=/etc/earthx/secrets" in setup and "DIR=/etc/earthx/secrets" in script
    assert "SETTINGS=$SECRETS_DIR/compose.env" in setup and "ENV_FILE=${ENV_FILE:-$DIR/compose.env}" in script
    assert 'as_service git -C "$dir" check-ignore -q .env || die' in setup
    assert 'as_service ln -s "$SETTINGS" "$dir/.env"' in setup
    assert "SERVICE_USER=earthx" in setup and "OWNER=earthx" in script


@pytest.mark.parametrize("name", ["EARTHX_GATEWAY_PROBE_HOSTS", "EARTHX_GATEWAY_PROBE_CA_FILE", "EARTHX_GATEWAY_PROBE_DELAY_MS"])
@pytest.mark.parametrize("value", ["data.probe.invalid", "/run/probe/ca.crt", ""])
def test_a_switch_of_the_stack_probe_fails_in_the_settings_and_in_the_environment(box: Secrets, name: str,
                                                                                  value: str) -> None:
    """M5-46 G8 (Otto 19.12.2026): the switches of the stack probe are never set on the server, not even empty."""
    result = box.run()
    assert f"ok    settings: {name} not set" in result.stdout.splitlines()
    wanted = f"settings: {name} is a switch of the stack probe and must not be set on the server"
    result = box.run(env={name: value})
    assert result.returncode == 1 and wanted in _fails(result)
    box.settings[name] = value
    box.write_settings()
    result = box.run()
    assert result.returncode == 1 and wanted in _fails(result)
    assert value == "" or value not in result.stdout + result.stderr
