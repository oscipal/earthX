"""What the routes under `/account` do, without HTTP (plan §3.3, §3.6, §3.8): sign in through the IdP, the session,
the account page, the export and the deletion. `api` holds one :class:`Accounts` per process and turns its answers
into responses; it hands the step of `jobs` in the deletion over as a function (PR 2), since `identity` imports
nothing of the platform.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from earthx.identity import keys, oidc, store
from earthx.identity.admin import Admin
from earthx.identity.config import IdentityConfig
from earthx.identity.idp_client import IdpClient, IdpError
from earthx.identity.mailer import Mailer
from earthx.identity.sessions import (
    FRESH_LOGIN,
    LIFETIME,
    LOGIN_LIFETIME,
    Session,
    SessionCache,
    digest,
    new_account_id,
    new_secret,
    plausible,
)

LOGGER = logging.getLogger("earthx.identity.accounts")

KEYS_SECONDS = 600.0
# The one error of the IdP after which the callback starts the login once more (M6-17a §8): the login page sat open
# longer than its session in the IdP.
RETRY_ERROR = ("temporarily_unavailable", "authentication_expired")

#: Removes what `jobs` keeps of an account (PR 2); called with the internal ID before the account itself goes.
JobsStep = Callable[[str], Awaitable[None]]


class TermsRefused(Exception):
    """A consent that is not taken: ``asked`` is false when no terms are asked for, true when the version is another."""

    def __init__(self, *, asked: bool) -> None:
        super().__init__("another version" if asked else "no terms to accept")
        self.asked = asked


class LoginRefused(Exception):
    """The login does not end in a session. ``reason`` is a fixed word for the error page and the log."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class LoginStart:
    login_id: str
    location: str


@dataclass(frozen=True)
class LoginEnd:
    session_id: str | None
    location: str


def safe_return_to(value: str | None) -> str:
    """A relative path of this origin, else ``/`` (T15): no scheme, no ``//``, no backslash, no control character."""
    if not value or len(value) > 512 or not value.startswith("/") or value.startswith("//"):
        return "/"
    if "\\" in value or any(ord(c) < 0x20 or ord(c) == 0x7F for c in value) or "/../" in f"{value}/":
        return "/"
    return value


