"""SQL on the schema `identity` (migration 051; plan §3.2, §3.6, §3.7), over a connection of the role
`earthx_identity`. Every function takes an open connection and leaves the transaction to the caller, except where a
step of the way of deletion must be one transaction of its own (:func:`finish_deletion`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from psycopg import AsyncConnection

from earthx.identity.sessions import IDLE, TOUCH_EVERY, Session, digest
from earthx.identity.user_keys import Sealed

AUDIT_DAYS = 90
# How long the mark of a sent notice to an old address is kept: longer than the realm keeps its events (7 days).
NOTICE_DAYS = 30


@dataclass(frozen=True)
class Login:
    state: str
    nonce: str
    verifier: str
    return_to: str
    action: str | None
    fresh: bool
    retried: bool


@dataclass(frozen=True)
class Account:
    account_id: str
    subject: str
    role: str
    email_verified: bool
    created_at: datetime
    last_login_at: datetime
    terms_version: str | None = None
    terms_accepted_at: datetime | None = None
    browser_tag: str | None = None


# --- Login ------------------------------------------------------------------------------------------------------------


async def put_login(conn: AsyncConnection, login_hash: bytes, login: Login, expires_at: datetime) -> None:
    await conn.execute(
        "INSERT INTO identity.login (login_hash, state, nonce, verifier, return_to, action, fresh, retried, expires_at)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (login_hash, login.state, login.nonce, login.verifier, login.return_to, login.action, login.fresh,
         login.retried, expires_at),
    )


async def take_login(conn: AsyncConnection, login_hash: bytes) -> Login | None:
    """The login under way, once: it is gone after this call, whatever the callback then finds."""
    row = await (
        await conn.execute(
            "DELETE FROM identity.login WHERE login_hash = %s"
            " RETURNING state, nonce, verifier, return_to, action, fresh, retried, expires_at > now()",
            (login_hash,),
        )
    ).fetchone()
    if row is None or not row[7]:
        return None
    return Login(*row[:7])


# --- Account and session ----------------------------------------------------------------------------------------------


async def sign_in(
    conn: AsyncConnection, *, account_id: str, issuer: str, subject: str, role: str, email_verified: bool
) -> tuple[Account, bool] | None:
    """The account of ``(issuer, subject)``, made at its first login, with role and confirmation set again; ``None`` while
    it is being deleted. The second value says whether it was made now."""
    row = await (
        await conn.execute(
            "INSERT INTO identity.account (account_id, issuer, subject, role, email_verified)"
            " VALUES (%s, %s, %s, %s, %s)"
            " ON CONFLICT (issuer, subject) DO UPDATE"
            " SET role = excluded.role, email_verified = excluded.email_verified, last_login_at = now()"
            " WHERE identity.account.state = 'active'"
            " RETURNING account_id, subject, role, email_verified, created_at, last_login_at, xmax = 0",
            (account_id, issuer, subject, role, email_verified),
        )
    ).fetchone()
    if row is None:
        return None
    return Account(*row[:6]), row[6]


async def open_session(
    conn: AsyncConnection,
    *,
    session_hash: bytes,
    account_id: str,
    auth_time: datetime,
    idp_session: str | None,
    lifetime_days: int,
) -> None:
    await conn.execute(
        "INSERT INTO identity.session (session_hash, account_id, auth_time, idp_session, expires_at)"
        " VALUES (%s, %s, %s, %s, now() + make_interval(days => %s))",
        (session_hash, account_id, auth_time, idp_session, lifetime_days),
    )


async def read_session(conn: AsyncConnection, session_hash: bytes) -> Session | None:
    """The session if it is neither past its end nor idle too long, and its account is active."""
    row = await (
        await conn.execute(
            "SELECT s.session_hash, s.account_id, a.subject, a.role, a.email_verified, s.auth_time, s.last_seen_at,"
            " s.expires_at, a.terms_version FROM identity.session s JOIN identity.account a USING (account_id)"
            " WHERE s.session_hash = %s AND s.expires_at > now() AND s.last_seen_at > now() - %s"
            " AND a.state = 'active'",
            (session_hash, IDLE),
        )
    ).fetchone()
    return Session(*row) if row is not None else None


async def touch_session(conn: AsyncConnection, session_hash: bytes) -> None:
    """Marks the use, at most every :data:`~earthx.identity.sessions.TOUCH_EVERY`, so a page with many calls writes once."""
    await conn.execute(
        "UPDATE identity.session SET last_seen_at = now() WHERE session_hash = %s AND last_seen_at < now() - %s",
        (session_hash, TOUCH_EVERY),
    )


async def close_session(conn: AsyncConnection, session_hash: bytes) -> tuple[str, str | None] | None:
    """Deletes the session; its account and the session of the IdP, to end that one too (A13)."""
    row = await (
        await conn.execute(
            "DELETE FROM identity.session WHERE session_hash = %s RETURNING account_id, idp_session", (session_hash,)
        )
    ).fetchone()
    return (row[0], row[1]) if row is not None else None


async def account(conn: AsyncConnection, account_id: str) -> Account | None:
    row = await (
        await conn.execute(
            "SELECT account_id, subject, role, email_verified, created_at, last_login_at, terms_version,"
            " terms_accepted_at, browser_tag FROM identity.account WHERE account_id = %s AND state = 'active'",
            (account_id,),
        )
    ).fetchone()
    return Account(*row) if row is not None else None


async def accept_terms(conn: AsyncConnection, account_id: str, version: str) -> bool:
    """Notes that the account accepted ``version`` of the terms of use now; ``False`` if it is not active."""
    row = await (
        await conn.execute(
            "UPDATE identity.account SET terms_version = %s, terms_accepted_at = now()"
            " WHERE account_id = %s AND state = 'active' RETURNING 1",
            (version, account_id),
        )
    ).fetchone()
    return row is not None


async def last_logins(conn: AsyncConnection) -> dict[str, tuple[str, datetime]]:
    """The internal ID and the last login per `sub`, for the sweep over the users of the IdP (§3.7)."""
    rows = await (
        await conn.execute("SELECT subject, account_id, last_login_at FROM identity.account WHERE state = 'active'")
    ).fetchall()
    return {subject: (account_id, at) for subject, account_id, at in rows}


# --- Audit ------------------------------------------------------------------------------------------------------------


async def audit(
    conn: AsyncConnection, account_id: str, event: str, provider: str | None = None, *, code: str | None = None
) -> None:
    """One event; ``provider`` only with the events of keys (migration 059), never anything of the key; ``code`` only
    with ``key_rejected``, the S3 code that led to it (migration 065)."""
    await conn.execute(
        "INSERT INTO identity.audit (account_id, event, provider, code) VALUES (%s, %s, %s, %s)",
        (account_id, event, provider, code),
    )


async def audit_rows(conn: AsyncConnection, account_id: str) -> list[tuple[datetime, str, str | None]]:
    return list(
        await (
            await conn.execute(
                "SELECT at, event, provider FROM identity.audit WHERE account_id = %s ORDER BY at, audit_id",
                (account_id,),
            )
        ).fetchall()
    )


# --- Keys of the users (migration 059; M5-45 plan §2) -----------------------------------------------------------------


@dataclass(frozen=True)
class KeyRow:
    provider: str
    kind: str
    sealed: Sealed
    status: str
    checked_at: datetime | None
    expires_at: datetime | None
    stored_at: datetime
    last_used_at: datetime
    #: When `api` last asked the provider, whatever came of it (migration 060; M5-46 plan §5, G5).
    check_tried_at: datetime | None = None
    #: Checks of a confirmed key that every attempt rejected, since when, and since when every attempt did not know it
    #: (migration 065; M5-47 plan §3.11).
    rejections: int = 0
    rejected_since: datetime | None = None
    unknown_since: datetime | None = None


_KEY_COLUMNS = (
    "provider, kind, sealed, nonce, salt, key_version, status, checked_at, expires_at, stored_at, last_used_at,"
    " check_tried_at, rejections, rejected_since, unknown_since"
)


def _key_row(row: tuple) -> KeyRow:
    provider, kind, sealed, nonce, salt, version, *rest = row
    return KeyRow(provider, kind, Sealed(bytes(sealed), bytes(nonce), bytes(salt), version), *rest)


async def key_rows(conn: AsyncConnection, account_id: str) -> list[KeyRow]:
    rows = await (
        await conn.execute(
            f"SELECT {_KEY_COLUMNS} FROM identity.user_key WHERE account_id = %s ORDER BY provider", (account_id,)
        )
    ).fetchall()
    return [_key_row(row) for row in rows]


async def put_key(
    conn: AsyncConnection,
    account_id: str,
    provider: str,
    kind: str,
    sealed: Sealed,
    *,
    status: str,
    checked_at: datetime | None,
    expires_at: datetime | None,
    tried_at: datetime | None = None,
) -> KeyRow:
    """Stores or replaces the one key of the account for ``provider``: one row per account and provider (F1 = 1). A
    key that was checked counts as tried at the same moment (M5-46, G5); one stored unconfirmed (``checked_at`` empty,
    M5-47 H22) as tried at ``tried_at``. A new key starts without rejections."""
    row = await (
        await conn.execute(
            "INSERT INTO identity.user_key (account_id, provider, kind, sealed, nonce, salt, key_version, status,"
            " checked_at, check_tried_at, expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (account_id, provider) DO UPDATE SET kind = excluded.kind, sealed = excluded.sealed,"
            " nonce = excluded.nonce, salt = excluded.salt, key_version = excluded.key_version,"
            " status = excluded.status, checked_at = excluded.checked_at, check_tried_at = excluded.check_tried_at,"
            " expires_at = excluded.expires_at, stored_at = now(), last_used_at = now(), rejections = 0,"
            " rejected_since = NULL, unknown_since = NULL"
            f" RETURNING {_KEY_COLUMNS}",
            (account_id, provider, kind, sealed.sealed, sealed.nonce, sealed.salt, sealed.version, status, checked_at,
             checked_at if tried_at is None else tried_at, expires_at),
        )
    ).fetchone()
    return _key_row(row)


async def claim_key_check(
    conn: AsyncConnection, account_id: str, provider: str, stored_at: datetime, every: timedelta
) -> bool:
    """Whether this caller may check the row stored at ``stored_at`` now: true at most once per ``every``, for one
    caller of all instances, since the try is set in the same statement (M5-46 plan §5, G5 = 1). A row replaced or
    removed meanwhile is not claimed."""
    claimed = await conn.execute(
        "UPDATE identity.user_key SET check_tried_at = now()"
        " WHERE account_id = %s AND provider = %s AND stored_at = %s"
        " AND (check_tried_at IS NULL OR check_tried_at <= now() - %s)",
        (account_id, provider, stored_at, every),
    )
    return claimed.rowcount > 0


async def mark_key_valid(conn: AsyncConnection, account_id: str, provider: str, stored_at: datetime) -> KeyRow | None:
    """The provider accepted the row stored at ``stored_at``: confirmed, and its rejections and its time of not being
    known are over (M5-47 plan §3.11); ``None`` if it was replaced or removed meanwhile."""
    row = await (
        await conn.execute(
            "UPDATE identity.user_key SET status = 'valid', checked_at = now(), rejections = 0, rejected_since = NULL,"
            " unknown_since = NULL"
            " WHERE account_id = %s AND provider = %s AND stored_at = %s"
            f" RETURNING {_KEY_COLUMNS}",
            (account_id, provider, stored_at),
        )
    ).fetchone()
    return None if row is None else _key_row(row)


async def note_key_rejection(
    conn: AsyncConnection, account_id: str, provider: str, stored_at: datetime
) -> KeyRow | None:
    """One more check of the row stored at ``stored_at`` whose every attempt rejected it (M5-47 H23); ``None`` if it
    was replaced or removed meanwhile."""
    row = await (
        await conn.execute(
            "UPDATE identity.user_key SET rejections = rejections + 1, rejected_since = coalesce(rejected_since, now())"
            " WHERE account_id = %s AND provider = %s AND stored_at = %s"
            f" RETURNING {_KEY_COLUMNS}",
            (account_id, provider, stored_at),
        )
    ).fetchone()
    return None if row is None else _key_row(row)


async def note_key_refused_in_use(
    conn: AsyncConnection, account_id: str, provider: str, stored_at: datetime, *, rejected: bool
) -> KeyRow | None:
    """A run read with the confirmed row stored at ``stored_at`` and the provider refused it (M5-48, Gesamtprobe J-K5):
    refused lately since the first time. A rejection counts as one at most, however many runs report it, so that only
    checks bring a key to :data:`~earthx.identity.keys.REJECTIONS` (H23); not known sets the time only. ``None`` if
    the row was replaced, removed or is no confirmed one."""
    change = (
        "rejections = greatest(rejections, 1), rejected_since = coalesce(rejected_since, now())"
        if rejected
        else "unknown_since = coalesce(unknown_since, now())"
    )
    row = await (
        await conn.execute(
            f"UPDATE identity.user_key SET {change}"
            " WHERE account_id = %s AND provider = %s AND stored_at = %s AND status = 'valid'"
            f" RETURNING {_KEY_COLUMNS}",
            (account_id, provider, stored_at),
        )
    ).fetchone()
    return None if row is None else _key_row(row)


async def note_key_unknown(conn: AsyncConnection, account_id: str, provider: str, stored_at: datetime) -> KeyRow | None:
    """Every attempt of a check did not know the row stored at ``stored_at`` (M5-47 H23): since when, kept from the
    first time; ``None`` if it was replaced or removed meanwhile."""
    row = await (
        await conn.execute(
            "UPDATE identity.user_key SET unknown_since = coalesce(unknown_since, now())"
            " WHERE account_id = %s AND provider = %s AND stored_at = %s"
            f" RETURNING {_KEY_COLUMNS}",
            (account_id, provider, stored_at),
        )
    ).fetchone()
    return None if row is None else _key_row(row)


async def drop_rejected_key(conn: AsyncConnection, account_id: str, provider: str, stored_at: datetime) -> bool:
    """The provider rejected the row stored at ``stored_at``: it goes (adr/0034 §6.3, Otto 19.12.2026), unless it was
    replaced or removed meanwhile."""
    deleted = await conn.execute(
        "DELETE FROM identity.user_key WHERE account_id = %s AND provider = %s AND stored_at = %s",
        (account_id, provider, stored_at),
    )
    return deleted.rowcount > 0


async def older_key_rows(
    conn: AsyncConnection, current: int, versions: list[int], after: tuple[str, str], limit: int
) -> list[tuple[str, KeyRow]]:
    """Up to ``limit`` rows after ``after`` (account, provider) sealed under a version older than ``current`` that the
    file still has (rotation, plan §3.2)."""
    rows = await (
        await conn.execute(
            f"SELECT account_id, {_KEY_COLUMNS} FROM identity.user_key"
            " WHERE key_version <> %s AND key_version = ANY(%s) AND (account_id, provider) > (%s, %s)"
            " ORDER BY account_id, provider LIMIT %s",
            (current, versions, *after, limit),
        )
    ).fetchall()
    return [(row[0], _key_row(row[1:])) for row in rows]


async def rewrap_key(conn: AsyncConnection, account_id: str, provider: str, old_version: int, sealed: Sealed) -> None:
    """The row sealed again under the current version of the instance key (rotation, plan §3.2), unless it changed."""
    await conn.execute(
        "UPDATE identity.user_key SET sealed = %s, nonce = %s, salt = %s, key_version = %s"
        " WHERE account_id = %s AND provider = %s AND key_version = %s",
        (sealed.sealed, sealed.nonce, sealed.salt, sealed.version, account_id, provider, old_version),
    )


async def drop_key(conn: AsyncConnection, account_id: str, provider: str) -> bool:
    deleted = await conn.execute(
        "DELETE FROM identity.user_key WHERE account_id = %s AND provider = %s", (account_id, provider)
    )
    return deleted.rowcount > 0


async def key_attempts(conn: AsyncConnection, account_id: str) -> tuple[int, datetime | None, int, datetime | None]:
    """The inputs of the last hour: of the account and its oldest, of all accounts and their oldest (plan §5)."""
    row = await (
        await conn.execute(
            "SELECT count(*) FILTER (WHERE account_id = %s), min(at) FILTER (WHERE account_id = %s), count(*), min(at)"
            " FROM identity.key_attempt WHERE at > now() - interval '1 hour'",
            (account_id, account_id),
        )
    ).fetchone()
    return row[0], row[1], row[2], row[3]


async def add_key_attempt(conn: AsyncConnection, account_id: str) -> None:
    await conn.execute("INSERT INTO identity.key_attempt (account_id) VALUES (%s)", (account_id,))


async def expire_keys(conn: AsyncConnection, *, versions: list[int] | None) -> dict[str, int]:
    """Keys past their end, keys of a version the file no longer has (only while keys are on, ``versions`` set), and
    the inputs older than an hour; counts only. A key without an end stays until it is removed (decision of
    2026-12-19)."""
    counts = {
        "keys_expired": (
            await conn.execute("DELETE FROM identity.user_key WHERE expires_at <= now()")
        ).rowcount,
        "key_attempts": (
            await conn.execute("DELETE FROM identity.key_attempt WHERE at <= now() - interval '1 hour'")
        ).rowcount,
    }
    if versions is not None:
        counts["keys_retired"] = (
            await conn.execute("DELETE FROM identity.user_key WHERE NOT key_version = ANY(%s)", (versions,))
        ).rowcount
    return counts


# --- Deletion (adr/0043 §7.3; plan §3.6) ------------------------------------------------------------------------------


async def start_deletion(conn: AsyncConnection, account_id: str) -> str | None:
    """Step 1: the account takes no request any more and every session of it is gone. Returns its `sub`."""
    row = await (
        await conn.execute(
            "UPDATE identity.account SET state = 'deleting' WHERE account_id = %s RETURNING subject", (account_id,)
        )
    ).fetchone()
    await conn.execute("DELETE FROM identity.session WHERE account_id = %s", (account_id,))
    await conn.execute("DELETE FROM identity.user_key WHERE account_id = %s", (account_id,))
    await conn.execute("DELETE FROM identity.key_attempt WHERE account_id = %s", (account_id,))
    return row[0] if row is not None else None


async def finish_deletion(conn: AsyncConnection, account_id: str, subject: str) -> None:
    """Step 3, in one transaction: the audit rows of the account go but one with the hash, the account goes, and the
    deletion list keeps the hashes and, until the IdP has deleted the user, the `sub`."""
    async with conn.transaction():
        await conn.execute("DELETE FROM identity.audit WHERE account_id = %s", (account_id,))
        await conn.execute(
            "INSERT INTO identity.audit (account_hash, event) VALUES (%s, 'account_deleted')", (digest(account_id),)
        )
        await conn.execute("DELETE FROM identity.account WHERE account_id = %s", (account_id,))
        await conn.execute(
            "INSERT INTO identity.deletion (subject_hash, account_hash, idp_subject_pending) VALUES (%s, %s, %s)"
            " ON CONFLICT (subject_hash) DO UPDATE SET idp_subject_pending = excluded.idp_subject_pending",
            (digest(subject), digest(account_id), subject),
        )


async def list_deleted_subject(conn: AsyncConnection, subject: str) -> None:
    """A user of the IdP without an account here that the sweep deleted (dormant): on the list as well, hash only."""
    await conn.execute(
        "INSERT INTO identity.deletion (subject_hash) VALUES (%s) ON CONFLICT (subject_hash) DO NOTHING",
        (digest(subject),),
    )


async def idp_deleted(conn: AsyncConnection, subject: str) -> None:
    """Step 4 done: the `sub` in clear goes from the list."""
    await conn.execute(
        "UPDATE identity.deletion SET idp_subject_pending = NULL WHERE subject_hash = %s", (digest(subject),)
    )


async def pending_idp_deletions(conn: AsyncConnection) -> list[str]:
    rows = await (
        await conn.execute("SELECT idp_subject_pending FROM identity.deletion WHERE idp_subject_pending IS NOT NULL")
    ).fetchall()
    return [row[0] for row in rows]


async def accounts_being_deleted(conn: AsyncConnection) -> list[tuple[str, str]]:
    rows = await (
        await conn.execute("SELECT account_id, subject FROM identity.account WHERE state = 'deleting'")
    ).fetchall()
    return [(row[0], row[1]) for row in rows]


async def deleted_subjects(conn: AsyncConnection, subjects: list[str]) -> set[str]:
    """Which of ``subjects`` the deletion list names: after a restore they are deleted again (§7.3, A12)."""
    if not subjects:
        return set()
    hashes = {digest(subject): subject for subject in subjects}
    rows = await (
        await conn.execute(
            "SELECT subject_hash FROM identity.deletion WHERE subject_hash = ANY(%s)", (list(hashes),)
        )
    ).fetchall()
    return {hashes[bytes(row[0])] for row in rows}


async def accounts_on_the_list(conn: AsyncConnection) -> list[tuple[str, str]]:
    """Accounts here whose `sub` the deletion list names: a restore brought them back."""
    rows = await (
        await conn.execute(
            "SELECT a.account_id, a.subject FROM identity.account a"
            " JOIN identity.deletion d ON d.subject_hash = sha256(convert_to(a.subject, 'UTF8'))"
        )
    ).fetchall()
    return [(row[0], row[1]) for row in rows]


# --- Notices (I15) ----------------------------------------------------------------------------------------------------


async def notice_sent(conn: AsyncConnection, kind: str, key: str) -> bool:
    row = await (
        await conn.execute(
            "SELECT 1 FROM identity.notice WHERE kind = %s AND key_hash = %s", (kind, digest(key))
        )
    ).fetchone()
    return row is not None


async def mark_notice(conn: AsyncConnection, kind: str, key: str) -> None:
    """The mail went out; ``sent_at`` is the moment of the warning that the deletion waits 30 days after."""
    await conn.execute(
        "INSERT INTO identity.notice (kind, key_hash) VALUES (%s, %s) ON CONFLICT DO NOTHING", (kind, digest(key))
    )


async def drop_notice(conn: AsyncConnection, kind: str, key: str) -> None:
    await conn.execute("DELETE FROM identity.notice WHERE kind = %s AND key_hash = %s", (kind, digest(key)))


async def warned_at(conn: AsyncConnection, subject: str) -> datetime | None:
    row = await (
        await conn.execute(
            "SELECT sent_at FROM identity.notice WHERE kind = 'dormant_warning' AND key_hash = %s", (digest(subject),)
        )
    ).fetchone()
    return row[0] if row is not None else None


# --- Upkeep -----------------------------------------------------------------------------------------------------------


async def expire_logins(conn: AsyncConnection) -> int:
    """Logins past their 10 minutes that never came back (plan §4.4b): every round, not only once a day."""
    return (await conn.execute("DELETE FROM identity.login WHERE expires_at <= now()")).rowcount


async def expire(conn: AsyncConnection) -> dict[str, int]:
    """Sessions past their end, audit rows over 90 days, marks of old notices (§3.7); counts only."""
    counts = {}
    for name, sql, values in (
        ("sessions", "DELETE FROM identity.session WHERE expires_at <= now() OR last_seen_at <= now() - %s", (IDLE,)),
        ("audit", "DELETE FROM identity.audit WHERE at < now() - make_interval(days => %s)", (AUDIT_DAYS,)),
        (
            "notices",
            "DELETE FROM identity.notice WHERE kind = 'email_changed' AND sent_at < now() - make_interval(days => %s)",
            (NOTICE_DAYS,),
        ),
    ):
        counts[name] = (await conn.execute(sql, values)).rowcount
    return counts
