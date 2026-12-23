"""Keycloak in operation (M6-17a, docs/plans/m6/m6-17a-idp-betrieb.md; adr/0043): the files under `deploy/auth/`.

The scripts run with stand-ins for `kc.sh` and `psql`; Keycloak itself runs only in the probe (plan §5). The realm and
the theme are read as files.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
AUTH = ROOT / "deploy" / "auth"
START = AUTH / "start.sh"
DB = AUTH / "db.sh"
RESET_FLOW = AUTH / "reset-flow.sh"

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
        f"--config-file={conf}", "start", "--import-realm", "--optimized-not-used",
    ]
    seen = (box / "args").read_text() + (box / "env").read_text() + result.stdout + result.stderr
    assert DB_VALUE not in seen and ADMIN_VALUE not in seen


def test_the_config_file_is_an_option_of_kc_sh_before_its_command(box: Path) -> None:
    """kc.sh knows `--config-file` only before the command; after `start` it exits 2 with "Unknown option" (probe
    05.12.2026). Extra options of start.sh go after `start`."""
    assert _start(box, "--verbose-not-used").returncode == 0
    args = (box / "args").read_text().splitlines()
    assert args[0].startswith("--config-file=") and args[1] == "start"
    assert not any(arg.startswith("--config-file") for arg in args[1:])
    calls = [line for line in START.read_text().splitlines() if '"$KC"' in line and not line.lstrip().startswith("#")]
    assert calls == ['exec "$KC" --config-file="$conf" start --import-realm "$@"']


def test_kcadm_takes_its_config_after_the_command() -> None:
    """The other way round for kcadm.sh: `--config` is an option of each command (`get`, `update`, `config credentials`,
    …), so it follows the command, in the probe's scripts and in the handbook."""
    wrappers = [line for path in sorted((AUTH / "probe").glob("*.sh")) for line in path.read_text().splitlines()
                if "$KCADM" in line and not line.lstrip().startswith(("#", "KCADM="))]
    assert wrappers and set(wrappers) == {'kc() { "$KCADM" "$@" --config "$CONFIG"; }'}
    handbook = [line for line in (ROOT / "docs" / "betrieb.md").read_text().splitlines() if "kcadm.sh " in line]
    assert handbook and all(re.search(r"kcadm\.sh (config credentials|add-roles|[a-z-]+ \S+) --config ", line) for line in handbook)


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


# --- the realm earthx (plan §3.5) ---------------------------------------------------------------------------------

REALM_FILE = AUTH / "realm" / "earthx-realm.json"
REALM_TEXT = REALM_FILE.read_text(encoding="utf-8")
REALM = json.loads(REALM_TEXT)
# The only values the file takes from the environment of the service, through Keycloak's placeholders.
PLACEHOLDERS = {"EARTHX_DOMAIN", "EARTHX_PUBLIC_NAME"}


def _profile() -> dict[str, Any]:
    (component,) = REALM["components"]["org.keycloak.userprofile.UserProfileProvider"]
    assert component["providerId"] == "declarative-user-profile"
    (config,) = component["config"]["kc.user.profile.config"]
    return json.loads(config)


def _client(client_id: str) -> dict[str, Any]:
    (client,) = [c for c in REALM["clients"] if c["clientId"] == client_id]
    return client


def test_the_realm_reads_only_its_two_placeholders() -> None:
    assert set(re.findall(r"\$\{([^}]*)\}", REALM_TEXT)) == PLACEHOLDERS
    assert REALM["displayName"] == REALM["displayNameHtml"] == "${EARTHX_PUBLIC_NAME}"


# The required actions of Keycloak 26.8.2 as it adds them to a realm without a list (DefaultRequiredActions), with
# UPDATE_EMAIL on (F8 = 1). With a list in the file Keycloak imports only the list, so it has to be whole.
DEFAULT_REQUIRED_ACTIONS = {
    "TERMS_AND_CONDITIONS": ("Terms and Conditions", False, 20),
    "UPDATE_PROFILE": ("Update Profile", True, 40),
    "VERIFY_EMAIL": ("Verify Email", True, 50),
    "CONFIGURE_TOTP": ("Configure OTP", True, 54),
    "UPDATE_PASSWORD": ("Update Password", True, 57),
    "delete_account": ("Delete Account", False, 60),
    "UPDATE_EMAIL": ("Update Email", False, 70),
    "webauthn-register": ("Webauthn Register", True, 80),
    "webauthn-register-passwordless": ("Webauthn Register Passwordless", True, 90),
    "VERIFY_PROFILE": ("Verify Profile", True, 100),
    "delete_credential": ("Delete Credential", True, 110),
    "idp_link": ("Linking Identity Provider", True, 120),
    "CONFIGURE_RECOVERY_AUTHN_CODES": ("Recovery Authentication Codes", True, 130),
    "update_user_locale": ("Update User Locale", True, 1000),
}


