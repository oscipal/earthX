"""T-C: the schema `identity` and its role (migration 051; M6-17b plan §3.2, A5).

The tests read only the rows of their own account: other tests of the worker commit accounts and audit rows of their
own (`_search_index_of_the_app`, `api` with its own pool).
"""

from __future__ import annotations

import psycopg
import pytest

from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations

_SHAPE = """
    SELECT array_agg(table_name || '.' || column_name || ':' || data_type ORDER BY table_name, column_name)
    FROM information_schema.columns WHERE table_schema = 'identity'
"""


def _down(conn: psycopg.Connection, name: str) -> None:
    conn.execute((MIGRATIONS_DIR / "down" / name).read_text(encoding="utf-8"))


def test_the_migration_goes_back_and_forth(conn: psycopg.Connection) -> None:
    shape = conn.execute(_SHAPE).fetchone()
    _down(conn, "068_account_browser_tag.sql")
    _down(conn, "067_keyed_runs.sql")
    _down(conn, "065_key_confirmation.sql")
    _down(conn, "060_key_check_tried.sql")
    _down(conn, "059_user_keys.sql")
    _down(conn, "056_account_terms.sql")
    _down(conn, "051_identity.sql")
    assert conn.execute("SELECT to_regnamespace('identity')").fetchone() == (None,)
    assert conn.execute("SELECT 1 FROM public.earthx_migrations WHERE version = '051'").fetchone() is None
    assert conn.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname = 'earthx_identity'").fetchone() == (False,)
    assert apply_migrations(conn) == ("051", "056", "059", "060", "065", "067", "068")
    assert conn.execute(_SHAPE).fetchone() == shape


#: The rows of the test's own account; see the docstring of the module.
_OURS = " WHERE account_id = 'AAAAAAAAAAAAAAAAAAAAAA'"

_ACCOUNT = (
    "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
    " VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'https://platform.example.invalid/auth/realms/earthx', 's', 'user', true)"
)


def test_the_consent_to_the_terms_goes_back_and_forth(conn: psycopg.Connection) -> None:
    """Migration 056 (M6-18 PR 2): the way back drops the consents and their audit rows, the rest stays."""
    conn.execute(_ACCOUNT)
    conn.execute("UPDATE identity.account SET terms_version = '2027-01', terms_accepted_at = now()" + _OURS)
    conn.execute("INSERT INTO identity.audit (account_id, event) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'terms_accepted')")
    conn.execute("INSERT INTO identity.audit (account_id, event) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'login')")
    _down(conn, "068_account_browser_tag.sql")
    _down(conn, "067_keyed_runs.sql")
    _down(conn, "065_key_confirmation.sql")
    _down(conn, "060_key_check_tried.sql")
    _down(conn, "059_user_keys.sql")
    _down(conn, "056_account_terms.sql")
    assert conn.execute("SELECT event FROM identity.audit" + _OURS).fetchall() == [("login",)]
    assert conn.execute("SELECT count(*) FROM identity.account" + _OURS).fetchone() == (1,)
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("INSERT INTO identity.audit (account_id, event) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'terms_accepted')")
    assert apply_migrations(conn) == ("056", "059", "060", "065", "067", "068")
    assert conn.execute("SELECT terms_version, terms_accepted_at FROM identity.account" + _OURS).fetchone() == (None, None)


@pytest.mark.parametrize(
    "change",
    [
        "terms_version = '2027-01'",
        "terms_accepted_at = now()",
        "terms_version = '2027 01', terms_accepted_at = now()",
        "terms_version = '', terms_accepted_at = now()",
    ],
)
def test_a_consent_is_a_version_and_its_moment_together(conn: psycopg.Connection, change: str) -> None:
    conn.execute(_ACCOUNT)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(f"UPDATE identity.account SET {change}" + _OURS)


def test_the_role_reaches_its_schema_and_nothing_else(conn: psycopg.Connection) -> None:
    """A5: a gap in `identity` reaches no other table of the platform. The catalogues PostGIS opens to everyone
    (`spatial_ref_sys`, `geometry_columns`, `geography_columns`) belong to the extension and hold no data of ours."""
    outside = conn.execute(
        "SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE c.relkind IN ('r', 'v', 'm', 'p') AND n.nspname NOT IN ('identity', 'pg_catalog', 'information_schema')"
        " AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid"
        "                 AND d.deptype = 'e')"
        " AND (has_table_privilege('earthx_identity', c.oid, 'SELECT')"
        "      OR has_table_privilege('earthx_identity', c.oid, 'INSERT,UPDATE,DELETE'))"
    ).fetchall()
    assert outside == []
    for schema in ("public", "pgstac"):
        assert conn.execute("SELECT has_schema_privilege('earthx_identity', %s, 'CREATE')", (schema,)).fetchone() == (
            False,
        )
    inside = conn.execute(
        "SELECT bool_and(has_table_privilege('earthx_identity', c.oid, 'SELECT,INSERT,UPDATE,DELETE'))"
        " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'identity'"
        " AND c.relkind = 'r'"
    ).fetchone()
    assert inside == (True,)
    role = conn.execute(
        "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls FROM pg_roles WHERE rolname = 'earthx_identity'"
    ).fetchone()
    assert role == (False, False, False, False)


