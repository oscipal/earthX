"""The routes of the account under `/account` (M6-17b PR 1; plan §3.3; adr/0043 §5.2, §7.1).

`api` is the backend for the frontend: it signs in at the IdP as a confidential client and then keeps a session of its
own in the cookie ``__Host-earthx-session``; the browser never holds a token of the IdP. Without
``EARTHX_ACCESS=accounts`` every route here answers ``404``. Every answer is ``no-store``. A request that changes
something must say ``Content-Type: application/json`` (CSRF, with ``SameSite=Strict``); without a session the answer is
``401`` with ``WWW-Authenticate: Session``, never ``Basic``, so the browser shows no dialog. Errors are problem documents
and the error page of a failed sign-in shows no value of the request.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from html import escape
from typing import Any

import psycopg
from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.routing import APIRoute

from earthx.api.processing_route import JobApi, Problem, _db
from earthx.api.viewer import SESSION_CHALLENGE
from earthx.identity.accounts import Accounts, LoginEnd, LoginRefused, LoginStart, TermsRefused
from earthx.identity.idp_client import IdpError
from earthx.identity.oidc import OPERATOR_ROLE
from earthx.identity.sessions import (
    LIFETIME,
    LOGIN_COOKIE,
    LOGIN_LIFETIME,
    SESSION_COOKIE,
    Session,
    clear_cookie,
    set_cookie,
)
from earthx.identity.user_keys import KEYS_COOKIE
from earthx.jobs import limits, owners

# Fixed texts of the error page, chosen by the reason of :class:`LoginRefused`; nothing of the request is shown.
_REFUSED = {
    "account not enabled": (403, "This account is not enabled on this platform yet."),
    "account deleted": (403, "This account was deleted."),
    "account being deleted": (403, "This account is being deleted."),
    "the IdP could not be reached": (503, "Signing in is not available right now. Please try again later."),
}
_REFUSED_DEFAULT = (400, "Signing in did not work. Please start again.")


class _AccountRoute(APIRoute):
    """``404`` while accounts are off, problem documents for errors, and ``no-store`` on every answer."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                if getattr(request.app.state, "earthx_accounts", None) is None:
                    raise Problem(404, "there is no such page")
                response = await original(request)
            except Problem as problem:
                response = problem.response()
            except IdpError:
                response = Problem(503, "the sign-in service is not available right now").response()
            response.headers["Cache-Control"] = "no-store"
            return response

        return handler


router = APIRouter(prefix="/account", route_class=_AccountRoute, tags=["Account"], include_in_schema=False)


def _accounts(request: Request) -> Accounts:
    return request.app.state.earthx_accounts


def _json_only(request: Request) -> None:
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise Problem(415, "send Content-Type: application/json")


async def _session(request: Request) -> Session:
    session = await _accounts(request).session(request.cookies.get(SESSION_COOKIE))
    if session is None:
        raise Problem(401, "sign in first", headers=SESSION_CHALLENGE)
    return session


def _to_idp(start: LoginStart) -> RedirectResponse:
    response = RedirectResponse(start.location, status_code=302)
    response.headers.append(
        "Set-Cookie",
        set_cookie(LOGIN_COOKIE, start.login_id, max_age=int(LOGIN_LIFETIME.total_seconds()), same_site="Lax"),
    )
    return response


def _error_page(reason: str) -> HTMLResponse:
    status, text = _REFUSED.get(reason, _REFUSED_DEFAULT)
    page = (
        "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>Sign in</title></head>"
        f"<body><main><h1>Sign in</h1><p>{escape(text)}</p><p><a href=\"/\">Back to the map</a></p></main></body></html>"
    )
    response = HTMLResponse(page, status_code=status)
    response.headers.append("Set-Cookie", clear_cookie(LOGIN_COOKIE, same_site="Lax"))
    return response


@router.get("/login")
async def login(
    request: Request, return_to: str | None = None, action: str | None = None, fresh: str | None = None
) -> Response:
    try:
        start = await _accounts(request).begin_login(return_to, fresh=fresh == "1", action=action)
    except LoginRefused as refused:
        return _error_page(refused.reason)
    return _to_idp(start)


@router.get("/callback")
async def callback(request: Request) -> Response:
    query = {key: value for key, value in request.query_params.items() if len(value) <= 4096}
    try:
        outcome = await _accounts(request).finish_login(
            request.cookies.get(LOGIN_COOKIE), query, request.cookies.get(SESSION_COOKIE)
        )
    except LoginRefused as refused:
        return _error_page(refused.reason)
    if isinstance(outcome, LoginStart):
        return _to_idp(outcome)
    return _signed_in(outcome)