def test_the_realm_lists_keycloaks_required_actions_with_update_email_on() -> None:
    """Probe 4, B5: without a list Keycloak adds UPDATE_EMAIL switched off, so U6 returned an error."""
    actions = {action["alias"]: action for action in REALM["requiredActions"]}
    assert set(actions) == set(DEFAULT_REQUIRED_ACTIONS)
    for alias, (name, enabled, priority) in DEFAULT_REQUIRED_ACTIONS.items():
        action = actions[alias]
        assert action["providerId"] == alias and action["name"] == name and action["priority"] == priority
        assert action["defaultAction"] is False
        assert action["enabled"] is (True if alias == "UPDATE_EMAIL" else enabled), alias


def test_changing_the_address_always_asks_to_log_in_again() -> None:
    """Otto 05.12.2026: a fresh login before UPDATE_EMAIL. Keycloak reads max_auth_age from the action's config
    (RequiredActionProvider.getMaxAuthAge, "0 means that re-authentication is always requested"); other actions keep
    the default of five minutes."""
    configs = {action["alias"]: action["config"] for action in REALM["requiredActions"]}
    assert configs.pop("UPDATE_EMAIL") == {"max_auth_age": "0"}
    assert all(config == {} for config in configs.values())


def test_the_probe_checks_the_required_actions_it_needs() -> None:
    setup = (AUTH / "probe" / "setup.sh").read_text(encoding="utf-8")
    needed = re.search(r"for alias in (.*?); do", setup, re.DOTALL)[1].replace("\\\n", " ").split()
    assert "UPDATE_EMAIL" in needed and set(needed) <= set(DEFAULT_REQUIRED_ACTIONS)
    on = {action["alias"] for action in REALM["requiredActions"] if action["enabled"]}
    assert set(needed) <= on
    assert "required-actions/UPDATE_EMAIL/config" in setup and "\"max_auth_age\":\"0\"" in setup


def test_the_realm_holds_no_secret_address_or_mail() -> None:
    def keys(value: Any) -> list[str]:
        if isinstance(value, dict):
            return [*value, *(k for v in value.values() for k in keys(v))]
        if isinstance(value, list):
            return [k for v in value for k in keys(v)]
        return []

    assert not [k for k in keys(REALM) if k in {"secret", "password", "credentials", "smtpServer", "identityProviders"}]
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", REALM_TEXT)
    assert "@" not in REALM_TEXT
    hosts = set(re.findall(r"https?://([^/\"]+)", REALM_TEXT))
    assert hosts == {"${EARTHX_DOMAIN}"}


def test_nobody_registers_and_every_address_is_confirmed() -> None:
    """Stage 2 of adr/0043 §5.2 (K5): Otto opens the registration with the stage `accounts` of M6-17b."""
    assert REALM["registrationAllowed"] is False
    assert REALM["verifyEmail"] is True
    assert REALM["registrationEmailAsUsername"] is True and REALM["loginWithEmailAllowed"] is True
    assert REALM["duplicateEmailsAllowed"] is False and REALM["editUsernameAllowed"] is False
    assert REALM["resetPasswordAllowed"] is True and REALM["rememberMe"] is False


def test_the_lockout_is_temporary_after_ten_failures() -> None:
    """adr/0043 §7.3: 10 failures, then a wait from 1 to 15 minutes, counted over 12 hours."""
    assert REALM["bruteForceProtected"] is True and REALM["permanentLockout"] is False
    assert REALM["failureFactor"] == 10
    assert (REALM["waitIncrementSeconds"], REALM["maxFailureWaitSeconds"]) == (60, 900)
    assert REALM["maxDeltaTimeSeconds"] == 12 * 3600


def test_the_password_policy() -> None:
    rules = REALM["passwordPolicy"].split(" and ")
    assert rules == ["length(12)", "notUsername", "notEmail", "passwordBlacklist(xato-net-1000000-min12.txt)",
                     "hashAlgorithm(argon2)"]


def test_the_deadlines_of_links_and_sessions() -> None:
    """adr/0043 §7.1, §7.3: confirmation 24 h, reset 30 min, session 30 min idle and 10 h at most."""
    attributes = REALM["attributes"]
    assert attributes["actionTokenGeneratedByUserLifespan.verify-email"] == "86400"
    assert attributes["actionTokenGeneratedByUserLifespan.reset-credentials"] == "1800"
    assert REALM["actionTokenGeneratedByUserLifespan"] == 1800
    assert (REALM["ssoSessionIdleTimeout"], REALM["ssoSessionMaxLifespan"]) == (1800, 36000)
    assert REALM["accessTokenLifespan"] == 300


