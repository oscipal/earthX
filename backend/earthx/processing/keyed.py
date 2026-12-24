"""The key a run reads with, in the child of the run (M5-48; docs/plans/m5/m5-48-jobs-mit-key.md §2.3, §2.4; adr/0034
§5.4).

A run on an entry whose files lie on a key host (``credential`` in ``hosts.yaml``) reads them only with the key of the
account that placed the order. The supervisor hands its values to the child over the pipe; the child builds the
:class:`~earthx.readers.credential.Credential` here (:func:`credential_for`), the way of the reads (a gateway of the
child's own with the hosts of the recipe and the run's share of the key's connections, :func:`run_key_for`) and hands
both to the core as :class:`RunKey`. While :func:`reading_with` holds it, the core opens an asset on a key host as a
:class:`~earthx.readers.cog.KeyedAsset` with that key (:func:`open_ref`, :func:`reader_for`); an asset there without
the key of its provider fails before its first read (:class:`~earthx.processing.errors.CredentialMissing`). Nothing of
the key leaves the child: not the recipe, not a file of the work directory, not a log line.

`api` sets the same for a tile with an operator under ``/keyed/`` (J9), through :func:`set_for_request`.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import cache
from typing import Any

from earthx.access.resolve import ResolvedAsset, open_asset_ref
from earthx.catalog.datasets import CATALOG_DIR
from earthx.catalog.providers import PROVIDERS_FILE, KeyProvider, load_providers
from earthx.processing.errors import CredentialMissing, UnsupportedRecipe
from earthx.processing.source_turns import host_line
from earthx.readers.access import ReadAccess, hosts_for
from earthx.readers.cog import AssetPath, CogReader, KeyedAsset, keyed_asset
from earthx.readers.credential import KINDS, Credential, in_use
from earthx.readers.keyed import KeyedVia, child_via
from earthx.readers.zarr_reader import ZarrAsset

__all__ = [
    "KEY_WAIT_S",
    "RunKey",
    "credential_for",
    "key_provider_of",
    "open_ref",
    "reader_for",
    "reading_with",
    "run_key_for",
    "set_for_request",
]

#: How long the child of a keyed run waits for its key from the supervisor (plan §2.3).
KEY_WAIT_S = 10.0
#: The account a run's places are counted under: the child reads with one key only.
_RUN_ACCOUNT = "run"


@dataclass(frozen=True, eq=False)
class RunKey:
    """The key of one run (or one request of ``/keyed/``) and the way its reads go; prints as the provider alone."""

    provider: str
    region: str
    account: str = field(repr=False)
    credential: Credential = field(repr=False)
    via: KeyedVia = field(repr=False)
    #: The policy the assets of a run are cleared with (the child's gateway); ``None`` in `api`, whose own clears them.
    policy: Any = field(default=None, repr=False)
    resolve: Any = field(default=None, repr=False)


_KEY: ContextVar[RunKey | None] = ContextVar("earthx_run_key", default=None)


@cache
def _providers() -> Mapping[str, KeyProvider]:
    return load_providers(CATALOG_DIR / PROVIDERS_FILE)


def key_provider_of(hrefs: list[str]) -> str | None:
    """The provider whose key the run needs, from the ``credential`` of the hosts it reads; ``None`` for none.

    A recipe that reads from the key hosts of two providers is none this core runs (one key per run)."""
    providers = {line.credential for host in hosts_for(hrefs) if (line := host_line(host)) and line.credential}
    if len(providers) > 1:
        raise UnsupportedRecipe("a run reads with the key of one provider")
    return next(iter(providers), None)


def credential_for(provider_id: str, values: Mapping[str, str]) -> Credential:
    """The :class:`Credential` of ``values`` for ``provider_id``; :class:`CredentialMissing` for anything else."""
    provider = _providers().get(provider_id)
    if provider is None or not isinstance(values, Mapping):
        raise CredentialMissing("no key of this provider")
    kind = provider.credential.value
    try:
        return Credential(provider_id, kind, {name: values[name] for name in KINDS[kind]})
    except (KeyError, TypeError, ValueError):
        raise CredentialMissing("the key does not have the values of its kind") from None


@contextmanager
def run_key_for(
    provider_id: str, values: Mapping[str, str], hrefs: list[str], *, transport: Any = None, resolve: Any = None
) -> Iterator[RunKey]:
    """The :class:`RunKey` of a run with these values of the key: the hosts of the recipe allowed, those of the provider
    as key hosts, the run's places of ``job_connections_per_key`` (§2.8). The gateway closes with the block."""
    credential = credential_for(provider_id, values)
    provider = _providers()[provider_id]
    hosts = hosts_for(hrefs)
    key_hosts = {host: provider_id for host in hosts if host in provider.key_hosts}
    extra = {} if resolve is None else {"resolve": resolve}
    with child_via(hosts, key_hosts, {provider_id: provider.job_connections_per_key}, transport=transport, **extra) as (
        via,
        policy,
    ):
        yield RunKey(provider_id, provider.s3_region, _RUN_ACCOUNT, credential, via, policy, resolve)


@contextmanager
def reading_with(key: RunKey | None) -> Iterator[None]:
    """The core reads with ``key`` in the block (``None``: without one); its values are hidden in every log record."""
    token = _KEY.set(key)
    try:
        if key is None:
            yield
        else:
            with in_use(key.credential):
                yield
    finally:
        _KEY.reset(token)


def provider_in_use() -> str | None:
    """The provider whose key the reads of this run go with, ``None`` without one: for the provenance (§2.9)."""
    key = _KEY.get()
    return None if key is None else key.provider


def set_for_request(key: RunKey) -> None:
    """The key of one request of ``/keyed/`` in `api`, set in the request's own context like ``KEYED_READ``."""
    _KEY.set(key)


def open_ref(ref: ResolvedAsset, access: ReadAccess, **options: Any) -> AssetPath | ZarrAsset:
    """What the core opens for ``ref``: on a key host a :class:`KeyedAsset` with the run's key, anywhere else what
    :func:`~earthx.access.resolve.open_asset_ref` clears. An asset on a key host without that provider's key fails."""
    (host,) = hosts_for([ref.href])
    line = host_line(host)
    if line is None or line.credential is None:
        return open_asset_ref(ref, access.policy, access.resolve, **options)
    key = _KEY.get()
    if key is None or key.provider != line.credential or key.policy is None:
        raise CredentialMissing("this file is read with a key, and the run has none of its provider")
    if ref.refs is not None or ref.reader != "cog":
        raise UnsupportedRecipe("only a COG is read with a key")
    extra = {} if key.resolve is None else {"resolve": key.resolve}
    return keyed_asset(
        ref.href,
        key.policy,
        dataset_id=ref.dataset_id,
        item_id=ref.item_id,
        asset=ref.asset,
        georeferencing=ref.georeferencing,
        provider=key.provider,
        region=key.region,
        via=key.via,
        **extra,
    )


def reader_for(target: AssetPath, **params: Any) -> CogReader:
    """The reader of a COG path; a :class:`KeyedAsset` opened with the key of the run (or the request)."""
    if not isinstance(target, KeyedAsset):
        return CogReader(target, **params)
    key = _KEY.get()
    if key is None or key.provider != target.provider:
        raise CredentialMissing("this file is read with a key, and the run has none of its provider")
    return CogReader(target, credential=key.credential, account=key.account, **params)