def test_the_role_works_its_own_tables(conn: psycopg.Connection) -> None:
    conn.execute("SET ROLE earthx_identity")
    conn.execute(
        "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
        " VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'https://platform.example.invalid/auth/realms/earthx', 's', 'user', true)"
    )
    conn.execute("INSERT INTO identity.audit (account_id, event) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'login')")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT 1 FROM public.earthx_job LIMIT 1")


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
        " VALUES ('short', 'https://x.invalid', 's', 'user', true)",
        "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
        " VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'https://x.invalid', 's', 'admin', true)",
        "INSERT INTO identity.audit (event) VALUES ('login')",
        "INSERT INTO identity.audit (account_id, event) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'account_deleted')",
        "INSERT INTO identity.audit (account_id, event) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'key_seen')",
        "INSERT INTO identity.deletion (subject_hash) VALUES ('\\x00')",
        "INSERT INTO identity.notice (kind, key_hash) VALUES ('free_text', sha256('x'))",
        "INSERT INTO identity.login (login_hash, state, nonce, verifier, return_to, expires_at)"
        " VALUES (sha256('x'), repeat('a', 43), repeat('a', 43), repeat('a', 43), 'https://elsewhere', now())",
    ],
)
def test_the_tables_refuse_what_they_must_not_hold(conn: psycopg.Connection, sql: str) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(sql)


def test_a_session_lives_at_most_30_days(conn: psycopg.Connection) -> None:
    conn.execute(
        "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
        " VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'https://x.invalid', 's', 'user', true)"
    )
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO identity.session (session_hash, account_id, auth_time, expires_at)"
            " VALUES (sha256('x'), 'AAAAAAAAAAAAAAAAAAAAAA', now(), now() + interval '31 days')"
        )


def test_no_column_holds_an_email_a_name_or_an_address() -> None:
    sql = (MIGRATIONS_DIR / "051_identity.sql").read_text(encoding="utf-8").lower()
    body = sql.split("create schema", 1)[1]
    for word in ("email ", "email text", "name text", "ip ", "inet"):
        assert word not in body, word


# --- The users' keys (migration 059; M5-45 plan §2.1) -----------------------------------------------------------------

_KEY = (
    "INSERT INTO identity.user_key (account_id, provider, kind, sealed, nonce, salt, key_version, status)"
    " VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'example', 's3', decode(repeat('ab', 40), 'hex'),"
    " decode(repeat('00', 12), 'hex'), decode(repeat('00', 32), 'hex'), 1, 'unchecked')"
)


def test_the_keys_go_back_and_forth(conn: psycopg.Connection) -> None:
    """The way back drops the keys, the counted inputs and the audit rows of keys; the rest stays."""
    conn.execute(_ACCOUNT)
    conn.execute(_KEY)
    conn.execute("INSERT INTO identity.key_attempt (account_id) VALUES ('AAAAAAAAAAAAAAAAAAAAAA')")
    conn.execute(
        "INSERT INTO identity.audit (account_id, event, provider) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'key_stored',"
        " 'example')"
    )
    conn.execute("INSERT INTO identity.audit (account_id, event) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'login')")
    _down(conn, "068_account_browser_tag.sql")
    _down(conn, "067_keyed_runs.sql")
    _down(conn, "065_key_confirmation.sql")
    _down(conn, "060_key_check_tried.sql")
    _down(conn, "059_user_keys.sql")
    assert conn.execute("SELECT to_regclass('identity.user_key'), to_regclass('identity.key_attempt')").fetchone() == (
        None, None
    )
    assert conn.execute("SELECT event FROM identity.audit" + _OURS).fetchall() == [("login",)]
    assert apply_migrations(conn) == ("059", "060", "065", "067", "068")
    conn.execute(_KEY)
    conn.execute("SET ROLE earthx_identity")
    assert conn.execute("SELECT count(*) FROM identity.user_key" + _OURS).fetchone() == (1,)
    conn.execute("DELETE FROM identity.user_key" + _OURS)