def test_only_the_change_of_an_address_is_kept_for_a_week_and_nothing_is_logged() -> None:
    """The listener jboss-logging writes addresses into the log (adr/0043 T18). M6-17b A8 = 1: the event UPDATE_EMAIL
    is stored for 7 days, so that `identity` writes to the previous address (F14); no other event, no admin event."""
    assert REALM["eventsEnabled"] is True and REALM["enabledEventTypes"] == ["UPDATE_EMAIL"]
    assert REALM["eventsExpiration"] == 7 * 86400
    assert REALM["adminEventsEnabled"] is False and REALM["adminEventsDetailsEnabled"] is False
    assert REALM["eventsListeners"] == []


def test_english_only_with_the_theme_of_the_platform() -> None:
    """K1 = 1: the rule `interface texts English only` comes before adr/0043 §10."""
    assert REALM["internationalizationEnabled"] is False
    assert REALM["supportedLocales"] == ["en"] and REALM["defaultLocale"] == "en"
    assert REALM["loginTheme"] == REALM["emailTheme"] == "earthx"


def test_the_profile_holds_the_address_and_no_name() -> None:
    profile = _profile()
    assert [a["name"] for a in profile["attributes"]] == ["username", "email"]
    assert "unmanagedAttributePolicy" not in profile, "no attribute outside the list"
    assert "firstName" not in REALM_TEXT and "lastName" not in REALM_TEXT


def test_the_client_of_api_takes_the_code_flow_with_pkce_to_one_address() -> None:
    client = _client("earthx-api")
    assert client["publicClient"] is False and "secret" not in client
    assert client["standardFlowEnabled"] is True
    assert client["implicitFlowEnabled"] is False and client["directAccessGrantsEnabled"] is False
    assert client["serviceAccountsEnabled"] is False
    assert client["redirectUris"] == ["https://${EARTHX_DOMAIN}/account/callback"]
    assert client["attributes"]["pkce.code.challenge.method"] == "S256"
    assert client["attributes"]["post.logout.redirect.uris"] == "https://${EARTHX_DOMAIN}/"
    assert client["webOrigins"] == [] and client["fullScopeAllowed"] is False
    assert REALM["scopeMappings"] == [{"client": "earthx-api", "roles": ["operator"]}]


def test_the_realm_role_reaches_the_id_token_of_api_alone() -> None:
    """M6-17b A6 = 1: `api` makes an operator only with the role in the id_token (claim `earthx_roles`)."""
    (mapper,) = _client("earthx-api")["protocolMappers"]
    assert mapper["protocolMapper"] == "oidc-usermodel-realm-role-mapper"
    assert mapper["config"]["claim.name"] == "earthx_roles" and mapper["config"]["multivalued"] == "true"
    assert mapper["config"]["id.token.claim"] == "true"
    for token in ("access.token.claim", "userinfo.token.claim", "introspection.token.claim"):
        assert mapper["config"][token] == "false"
    assert "protocolMappers" not in _client("earthx-admin-api")


def test_the_admin_client_is_a_service_account_that_manages_users_only() -> None:
    client = _client("earthx-admin-api")
    assert client["serviceAccountsEnabled"] is True and "secret" not in client
    assert client["standardFlowEnabled"] is False and client["directAccessGrantsEnabled"] is False
    assert client["implicitFlowEnabled"] is False and client["redirectUris"] == []
    (user,) = REALM["users"]
    assert user["serviceAccountClientId"] == "earthx-admin-api"
    assert user["clientRoles"] == {"realm-management": ["manage-users", "view-users", "view-events"]}
    assert "realmRoles" not in user and "credentials" not in user
    assert [c["clientId"] for c in REALM["clients"]] == ["earthx-api", "earthx-admin-api"]


def test_the_token_of_the_service_account_reaches_the_admin_api_with_its_three_roles_only() -> None:
    # Keycloak 26.8 checks audience and scope of every call to the Admin API: without the client scope kc-admin-api
    # the token lacks both and every call is 401 (M6-35, first login in the stack probe; measured with 26.8.3).
    client = _client("earthx-admin-api")
    assert client["defaultClientScopes"] == ["basic", "service_account", "kc-admin-api"]
    assert client["optionalClientScopes"] == []
    # Without the deprecated full scope the token carries only the roles mapped here, and these are the account's own.
    assert client["fullScopeAllowed"] is False
    (user,) = REALM["users"]
    assert REALM["clientScopeMappings"] == {
        "realm-management": [{"client": "earthx-admin-api", "roles": user["clientRoles"]["realm-management"]}],
    }
    assert _client("earthx-api")["fullScopeAllowed"] is False


def _flow(alias: str) -> list[tuple[str, str]]:
    (flow,) = [f for f in REALM["authenticationFlows"] if f["alias"] == alias]
    return [(e.get("flowAlias") or e["authenticator"], e["requirement"]) for e in flow["authenticationExecutions"]]


