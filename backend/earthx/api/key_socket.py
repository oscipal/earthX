"""`api`'s side of the socket that opens the key of a run (M5-48; docs/plans/m5/m5-48-jobs-mit-key.md §2.1, §2.6, §9a;
KLAERUNGEN B8, Nachtrag Otto 23.12.2026).

Only `api` holds the instance key (S29). The worker asks here, over a Unix socket in a volume that only the two services
mount and no port on any network, for the key of a run it picked up. One line of JSON in, one line out, then the
connection closes:

* ``{"ticket": …, "run": …, "attempt": …}``: the ticket is used up in one statement, and only if it is the ticket of
  that run and attempt, bound to the account of the run, at most :data:`~earthx.jobs.queue.KEY_TICKET_SECONDS` old,
  and the run is running under a lease that holds. Then the grant `api` signed when it accepted the order is checked
  against the instance key, and the account's key is opened as for a tile (``USABLE``). The answer is the values, or
  ``{"refused": "credential_missing"}``, the same for every failure.
* ``{"report": …, "run": …, "attempt": …, "code": …}``: the source refused the key of the run; with the second ticket of
  the attempt, the key is checked as a tile that was refused asks (H23 decides whether it goes). The answer is
  ``{"reported": true}`` or ``{"reported": false}``.

At most :data:`MAX_CONNECTIONS` at once and :data:`PER_SECOND` in a second; beyond that, and for a line over
:data:`~earthx.jobs.key_socket.MAX_LINE` bytes, not JSON or later than :data:`~earthx.jobs.key_socket.TIMEOUT_S`, the
connection closes without an answer. Nothing of a line, a ticket or a key goes into a log or an error; a failure is named
by its class.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import socket
import stat
import time
from collections import deque
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from psycopg_pool import AsyncConnectionPool

from earthx.catalog.providers import KeyProvider
from earthx.identity.keys import Keys, KeySpec
from earthx.identity.user_keys import grant_holds
from earthx.jobs.key_socket import MAX_LINE, REPORTED_CODES, TIMEOUT_S
from earthx.jobs.queue import OPEN_TICKET_SQL, REPORT_TICKET_SQL

__all__ = ["MAX_CONNECTIONS", "PER_SECOND", "KeySocket"]

LOGGER = logging.getLogger("earthx.api.key_socket")

#: Connections at once and per second (plan §2.1).
MAX_CONNECTIONS = 4
PER_SECOND = 20
_REFUSED = {"refused": "credential_missing"}
_TICKET = 22  # `secrets.token_urlsafe(16)`
_RUN_MAX = 2**63 - 1


class KeySocket:
    """The socket of this process: bound at start, removed at the end."""

    def __init__(
        self,
        directory: Path,
        *,
        pool: AsyncConnectionPool,
        keys: Keys | None,
        providers: Mapping[str, KeyProvider],
        name: str | None = None,
        clock: Any = time.monotonic,
    ) -> None:
        self.directory = directory
        self.path = directory / f"{name or socket.gethostname()}.sock"
        self.pool = pool
        self.keys = keys
        self.providers = providers
        self._server: asyncio.AbstractServer | None = None
        self._open = 0
        self._recent: deque[float] = deque()
        self._clock = clock

    async def start(self) -> None:
        """Bind the socket with mode 0660; a socket of the same name left by an earlier process goes first."""
        with contextlib.suppress(FileNotFoundError):
            if stat.S_ISSOCK(os.lstat(self.path).st_mode):
                self.path.unlink()
        self._server = await asyncio.start_unix_server(self._connected, path=str(self.path), limit=MAX_LINE + 1)
        os.chmod(self.path, 0o660)

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        with contextlib.suppress(FileNotFoundError):
            self.path.unlink()

    def healthy(self) -> bool:
        """Serving, and the socket and its directory open to their owner and group alone (§9a, `compose-topology`)."""
        if self._server is None or not self._server.is_serving():
            return False
        try:
            directory, bound = os.lstat(self.directory), os.lstat(self.path)
        except OSError:
            return False
        return (
            stat.S_ISDIR(directory.st_mode)
            and stat.S_IMODE(directory.st_mode) & 0o007 == 0
            and stat.S_ISSOCK(bound.st_mode)
            and stat.S_IMODE(bound.st_mode) == 0o660
        )

    def _admit(self) -> bool:
        now = self._clock()
        while self._recent and now - self._recent[0] >= 1.0:
            self._recent.popleft()
        if self._open >= MAX_CONNECTIONS or len(self._recent) >= PER_SECOND:
            return False
        self._recent.append(now)
        return True

    async def _connected(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if not self._admit():
            writer.close()
            return
        self._open += 1
        try:
            line = await asyncio.wait_for(reader.readline(), TIMEOUT_S)
            answer = await asyncio.wait_for(self.answer(line), TIMEOUT_S) if line.endswith(b"\n") else None
            if answer is not None:
                writer.write(answer)
                await asyncio.wait_for(writer.drain(), TIMEOUT_S)
        except (TimeoutError, ValueError, ConnectionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        except Exception as error:  # noqa: BLE001 - the class only; the connection closes without an answer
            LOGGER.warning("the key socket failed", extra={"error": type(error).__name__})
        finally:
            self._open -= 1
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def answer(self, line: bytes) -> bytes | None:
        """The answer to one line, or ``None`` for a line that is no question of the worker."""
        if len(line) > MAX_LINE:
            return None
        try:
            question = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(question, dict):
            return None
        run, attempt = question.get("run"), question.get("attempt")
        if not (_number(run) and _number(attempt)):
            return None
        if set(question) == {"ticket", "run", "attempt"} and _ticket(question["ticket"]):
            document = await self._open_key(question["ticket"], run, attempt)
        elif set(question) == {"report", "run", "attempt", "code"} and _ticket(question["report"]):
            if question["code"] not in REPORTED_CODES:
                return None
            document = {"reported": await self._report(question["report"], run, attempt, question["code"])}
        else:
            return None
        encoded = json.dumps(document, separators=(",", ":")).encode() + b"\n"
        return encoded if len(encoded) <= MAX_LINE else json.dumps(_REFUSED).encode() + b"\n"

    async def _claimed(self, sql: str, ticket: str, run: int, attempt: int) -> tuple[str, KeyProvider] | None:
        """Use up the ticket of the run; the account and the provider of the run if its grant holds."""
        if self.keys is None:
            return None
        async with self.pool.connection() as conn:
            row = await (await conn.execute(sql, {"ticket": ticket, "run": run, "attempt": attempt})).fetchone()
        if row is None:
            return None
        owner, provider_id, signed, until = row
        provider = self.providers.get(provider_id)
        if provider is None or not grant_holds(
            self.keys.instance, account_id=owner, provider=provider_id, until=int(until), signed=bytes(signed)
        ):
            return None
        return owner, provider

    async def _open_key(self, ticket: str, run: int, attempt: int) -> dict[str, Any]:
        claimed = await self._claimed(OPEN_TICKET_SQL, ticket, run, attempt)
        if claimed is None or self.keys is None:
            return _REFUSED
        owner, provider = claimed
        found = await self.keys.used_by_a_run(owner, _spec(provider))
        if found is None:
            return _REFUSED
        return {"values": {name: secret.reveal() for name, secret in found.values.items()}}

    async def _report(self, ticket: str, run: int, attempt: int, code: str) -> bool:
        claimed = await self._claimed(REPORT_TICKET_SQL, ticket, run, attempt)
        if claimed is None or self.keys is None:
            return False
        owner, provider = claimed
        await self.keys.refused_in_use(owner, _spec(provider), rejected=code == "SignatureDoesNotMatch")
        return True


def _spec(provider: KeyProvider) -> KeySpec:
    return KeySpec(provider.provider_id, provider.title, provider.credential.value, provider.fields)


def _number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= _RUN_MAX


def _ticket(value: object) -> bool:
    return isinstance(value, str) and len(value) == _TICKET and all(c.isalnum() or c in "-_" for c in value)
