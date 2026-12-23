"""The lock on an entry read with a user's own key (adr/0034 §5.4; M5-47 plan §3.4).

Every route that reads the files of an entry with ``W3`` answers ``403`` before any request to the source, except under
``/keyed/`` in ``api`` (:mod:`earthx.api.keyed_tiles`): no read without a key ever goes to a key host. The header
``X-EarthX-Locked`` names the provider whose key unlocks it, for the lock of the frontend; the answer is never cached.

:data:`KEYED_READ` is what ``/keyed/`` hands the tile routes of :mod:`earthx.api.tiler` for one request, once the key of
the account has passed its check: the provider, the opened key, the account and the way the reads go. Set in that
request's own context; a request without it is locked as before.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field

from fastapi import HTTPException

from earthx.catalog.registry import DatasetConfig, DatasetRegistry
from earthx.readers.credential import Credential
from earthx.readers.keyed import KeyedVia

__all__ = ["KEYED_READ", "LOCKED_HEADER", "NO_STORE", "KeyedRead", "locked", "refuse_keyed"]

#: The header that names the provider of the key an entry needs.
LOCKED_HEADER = "X-EarthX-Locked"
#: An answer about one user's key is that user's alone (adr/0024 R7).
NO_STORE = "private, no-store"




@dataclass(frozen=True)
class KeyedRead:
    """One request's reads with the key of ``account`` for ``provider``; ``credential`` never leaves the process."""

    provider: str
    region: str
    account: str = field(repr=False)
    credential: Credential = field(repr=False)
    via: KeyedVia = field(repr=False)


KEYED_READ: ContextVar[KeyedRead | None] = ContextVar("earthx_keyed_read", default=None)


def locked(provider_id: str, title: str, dataset_id: str | None = None) -> HTTPException:
    what = repr(dataset_id) if dataset_id is not None else "this entry"
    return HTTPException(
        status_code=403,
        detail=f"{what} is read with your own key of {title}",
        headers={LOCKED_HEADER: provider_id, "Cache-Control": NO_STORE},
    )


def refuse_keyed(registry: DatasetRegistry, config: DatasetConfig) -> None:
    """``403`` with :data:`LOCKED_HEADER` for an entry whose files need a user's key, nothing for any other.

    Within a request of ``/keyed/`` (:data:`KEYED_READ` set) the entry has to be one of that key's provider instead,
    and any other is a ``404``: ``/keyed/`` serves nothing else.
    """
    provider = registry.key_provider(config)
    keyed = KEYED_READ.get()
    if keyed is not None:
        if provider is None or provider.provider_id != keyed.provider:
            raise HTTPException(status_code=404, detail=f"no dataset {config.dataset_id!r} read with a key")
        return
    if provider is None:
        return
    raise locked(provider.provider_id, provider.title, config.dataset_id)