def _condition(alias: str) -> dict[str, str]:
    """The config of the condition a sub-flow starts with."""
    (flow,) = [f for f in REALM["authenticationFlows"] if f["alias"] == alias]
    name = flow["authenticationExecutions"][0]["authenticatorConfig"]
    (config,) = [c["config"] for c in REALM["authenticatorConfig"] if c["alias"] == name]
    return config


def test_an_operator_logs_in_with_a_second_factor() -> None:
    """adr/0043 I3 = 1, K6 = 1: passkey or TOTP for the role operator; voluntary passkeys for everyone else."""
    assert REALM["browserFlow"] == "earthx browser"
    assert _flow("earthx browser") == [("auth-cookie", "ALTERNATIVE"), ("earthx forms", "ALTERNATIVE")]
    assert _flow("earthx forms") == [("auth-username-password-form", "REQUIRED"),
                                     ("earthx operator second factor", "CONDITIONAL")]
    assert _flow("earthx operator second factor") == [
        ("conditional-user-role", "REQUIRED"), ("webauthn-authenticator", "ALTERNATIVE"), ("auth-otp-form", "ALTERNATIVE"),
    ]
    assert _condition("earthx operator second factor") == {"condUserRole": "operator", "negate": "false"}
    assert [r["name"] for r in REALM["roles"]["realm"]] == ["operator"]
    assert REALM["webAuthnPolicyPasswordlessPasskeysEnabled"] is True
    assert REALM["webAuthnPolicyPasswordlessUserVerificationRequirement"] == "required"


def test_forgot_password_is_closed_for_operators() -> None:
    """M6-37: Keycloak's own flow signs an operator in with the mailbox alone, without the second factor. The refusal
    comes after the link of the mail, so the form for the address tells nobody who is an operator, and before the new
    password. The last step is Keycloak's own for accounts with an OTP."""
    assert REALM["resetCredentialsFlow"] == "earthx reset credentials"
    assert _flow("earthx reset credentials") == [
        ("reset-credentials-choose-user", "REQUIRED"), ("reset-credential-email", "REQUIRED"),
        ("earthx operator reset", "CONDITIONAL"), ("reset-password", "REQUIRED"), ("earthx reset OTP", "CONDITIONAL"),
    ]
    assert _flow("earthx operator reset") == [("conditional-user-role", "REQUIRED"), ("deny-access-authenticator", "REQUIRED")]
    assert _condition("earthx operator reset") == {"condUserRole": "operator", "negate": "false"}
    assert _flow("earthx reset OTP") == [("conditional-user-configured", "REQUIRED"), ("reset-otp", "REQUIRED")]


def test_the_steps_of_every_flow_run_in_the_order_of_the_file() -> None:
    """Keycloak sorts by priority, the tests above read the order of the file."""
    for flow in REALM["authenticationFlows"]:
        priorities = [e["priority"] for e in flow["authenticationExecutions"]]
        assert priorities == sorted(set(priorities)), flow["alias"]


# --- reset-flow.sh: the same flow on a realm imported before (M6-37) ------------------------------------------------

def _rows(alias: str, level: int = 0) -> list[str]:
    """The flow as `get …/executions` of the admin API lists it: level,priority,requirement,provider."""
    (flow,) = [f for f in REALM["authenticationFlows"] if f["alias"] == alias]
    rows = []
    for e in flow["authenticationExecutions"]:
        rows.append(f"{level},{e['priority']},{e['requirement']},{e.get('authenticator', '')}")
        if e["authenticatorFlow"]:
            rows += _rows(e["flowAlias"], level + 1)
    return rows


def _reset_flow(box: Path, bound: str, rows: list[str], role: str = "operator") -> subprocess.CompletedProcess[str]:
    """Runs the script with a kcadm that answers as Keycloak would and writes down every change."""
    (box / "rows").write_text("\n".join(rows) + "\n")
    (box / "bound").write_text(bound + "\n")
    (box / "kcadm.config").write_text("{}")
    kcadm = _stub(box / "kcadm", """cat > /dev/null
case "$1" in create | update | delete) printf '%s\n' "$*" >> "$OUT/calls" ;; esac
case "$*" in
  "get realms/earthx "*) cat "$OUT/bound" ;;
  "get authentication/flows "*) echo old-id,'earthx reset credentials' ;;
  *"--fields level,"*) cat "$OUT/rows" ;;
  *"--fields id,displayName"*) printf '%s\n' 'deny-id,earthx operator reset' 'otp-id,earthx reset OTP' ;;
  *"--fields providerId,authenticationConfig"*) printf '%s\n' reset-credential-email, conditional-user-role,config-id ;;
  "get authentication/config/config-id "*) printf '{ "config" : { "condUserRole" : "%s", "negate" : "false" } }\n' "$ROLE" ;;
  "create "*/execution*) echo step-id ;;
  "update realms/earthx "*) echo 'earthx reset credentials' > "$OUT/bound" ;;
esac
""")
    env = {"PATH": os.environ["PATH"], "OUT": str(box), "ROLE": role, "KCADM": str(kcadm),
           "KCADM_CONFIG": str(box / "kcadm.config")}
    # As in docs/betrieb.md: the script comes in on stdin, which no kcadm may eat.
    return subprocess.run(["bash", "-s"], input=RESET_FLOW.read_text(encoding="utf-8"), capture_output=True, text=True,
                          env=env, check=False)