def test_a_key_goes_with_its_account(conn: psycopg.Connection) -> None:
    conn.execute(_ACCOUNT)
    conn.execute(_KEY)
    conn.execute("INSERT INTO identity.key_attempt (account_id) VALUES ('AAAAAAAAAAAAAAAAAAAAAA')")
    conn.execute("DELETE FROM identity.account")
    assert conn.execute("SELECT (SELECT count(*) FROM identity.user_key), (SELECT count(*) FROM identity.key_attempt)"
                        ).fetchone() == (0, 0)


@pytest.mark.parametrize(
    "change",
    [
        "provider = 'Example'",
        "kind = 'clms'",
        "sealed = decode('00', 'hex')",
        "sealed = decode(repeat('ab', 2065), 'hex')",
        "nonce = decode('00', 'hex')",
        "salt = decode('00', 'hex')",
        "key_version = 0",
        "status = 'none'",
        "status = 'valid'",
        "checked_at = now()",
        # An account no test makes.
        "provider = 'other', account_id = 'ZZZZZZZZZZZZZZZZZZZZZZ'",
    ],
)
def test_a_key_row_refuses_what_it_must_not_hold(conn: psycopg.Connection, change: str) -> None:
    conn.execute(_ACCOUNT)
    conn.execute(_KEY)
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation)):
        conn.execute(f"UPDATE identity.user_key SET {change}" + _OURS)


@pytest.mark.parametrize(
    ("event", "provider"),
    [("key_stored", None), ("key_removed", None), ("key_rejected", None), ("login", "example"),
     ("key_stored", "Not-A-Provider")],
)
def test_the_audit_names_a_provider_exactly_for_the_events_of_keys(conn: psycopg.Connection, event, provider) -> None:
    conn.execute(_ACCOUNT)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO identity.audit (account_id, event, provider) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', %s, %s)",
            (event, provider),
        )


@pytest.mark.parametrize(
    ("event", "code"),
    [("key_stored", "SignatureDoesNotMatch"), ("key_removed", "InvalidAccessKeyId"), ("key_rejected", "AccessDenied"),
     ("key_rejected", "signaturedoesnotmatch"), ("key_rejected", "")],
)
def test_the_audit_names_a_code_only_for_a_rejection_and_only_one_of_two(conn: psycopg.Connection, event, code) -> None:
    """Migration 065 (M5-47 plan §3.11): the S3 code that led to ``key_rejected``, nothing else of an answer."""
    conn.execute(_ACCOUNT)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO identity.audit (account_id, event, provider, code)"
            " VALUES ('AAAAAAAAAAAAAAAAAAAAAA', %s, 'example', %s)",
            (event, code),
        )


@pytest.mark.parametrize("code", ["SignatureDoesNotMatch", "InvalidAccessKeyId", None])
def test_a_rejection_names_its_code_or_none(conn: psycopg.Connection, code) -> None:
    conn.execute(_ACCOUNT)
    conn.execute(
        "INSERT INTO identity.audit (account_id, event, provider, code)"
        " VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'key_rejected', 'example', %s)",
        (code,),
    )
    assert conn.execute("SELECT code FROM identity.audit" + _OURS).fetchone() == (code,)


@pytest.mark.parametrize(
    "change", ["rejections = 1", "rejected_since = now()", "rejections = -1, rejected_since = now()",
               "rejections = 1001, rejected_since = now()"]
)
def test_the_rejections_of_a_key_count_from_a_moment(conn: psycopg.Connection, change: str) -> None:
    conn.execute(_ACCOUNT)
    conn.execute(_KEY)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(f"UPDATE identity.user_key SET {change}" + _OURS)


def test_the_way_back_of_the_confirmation_keeps_the_keys_and_the_audit(conn: psycopg.Connection) -> None:
    conn.execute(_ACCOUNT)
    conn.execute(_KEY)
    conn.execute("UPDATE identity.user_key SET rejections = 2, rejected_since = now(), unknown_since = now()" + _OURS)
    conn.execute(
        "INSERT INTO identity.audit (account_id, event, provider, code)"
        " VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'key_rejected', 'example', 'SignatureDoesNotMatch')"
    )
    _down(conn, "068_account_browser_tag.sql")
    _down(conn, "067_keyed_runs.sql")
    _down(conn, "065_key_confirmation.sql")
    assert conn.execute("SELECT count(*) FROM identity.user_key" + _OURS).fetchone() == (1,)
    assert conn.execute("SELECT event, provider FROM identity.audit" + _OURS).fetchall() == [("key_rejected", "example")]
    assert apply_migrations(conn) == ("065", "067", "068")
    assert conn.execute("SELECT rejections, rejected_since, unknown_since FROM identity.user_key" + _OURS).fetchone() == (
        0, None, None
    )


