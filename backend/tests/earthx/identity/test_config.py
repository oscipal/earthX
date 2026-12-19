"""The settings of `identity` (M6-17b plan §3.5): off by default, complete or no start, no value in an error."""

from __future__ import annotations

from pathlib import Path

import pytest

from earthx.identity.config import ConfigError, from_environ

SUB = "0b5e8a52-3f0c-4d2e-9b7a-6c1d2e3f4a5b"


@pytest.fixture
def environ(tmp_path: Path) -> dict[str, str]:
    for name in ("client", "service", "smtp"):
        (tmp_path / name).write_text(f"{name}-secret-value-fangwert\n", encoding="utf-8")
    return {
        "EARTHX_ACCESS": "accounts",
        "EARTHX_ACCOUNTS": f"{SUB}, ",
        "EARTHX_OPERATORS": SUB,
        "EARTHX_PUBLIC_URL": "https://platform.example.invalid/",
        "EARTHX_IDP_INTERNAL_URL": "http://auth:8080/auth",
        "EARTHX_IDP_CLIENT_SECRET_FILE": str(tmp_path / "client"),
        "EARTHX_IDP_SERVICE_SECRET_FILE": str(tmp_path / "service"),
        "EARTHX_IDENTITY_PGPASSFILE": "/run/secrets/identity-pgpass",
        "EARTHX_SMTP_HOST": "relay.example.invalid",
        "EARTHX_MAIL_FROM": "noreply@example.invalid",
        "EARTHX_CONTACT": "contact@example.invalid",
        "EARTHX_IDENTITY_SMTP_USER": "identity-user",
        "EARTHX_IDENTITY_SMTP_PASSWORD_FILE": str(tmp_path / "smtp"),
    }


@pytest.mark.parametrize("environ", [{}, {"EARTHX_ACCESS": ""}, {"EARTHX_ACCESS": "locked"}])
def test_accounts_are_off_unless_switched_on_and_nothing_else_is_read(environ) -> None:
    config = from_environ(environ)
    assert config.access == "locked" and not config.enabled and config.smtp is None


@pytest.mark.parametrize("value", ["public", "open", "Accounts", "accounts,locked"])
def test_any_other_access_level_stops_the_start(value: str) -> None:
    """A3 = 1: the switch knows `locked` and `accounts`; `public` comes with M6-12 part B."""
    with pytest.raises(ConfigError, match="EARTHX_ACCESS"):
        from_environ({"EARTHX_ACCESS": value})


def test_a_complete_environment_switches_accounts_on(environ) -> None:
    config = from_environ(environ)
    assert config.enabled and not config.signup_open
    assert config.accounts == config.operators == {SUB}
    assert config.issuer == "https://platform.example.invalid/auth/realms/earthx"
    assert config.redirect_uri == "https://platform.example.invalid/account/callback"
    assert config.client_secret == "client-secret-value-fangwert" and config.smtp is not None
    assert config.smtp.port == 587 and config.smtp.reply_to == "contact@example.invalid"
    assert "fangwert" not in repr(config)


def test_only_the_list_may_sign_in_unless_sign_up_is_open(environ) -> None:
    assert not from_environ(environ).may_log_in("7c9d0e1f-2a3b-4c5d-8e6f-7a8b9c0d1e2f")
    assert from_environ(environ | {"EARTHX_SIGNUP": "open"}).may_log_in("7c9d0e1f-2a3b-4c5d-8e6f-7a8b9c0d1e2f")


def test_the_terms_of_use_are_asked_for_only_with_a_version(environ) -> None:
    assert from_environ(environ).terms_version == ""
    assert from_environ(environ | {"EARTHX_TERMS_VERSION": " 2027-01 "}).terms_version == "2027-01"
    assert from_environ({"EARTHX_TERMS_VERSION": "2027-01"}).terms_version == ""