def _calls(box: Path) -> list[str]:
    return (box / "calls").read_text().splitlines() if (box / "calls").exists() else []


def test_the_script_builds_the_flow_of_the_realm_file_and_binds_it_last(tmp_path: Path) -> None:
    result = _reset_flow(tmp_path, "reset credentials", _rows("earthx reset credentials"))
    assert result.returncode == 0, result.stderr
    assert result.stdout == "reset flow: built and bound\n"
    calls = _calls(tmp_path)
    assert calls[0].startswith("delete authentication/flows/old-id "), "a run that stopped half way starts over"
    assert calls[-1].startswith("update realms/earthx ") and "resetCredentialsFlow=earthx reset credentials" in calls[-1]
    assert sum(call.startswith("update realms/earthx ") for call in calls) == 1
    steps = [re.search(r"provider=(\S+)", call)[1] for call in calls if "provider=" in call]
    assert steps == [row.split(",")[3] for row in _rows("earthx reset credentials") if not row.endswith(",")]
    assert sum('"requirement":"REQUIRED"' in call for call in calls) == len(steps)
    assert sum('"requirement":"CONDITIONAL"' in call for call in calls) == 2


@pytest.mark.parametrize(("change", "role"), [
    (lambda rows: [row.replace("1,20,REQUIRED,deny", "1,20,DISABLED,deny") for row in rows], "operator"),
    (lambda rows: [row for row in rows if "deny-access" not in row], "operator"),
    (lambda rows: rows, "somebody"),
], ids=["refusal disabled", "refusal missing", "condition for another role"])
@pytest.mark.parametrize("bound", ["reset credentials", "earthx reset credentials"])
def test_the_script_never_accepts_a_flow_that_lets_operators_through(
    tmp_path: Path, bound: str, change: Callable[[list[str]], list[str]], role: str,
) -> None:
    result = _reset_flow(tmp_path, bound, change(_rows("earthx reset credentials")), role)
    assert result.returncode == 1 and "reset flow: " in result.stderr
    assert not [call for call in _calls(tmp_path) if call.startswith("update realms/earthx ")]


def test_the_script_changes_nothing_when_the_flow_is_bound(tmp_path: Path) -> None:
    result = _reset_flow(tmp_path, "earthx reset credentials", _rows("earthx reset credentials"))
    assert result.returncode == 0 and result.stdout == "reset flow: already bound, as expected\n"
    assert _calls(tmp_path) == []


def test_the_script_stops_without_a_login(tmp_path: Path) -> None:
    result = subprocess.run(["bash", str(RESET_FLOW)], capture_output=True, text=True, check=False,
                            env={"PATH": os.environ["PATH"], "KCADM": "false", "KCADM_CONFIG": str(tmp_path / "none")})
    assert result.returncode == 1 and "no login" in result.stderr


def test_the_probe_signs_in_as_operators_with_and_without_a_factor() -> None:
    """The accounts of operators.sh and the steps of check.sh belong together; only the probe runs them."""
    accounts = (AUTH / "probe" / "operators.sh").read_text(encoding="utf-8")
    check = (AUTH / "probe" / "check.sh").read_text(encoding="utf-8")
    phrase = re.search(r"^PHRASE='(.+)'$", accounts, re.M)[1]
    assert re.search(r"^PHRASE='(.+)'$", check, re.M)[1] == phrase.replace(" ", "+")
    assert re.findall(r"^operator (\S+)$", accounts, re.M) == ["op-none", "op-otp", "op-new"]
    for step in ("sign_in op-none", "sign_in op-otp", "for name in op-none op-otp; do", "forgot user"):
        assert f"\n{step}\n" in check, step
    # The order of E14 (probe of 23.12.2026): the mail of the admin after a refused reset, first in the same window.
    assert re.findall(r"^(?:forgot|open_mail|: >\"\$JAR\"|sign_in) ?(op-new.*)?$", check[check.index("\nforgot op-new\n"):], re.M) == [
        "op-new", 'op-new "$ADMIN"', "", 'op-new "$ADMIN"', "op-new", "", 'op-new "$ADMIN"',
    ]


