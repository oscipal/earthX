"""The Admin API of Keycloak, as the service account `earthx-admin-api` (S22; adr/0043 §7.3; plan §3.3, §3.6, §3.7).

Rights of the account in the realm: `manage-users`, `view-users`, `view-events`, nothing else (§3.10). What it reads
(email, passkeys, events) is used for one answer or one mail and never stored. A `sub` travels in the path only to the
internal address of the IdP; `idp_client` logs no path.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from earthx.identity.config import REALM, SERVICE_CLIENT_ID, IdentityConfig
from earthx.identity.idp_client import IdpClient, IdpError

_ADMIN = f"/admin/realms/{REALM}"
_TOKEN_PATH = f"/realms/{REALM}/protocol/openid-connect/token"
PAGE = 100
# A bound for the walk through the users: a realm of the platform stays far below; an IdP that keeps answering full
# pages ends the walk with an error instead of holding the sweep.
MAX_USERS = 1_000_000
# Renew the token of the service account this long before it runs out.
_TOKEN_MARGIN_S = 30.0


@dataclass(frozen=True)
class User:
    subject: str
    email: str | None
    email_verified: bool
    created_at: datetime


@dataclass(frozen=True)
class Passkey:
    credential_id: str
    label: str
    created_at: datetime | None


@dataclass(frozen=True)
class EmailChange:
    event_key: str
    subject: str
    previous_email: str


class Admin:
    def __init__(self, client: IdpClient, config: IdentityConfig, clock=time.monotonic) -> None:
        self._client = client
        self._config = config
        self._clock = clock
        self._token: str | None = None
        self._token_until = 0.0

    async def _bearer(self) -> str:
        if self._token is None or self._clock() >= self._token_until:
            answer = await self._client.json(
                "service-token",
                "POST",
                _TOKEN_PATH,
                form={
                    "grant_type": "client_credentials",
                    "client_id": SERVICE_CLIENT_ID,
                    "client_secret": self._config.service_secret,
                },
            )
            token = answer.get("access_token") if isinstance(answer, dict) else None
            lifetime = answer.get("expires_in", 60) if isinstance(answer, dict) else 60
            if not isinstance(token, str) or not isinstance(lifetime, int):
                raise IdpError("service-token", 200, "no access token in the answer")
            self._token = token
            self._token_until = self._clock() + max(0.0, lifetime - _TOKEN_MARGIN_S)
        return self._token

    async def _call(self, kind: str, method: str, path: str, **options: Any) -> Any:
        options.setdefault("expect", (200,))
        answer = await self._client.request(kind, method, _ADMIN + path, bearer=await self._bearer(), **options)
        if answer.status_code == 204 or not answer.content:
            return None
        try:
            return answer.json()
        except ValueError:
            raise IdpError(kind, answer.status_code, "answer is not JSON") from None

    async def user(self, subject: str) -> User | None:
        answer = await self._call("admin-user", "GET", f"/users/{subject}", expect=(200, 404))
        return _user(answer) if isinstance(answer, dict) else None

    async def users(self) -> AsyncIterator[User]:
        """Every user of the realm, a page of :data:`PAGE` at a time (`briefRepresentation` carries what is needed)."""
        first = 0
        while True:
            page = await self._call(
                "admin-users", "GET", "/users", params={"first": first, "max": PAGE, "briefRepresentation": True}
            )
            if not isinstance(page, list):
                raise IdpError("admin-users", 200, "answer is not a list")
            for item in page:
                # The service account is a user of the realm too, without an address: never one of the sweep's.
                if isinstance(item, dict) and not str(item.get("username", "")).startswith("service-account-"):
                    yield _user(item)
            if len(page) < PAGE:
                return
            first += PAGE
            if first >= MAX_USERS:
                raise IdpError("admin-users", 200, "more users than the sweep walks")

    async def passkeys(self, subject: str) -> list[Passkey]:
        answer = await self._call("admin-credentials", "GET", f"/users/{subject}/credentials", expect=(200, 404))
        if not isinstance(answer, list):
            return []
        return [
            Passkey(
                credential_id=str(item["id"]),
                label=str(item.get("userLabel") or "Passkey"),
                created_at=_time(item.get("createdDate")),
            )
            for item in answer
            if isinstance(item, dict) and item.get("type") == "webauthn-passwordless" and isinstance(item.get("id"), str)
        ]

    async def delete_user(self, subject: str) -> None:
        """Gone in the IdP, also when it was already gone (`404`): the way of §3.6 may run twice."""
        await self._call("admin-delete-user", "DELETE", f"/users/{subject}", expect=(204, 404))

    async def end_session(self, idp_session: str) -> None:
        """Ends the session of the IdP that the login opened (A13), so logging out asks nothing in the IdP."""
        await self._call("admin-end-session", "DELETE", f"/sessions/{idp_session}", expect=(204, 404))

    async def email_changes(self, since: datetime) -> list[EmailChange]:
        """The events ``UPDATE_EMAIL`` since ``since`` (kept 7 days by the realm, §3.10), for the notice of F14."""
        answer = await self._call(
            "admin-events",
            "GET",
            "/events",
            params={"type": "UPDATE_EMAIL", "dateFrom": since.strftime("%Y-%m-%d"), "max": 1000},
        )
        changes = []
        for item in answer if isinstance(answer, list) else []:
            details = item.get("details") if isinstance(item, dict) else None
            if not isinstance(details, dict) or not isinstance(item.get("userId"), str):
                continue
            previous = details.get("previous_email")
            if isinstance(previous, str) and previous and previous != details.get("updated_email"):
                key = f"{item.get('id') or ''}|{item['userId']}|{item.get('time')}"
                changes.append(EmailChange(event_key=key, subject=item["userId"], previous_email=previous))
        return changes


def _user(item: dict) -> User:
    if not isinstance(item.get("id"), str):
        raise IdpError("admin-user", 200, "user without id")
    email = item.get("email")
    return User(
        subject=item["id"],
        email=email if isinstance(email, str) and email else None,
        email_verified=item.get("emailVerified") is True,
        created_at=_time(item.get("createdTimestamp")) or datetime.now(UTC),
    )


def _time(value: object) -> datetime | None:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return datetime.fromtimestamp(value / 1000, UTC)
    return None
