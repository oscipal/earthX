"""Who asks, under the stage ``accounts`` (M6-17b PR 2; plan §4.2; adr/0043 §5.2).

Without ``EARTHX_ACCESS=accounts`` there is nobody to ask for: :func:`viewer` answers ``None`` and every route stays as
it is (the Basic Auth of the proxy guards it). With it, a route that needs an account gets the one of the session
cookie, or :class:`SignInFirst`, which the route answers with ``401`` and ``WWW-Authenticate: Session``, never
``Basic``, so the browser shows no dialog.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from earthx.identity.oidc import OPERATOR_ROLE
from earthx.identity.sessions import SESSION_COOKIE

__all__ = ["SESSION_CHALLENGE", "TERMS_FIRST", "SignInFirst", "Viewer", "viewer"]

SESSION_CHALLENGE = {"WWW-Authenticate": "Session"}
#: The ``403`` of a run, an estimate, a permalink or an upload before the consent to the terms of use (T4).
TERMS_FIRST = "Accept the terms of use first"


class SignInFirst(Exception):
    """Accounts are on and the request has no session."""


@dataclass(frozen=True, slots=True)
class Viewer:
    account_id: str
    operator: bool
    email_verified: bool
    #: Whether the account accepted the terms of use asked for now, or none are asked for (M6-18 PR 2, T4).
    terms_accepted: bool = True

    @property
    def counted(self) -> bool:
        """Whether the limits of an account hold for it (adr/0043 §6.2): not for an operator."""
        return not self.operator

    def owns(self, owner: str | None) -> bool:
        """Whether a job, a permalink or a bundle of ``owner`` is this account's own; one without an owner (placed
        before the stage ``accounts``) is an operator's to see."""
        return owner == self.account_id if owner is not None else self.operator


async def viewer(request: Request) -> Viewer | None:
    """The account of the request, ``None`` while accounts are off; :class:`SignInFirst` without a session."""
    accounts = getattr(request.app.state, "earthx_accounts", None)
    if accounts is None:
        return None
    session = await accounts.session(request.cookies.get(SESSION_COOKIE))
    if session is None:
        raise SignInFirst
    return Viewer(
        session.account_id, session.role == OPERATOR_ROLE, session.email_verified, accounts.terms_accepted(session)
    )
