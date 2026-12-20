"""What the routes under `/keys` do, without HTTP (M5-45; docs/plans/m5/m5-45-keys-am-konto.md §2, §4, §5).

A user stores one key per provider at their account; it is sealed under the instance key
(:mod:`earthx.identity.user_keys`), every browser of the account sees the same status, and the answer is the status
only. `identity` imports nothing of the platform: `api` hands over what
``providers.yaml`` says of a provider as :class:`KeySpec` and the way to check a key as :class:`KeyCheck`. Every
refusal is a :class:`KeyRefused` with a fixed text that names a field at most, never a value, a length or a character
of it.

The check (M5-46; docs/plans/m5/m5-46-gateway-nachweis.md §5; adr/0034 §6.3 with Otto's addendum of 19.12.2026): only a
key the provider accepts is stored. ``GET /keys`` asks again for a key checked more than :data:`RECHECK_AFTER` ago, at
most once per :data:`CHECK_EVERY`, and a key the provider then rejects is deleted, with the audit event
``key_rejected``. A key that cannot be checked stays as it is; deleting is not undone.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import Enum
from typing import Any, Protocol

from psycopg_pool import AsyncConnectionPool

from earthx.identity import store
from earthx.identity.sessions import Session
from earthx.identity.user_keys import InstanceKeys, Secret, seal, unseal

#: Inputs per account and hour, and over all accounts (plan §5, F6 = 1).
PER_ACCOUNT = 5
PER_HOUR = 60
#: The body of `PUT /keys/{provider}`; an S3 key needs far less, the rest is room for later kinds (M6-28 §7).
MAX_BODY = 2048
MAX_SEALED = 2048
#: Rows sealed again per transaction when the instance key turns (plan §3.2).
RESEAL_BATCH = 200
#: ``GET /keys`` asks the provider again once the last yes is this old, and asks about one key at most once in
#: :data:`CHECK_EVERY`, whatever came of it (adr/0034 §6.3; M5-46 G5).
RECHECK_AFTER = timedelta(hours=6)
CHECK_EVERY = timedelta(minutes=10)

_S3_KEY_ID = re.compile(r"[A-Za-z0-9]{16,128}")
_S3_SECRET = re.compile(r"[\x21-\x7e]{16,256}")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class _Field:
    pattern: re.Pattern[str] | None
    secret: bool
    refusal: str


#: The fields of each kind (`catalog.providers` names which a provider's form has); ``expires_on`` is no secret.
_KINDS: Mapping[str, Mapping[str, _Field]] = {
    "s3": {
        "access_key_id": _Field(_S3_KEY_ID, True, "not the form of a key ID"),
        "secret_access_key": _Field(_S3_SECRET, True, "not the form of a secret key"),
        "expires_on": _Field(None, False, "want a day as YYYY-MM-DD"),
    },
}
_REQUIRED: Mapping[str, frozenset[str]] = {"s3": frozenset({"access_key_id", "secret_access_key"})}


class KeyRefused(Exception):
    """A key that is not stored; ``status`` and ``detail`` are what the route answers, nothing of the request."""

    def __init__(self, status: int, detail: str, *, retry_after: int | None = None) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.retry_after = retry_after


class CheckOutcome(Enum):
    VALID = "valid"
    INVALID = "invalid"
    UNAVAILABLE = "unavailable"


class KeyCheck(Protocol):
    """The way a key is checked before it is stored (M5-46 sets one in `api`, through `gateway`; adr/0034 §6.3)."""

    async def __call__(self, provider: str, kind: str, values: Mapping[str, Secret]) -> CheckOutcome: ...


@dataclass(frozen=True)
class KeySpec:
    """What `api` reads for a provider in ``providers.yaml``: id, title, kind and the fields of its form."""

    provider: str
    title: str
    kind: str
    fields: tuple[str, ...]


@dataclass(frozen=True)
class KeyStatus:
    provider: str
    title: str
    status: str
    expires_on: str | None = None
    checked_at: str | None = None
    stored: str | None = None
    #: The provider rejected the stored key just now and it was deleted: said once, in the answer that deleted it (G11).
    rejected: bool = False

    def to_json(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "title": self.title,
            "status": self.status,
            "expires_on": self.expires_on,
            "checked_at": self.checked_at,
            "stored": self.stored,
            "rejected": self.rejected,
        }


class Keys:
    def __init__(self, instance: InstanceKeys, pool: AsyncConnectionPool, *, check: KeyCheck | None = None) -> None:
        self.instance = instance
        self.pool = pool
        self.check = check

    async def put(self, session: Session, spec: KeySpec, body: bytes) -> KeyStatus:
        """Counts the input, reads the body, checks the key, and seals and stores it only if the provider accepts it
        (plan §4; M5-46 plan §5). A key that is refused or cannot be checked leaves a stored one as it was."""
        await self._count(session.account_id)
        values, expires_on = _read(spec, body)
        if self.check is None:
            raise KeyRefused(503, _UNAVAILABLE.format(title=spec.title))
        outcome = await self.check(spec.provider, spec.kind, values)
        if outcome is CheckOutcome.INVALID:
            async with self.pool.connection() as conn:
                await store.audit(conn, session.account_id, "key_rejected", spec.provider)
            raise KeyRefused(422, f"Key rejected by {spec.title}")
        if outcome is not CheckOutcome.VALID:
            raise KeyRefused(503, _UNAVAILABLE.format(title=spec.title))
        status, checked_at = "valid", datetime.now(UTC)
        plaintext = json.dumps({name: secret.reveal() for name, secret in values.items()}).encode()
        if len(plaintext) > MAX_SEALED:
            raise KeyRefused(413, "the key is too long")
        sealed = seal(
            self.instance, account_id=session.account_id, provider=spec.provider, kind=spec.kind, plaintext=plaintext
        )
        expires_at = None if expires_on is None else _end_of(expires_on)
        async with self.pool.connection() as conn, conn.transaction():
            row = await store.put_key(
                conn, session.account_id, spec.provider, spec.kind, sealed, status=status, checked_at=checked_at,
                expires_at=expires_at,
            )
            await store.audit(conn, session.account_id, "key_stored", spec.provider)
        return _status(spec.title, row)

    async def remove(self, session: Session, provider: str) -> None:
        async with self.pool.connection() as conn, conn.transaction():
            if await store.drop_key(conn, session.account_id, provider):
                await store.audit(conn, session.account_id, "key_removed", provider)

    async def statuses(self, session: Session, specs: list[KeySpec]) -> list[KeyStatus]:
        """One status per provider, the same in every browser of the account. A key that is due is checked first, the
        providers side by side (:meth:`_recheck`); the key is opened in memory for that only, never kept."""
        async with self.pool.connection() as conn:
            rows = {row.provider: row for row in await store.key_rows(conn, session.account_id)}
        checked = await asyncio.gather(
            *(self._recheck(session.account_id, spec, rows[spec.provider]) for spec in specs if spec.provider in rows)
        )
        found = {status.provider: status for status in checked}
        return [found.get(spec.provider) or KeyStatus(spec.provider, spec.title, "none") for spec in specs]

    async def _recheck(self, account_id: str, spec: KeySpec, row: store.KeyRow) -> KeyStatus:
        """The status of ``row``, checked again if it is due and this caller claims the check (G5). Accepted: ``valid``
        and a new ``checked_at``. Rejected: the row goes and the audit says ``key_rejected``, in one transaction, and
        the answer says ``none`` with ``rejected``. Anything else leaves the row as it was."""
        if self.check is None or not _due(row) or row.kind != spec.kind:
            return _status(spec.title, row)
        async with self.pool.connection() as conn:
            if not await store.claim_key_check(conn, account_id, row.provider, row.stored_at, CHECK_EVERY):
                return _status(spec.title, row)
        values = _opened(self.instance, account_id, row)
        if values is None:
            return _status(spec.title, row)
        outcome = await self.check(spec.provider, spec.kind, values)
        if outcome is CheckOutcome.VALID:
            async with self.pool.connection() as conn:
                accepted = await store.mark_key_valid(conn, account_id, row.provider, row.stored_at)
            return _status(spec.title, accepted) if accepted is not None else await self._now(account_id, spec)
        if outcome is CheckOutcome.INVALID:
            async with self.pool.connection() as conn, conn.transaction():
                if await store.drop_rejected_key(conn, account_id, row.provider, row.stored_at):
                    await store.audit(conn, account_id, "key_rejected", row.provider)
                    return KeyStatus(spec.provider, spec.title, "none", rejected=True)
            return await self._now(account_id, spec)
        return _status(spec.title, row)

    async def _now(self, account_id: str, spec: KeySpec) -> KeyStatus:
        """The row as it is now, after it changed under a check (replaced or removed meanwhile)."""
        async with self.pool.connection() as conn:
            rows = [row for row in await store.key_rows(conn, account_id) if row.provider == spec.provider]
        return _status(spec.title, rows[0]) if rows else KeyStatus(spec.provider, spec.title, "none")

    async def reseal(self) -> dict[str, int]:
        """Every row of an older version of the instance key that the file still has, sealed again under the current
        one, :data:`RESEAL_BATCH` rows per transaction (rotation, plan §3.2); afterwards the old line may leave the
        file. A row that does not open stays as it is and is counted; it goes once its version leaves the file."""
        counts = {"keys_resealed": 0, "keys_unopened": 0}
        current, after = self.instance.current, ("", "")
        while True:
            async with self.pool.connection() as conn, conn.transaction():
                batch = await store.older_key_rows(conn, current, sorted(self.instance.keys), after, RESEAL_BATCH)
                for account_id, row in batch:
                    opened = unseal(
                        self.instance, account_id=account_id, provider=row.provider, kind=row.kind, row=row.sealed
                    )
                    if opened is None:
                        counts["keys_unopened"] += 1
                        continue
                    again = seal(
                        self.instance, account_id=account_id, provider=row.provider, kind=row.kind, plaintext=opened
                    )
                    await store.rewrap_key(conn, account_id, row.provider, row.sealed.version, again)
                    counts["keys_resealed"] += 1
            if len(batch) < RESEAL_BATCH:
                return counts
            after = (batch[-1][0], batch[-1][1].provider)

    async def _count(self, account_id: str) -> None:
        """Five inputs per account and hour, sixty over all (plan §5); every input counts, the refused ones too."""
        async with self.pool.connection() as conn, conn.transaction():
            mine, my_oldest, every, oldest = await store.key_attempts(conn, account_id)
            if mine >= PER_ACCOUNT or every >= PER_HOUR:
                first = my_oldest if mine >= PER_ACCOUNT else oldest
                raise KeyRefused(429, "Too many tries; try again later", retry_after=_wait(first))
            await store.add_key_attempt(conn, account_id)


_UNAVAILABLE = "The key can't be checked at {title} right now. Try again later."


def _due(row: store.KeyRow) -> bool:
    """A key that has not expired and was never checked, or not in the last :data:`RECHECK_AFTER`."""
    if _effective(row) == "expired":
        return False
    return row.checked_at is None or row.checked_at <= datetime.now(UTC) - RECHECK_AFTER


def _opened(instance: InstanceKeys, account_id: str, row: store.KeyRow) -> dict[str, Secret] | None:
    """The values of a stored key, in memory for one check; ``None`` for a row the instance key no longer opens."""
    plaintext = unseal(instance, account_id=account_id, provider=row.provider, kind=row.kind, row=row.sealed)
    if plaintext is None:
        return None
    try:
        document = json.loads(plaintext)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(document, dict) or not all(isinstance(value, str) for value in document.values()):
        return None
    return {name: Secret(value) for name, value in document.items()}


def _read(spec: KeySpec, body: bytes) -> tuple[dict[str, Secret], date | None]:
    """The values of the form, or :class:`KeyRefused` naming a field of ``spec`` at most."""
    try:
        document = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise KeyRefused(400, "send a JSON object with the fields of the key") from None
    if not isinstance(document, dict):
        raise KeyRefused(400, "send a JSON object with the fields of the key")
    kind = _KINDS[spec.kind]
    if any(name not in spec.fields for name in document):
        raise KeyRefused(422, "unknown field")
    values: dict[str, Secret] = {}
    expires_on: date | None = None
    for name in spec.fields:
        value = document.get(name)
        if value is None or value == "":
            if name in _REQUIRED[spec.kind]:
                raise KeyRefused(422, f"{name}: missing")
            continue
        field = kind[name]
        if not isinstance(value, str):
            raise KeyRefused(422, f"{name}: want text")
        if field.secret:
            if not field.pattern.fullmatch(value):
                raise KeyRefused(422, f"{name}: {field.refusal}")
            values[name] = Secret(value)
        else:
            expires_on = _day(name, value, field.refusal)
    return values, expires_on


def _day(name: str, value: str, refusal: str) -> date:
    try:
        day = date.fromisoformat(value) if _DAY.fullmatch(value) else None
    except ValueError:
        day = None
    if day is None:
        raise KeyRefused(422, f"{name}: {refusal}")
    if day < datetime.now(UTC).date():
        raise KeyRefused(422, f"{name}: the key has expired")
    return day


def _end_of(day: date) -> datetime:
    """A key that expires on ``day`` holds until the end of that day, UTC."""
    return datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(days=1)


def _wait(first: datetime | None) -> int:
    if first is None:
        return 60
    left = first + timedelta(hours=1) - datetime.now(UTC)
    return max(1, int(left.total_seconds()) + 1)


def _effective(row: store.KeyRow) -> str:
    """The stored status, or ``expired`` once the day the user gave is over."""
    if row.expires_at is not None and row.expires_at <= datetime.now(UTC):
        return "expired"
    return row.status


def _expires_on(row: store.KeyRow) -> str | None:
    return None if row.expires_at is None else (row.expires_at - timedelta(days=1)).date().isoformat()


def _status(title: str, row: store.KeyRow) -> KeyStatus:
    return KeyStatus(
        provider=row.provider,
        title=title,
        status=_effective(row),
        expires_on=_expires_on(row),
        checked_at=_iso(row.checked_at),
        stored=_iso(row.stored_at),
    )


def export(rows: list[store.KeyRow]) -> list[dict[str, Any]]:
    """What „Export my data“ says of the keys (adr/0043 §7.3): status and times, never the key or its seal."""
    return [
        {
            "provider": row.provider,
            "kind": row.kind,
            "status": _effective(row),
            "stored": _iso(row.stored_at),
            "checked": _iso(row.checked_at),
            "expires_on": _expires_on(row),
            "last_used": _iso(row.last_used_at),
            "check_tried": _iso(row.check_tried_at),
        }
        for row in rows
    ]


def _iso(moment: datetime | None) -> str | None:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z") if moment is not None else None