def test_without_an_account_at_the_relay_no_mail_goes_out(environ) -> None:
    assert from_environ(environ | {"EARTHX_IDENTITY_SMTP_USER": ""}).smtp is None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("EARTHX_PUBLIC_URL", "http://platform.example.invalid"),
        ("EARTHX_PUBLIC_URL", "https://platform.example.invalid/path"),
        ("EARTHX_PUBLIC_URL", "https://user@platform.example.invalid"),
        ("EARTHX_PUBLIC_URL", ""),
        ("EARTHX_ACCOUNTS", "fangwert@example.invalid"),
        ("EARTHX_OPERATORS", "not-a-uuid"),
        ("EARTHX_SIGNUP", "yes"),
        ("EARTHX_TERMS_VERSION", "2027 01"),
        ("EARTHX_TERMS_VERSION", "v" * 33),
        ("EARTHX_TERMS_VERSION", "<b>"),
        ("EARTHX_IDP_INTERNAL_URL", ""),
        ("EARTHX_IDP_CLIENT_SECRET_FILE", "/nonexistent/fangwert"),
        ("EARTHX_IDENTITY_PGPASSFILE", ""),
        ("EARTHX_SMTP_HOST", "relay.example.invalid:25"),
        ("EARTHX_SMTP_HOST", ""),
        ("EARTHX_MAIL_FROM", "fangwert"),
        ("EARTHX_CONTACT", ""),
        ("EARTHX_IDENTITY_SMTP_PASSWORD_FILE", ""),
    ],
)
def test_a_missing_or_unusable_setting_stops_the_start_naming_itself(environ, name: str, value: str) -> None:
    with pytest.raises(ConfigError, match=name) as raised:
        from_environ(environ | {name: value})
    assert "fangwert" not in str(raised.value)


def test_a_secret_file_without_a_usable_secret_stops_the_start(environ, tmp_path: Path) -> None:
    (tmp_path / "client").write_text("short\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="EARTHX_IDP_CLIENT_SECRET_FILE"):
        from_environ(environ)


# --- The instance key of the users' keys (S29, M5-45 plan §3.3) -------------------------------------------------------

USER_KEYS = "1 " + "a1" * 32


def test_without_the_instance_key_the_users_keys_are_off(environ) -> None:
    assert from_environ(environ).user_keys is None


def test_an_empty_instance_key_file_is_off(environ, tmp_path: Path) -> None:
    (tmp_path / "user_keys").write_text("\n", encoding="utf-8")
    assert from_environ(environ | {"EARTHX_USER_KEYS_FILE": str(tmp_path / "user_keys")}).user_keys is None


def test_the_instance_key_switches_keys_on_and_hides_in_the_repr(environ, tmp_path: Path) -> None:
    (tmp_path / "user_keys").write_text(f"{USER_KEYS}\n", encoding="utf-8")
    config = from_environ(environ | {"EARTHX_USER_KEYS_FILE": str(tmp_path / "user_keys")})
    assert config.user_keys is not None and config.user_keys.current == 1
    assert "a1a1" not in repr(config)


@pytest.mark.parametrize("content", [None, "1 not-hex\n", b"\xff\xfe"])
def test_an_instance_key_file_that_cannot_be_used_stops_the_start(environ, tmp_path: Path, content) -> None:
    path = tmp_path / "fangwert-path"
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    elif isinstance(content, bytes):
        path.write_bytes(content)
    with pytest.raises(ConfigError) as refused:
        from_environ(environ | {"EARTHX_USER_KEYS_FILE": str(path)})
    assert str(refused.value).startswith("EARTHX_USER_KEYS_FILE: ")
    assert "fangwert" not in str(refused.value) and "not-hex" not in str(refused.value)


def test_while_accounts_are_locked_the_instance_key_is_not_read(tmp_path: Path) -> None:
    config = from_environ({"EARTHX_ACCESS": "locked", "EARTHX_USER_KEYS_FILE": str(tmp_path / "missing")})
    assert config.user_keys is None
