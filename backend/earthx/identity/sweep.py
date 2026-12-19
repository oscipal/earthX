"""The upkeep of the accounts (plan §3.7; adr/0043 §7.1, §7.3; M6-17a §8): once a day, and every few minutes the
notice to the previous address (F14, I15), the end of logins that never came back (plan §4.4b) and the term of the
users' keys (M5-45). Each part counts what it did and what failed; a failure at the IdP or the relay stops neither the
part nor the round. The lines carry numbers only.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import UTC, datetime, timedelta

from earthx.identity import store
from earthx.identity.accounts import Accounts
from earthx.identity.admin import User
from earthx.identity.idp_client import IdpError
from earthx.identity.mailer import MailError

LOGGER = logging.getLogger("earthx.identity.sweep")

UNVERIFIED = timedelta(days=7)
DORMANT = timedelta(days=730)
WARNING_AHEAD = timedelta(days=30)
# The events of the realm are asked for by day; two days back so that the turn of a day loses none.
EVENTS_BACK = timedelta(days=2)


async def daily(accounts: Accounts, now: datetime | None = None) -> Counter[str]:
    moment = now or datetime.now(UTC)
    counts: Counter[str] = Counter()
    async with accounts.pool.connection() as conn:
        counts.update({f"expired_{name}": n for name, n in (await store.expire(conn)).items()})
        unfinished = await store.accounts_being_deleted(conn)
        restored = await store.accounts_on_the_list(conn)
        pending = await store.pending_idp_deletions(conn)
    for account_id, _ in [*unfinished, *restored]:
        counts["deleted_again" if await accounts.delete_account(account_id) else "idp_failed"] += 1
    for subject in pending:
        counts["idp_deleted_later" if await accounts.delete_in_idp(subject) else "idp_failed"] += 1
    try:
        users = [user async for user in accounts.admin.users()]
    except IdpError:
        counts["idp_failed"] += 1
        users = []
    await _users(accounts, users, moment, counts)
    LOGGER.info("account sweep", extra={"counts": dict(sorted(counts.items()))})
    return counts


async def _users(accounts: Accounts, users: list[User], moment: datetime, counts: Counter[str]) -> None:
    async with accounts.pool.connection() as conn:
        known = await store.last_logins(conn)
        listed = await store.deleted_subjects(conn, [user.subject for user in users])
    for user in users:
        try:
            if user.subject in listed:
                # A restore of the IdP's database brought back a user that was deleted (A12).
                counts["deleted_again" if await accounts.delete_in_idp(user.subject) else "idp_failed"] += 1
            elif not user.email_verified and moment - user.created_at > UNVERIFIED:
                # Signed in once without a confirmed address: the whole way of §3.6, so no account stays behind.
                if user.subject in known:
                    done = await accounts.delete_account(known[user.subject][0])
                else:
                    await accounts.admin.delete_user(user.subject)
                    done = True
                counts["unverified_deleted" if done else "idp_failed"] += 1
            else:
                await _dormant(accounts, user, known.get(user.subject), moment, counts)
        except IdpError:
            counts["idp_failed"] += 1
        except MailError:
            counts["mail_failed"] += 1


async def _dormant(
    accounts: Accounts,
    user: User,
    known: tuple[str, datetime] | None,
    moment: datetime,
    counts: Counter[str],
) -> None:
    """Warn 30 days ahead, delete after 24 months and at least 30 days after the warning; never without a warning."""
    last_seen = known[1] if known is not None else user.created_at
    if moment - last_seen < DORMANT - WARNING_AHEAD:
        return
    async with accounts.pool.connection() as conn:
        warned = await store.warned_at(conn, user.subject)
        if warned is None:
            if accounts.mailer is None or user.email is None:
                counts["dormant_not_warned"] += 1
            elif await accounts.send(conn, "dormant_warning", user.subject, user.email):
                counts["dormant_warned"] += 1
            return
    if moment - last_seen < DORMANT or moment - warned < WARNING_AHEAD:
        return
    if known is not None:
        done = await accounts.delete_account(known[0])
    else:
        async with accounts.pool.connection() as conn:
            await store.list_deleted_subject(conn, user.subject)
        await accounts.admin.delete_user(user.subject)
        done = True
    counts["dormant_deleted" if done else "idp_failed"] += 1


async def logins(accounts: Accounts) -> Counter[str]:
    """Logins that were started and never finished go within one round of their end (plan §4.4b)."""
    async with accounts.pool.connection() as conn:
        counts = Counter({"expired_logins": await store.expire_logins(conn)})
    if counts["expired_logins"]:
        LOGGER.info("expired logins", extra={"counts": dict(counts)})
    return +counts


async def keys(accounts: Accounts) -> Counter[str]:
    """Keys of an older version of the instance key sealed again under the current one, then keys past their day, keys
    of a version the file no longer has, and the counted inputs older than an hour (M5-45 plan §2.5, §3.2): every
    round, numbers only in the log."""
    counts: Counter[str] = Counter()
    versions = None
    if accounts.user_keys is not None:
        counts.update(await accounts.user_keys.reseal())
        versions = sorted(accounts.user_keys.instance.keys)
    async with accounts.pool.connection() as conn:
        counts.update(await store.expire_keys(conn, versions=versions))
    if +counts:
        LOGGER.info("expired keys", extra={"counts": dict(sorted((+counts).items()))})
    return +counts


async def notices(accounts: Accounts, now: datetime | None = None) -> Counter[str]:
    """The notice to the previous address after „change email“ (F14 = 1), once per event of the realm."""
    counts: Counter[str] = Counter()
    if accounts.mailer is None:
        return counts
    moment = now or datetime.now(UTC)
    try:
        changes = await accounts.admin.email_changes(moment - EVENTS_BACK)
    except IdpError:
        counts["idp_failed"] += 1
        changes = []
    async with accounts.pool.connection() as conn:
        for change in changes:
            try:
                if await accounts.send(conn, "email_changed", change.event_key, change.previous_email):
                    counts["notified"] += 1
            except MailError:
                counts["mail_failed"] += 1
    if counts:
        LOGGER.info("email change notices", extra={"counts": dict(sorted(counts.items()))})
    return counts