def _signed_in(end: LoginEnd) -> Response:
    response = RedirectResponse(end.location, status_code=302)
    response.headers.append("Set-Cookie", clear_cookie(LOGIN_COOKIE, same_site="Lax"))
    if end.session_id is not None:
        response.headers.append(
            "Set-Cookie", set_cookie(SESSION_COOKIE, end.session_id, max_age=int(LIFETIME.total_seconds()))
        )
    return response


@router.post("/logout", status_code=204)
async def logout(request: Request) -> Response:
    _json_only(request)
    await _accounts(request).logout(request.cookies.get(SESSION_COOKIE))
    response = Response(status_code=204)
    response.headers.append("Set-Cookie", clear_cookie(SESSION_COOKIE))
    return response


@router.get("")
async def account(request: Request) -> Response:
    session = await _session(request)
    accounts = _accounts(request)
    document = await _account_or_401(accounts.profile, session)
    document["usage"] = await _jobs_part(request, lambda conn: _usage(conn, session))
    # Whether keys can be stored here at all (M5-45, the instance key S29); the frontend locks the form otherwise.
    document["keys"] = accounts.user_keys is not None
    return JSONResponse(document)


@router.delete("", status_code=204)
async def delete_account(request: Request) -> Response:
    _json_only(request)
    session = await _session(request)
    accounts = _accounts(request)
    if not accounts.fresh_enough(session):
        return JSONResponse(
            {
                "type": "about:blank",
                "title": "Unauthorized",
                "status": 401,
                "detail": "sign in again to delete the account",
                "reauth": "/account/login?return_to=/account&fresh=1",
            },
            status_code=401,
            headers=SESSION_CHALLENGE,
            media_type="application/problem+json",
        )
    await accounts.delete(session)
    response = Response(status_code=204)
    response.headers.append("Set-Cookie", clear_cookie(SESSION_COOKIE))
    # The device cookie of the keys goes with the account (adr/0043 §7.3); its keys went in step 1.
    response.headers.append("Set-Cookie", clear_cookie(KEYS_COOKIE))
    return response


@router.post("/terms", status_code=204)
async def accept_terms(request: Request) -> Response:
    """The consent to the terms of use: ``{"version": "<the version of GET /account>"}`` (M6-18 PR 2, T4)."""
    _json_only(request)
    session = await _session(request)
    try:
        body = json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        body = None
    version = body.get("version") if isinstance(body, dict) else None
    if not isinstance(version, str) or not version:
        raise Problem(400, "send the version of the terms you accept")
    try:
        await _accounts(request).accept_terms(session, version)
    except TermsRefused as refused:
        if not refused.asked:
            raise Problem(404, "there are no terms to accept") from None
        raise Problem(409, "these are not the terms asked for now; reload the page") from None
    except LoginRefused:
        raise Problem(401, "sign in first", headers=SESSION_CHALLENGE) from None
    return Response(status_code=204)


@router.get("/export")
async def export(request: Request) -> Response:
    session = await _session(request)
    document = await _account_or_401(_accounts(request).export, session)
    document["usage"] = await _jobs_part(request, lambda conn: _usage(conn, session))
    document.update(await _jobs_part(request, lambda conn: owners.export(conn, session.account_id)) or {})
    return Response(
        json.dumps(document, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="account.json"'},
    )


async def _account_or_401(read: Callable[[Session], Awaitable[dict]], session: Session) -> dict:
    try:
        return await read(session)
    except LoginRefused:
        raise Problem(401, "sign in first", headers=SESSION_CHALLENGE) from None


async def _jobs_part(request: Request, read: Callable[[psycopg.Connection], Any]) -> Any:
    """What the tables of the jobs hold for the account (`identity` does not know them); ``None`` without the queue."""
    api: JobApi | None = getattr(request.app.state, "earthx_job_api", None)
    return None if api is None else await _db(api, read)


def _usage(conn: psycopg.Connection, session: Session) -> dict[str, dict[str, int]] | None:
    """Each count of the account beside its limit (plan §4.3); an operator has none (adr/0043 §6.2)."""
    if session.role == OPERATOR_ROLE:
        return None
    return limits.usage(conn, session.account_id).to_json(limits.limits(conn))