class Accounts:
    def __init__(
        self,
        config: IdentityConfig,
        pool: AsyncConnectionPool,
        client: IdpClient,
        *,
        mailer: Mailer | None = None,
        jobs_step: JobsStep | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.pool = pool
        self.client = client
        self.admin = Admin(client, config)
        self.mailer = mailer
        self.jobs_step = jobs_step
        self.cache = SessionCache()
        self._clock = clock
        self._keys: Mapping[str, Any] | None = None
        self._keys_at = 0.0
        #: The keys of the users (M5-45), only with the instance key S29; ``None``: `/keys` answers ``404``.
        self.user_keys = keys.Keys(config.user_keys, pool) if config.user_keys is not None else None

    # --- Sign in ------------------------------------------------------------------------------------------------------

    async def begin_login(
        self, return_to: str | None, *, fresh: bool = False, action: str | None = None, retried: bool = False
    ) -> LoginStart:
        if not oidc.valid_action(action):
            raise LoginRefused("unknown action")
        login_id, state, nonce, verifier = new_secret(), new_secret(), new_secret(), new_secret()
        login = store.Login(state, nonce, verifier, safe_return_to(return_to), action, fresh, retried)
        async with self.pool.connection() as conn:
            await store.put_login(conn, digest(login_id), login, datetime.now(UTC) + LOGIN_LIFETIME)
        location = oidc.authorization_url(
            self.config, state=state, nonce=nonce, verifier=verifier, fresh=fresh, action=action
        )
        return LoginStart(login_id, location)

    async def finish_login(
        self, login_id: str | None, query: Mapping[str, str], previous_session_id: str | None = None
    ) -> LoginEnd | LoginStart:
        """The callback. Returns the session to set and where to go, or a new :class:`LoginStart` after the one error
        that is retried once; anything else is :class:`LoginRefused`. A session the browser still had ends here: every
        login gets a new ID (session fixation, adr/0043 §7.1)."""
        if not plausible(login_id):
            raise LoginRefused("no login under way")
        async with self.pool.connection() as conn:
            login = await store.take_login(conn, digest(login_id))
        if login is None:
            raise LoginRefused("no login under way")
        state = query.get("state", "")
        if not _same(state, login.state):
            raise LoginRefused("state does not match")
        if "error" in query:
            if (query.get("error"), query.get("error_description")) == RETRY_ERROR and not login.retried:
                return await self.begin_login(login.return_to, fresh=login.fresh, action=login.action, retried=True)
            # A cancelled action of the account page (kc_action) comes back as an error too: no new session then.
            if login.action is not None and query.get("error") in ("access_denied", "temporarily_unavailable"):
                return LoginEnd(None, login.return_to)
            raise LoginRefused("the IdP answered with an error")
        code = query.get("code", "")
        if not code or len(code) > 2048:
            raise LoginRefused("no code")
        try:
            token = await oidc.exchange_code(self.client, self.config, code=code, verifier=login.verifier)
            try:
                claims = oidc.verify_id_token(
                    token, await self._realm_keys(), issuer=self.config.issuer, nonce=login.nonce
                )
            except oidc.UnknownKeyError:
                # A new key of the realm (rotation): read the keys once more, at most once per sign-in.
                self._keys = None
                claims = oidc.verify_id_token(
                    token, await self._realm_keys(), issuer=self.config.issuer, nonce=login.nonce
                )
        except IdpError as error:
            LOGGER.warning("login failed at the IdP", extra={"step": error.kind, "status": error.status})
            raise LoginRefused("the IdP could not be reached") from None
        except oidc.TokenError as error:
            LOGGER.warning("login refused: id_token", extra={"check": str(error)})
            raise LoginRefused("the answer of the IdP was not accepted") from None
        if login.fresh and datetime.now(UTC) - claims.auth_time > FRESH_LOGIN:
            raise LoginRefused("the sign-in is not fresh")
        if not self.config.may_log_in(claims.subject):
            LOGGER.info("login refused: account not enabled")
            raise LoginRefused("account not enabled")
        role, half = oidc.role_of(claims, self.config.operators)
        if half:
            LOGGER.warning("operator needs both the list and the realm role; signed in as user")
        session_id = new_secret()
        async with self.pool.connection() as conn, conn.transaction():
            if await store.deleted_subjects(conn, [claims.subject]):
                raise LoginRefused("account deleted")
            signed_in = await store.sign_in(
                conn,
                account_id=new_account_id(),
                issuer=self.config.issuer,
                subject=claims.subject,
                role=role,
                email_verified=claims.email_verified,
            )
            if signed_in is None:
                raise LoginRefused("account being deleted")
            account, created = signed_in
            await store.open_session(
                conn,
                session_hash=digest(session_id),
                account_id=account.account_id,
                auth_time=claims.auth_time,
                idp_session=claims.idp_session,
                lifetime_days=LIFETIME.days,
            )
            await store.drop_notice(conn, "dormant_warning", claims.subject)
            if plausible(previous_session_id):
                await store.close_session(conn, digest(previous_session_id))
                self.cache.forget(digest(previous_session_id))
            if created:
                await store.audit(conn, account.account_id, "account_created")
            await store.audit(conn, account.account_id, "login")
        return LoginEnd(session_id, login.return_to)

    async def _realm_keys(self) -> Mapping[str, Any]:
        if self._keys is None or self._clock() - self._keys_at > KEYS_SECONDS:
            self._keys = await oidc.realm_keys(self.client)
            self._keys_at = self._clock()
        return self._keys

    # --- Session ------------------------------------------------------------------------------------------------------

    async def session(self, session_id: str | None) -> Session | None:
        if not plausible(session_id):
            return None
        session_hash = digest(session_id)
        cached = self.cache.get(session_hash)
        if cached is not None:
            return cached
        async with self.pool.connection() as conn:
            found = await store.read_session(conn, session_hash)
            if found is not None:
                await store.touch_session(conn, session_hash)
        if found is None:
            return None
        found = self._as_configured(found)
        if found is not None:
            self.cache.put(found)
        return found

    def _as_configured(self, session: Session) -> Session | None:
        """The lists of the configuration as they are now, not as they were at the sign-in: an account taken off
        EARTHX_ACCOUNTS has no session, one taken off EARTHX_OPERATORS is a user again (A6, A14)."""
        if not self.config.may_log_in(session.subject):
            return None
        if session.role == oidc.OPERATOR_ROLE and session.subject not in self.config.operators:
            return replace(session, role="user")
        return session

    async def logout(self, session_id: str | None) -> None:
        if not plausible(session_id):
            return
        session_hash = digest(session_id)
        self.cache.forget(session_hash)
        async with self.pool.connection() as conn, conn.transaction():
            closed = await store.close_session(conn, session_hash)
            if closed is not None:
                await store.audit(conn, closed[0], "logout")
        if closed is not None and closed[1] is not None:
            try:
                await self.admin.end_session(closed[1])
            except IdpError as error:
                # The session of the IdP runs out after 30 min without use anyway (adr/0043 §7.1).
                LOGGER.warning("the session in the IdP was not ended", extra={"status": error.status})

    # --- Terms of use (T4) ----------------------------------------------------------------------------------------------

    def terms_accepted(self, session: Session) -> bool:
        """Whether the account may act: no version is asked for, or it accepted the one asked for now."""
        return not self.config.terms_version or session.terms_version == self.config.terms_version

    async def accept_terms(self, session: Session, version: str) -> None:
        """Notes the consent to ``version``, which must be the version asked for now (:class:`TermsRefused`)."""
        if not self.config.terms_version:
            raise TermsRefused(asked=False)
        if not _same(version, self.config.terms_version):
            raise TermsRefused(asked=True)
        async with self.pool.connection() as conn, conn.transaction():
            if not await store.accept_terms(conn, session.account_id, version):
                raise LoginRefused("account gone")
            await store.audit(conn, session.account_id, "terms_accepted")
        self.cache.forget_account(session.account_id)

    def _terms(self, account: store.Account) -> dict[str, Any] | None:
        if not self.config.terms_version:
            return None
        return {"version": self.config.terms_version, "accepted": account.terms_version == self.config.terms_version}

    # --- Account page, export -----------------------------------------------------------------------------------------

    async def profile(self, session: Session) -> dict[str, Any]:
        async with self.pool.connection() as conn:
            account = await store.account(conn, session.account_id)
        if account is None:
            raise LoginRefused("account gone")
        user = await self.admin.user(account.subject)
        passkeys = await self.admin.passkeys(account.subject)
        login = "/account/login?return_to=/account&action="
        document: dict[str, Any] = {
            "role": session.role,
            "email": user.email if user else None,
            "email_verified": user.email_verified if user else account.email_verified,
            "created": _iso(account.created_at),
            "last_login": _iso(account.last_login_at),
            "access": self.config.access,
            "passkeys": [
                {"name": key.label, "created": _iso(key.created_at),
                 "remove": f"{login}delete_credential:{key.credential_id}"}
                for key in passkeys
            ],
            "links": {
                "change_email": f"{login}UPDATE_EMAIL",
                "change_password": f"{login}UPDATE_PASSWORD",
                "add_passkey": f"{login}webauthn-register-passwordless",
                "delete_account": "/account/login?return_to=/account&fresh=1",
            },
        }
        terms = self._terms(account)
        if terms is not None:
            document["terms"] = terms
        # What the browsers of the account keep is written with it, and dropped where another account signs in (M6-39 PR 2).
        if account.browser_tag is not None:
            document["browser_tag"] = account.browser_tag
        return document

    async def export(self, session: Session) -> dict[str, Any]:
        async with self.pool.connection() as conn, conn.transaction():
            account = await store.account(conn, session.account_id)
            if account is None:
                raise LoginRefused("account gone")
            await store.audit(conn, account.account_id, "exported")
            events = await store.audit_rows(conn, account.account_id)
            key_rows = await store.key_rows(conn, account.account_id)
        user = await self.admin.user(account.subject)
        passkeys = await self.admin.passkeys(account.subject)
        document: dict[str, Any] = {
            "account": {
                "id": account.account_id,
                "role": account.role,
                "created": _iso(account.created_at),
                "last_login": _iso(account.last_login_at),
                "browser_tag": account.browser_tag,
            },
            "email": user.email if user else None,
            "email_verified": user.email_verified if user else account.email_verified,
            "passkeys": [{"name": key.label, "created": _iso(key.created_at)} for key in passkeys],
            "audit": [
                {"at": _iso(at), "event": event} | ({"provider": provider} if provider is not None else {})
                for at, event, provider in events
            ],
            "keys": keys.export(key_rows),
        }
        if account.terms_version is not None:
            document["terms"] = {"version": account.terms_version, "accepted": _iso(account.terms_accepted_at)}
        return document

    # --- Deletion -----------------------------------------------------------------------------------------------------

    def fresh_enough(self, session: Session) -> bool:
        return datetime.now(UTC) - session.auth_time <= FRESH_LOGIN

    async def delete(self, session: Session) -> None:
        """The way of §3.6 for the account of ``session``; a failed IdP leaves the `sub` on the list for the sweep."""
        self.cache.forget_account(session.account_id)
        await self.delete_account(session.account_id)

    async def delete_account(self, account_id: str) -> bool:
        """Steps 1 to 4 of §3.6; each may be run again. Returns whether the IdP has deleted the user too."""
        async with self.pool.connection() as conn, conn.transaction():
            subject = await store.start_deletion(conn, account_id)
        if self.user_keys is not None:
            # Its keys left with step 1; what a service holds of them in memory goes now (M5-47 plan §3.4).
            self.user_keys.changed(account_id, None)
        if subject is None:
            return True
        if self.jobs_step is not None:
            await self.jobs_step(account_id)
        async with self.pool.connection() as conn:
            await store.finish_deletion(conn, account_id, subject)
        return await self.delete_in_idp(subject)

    async def delete_in_idp(self, subject: str) -> bool:
        try:
            await self.admin.delete_user(subject)
        except IdpError as error:
            LOGGER.warning("the user was not deleted in the IdP; the sweep tries again", extra={"status": error.status})
            return False
        async with self.pool.connection() as conn:
            await store.idp_deleted(conn, subject)
        return True

    async def send(self, conn: AsyncConnection, kind: str, key: str, recipient: str) -> bool:
        """One mail of I15 per ``key``, marked only after the relay took it: a warning that did not go out never
        counts as given (§3.7). The lock of the sweep keeps two rounds apart; a crash between the two steps sends the
        mail once more, never not at all."""
        if self.mailer is None or await store.notice_sent(conn, kind, key):
            return False
        await asyncio.to_thread(self.mailer.send, kind, recipient)
        await store.mark_notice(conn, kind, key)
        return True


def _same(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def _iso(moment: datetime | None) -> str | None:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z") if moment is not None else None
