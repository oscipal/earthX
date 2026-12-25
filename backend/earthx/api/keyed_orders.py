"""Whether a job may read with the key of the account that places it (M5-48; docs/plans/m5/m5-48-jobs-mit-key.md §2.5,
§2.9, §9a J3).

An order on an entry whose files need a user's key is placed only by a signed-in account with a key of the entry's
provider that the provider confirmed. It is checked here, at the order, the way a refused tile asks (``Keys.for_a_job``;
G5: a check of the last ten minutes stands). The answers, in the words of the Data catalogue (``docs/ui/leitfaden.md``,
row „Unlock“):

* confirmed and not expiring before the grant ends: the order goes on with a grant `api` signs with the instance key
  (:func:`~earthx.identity.user_keys.grant`), valid for :data:`GRANT_FOR`;
* stored, not confirmed yet: ``409`` „Key stored. Not confirmed by <provider> yet.“;
* refused lately, rejected, expired or none: ``409`` with ``X-EarthX-Locked``;
* the provider could not be asked: ``503`` „The key can't be checked at <provider> right now. Try again later.“;
* expiring before the grant ends: ``409`` „Key for <provider> expires before the job could end.“

The estimate checks nothing: it reads no key (§2.5).
"""

from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta

from earthx.api.key_lock import LOCKED_HEADER, NO_STORE
from earthx.api.viewer import Viewer
from earthx.catalog.providers import KeyProvider
from earthx.identity.accounts import Accounts
from earthx.identity.keys import KeySpec
from earthx.identity.user_keys import grant
from earthx.jobs.submit import KeyedOrder

__all__ = ["GRANT_FOR", "KeyedOrderRefused", "keyed_order"]

#: How long the grant of an order holds: the longest a keyed run may wait and run (plan §2.5, „höchstens 24 h“).
GRANT_FOR = timedelta(hours=24)


class KeyedOrderRefused(Exception):
    """The order is not placed; ``status`` and ``detail`` are the answer, ``headers`` its headers."""

    def __init__(self, status: int, detail: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(detail)
        self.status, self.detail, self.headers = status, detail, {"Cache-Control": NO_STORE, **(headers or {})}


def _locked(provider: KeyProvider, detail: str) -> KeyedOrderRefused:
    return KeyedOrderRefused(409, detail, {LOCKED_HEADER: provider.provider_id})


async def keyed_order(
    accounts: Accounts | None, who: Viewer | None, provider: KeyProvider, *, now: float | None = None
) -> KeyedOrder:
    """The keyed order of ``who``, with its grant, or :class:`KeyedOrderRefused` (module doc)."""
    title = provider.title
    keys = None if accounts is None else accounts.user_keys
    if who is None or keys is None:
        raise _locked(provider, f"Needs a key from {title}")
    spec = KeySpec(provider.provider_id, title, provider.credential.value, provider.fields)
    status, unreachable = await keys.for_a_job(who.account_id, spec)
    if unreachable:
        raise KeyedOrderRefused(503, f"The key can't be checked at {title} right now. Try again later.")
    if status.status == "unconfirmed":
        raise KeyedOrderRefused(409, f"Key stored. Not confirmed by {title} yet.")
    if status.status == "unavailable":
        raise _locked(provider, f"{title} doesn't accept this key right now.")
    if status.status == "expired":
        raise _locked(provider, f"Key for {title} expired. Enter a new one.")
    if status.status != "valid":
        if status.rejected:
            raise _locked(provider, f"Key rejected by {title}. Enter a new one.")
        raise _locked(provider, f"Needs a key from {title}")
    started = time.time() if now is None else now
    until = int(started + GRANT_FOR.total_seconds())
    if status.expires_on is not None and _end_of(status.expires_on) < until:
        raise KeyedOrderRefused(409, f"Key for {title} expires before the job could end.")
    signed = grant(keys.instance, account_id=who.account_id, provider=provider.provider_id, until=until)
    return KeyedOrder(provider.provider_id, who.account_id, signed, until)


def _end_of(expires_on: str) -> float:
    """The end of the day the user gave as „Expires on“, UTC, in seconds since the epoch."""
    day = date.fromisoformat(expires_on)
    return datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() + timedelta(days=1).total_seconds()
