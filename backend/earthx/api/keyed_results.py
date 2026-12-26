"""The tiles of a result read with an account's key, for that account alone (M5-48 plan §2.10, J7).

Such a result carries ``keyed: <provider>`` in the metadata of its files, and the `tiler`, which knows no account,
answers it with ``403`` before any byte is read. Its owner reads its tiles, TileJSON and statistics here, under
``/keyed/results/{result_id}/…`` in `api`, with the routes of the `tiler` (:mod:`earthx.api.result_tiles`) and these
steps first, in this order:

1. The shape of ``result_id``, without a request.
2. A session from the cookie.
3. A live job of that account on the result: not dismissed, not deleted, its run read with a key and finished
   (:func:`~earthx.jobs.submit.owns_keyed_result`). A yes is kept :data:`OWNER_KEPT_S` in this process.
4. The result's files are one read with a key (:class:`~earthx.api.result_tiles.ResultSources` with ``keyed``).

Each step that fails answers the same ``404`` (K8): no session, another's job, an unknown result and one read without a
key look alike. The answers are ``private, no-store`` with ``Vary: Cookie`` like every other under ``/keyed/``, and no
log line names a result or an account.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Annotated

import psycopg
from fastapi import HTTPException, Path, Request
from psycopg_pool import ConnectionPool, PoolTimeout
from starlette.concurrency import run_in_threadpool

from earthx.api.result_tiles import result_path
from earthx.identity.sessions import SESSION_COOKIE
from earthx.jobs.submit import owns_keyed_result
from earthx.objectstore.results import is_result_id
from earthx.readers.cog import AssetPath

__all__ = ["OWNER_KEPT_S", "ResultOwners", "keyed_result_path"]

LOGGER = logging.getLogger("earthx.api.keyed")

#: How long a yes of the owner check is kept: as long as the answer of a ``HEAD`` on the result (`result_tiles`).
OWNER_KEPT_S = 60.0
_KEPT_ENTRIES = 512


class ResultOwners:
    """Whether an account owns a result read with a key: the job queue, and a short memory of each yes."""

    def __init__(
        self, pool: ConnectionPool, *, clock: Callable[[], float] = time.monotonic, kept_s: float = OWNER_KEPT_S
    ) -> None:
        self._pool = pool
        self._clock = clock
        self._kept_s = kept_s
        self._yes: OrderedDict[tuple[str, str], float] = OrderedDict()
        self._lock = threading.Lock()

    async def owns(self, account: str, result_id: str) -> bool:
        found = (account, result_id)
        with self._lock:
            since = self._yes.get(found)
            if since is not None and self._clock() - since < self._kept_s:
                return True
            self._yes.pop(found, None)

        def ask() -> bool:
            with self._pool.connection() as conn:
                return owns_keyed_result(conn, account, result_id)

        if not await run_in_threadpool(ask):
            return False
        with self._lock:
            self._yes[found] = self._clock()
            while len(self._yes) > _KEPT_ENTRIES:
                self._yes.popitem(last=False)
        return True


def _no_such_result() -> HTTPException:
    return HTTPException(status_code=404, detail="there is no such result")


async def keyed_result_path(
    request: Request, result_id: Annotated[str, Path(description="the result of a finished job of this account")]
) -> AssetPath:
    """Steps 1 to 3 of the module doc, then the path of :func:`~earthx.api.result_tiles.result_path` (step 4)."""
    if not is_result_id(result_id):
        raise _no_such_result()
    accounts = getattr(request.app.state, "earthx_accounts", None)
    owners: ResultOwners | None = getattr(request.app.state, "earthx_result_owners", None)
    session = None if accounts is None or owners is None else await accounts.session(request.cookies.get(SESSION_COOKIE))
    if session is None or owners is None:
        raise _no_such_result()
    try:
        owned = await owners.owns(session.account_id, result_id)
    except (PoolTimeout, psycopg.OperationalError):
        LOGGER.warning("the queue database is not reachable")
        raise HTTPException(status_code=503, detail="the job queue is not reachable; try again") from None
    if not owned:
        raise _no_such_result()
    return await result_path(request, result_id)
