"""The settings of `identity`, read once at the start of `api` (docs/plans/m6/m6-17b-konten-backend.md §3.5).

Only ``EARTHX_ACCESS=accounts`` switches accounts on; with ``locked`` (the default) nothing else is read and `/account`
answers ``404`` (adr/0043 §5.2). ``public`` comes with M6-12 part B (A3), so it is refused here like any other value.
An error names the variable, never its value; secrets come from files (adr/0042 §6.3) and are never in the environment.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from earthx.identity.user_keys import InstanceKeys, parse_instance_keys

ACCESS_ENV = "EARTHX_ACCESS"
LOCKED = "locked"
ACCOUNTS = "accounts"
ACCESS_LEVELS = (LOCKED, ACCOUNTS)

REALM = "earthx"
CLIENT_ID = "earthx-api"
SERVICE_CLIENT_ID = "earthx-admin-api"
IDENTITY_DB_USER = "earthx_identity"
SMTP_PORT = 587

# A `sub` of Keycloak is a UUID; the lists name nothing else (A14 = 1).
_SUBJECT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# https and a host name, nothing else: no port, path, query, fragment or credentials.
_PUBLIC_URL = re.compile(r"https://[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+")
_HOST = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+")
_ADDRESS = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[a-z0-9.-]{1,253}")
# A version of the terms of use, such as 2027-01 (migration 055 holds the same form).
_TERMS_VERSION = re.compile(r"[A-Za-z0-9._-]{1,32}")


class ConfigError(ValueError):
    """A setting of `identity` is missing or unusable; the message names the variable alone."""


@dataclass(frozen=True)
class SmtpConfig:
    """The mail of I15: one relay, port 587, STARTTLS, an account of its own (A8 = 1)."""

    host: str
    user: str
    password: str = field(repr=False)
    sender: str
    reply_to: str
    platform_url: str
    port: int = SMTP_PORT


@dataclass(frozen=True)
class IdentityConfig:
    access: str
    signup_open: bool = False
    accounts: frozenset[str] = frozenset()
    operators: frozenset[str] = frozenset()
    public_url: str = ""
    idp_internal_url: str = ""
    client_secret: str = field(default="", repr=False)
    service_secret: str = field(default="", repr=False)
    db_passfile: str = ""
    smtp: SmtpConfig | None = None
    #: The version of the terms of use every account must accept before it runs jobs; empty: nobody is asked (T4).
    terms_version: str = ""
    #: The instance key of the users' keys (S29, M5-45); ``None``: keys are off and `/keys` answers ``404``.
    user_keys: InstanceKeys | None = field(default=None, repr=False)

    @property
    def enabled(self) -> bool:
        return self.access == ACCOUNTS

    @property
    def issuer(self) -> str:
        """``iss`` of the realm: the public address, as Keycloak names it outward (adr/0043 §7.1)."""
        return f"{self.public_url}/auth/realms/{REALM}"

    @property
    def redirect_uri(self) -> str:
        return f"{self.public_url}/account/callback"

    def may_log_in(self, subject: str) -> bool:
        """Stage 2: only the accounts of the list, unless sign-up is open (adr/0043 §5.2, the double lock)."""
        return self.signup_open or subject in self.accounts


def from_environ(environ: Mapping[str, str] | None = None) -> IdentityConfig:
    values = os.environ if environ is None else environ
    access = values.get(ACCESS_ENV, LOCKED).strip() or LOCKED
    if access not in ACCESS_LEVELS:
        raise ConfigError(f"{ACCESS_ENV} must be one of {', '.join(ACCESS_LEVELS)}")
    if access == LOCKED:
        return IdentityConfig(access=LOCKED)
    signup = values.get("EARTHX_SIGNUP", "").strip()
    if signup not in ("", "open"):
        raise ConfigError("EARTHX_SIGNUP must be empty or open")
    return IdentityConfig(
        access=access,
        signup_open=signup == "open",
        accounts=_subjects(values, "EARTHX_ACCOUNTS"),
        operators=_subjects(values, "EARTHX_OPERATORS"),
        public_url=_public_url(values),
        idp_internal_url=_required(values, "EARTHX_IDP_INTERNAL_URL"),
        client_secret=_secret(values, "EARTHX_IDP_CLIENT_SECRET_FILE"),
        service_secret=_secret(values, "EARTHX_IDP_SERVICE_SECRET_FILE"),
        db_passfile=_required(values, "EARTHX_IDENTITY_PGPASSFILE"),
        smtp=_smtp(values),
        terms_version=_terms_version(values),
        user_keys=_user_keys(values),
    )


def _terms_version(values: Mapping[str, str]) -> str:
    value = values.get("EARTHX_TERMS_VERSION", "").strip()
    if value and not _TERMS_VERSION.fullmatch(value):
        raise ConfigError("EARTHX_TERMS_VERSION: want 1 to 32 letters, digits, dots, hyphens or underscores")
    return value


def _user_keys(values: Mapping[str, str]) -> InstanceKeys | None:
    """S29 (M5-45 plan §3.3): unset or an empty file is off; a file that cannot be read or has another form stops the
    start, naming the variable."""
    name = "EARTHX_USER_KEYS_FILE"
    path = values.get(name, "").strip()
    if not path:
        return None
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise ConfigError(f"{name}: the file cannot be read") from None
    try:
        return parse_instance_keys(text)
    except ValueError as error:
        raise ConfigError(f"{name}: {error}") from None


def _required(values: Mapping[str, str], name: str) -> str:
    value = values.get(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is missing")
    return value


def _subjects(values: Mapping[str, str], name: str) -> frozenset[str]:
    items = [item.strip() for item in values.get(name, "").split(",") if item.strip()]
    if any(not _SUBJECT.fullmatch(item) for item in items):
        raise ConfigError(f"{name}: want sub values of the IdP (UUID), separated by commas")
    return frozenset(items)


def _public_url(values: Mapping[str, str]) -> str:
    raw = _required(values, "EARTHX_PUBLIC_URL").rstrip("/")
    if not _PUBLIC_URL.fullmatch(raw):
        raise ConfigError("EARTHX_PUBLIC_URL must be https://<name> without path for accounts")
    return raw


def _secret(values: Mapping[str, str], name: str) -> str:
    path = _required(values, name)
    try:
        secret = Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        raise ConfigError(f"{name}: the file cannot be read") from None
    if len(secret) < 16 or any(character.isspace() for character in secret):
        raise ConfigError(f"{name}: the file holds no usable secret")
    return secret


def _address(values: Mapping[str, str], name: str) -> str:
    value = _required(values, name)
    if not _ADDRESS.fullmatch(value):
        raise ConfigError(f"{name} is not a mail address")
    return value


def _smtp(values: Mapping[str, str]) -> SmtpConfig | None:
    """``None`` without an account of its own at the relay: then `identity` sends no mail, warns no dormant account and
    so deletes none (§3.7)."""
    if not values.get("EARTHX_IDENTITY_SMTP_USER", "").strip():
        return None
    host = _required(values, "EARTHX_SMTP_HOST").lower()
    if not _HOST.fullmatch(host):
        raise ConfigError("EARTHX_SMTP_HOST must be a host name without port")
    sender = _address(values, "EARTHX_MAIL_FROM")
    return SmtpConfig(
        host=host,
        user=_required(values, "EARTHX_IDENTITY_SMTP_USER"),
        password=_secret(values, "EARTHX_IDENTITY_SMTP_PASSWORD_FILE"),
        sender=sender,
        reply_to=_address(values, "EARTHX_CONTACT"),
        platform_url=_public_url(values),
    )
