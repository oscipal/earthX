"""What the routes under `/keys` do, without HTTP (M5-45; docs/plans/m5/m5-45-keys-am-konto.md §2, §4, §5).

A user stores one key per provider at their account; it is sealed under the instance key
(:mod:`earthx.identity.user_keys`), every browser of the account sees the same status, and the answer is the status
only. `identity` imports nothing of the platform: `api` hands over what
``providers.yaml`` says of a provider as :class:`KeySpec` and the way to check a key as :class:`KeyCheck`. Every
refusal is a :class:`KeyRefused` with a fixed text that names a field at most, never a value, a length or a character
of it.

The check (M5-46; docs/plans/m5/m5-46-gateway-nachweis.md §5; adr/0034 §6.3 with Otto's addenda; M5-47 plan §3.11):

- ``PUT`` stores a key the provider accepts (*valid*, confirmed) or does not know yet (*unconfirmed*, H22 = 1; a new key
  can take hours to reach every node of the provider). A key it rejects is not stored and counts as ``key_rejected``.
- ``GET /keys`` asks again for a key checked more than :data:`RECHECK_AFTER` ago, and at once for an unconfirmed key or
  one the provider refused lately, at most once per :data:`CHECK_EVERY` (G5).
- A confirmed key goes only after :data:`REJECTIONS` checks over at least :data:`REJECTED_FOR` in which every attempt
  rejected it (H23 = 1); a yes in between starts the count again. Not known to the provider leaves it *unavailable* for
  now and never deletes it. An unconfirmed key goes at its first rejection (H27 = 1), or once it is
  :data:`UNCONFIRMED_FOR` old without a yes; both are found at a check, never by a job of their own.
- A key that cannot be checked stays as it is; deleting is not undone. Every ``key_rejected`` names the code that led to
  it (``SignatureDoesNotMatch`` or ``InvalidAccessKeyId``), nothing else of an answer.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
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
#: A run that reports a refusal of the key has it checked again once the last check is this old (M5-48, J-K5): a
#: report comes once per attempt and one run with the key per account and provider reads at a time (§2.8).
REPORT_CHECK_EVERY = timedelta(minutes=1)
#: A confirmed key goes after this many rejected checks over at least this long (M5-47 H23 = 1).
REJECTIONS = 3
REJECTED_FOR = timedelta(minutes=30)
#: An unconfirmed key goes once it is this old without a yes (M5-47 H23 = 1; Otto measured 15 min to about 21 h).
UNCONFIRMED_FOR = timedelta(hours=24)
#: The codes the audit learns (M5-47 plan §3.11).
REJECTED_CODE = "SignatureDoesNotMatch"
UNKNOWN_CODE = "InvalidAccessKeyId"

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
    #: The provider read the check object with the key: confirmed.
    VALID = "valid"
    #: ``SignatureDoesNotMatch`` (with ``strict``: from every attempt).
    INVALID = "invalid"
    #: ``InvalidAccessKeyId`` without a yes: not, or not yet, known to the provider.
    UNKNOWN = "unknown"
    UNAVAILABLE = "unavailable"


class KeyCheck(Protocol):
    """The way a key is checked (M5-46 sets one in `api`, through `gateway`; adr/0034 §6.3). ``strict`` for a confirmed
    key: rejected only when every attempt rejects it (M5-47 H23)."""

    async def __call__(
        self, provider: str, kind: str, values: Mapping[str, Secret], *, strict: bool = False
    ) -> CheckOutcome: ...


@dataclass(frozen=True)
class KeySpec:
    """What `api` reads for a provider in ``providers.yaml``: id, title, kind and the fields of its form."""

    provider: str
    title: str
    kind: str
    fields: tuple[str, ...]


@dataclass(frozen=True)
class OpenedKey:
    """A stored key opened for a read: when it was stored (it names the row), what ``/keys`` says of it, its values."""

    stored_at: datetime
    shown: str
    values: dict[str, Secret] = field(repr=False)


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
        #: Told the account and the provider (``None``: every provider) when a key is stored, removed or deleted, so
        #: that what a service keeps of it in memory goes at once (M5-47 plan §3.4, H12, H30).
        self.on_change: Callable[[str, str | None], None] | None = None

    def changed(self, account_id: str, provider: str | None) -> None:
        if self.on_change is not None:
            self.on_change(account_id, provider)

    async def opened(self, account_id: str, spec: KeySpec) -> OpenedKey | None:
        """The account's key for ``spec`` with its values, opened in memory, if it may read now (stored, not expired, of
        the provider's kind; M5-47 plan §3.4, step 3); ``None`` otherwise.

        Asks nothing of the provider, except for a key still unconfirmed :data:`UNCONFIRMED_FOR` after it was stored:
        that one is checked now, at its next use, and deleted if the provider still does not know it (H23 = 1)."""
        row = await self._row(account_id, spec)
        if row is not None and _shown(row) == "unconfirmed" and row.stored_at <= datetime.now(UTC) - UNCONFIRMED_FOR:
            await self._recheck(account_id, spec, row, due=True)
            row = await self._row(account_id, spec)
        if row is None or row.kind != spec.kind or not usable(row):
            return None
        values = _opened(self.instance, account_id, row)
        return None if values is None else OpenedKey(row.stored_at, _shown(row), values)

    async def used_by_a_run(self, account_id: str, spec: KeySpec) -> OpenedKey | None:
        """The key a run of the account reads with (M5-48 plan §2.1): :meth:`opened`, and the audit says ``key_used``
        with the provider and nothing of the run (J15)."""
        found = await self.opened(account_id, spec)
        if found is not None:
            async with self.pool.connection() as conn:
                await store.audit(conn, account_id, "key_used", spec.provider)
        return found

    async def _row(self, account_id: str, spec: KeySpec) -> store.KeyRow | None:
        async with self.pool.connection() as conn:
            rows = [row for row in await store.key_rows(conn, account_id) if row.provider == spec.provider]
        return rows[0] if rows else None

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
                await store.audit(conn, session.account_id, "key_rejected", spec.provider, code=REJECTED_CODE)
            raise KeyRefused(422, f"Key rejected by {spec.title}")
        if outcome is CheckOutcome.UNAVAILABLE:
            raise KeyRefused(503, _UNAVAILABLE.format(title=spec.title))
        now = datetime.now(UTC)
        # Not known to the provider yet: stored unconfirmed, as tried now (H22 = 1).
        status, checked_at = ("valid", now) if outcome is CheckOutcome.VALID else ("unchecked", None)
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
                expires_at=expires_at, tried_at=now,
            )
            await store.audit(conn, session.account_id, "key_stored", spec.provider)
        self.changed(session.account_id, spec.provider)
        return _status(spec.title, row)

    async def remove(self, session: Session, provider: str) -> None:
        async with self.pool.connection() as conn, conn.transaction():
            if await store.drop_key(conn, session.account_id, provider):
                await store.audit(conn, session.account_id, "key_removed", provider)
        self.changed(session.account_id, provider)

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

    async def recheck(self, account_id: str, spec: KeySpec) -> KeyStatus:
        """The status of the account's key for ``spec`` after a check, if one is due and claimed (G5): the way a tile
        whose read the provider refused asks (M5-47 H24 = 1). Without a key the status is ``none``."""
        async with self.pool.connection() as conn:
            rows = [row for row in await store.key_rows(conn, account_id) if row.provider == spec.provider]
        if not rows:
            return KeyStatus(spec.provider, spec.title, "none")
        return await self._recheck(account_id, spec, rows[0], due=True)

    async def refused_in_use(self, account_id: str, spec: KeySpec, *, rejected: bool) -> KeyStatus:
        """A run read with the account's key and the provider refused it (M5-48 plan §2.7; Gesamtprobe J-K5): checked
        again unless the last check is less than :data:`REPORT_CHECK_EVERY` old (G5 keeps :data:`CHECK_EVERY` for the
        rest, so a job right after "Unlock" lost its refusal). Without a check the refusal is kept all the same: the key
        shows as refused lately, and ``GET /keys`` asks again once a check is free. However many runs report it, that
        counts as one rejection at most: deleting it takes checks (H23); a yes ends the refusal."""
        async with self.pool.connection() as conn:
            rows = [row for row in await store.key_rows(conn, account_id) if row.provider == spec.provider]
        if not rows:
            return KeyStatus(spec.provider, spec.title, "none")
        seen: list[CheckOutcome] = []
        status = await self._recheck(account_id, spec, rows[0], due=True, seen=seen, every=REPORT_CHECK_EVERY)
        if seen:
            return status
        async with self.pool.connection() as conn:
            noted = await store.note_key_refused_in_use(conn, account_id, spec.provider, rows[0].stored_at, rejected=rejected)
        return status if noted is None else _status(spec.title, noted)

    async def for_a_job(self, account_id: str, spec: KeySpec) -> tuple[KeyStatus, bool]:
        """The status of the account's key when it places a job that reads with it (M5-48 plan §2.5): checked as
        :meth:`recheck` does (G5: a check of the last ten minutes stands), and whether the provider could not be asked
        now. Without a key the status is ``none``."""
        async with self.pool.connection() as conn:
            rows = [row for row in await store.key_rows(conn, account_id) if row.provider == spec.provider]
        if not rows:
            return KeyStatus(spec.provider, spec.title, "none"), False
        seen: list[CheckOutcome] = []
        status = await self._recheck(account_id, spec, rows[0], due=True, seen=seen)
        return status, seen == [CheckOutcome.UNAVAILABLE]

    async def confirm(self, account_id: str, provider: str, stored_at: datetime) -> bool:
        """The first yes in use (a tile read with the key, M5-47 H22): an unconfirmed key, or one refused lately, is
        confirmed. False if the row was replaced or removed meanwhile."""
        async with self.pool.connection() as conn:
            return await store.mark_key_valid(conn, account_id, provider, stored_at) is not None

    async def _recheck(
        self,
        account_id: str,
        spec: KeySpec,
        row: store.KeyRow,
        *,
        due: bool = False,
        seen: list[CheckOutcome] | None = None,
        every: timedelta = CHECK_EVERY,
    ) -> KeyStatus:
        """The status of ``row``, checked again if it is due (or the caller says so) and this caller claims the check
        (G5); what each outcome does is the module doc's. Anything not named there leaves the row as it was."""
        if self.check is None or _effective(row) == "expired" or row.kind != spec.kind or not (due or _due(row)):
            return _status(spec.title, row)
        async with self.pool.connection() as conn:
            if not await store.claim_key_check(conn, account_id, row.provider, row.stored_at, every):
                return _status(spec.title, row)
        values = _opened(self.instance, account_id, row)
        if values is None:
            return _status(spec.title, row)
        confirmed = row.status == "valid"
        outcome = await self.check(spec.provider, spec.kind, values, strict=confirmed)
        if seen is not None:
            seen.append(outcome)
        if outcome is CheckOutcome.VALID:
            async with self.pool.connection() as conn:
                accepted = await store.mark_key_valid(conn, account_id, row.provider, row.stored_at)
            return _status(spec.title, accepted) if accepted is not None else await self._now(account_id, spec)
        if confirmed:
            return await self._refused_confirmed(account_id, spec, row, outcome)
        now = datetime.now(UTC)
        if outcome is CheckOutcome.INVALID:
            return await self._drop(account_id, spec, row, REJECTED_CODE)
        if outcome is CheckOutcome.UNKNOWN and row.stored_at <= now - UNCONFIRMED_FOR:
            return await self._drop(account_id, spec, row, UNKNOWN_CODE)
        return _status(spec.title, row)

    async def _refused_confirmed(
        self, account_id: str, spec: KeySpec, row: store.KeyRow, outcome: CheckOutcome
    ) -> KeyStatus:
        """A confirmed key that the check did not confirm: one more rejection, and the row goes once there are
        :data:`REJECTIONS` over :data:`REJECTED_FOR`; not known, and it is unavailable for now (H23 = 1)."""
        async with self.pool.connection() as conn:
            if outcome is CheckOutcome.INVALID:
                noted = await store.note_key_rejection(conn, account_id, row.provider, row.stored_at)
            elif outcome is CheckOutcome.UNKNOWN:
                noted = await store.note_key_unknown(conn, account_id, row.provider, row.stored_at)
            else:
                return _status(spec.title, row)
        if noted is None:
            return await self._now(account_id, spec)
        if outcome is CheckOutcome.INVALID and noted.rejections >= REJECTIONS and noted.rejected_since is not None:
            if noted.rejected_since <= datetime.now(UTC) - REJECTED_FOR:
                return await self._drop(account_id, spec, noted, REJECTED_CODE)
        return _status(spec.title, noted)

    async def _drop(self, account_id: str, spec: KeySpec, row: store.KeyRow, code: str) -> KeyStatus:
        """The row goes and the audit says ``key_rejected`` with ``code``, in one transaction; the answer says ``none``
        with ``rejected``, once (G11)."""
        async with self.pool.connection() as conn, conn.transaction():
            dropped = await store.drop_rejected_key(conn, account_id, row.provider, row.stored_at)
            if dropped:
                await store.audit(conn, account_id, "key_rejected", row.provider, code=code)
        if dropped:
            self.changed(account_id, row.provider)
            # The day the user gave stays in the answer that deleted it: past it, the page says "expired" (M5-47 H11 = 1).
            return KeyStatus(spec.provider, spec.title, "none", expires_on=_expires_on(row), rejected=True)
        return await self._now(account_id, spec)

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
    """A key that has not expired and is unconfirmed, was refused lately, or was not checked in the last
    :data:`RECHECK_AFTER`."""
    if _effective(row) == "expired":
        return False
    if row.checked_at is None or row.rejections or row.unknown_since is not None:
        return True
    return row.checked_at <= datetime.now(UTC) - RECHECK_AFTER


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


def _shown(row: store.KeyRow) -> str:
    """What ``/keys`` answers (M5-47 plan §3.11): ``valid``, ``unconfirmed`` (stored, no yes yet), ``unavailable`` (a
    confirmed key the provider refused lately) or ``expired``."""
    effective = _effective(row)
    if effective == "unchecked":
        return "unconfirmed"
    if effective == "valid" and (row.rejections or row.unknown_since is not None):
        return "unavailable"
    return effective


#: The answers of ``/keys`` with which a key is read: a tile may confirm an unconfirmed one (M5-47 H22).
USABLE = frozenset({"valid", "unconfirmed", "unavailable"})


def usable(row: store.KeyRow) -> bool:
    """Whether ``row`` may read: stored and not expired (M5-47 plan §3.4, step 3)."""
    return _shown(row) in USABLE


def _expires_on(row: store.KeyRow) -> str | None:
    return None if row.expires_at is None else (row.expires_at - timedelta(days=1)).date().isoformat()


def _status(title: str, row: store.KeyRow) -> KeyStatus:
    return KeyStatus(
        provider=row.provider,
        title=title,
        status=_shown(row),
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