def test_the_probe_can_send_the_operator_a_new_mail() -> None:
    """The block m6-37-op-mail: the same actions as the mail of setup.sh, and no link of a mail in the output."""
    def actions(name: str) -> list[str]:
        return re.findall(r"printf '(\[.+\])'", (AUTH / "probe" / name).read_text(encoding="utf-8"))

    assert actions("op-mail.sh") == actions("setup.sh") == actions("operators.sh") != []
    links = (AUTH / "probe" / "op-links.sh").read_text(encoding="utf-8")
    assert not re.search(r"printf[^\n]*(\$url|WORK/body)", links)
    plan = (ROOT / "docs/plans/m6/m6-37-operator-reset.md").read_text(encoding="utf-8")
    names = re.findall(r"^<!-- local-check:(\S+) -->$", plan, re.M)
    assert names == ["m6-37-op-mail", "m6-37-realm-step"]
    for name in names:
        assert f"local-check.ps1 -Pr 609 -Name {name}`" in plan, name
    for script in re.findall(r"'/probe/([a-z-]+\.sh)'", plan):
        assert (AUTH / "probe" / script).is_file(), script


# --- theme and blacklist (plan §3.6, K7 = 1) ----------------------------------------------------------------------

THEME = AUTH / "theme" / "earthx"
BLACKLIST = AUTH / "blacklist" / "xato-net-1000000-min12.txt"
OLD_BLACKLIST = AUTH / "blacklist" / "10k-most-common.txt"


def test_the_theme_loads_nothing_from_elsewhere_and_has_no_inline_script() -> None:
    """The copies of Keycloak's templates (*.ftl, M6-34) are checked by test_deploy_auth_csp.py."""
    files = [p for p in THEME.rglob("*") if p.is_file()]
    assert sorted(p.relative_to(THEME).as_posix() for p in files if p.suffix != ".ftl") == [
        "email/messages/messages_en.properties", "email/theme.properties", "login/resources/css/earthx.css",
        "login/resources/img/logo.svg", "login/resources/js/earthx-csp.js", "login/resources/js/earthx-email-confirm.js",
        "login/theme.properties",
    ]
    for path in (p for p in files if p.suffix != ".ftl"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"https?://(?!www\.w3\.org/2000/svg)", text), path.name
        assert "<script" not in text and "@import" not in text, path.name


def test_the_theme_builds_on_keycloaks_own_and_is_always_dark() -> None:
    login = (THEME / "login" / "theme.properties").read_text(encoding="utf-8")
    assert "\nparent=keycloak.v2\n" in login
    assert "\nstyles=css/styles.css css/earthx.css\n" in login, "keycloak.v2's own styles first"
    assert "pf-v5-theme-dark" in login
    assert "\nparent=base\n" in (THEME / "email" / "theme.properties").read_text(encoding="utf-8")


def test_the_mail_of_an_admin_names_every_required_action() -> None:
    """Without a text of its own the mail "Update Your Account" shows the key, as requiredAction.webauthn-register did."""
    lines = (THEME / "email" / "messages" / "messages_en.properties").read_text(encoding="utf-8").splitlines()
    pairs = [line.split("=", 1) for line in lines if line and not line.startswith("#")]
    texts = dict(pairs)
    assert len(texts) == len(pairs), "a key twice"
    # Keycloak's base theme names UPDATE_PASSWORD; its line here would look like a secret (test_deploy_setup.py).
    aliases = {action["alias"] for action in REALM["requiredActions"]} - {"UPDATE_PASSWORD"}
    assert set(texts) == {f"requiredAction.{alias}" for alias in aliases}
    for key, text in texts.items():
        assert re.fullmatch(r"[A-Z][A-Za-z ]+", text), key


def test_the_logo_and_the_colours_are_the_frontends() -> None:
    assert (THEME / "login/resources/img/logo.svg").read_bytes() == (ROOT / "frontend/public/favicon.svg").read_bytes()
    tokens = (ROOT / "frontend" / "src" / "tokens.css").read_text(encoding="utf-8")
    tech = tokens[tokens.index(".app[data-theme='tech']"):]
    tech = tech[: tech.index("}")]
    css = (THEME / "login/resources/css/earthx.css").read_text(encoding="utf-8")
    for token in ("accent", "text", "muted", "danger", "on-accent", "map-bg"):
        value = re.search(rf"--{token}: ([^;]+);", tech)[1]
        assert value in css, token


