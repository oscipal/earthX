"""The lock on an entry read with a user's own key (adr/0034 §5.4; M5-47 plan §3.4).

Until tiles with a key come (M5-47 PR 2, under ``/keyed/`` in ``api``), every route that reads the files of an entry
with ``W3`` answers ``403`` before any request to the source: no read without a key ever goes to a key host. The header
``X-EarthX-Locked`` names the provider whose key unlocks it, for the lock of the frontend; the answer is never cached.
"""

from __future__ import annotations

from fastapi import HTTPException

from earthx.catalog.registry import DatasetConfig, DatasetRegistry

__all__ = ["LOCKED_HEADER", "NO_STORE", "refuse_keyed"]

#: The header that names the provider of the key an entry needs.
LOCKED_HEADER = "X-EarthX-Locked"
#: An answer about one user's key is that user's alone (adr/0024 R7).
NO_STORE = "private, no-store"


def refuse_keyed(registry: DatasetRegistry, config: DatasetConfig) -> None:
    """``403`` with :data:`LOCKED_HEADER` for an entry whose files need a user's key, nothing for any other."""
    provider = registry.key_provider(config)
    if provider is None:
        return
    raise HTTPException(
        status_code=403,
        detail=f"{config.dataset_id!r} is read with your own key of {provider.title}",
        headers={LOCKED_HEADER: provider.provider_id, "Cache-Control": NO_STORE},
    )