def test_no_column_of_the_keys_holds_an_address_a_browser_or_an_area() -> None:
    sql = (MIGRATIONS_DIR / "059_user_keys.sql").read_text(encoding="utf-8").lower()
    body = sql.split("create table", 1)[1]
    for word in ("ip ", "inet", "agent", "aoi", "geometry", "email", "hash"):
        assert word not in body, word


def test_the_keyed_runs_go_back_and_forth(conn: psycopg.Connection) -> None:
    """Migration 067 (M5-48): the way back drops the columns of keyed runs and the rows of `key_used`, the rest stays."""
    conn.execute(_ACCOUNT)
    conn.execute(
        "INSERT INTO identity.audit (account_id, event, provider) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'key_used', 'example')"
    )
    conn.execute("INSERT INTO identity.audit (account_id, event) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'login')")
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("INSERT INTO identity.audit (account_id, event) VALUES ('AAAAAAAAAAAAAAAAAAAAAA', 'key_used')")
    _down(conn, "068_account_browser_tag.sql")
    _down(conn, "067_keyed_runs.sql")
    assert conn.execute("SELECT event FROM identity.audit" + _OURS).fetchall() == [("login",)]
    columns = "SELECT count(*) FROM information_schema.columns WHERE table_name = 'earthx_run' AND column_name LIKE 'key_%'"
    assert conn.execute(columns).fetchone() == (0,)
    assert apply_migrations(conn) == ("067", "068")
    assert conn.execute(columns).fetchone() == (6,)


def test_the_browser_tag_goes_back_and_forth(conn: psycopg.Connection) -> None:
    """Migration 068 (M6-39 PR 2): every account has a random tag of its own, also one made before; the way back drops it."""
    conn.execute(_ACCOUNT)
    conn.execute(
        "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
        " VALUES ('BBBBBBBBBBBBBBBBBBBBBB', 'https://platform.example.invalid/auth/realms/earthx', 't', 'user', true)"
    )
    two = " WHERE account_id IN ('AAAAAAAAAAAAAAAAAAAAAA', 'BBBBBBBBBBBBBBBBBBBBBB')"
    tags = [row[0] for row in conn.execute("SELECT browser_tag FROM identity.account" + two).fetchall()]
    assert len(tags) == 2 and len(set(tags)) == 2
    assert all(len(tag) == 32 and tag not in ("s", "t") and "A" not in tag for tag in tags)
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("UPDATE identity.account SET browser_tag = 'someone@example.invalid'" + _OURS)
    _down(conn, "068_account_browser_tag.sql")
    column = "SELECT count(*) FROM information_schema.columns WHERE table_name = 'account' AND column_name = 'browser_tag'"
    assert conn.execute(column).fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM identity.account" + two).fetchone() == (2,)
    assert apply_migrations(conn) == ("068",)
    assert conn.execute("SELECT count(DISTINCT browser_tag) FROM identity.account" + two).fetchone() == (2,)


@pytest.mark.parametrize(
    "values",
    [
        "key_owner = 'AAAAAAAAAAAAAAAAAAAAAA'",
        "key_provider = 'example', key_grant = '\\x00'::bytea, key_grant_until = now()",
        "key_provider = 'example', key_grant = decode(repeat('00', 32), 'hex')",
        "key_provider = 'example', key_ticket_sha = decode(repeat('00', 32), 'hex')",
        "key_provider = 'Example'",
    ],
)
def test_a_keyed_run_holds_together(conn: psycopg.Connection, values: str) -> None:
    """An owner without a provider, a grant without its term or of the wrong length, a ticket without a grant: refused."""
    conn.execute("INSERT INTO public.earthx_recipe (recipe_id, body) VALUES ('keyed-schema-test-000', '{}'::jsonb)")
    run = conn.execute(
        "INSERT INTO public.earthx_run (cache_key, cacheable, recipe_id, status, hosts, max_seconds, expires_at)"
        " VALUES ('keyed-schema-test', false, 'keyed-schema-test-000', 'accepted', '{}', 600, now()) RETURNING run_id"
    ).fetchone()
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute(f"UPDATE public.earthx_run SET {values} WHERE run_id = %s", (run[0],))
