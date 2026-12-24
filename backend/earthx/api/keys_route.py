"""The keys of the users under `/keys` (M5-45; docs/plans/m5/m5-45-keys-am-konto.md §4; adr/0034 §5.2).

``PUT /keys/{provider}`` stores the key of the signed-in account for a provider of ``providers.yaml``, ``GET /keys``
answers the status per provider, ``DELETE /keys/{provider}`` removes it. Every route answers ``404`` while accounts or
the instance key (S29) are off, and ``no-store``. A change needs ``Content-Type: application/json`` (CSRF, with
``SameSite=Strict``). The body is read here by hand and never echoed: a model of FastAPI would answer a ``422`` with the
values it was given. The answer of ``PUT`` is the status alone; the key belongs to the account, every browser of it
sees the same status.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

import psycopg
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from earthx.api.account_route import _json_only, _session
from earthx.api.processing_route import Problem
from earthx.catalog.providers import KeyProvider
from earthx.identity.keys import MAX_BODY, KeyRefused, Keys, KeySpec
from earthx.jobs import queue

LOGGER = logging.getLogger("earthx.api.keys")


class _KeysRoute(APIRoute):
    """``404`` while keys are off, problem documents for errors, ``no-store`` on every answer."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                if _keys_of(request) is None:
                    raise Problem(404, "there is no such page")
                response = await original(request)
            except KeyRefused as refused:
                headers = {} if refused.retry_after is None else {"Retry-After": str(refused.retry_after)}
                response = Problem(refused.status, refused.detail, headers=headers).response()
            except Problem as problem:
                response = problem.response()
            response.headers["Cache-Control"] = "no-store"
            return response

        return handler


router = APIRouter(prefix="/keys", route_class=_KeysRoute, tags=["Keys"], include_in_schema=False)


def _keys_of(request: Request) -> Keys | None:
    accounts = getattr(request.app.state, "earthx_accounts", None)
    return None if accounts is None else accounts.user_keys


def _keys(request: Request) -> Keys:
    return request.app.state.earthx_accounts.user_keys


def _spec(provider: KeyProvider) -> KeySpec:
    return KeySpec(provider.provider_id, provider.title, provider.credential.value, provider.fields)


def _provider(request: Request, provider_id: str) -> KeySpec:
    provider = request.app.state.earthx_registry.providers.get(provider_id)
    if provider is None:
        raise Problem(404, "no such provider")
    return _spec(provider)


async def _body(request: Request) -> bytes:
    """At most :data:`MAX_BODY` bytes; a longer body is ``413`` before it is read to the end."""
    length = request.headers.get("content-length")
    if length is not None and (not length.isdigit() or int(length) > MAX_BODY):
        raise Problem(413, "the key is too long")
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise Problem(413, "the key is too long")
    return body


@router.get("")
async def statuses(request: Request) -> Response:
    session = await _session(request)
    specs = [_spec(provider) for provider in request.app.state.earthx_registry.providers.values()]
    found = await _keys(request).statuses(session, specs)
    return JSONResponse({"keys": [status.to_json() for status in found]})


@router.put("/{provider_id}")
async def store_key(request: Request, provider_id: str) -> Response:
    session = await _session(request)
    spec = _provider(request, provider_id)
    _json_only(request)
    body = await _body(request)
    stored = await _keys(request).put(session, spec, body)
    return JSONResponse(stored.to_json())


@router.delete("/{provider_id}", status_code=204)
async def remove_key(request: Request, provider_id: str) -> Response:
    _json_only(request)
    session = await _session(request)
    spec = _provider(request, provider_id)
    await _keys(request).remove(session, spec.provider)
    await _withdraw_runs(request, session.account_id, spec.provider)
    return Response(status_code=204)


async def _withdraw_runs(request: Request, account_id: str, provider_id: str) -> None:
    """The account's runs that read with the key it removed end (M5-48 J4, plan §2.6): waiting ones at once, running
    ones between two blocks, as ``credential_removed``. Where the queue cannot be reached now, no ticket opens the
    removed key anyway: `api` finds none to open."""
    job_api = getattr(request.app.state, "earthx_job_api", None)
    if job_api is None:
        return

    def withdraw() -> int:
        with job_api.pool.connection() as conn:
            return queue.withdraw_keys(conn, account_id, provider_id)

    try:
        touched = await asyncio.to_thread(withdraw)
    except psycopg.Error as error:
        LOGGER.warning("the runs of a removed key were not ended", extra={"error": type(error).__name__})
        return
    if touched:
        LOGGER.info("runs of a removed key ended", extra={"provider": provider_id, "runs": touched})
