"""The one HTTP client of `identity`: to the internal address of the IdP and nowhere else (I14, adr/0043 §7.1).

`api` exchanges the code of a login, reads the keys of the realm and calls the Admin API of Keycloak over the Docker
network (docs/plans/m6/m6-17b-konten-backend.md §3.4). Every call takes a **path** below the base, never a URL; an
address in an answer is never followed. No redirects, no proxy from the environment, short time limits, at most 1 MB
an answer. A log line names the kind of call, the status and the time, never the path, a query, a body or a header.
`.importlinter` (`identity-http-only-to-idp`) lets no other file of `identity` import an HTTP client.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Mapping
from typing import Any

import httpx

LOGGER = logging.getLogger("earthx.identity.idp_client")

CONNECT_TIMEOUT_S = 2.0
TOTAL_TIMEOUT_S = 5.0
MAX_ANSWER_BYTES = 1_000_000

# A path below the base: segments of letters, digits and `-_.:@`, no `..`, no query, no fragment, no second slash.
_PATH = re.compile(r"(/[A-Za-z0-9_.:@-]+)+")


class IdpError(Exception):
    """A call to the IdP failed. The message names the kind of call and the status, never a value of the answer."""

    def __init__(self, kind: str, status: int | None, reason: str) -> None:
        super().__init__(f"{kind}: {reason}" + (f" (status {status})" if status is not None else ""))
        self.kind = kind
        self.status = status


def check_base(base: str) -> str:
    """``base`` without a trailing slash, if it is ``http://<host>:<port>/<path>`` with nothing else; else an error that
    names the variable, never the value. The internal address is plain HTTP inside the Docker network (I14)."""
    base = base.rstrip("/")
    try:
        parts = httpx.URL(base)
    except httpx.InvalidURL:
        parts = None
    if (
        parts is None
        or parts.scheme != "http"
        or not parts.host
        or parts.port is None
        or parts.userinfo
        or parts.query
        or parts.fragment
        or "?" in base
        or "#" in base
        or ".." in base
        or (parts.path not in ("", "/") and not _PATH.fullmatch(parts.path))
    ):
        raise ValueError("EARTHX_IDP_INTERNAL_URL is not http://<host>:<port>/<path> without query or credentials")
    return base


class IdpClient:
    """Calls to the IdP below ``base``. ``transport`` is for tests (a fixture IdP), never set in the process."""

    def __init__(self, base: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.base = check_base(base)
        self._client = httpx.AsyncClient(
            base_url=self.base,
            timeout=httpx.Timeout(TOTAL_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(
        self,
        kind: str,
        method: str,
        path: str,
        *,
        form: Mapping[str, str] | None = None,
        params: Mapping[str, str | int | bool] | None = None,
        bearer: str | None = None,
        expect: tuple[int, ...] = (200,),
    ) -> httpx.Response:
        """One call to ``base + path``. ``kind`` names it in the log (``token``, ``certs``, ``admin-user`` …).

        A status outside ``expect`` is an :class:`IdpError`, and so is an answer over :data:`MAX_ANSWER_BYTES`.
        """
        if not _PATH.fullmatch(path) or ".." in path:
            raise IdpError(kind, None, "not a path below the base")
        headers = {"Accept": "application/json"}
        if bearer is not None:
            headers["Authorization"] = f"Bearer {bearer}"
        started = time.monotonic()
        status: int | None = None
        try:
            async with self._client.stream(
                method,
                self.base + path,
                data=dict(form) if form is not None else None,
                params={key: _param(value) for key, value in params.items()} if params else None,
                headers=headers,
            ) as response:
                status = response.status_code
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_ANSWER_BYTES:
                        raise IdpError(kind, status, "answer too large")
                answer = httpx.Response(status, content=bytes(body), request=response.request)
        except httpx.HTTPError as error:
            raise IdpError(kind, status, type(error).__name__) from None
        finally:
            LOGGER.info(
                "idp call",
                extra={"idp_call": kind, "status": status, "duration_ms": round((time.monotonic() - started) * 1000)},
            )
        if status not in expect:
            raise IdpError(kind, status, "unexpected status")
        return answer

    async def json(self, kind: str, method: str, path: str, **options: Any) -> Any:
        answer = await self.request(kind, method, path, **options)
        try:
            return answer.json()
        except ValueError:
            raise IdpError(kind, answer.status_code, "answer is not JSON") from None


def _param(value: str | int | bool) -> str:
    return ("true" if value else "false") if isinstance(value, bool) else str(value)