def test_the_heading_keeps_the_case_of_the_name_and_only_errors_are_red() -> None:
    """Probe 3, B1 and B7: keycloak.v2 writes the heading in capitals; a success message was red like an error."""
    css = (THEME / "login/resources/css/earthx.css").read_text(encoding="utf-8")
    found = re.findall(r"([^{}]+?)\s*\{([^}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL))
    rules = {selector.strip(): body for selector, body in found}
    assert "text-transform: none;" in rules["#kc-header-wrapper"]
    red = [selector for selector, body in rules.items() if "var(--earthx-danger)" in body and "color:" in body]
    assert red == [".pf-v5-c-helper-text__item.pf-m-error,\n.pf-v5-c-alert.pf-m-danger .kc-feedback-text"]


EMAIL_CONFIRM = THEME / "login/resources/js/earthx-email-confirm.js"


def test_the_second_email_field_comes_from_a_file_of_the_theme() -> None:
    """Otto 05.12.2026: the field is part of the theme, compared in the browser, no inline script (T17), no Java.
    keycloak.v2's template.ftl loads `scripts` as <script src> from the theme's resources."""
    login = (THEME / "login" / "theme.properties").read_text(encoding="utf-8")
    assert re.findall(r"^scripts=(.*)$", login, re.M) == ["js/earthx-email-confirm.js"]
    assert not list(AUTH.rglob("*.jar")), "no extension of Keycloak"


def test_the_second_email_field_is_never_sent_and_only_guards_against_typos() -> None:
    """The copy of the email field loses every attribute but class, type and maxlength, so it has no name and is not
    part of the form data; a mismatch stops the submit with the English message, cancelling does not compare."""
    script = EMAIL_CONFIRM.read_text(encoding="utf-8")
    assert "'kc-register-form': [null, 'Confirm email']," in script
    assert "'kc-update-email-form': ['New email', 'Confirm new email']" in script
    assert "var MESSAGE = 'Email addresses do not match';" in script
    assert "if (['class', 'type', 'maxlength'].indexOf(attributes[k].name) < 0) {" in script
    assert not re.search(r"setAttribute\('name'|\.name\s*=[^=]", script), "the script never gives the copy a name"
    assert "event.submitter.name === 'cancel-aia'" in script
    assert "event.preventDefault();" in script and "return value.trim().toLowerCase();" in script
    for forbidden in ("innerHTML", "fetch(", "XMLHttpRequest", "eval(", "localStorage", "document.cookie", "http"):
        assert forbidden not in script, forbidden


def test_the_first_field_for_a_new_address_starts_empty_unless_keycloak_reports_an_error() -> None:
    """Probe 5, B5: Keycloak fills the field of UPDATE_EMAIL with the current address. The script empties it, but keeps
    what someone typed when Keycloak sends the page back with an error for it (input-error-email)."""
    script = EMAIL_CONFIRM.read_text(encoding="utf-8")
    assert re.search(r"if \(!document\.getElementById\('input-error-email'\)\) \{\s+email\.value = '';\s+\}", script)
    assert "if (labels[0]) {" in script, "only the page for changing the address renames and empties the first field"


def test_the_blacklist_is_the_filtered_collection_and_named_in_the_policy() -> None:
    """M6-17b A9 = 1: SecLists 2026.2, xato-net-10-million-passwords-1000000.txt (the public-domain collection of Mark
    Burnett), lines of 12 characters or more, lower case, without duplicates. Source and filter in SOURCE.txt."""
    raw = BLACKLIST.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "463363d6be260dec0b2bb9cbad7a808811cfadc55436afb245312f3c336528a1"
    lines = raw.decode("ascii").split("\n")
    assert lines[-1] == "" and len(lines) - 1 == 46_146
    words = lines[:-1]
    assert all(len(word) >= 12 and word == word.lower() and word.strip() == word for word in words)
    assert len(set(words)) == len(words)
    assert not [word for word in words if re.search(r"[^@\s]+@[^@\s]+\.[a-z]{2,}$|https?://|www\.", word)]
    source = (AUTH / "blacklist" / "SOURCE.txt").read_text(encoding="utf-8")
    assert "145f1f45ba7bc5fd6b3966d3a79bf95654deb20e" in source and "Mark Burnett" in source
    assert "463363d6be260dec0b2bb9cbad7a808811cfadc55436afb245312f3c336528a1" in source
    # The list of M6-17a stays for one release: the realm on the server names it until the kcadm step (plan §6).
    old = OLD_BLACKLIST.read_bytes()
    assert hashlib.sha256(old).hexdigest() == "68782d6a4a19a4768d5f15dd66bd534e7a33055cc755411e33f16d18c50fdcce"
    license_text = (AUTH / "blacklist" / "LICENSE-SecLists.txt").read_text(encoding="utf-8")
    assert license_text.startswith("MIT License") and "Daniel Miessler" in license_text
    assert f"passwordBlacklist({BLACKLIST.name})" in REALM["passwordPolicy"]
    compose = (ROOT / "compose.prod.yaml").read_text(encoding="utf-8")
    assert "./deploy/auth/blacklist:/opt/keycloak/data/password-blacklists:ro" in compose



# --- update path (K9 = 2) -------------------------------------------------------------------------------------------

DEPENDABOT = ROOT / ".github" / "dependabot.yml"
WATCHED = re.compile(r"^\s+image: (quay\.io/keycloak/keycloak|caddy):", re.M)


def _dependabot_update() -> dict[str, Any]:
    import yaml

    config = yaml.safe_load(DEPENDABOT.read_text(encoding="utf-8"))
    assert config["version"] == 2
    [update] = config["updates"]
    return update


def test_dependabot_watches_only_keycloak_and_caddy_in_the_compose_files() -> None:
    update = _dependabot_update()
    assert update["package-ecosystem"] == "docker-compose"
    assert update["schedule"]["interval"] == "daily"
    assert [a["dependency-name"] for a in update["allow"]] == ["*keycloak/keycloak", "caddy"]
    assert "registries" not in update, "both registries are public"


def test_dependabot_reads_every_compose_file_that_names_keycloak_or_caddy() -> None:
    named = {
        "/" + path.parent.relative_to(ROOT).as_posix().removeprefix(".")
        for path in [*ROOT.glob("*.y*ml"), *ROOT.glob("deploy/**/*.y*ml")]
        if WATCHED.search(path.read_text(encoding="utf-8"))
    }
    assert named == {"/", "/deploy/auth", "/deploy/proxy"}
    assert sorted(_dependabot_update()["directories"]) == sorted(named)


def test_every_allowed_image_has_a_group_that_spans_all_directories() -> None:
    update = _dependabot_update()
    groups = update["groups"]
    for allowed in update["allow"]:
        name = allowed["dependency-name"]
        matching = [g for g in groups.values() if name in g["patterns"]]
        assert len(matching) == 1, f"{name} needs exactly one group"
        assert matching[0]["group-by"] == "dependency-name"
    assert len(groups) == len(update["allow"]), "no group without an allowed image"
    assert len(update["directories"]) == 3, "group-by only works across the listed directories"


# --- the probe of M6-17b (docs/plans/m6/m6-17b-konten-backend.md §5.1, A11) ---------------------------------------

FANGWERT = AUTH / "probe" / "fangwert.sh"
EVENTS = ('[ { "type" : "UPDATE_EMAIL", "details" : { "previous_email" : "fangwert@probe.invalid", '
          '"updated_email" : "fangwert-neu@probe.invalid" } } ]')


def _fangwert(tmp_path: Path, mode: str, credentials: str) -> subprocess.CompletedProcess[str]:
    kcadm = _stub(tmp_path / "kcadm", f"""case "$*" in
  *"config credentials"*) exit 0 ;;
  *"username=fangwert-neu@probe.invalid"*) echo 0d5c1f3e-1111-4222-8333-944455566677 ;;
  *"username=fangwert@probe.invalid"*) echo ;;
  *credentials*) printf '{credentials}' ;;
  *"get users/"*) echo true ;;
  *"get events"*) echo '{EVENTS}' ;;
esac
""")
    script = FANGWERT.read_text(encoding="utf-8").replace("/opt/keycloak/bin/kcadm.sh", str(kcadm))
    script = script.replace("/run/secrets/auth-admin-password", "/dev/null")
    return subprocess.run(["bash", "-s", mode], input=script, capture_output=True, text=True, check=False)


def test_the_canary_report_names_the_fields_of_the_events_but_no_value(tmp_path: Path) -> None:
    result = _fangwert(tmp_path, "report", "c1,password\\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "fangwert konto: neue-adresse=yes passkeys=0 verified=true",
        "events UPDATE_EMAIL: 1; details: [previous_email updated_email]",
    ]
    assert "@" not in result.stdout + result.stderr


def test_the_canary_passkey_is_given_only_when_there_is_exactly_one(tmp_path: Path) -> None:
    one = _fangwert(tmp_path, "passkey", "c1,password\\nc2,webauthn-passwordless\\n")
    assert one.returncode == 0 and one.stdout == "passkey c2\n"
    for credentials in ("c1,password\\n", "c2,webauthn-passwordless\\nc3,webauthn-passwordless\\n"):
        result = _fangwert(tmp_path, "passkey", credentials)
        assert result.returncode == 1 and result.stdout == ""
    assert _fangwert(tmp_path, "other", "").returncode == 2


def test_the_plan_runs_the_canary_probe_in_three_blocks_with_the_pr_number() -> None:
    plan = (ROOT / "docs" / "plans" / "m6" / "m6-17b-konten-backend.md").read_text(encoding="utf-8")
    names = re.findall(r"^<!-- local-check:(m6-17b-probe-[a-z-]+) -->$", plan, re.MULTILINE)
    assert names == ["m6-17b-probe-start", "m6-17b-probe-passkey", "m6-17b-probe-end"]
    for name in names:
        assert f"local-check.ps1 -Pr 542 -Name {name}" in plan
    assert "/probe/fangwert.sh passkey" in plan and "'/probe/fangwert.sh', 'report'" in plan
