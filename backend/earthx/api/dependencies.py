"""What the federating client needs besides pgstac: a gateway, and a cache pool.

Two database drivers live in this process on purpose (docs/plans/m1/m1-07-stac-api.md
§5): ``stac-fastapi-pgstac`` speaks ``asyncpg``/``buildpg`` to pgstac itself, and this
module opens a second, small ``psycopg`` pool for the pieces M1-04 and M1-06 already
built on ``psycopg`` — the registry's collection load and the search cache. Rebuilding
either on ``asyncpg`` would touch code that is already accepted and tested, for a pool
this process's traffic does not make the bottleneck.

Two later tasks put the *same* pool to a third use that its name no longer quite
covers: M3-11a reads a materialized dataset's own items through it
(``catalog.pgstac.fetch_item``, from ``api.coverage_route``'s and ``api.tiler``'s
``earthx_cache_pool``), and M3-11c's ``local-sql`` area way
(``catalog.local_coverage.area_coverage``) unions them. Small still, on purpose — only
this process's own traffic, never a bulk read.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from psycopg_pool import AsyncConnectionPool

from earthx.catalog.hosts import address_separate_of
from earthx.catalog.registry import DatasetRegistry
from earthx.gateway import Gateway, GatewayError, Policy, ReadSlots, host_of, inspect_url, instance_share

LOGGER = logging.getLogger("earthx.api.dependencies")

# Small on purpose (§5 of the plan): this process's own traffic, never a bulk read
# — a handful of item reads and one union over a materialized collection's own
# footprints per request, not a batch load (module docstring).
_CACHE_POOL_MIN_SIZE = 1
_CACHE_POOL_MAX_SIZE = 5
_VECTOR_POOL_MAX_SIZE = 5

# M3-07a: the geocoder's own gateway, built and validated separately from the
# registry's (below). An unset `EARTHX_GEOCODER_URL` turns place search off — the
# safe end of the range, like an empty `EARTHX_ALLOWED_HOSTS`.
GEOCODER_URL_ENV = "EARTHX_GEOCODER_URL"
# M6-16 E4 (L7 = 1): the file of the secret the keys of the place-search cache are made with, 64 hex characters
# (`geocode/cache_key`, docs/betrieb.md §9.1, S18). Unset (laptop, CI): a random secret per process start.
GEOCODE_KEY_FILE_ENV = "EARTHX_GEOCODE_KEY_FILE"
_GEOCODE_KEY = re.compile(r"[0-9a-f]{64}")
# M5-18 §3.1: dropped in favour of the instance's one `EARTHX_USER_AGENT`; only named to warn when still set.
RETIRED_GEOCODER_USER_AGENT_ENV = "EARTHX_GEOCODER_USER_AGENT"

# NM4-03: where a client reaches the tiler. The links of a results document that lead there are built from
# this value alone, never from the `Host` header of the request (header injection).
TILER_URL_ENV = "EARTHX_TILER_URL"
# M5-25: the address people and crawlers reach this platform at; the sitemap and the pages of the datasets name it.
PUBLIC_URL_ENV = "EARTHX_PUBLIC_URL"

# ``http(s)://host[:port][/path]``: no credentials, query or fragment, nothing outside the URL-safe characters.
_TILER_BASE = re.compile(
    r"https?://(?:[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?|\[[0-9A-Fa-f:.]+\])(?::(?P<port>[0-9]{1,5}))?(?:/[A-Za-z0-9._~/-]*)?"
)

# Measured against the live service in the plan step (plan §3): Russia's outline at
# the smallest threshold we ask for is a little over 0.6 MB. Tighter than the
# registry gateway's defaults on purpose — this gateway only ever talks to one host
# for one small answer, never a dataset's assets.
_GEOCODER_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_GEOCODER_CONNECTIONS_PER_HOST = 1
_GEOCODER_READ_TIMEOUT_S = 10.0


@dataclass(frozen=True, slots=True)
class GeocoderConfig:
    base_url: str
    cache_secret: bytes = field(repr=False)


class GeocodeKeyError(ValueError):
    """The file of the cache secret is set but not usable; the message names the variable, never the path or a value."""


def geocode_cache_secret(environ: Mapping[str, str] | None = None) -> bytes:
    """The secret of the place-search cache's keys (M6-16 E4): from ``EARTHX_GEOCODE_KEY_FILE``, else random.

    Without the file a process draws its own secret, so the cache only finds what this process wrote; on the server
    the file is set and every process of `api` shares the rows (docs/betrieb.md §9.1, S18).
    """
    values = environ if environ is not None else os.environ
    path = values.get(GEOCODE_KEY_FILE_ENV, "").strip()
    if not path:
        return secrets.token_bytes(32)
    try:
        value = Path(path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        raise GeocodeKeyError(f"{GEOCODE_KEY_FILE_ENV} names a file that cannot be read") from None
    if not _GEOCODE_KEY.fullmatch(value):
        raise GeocodeKeyError(f"{GEOCODE_KEY_FILE_ENV} names a file without 64 hex characters")
    return bytes.fromhex(value)


def resolve_geocoder_config(environ: Mapping[str, str] | None = None) -> GeocoderConfig | None:
    """The geocoder's settings from the environment, or None if place search is off.

    The usage policy of the public service (plan §2.1) asks that it can be switched
    "at our request at any time" "without requiring a software update" — an
    environment variable is what makes that possible without a release.
    """
    values = environ if environ is not None else os.environ
    raw = values.get(GEOCODER_URL_ENV, "").strip()
    if not raw:
        return None
    try:
        secret = geocode_cache_secret(values)
    except GeocodeKeyError as error:
        LOGGER.warning(f"{error}; place search stays off")
        return None
    return GeocoderConfig(base_url=raw.rstrip("/"), cache_secret=secret)


def warn_retired_settings(environ: Mapping[str, str] | None = None) -> None:
    """Say at start that a setting this process no longer reads is still set; never its value."""
    values = environ if environ is not None else os.environ
    if values.get(RETIRED_GEOCODER_USER_AGENT_ENV, "").strip():
        LOGGER.warning(
            f"{RETIRED_GEOCODER_USER_AGENT_ENV} is no longer read; the geocoder sends EARTHX_USER_AGENT like every request"
        )


def resolve_tiler_base(environ: Mapping[str, str] | None = None) -> str | None:
    """The public base URL of the tiler from the environment, without a trailing slash; None if unset or unusable.

    Only ``http`` or ``https`` with a host, no credentials, no query, no fragment: anything else would
    put something into the links of every results document that the operator did not mean. An unusable
    value is logged without the value itself and treated like an unset one.
    """
    values = environ if environ is not None else os.environ
    raw = values.get(TILER_URL_ENV, "").strip().rstrip("/")
    if not raw:
        return None
    match = _TILER_BASE.fullmatch(raw)
    if match is None or int(match["port"] or 0) > 65535:
        LOGGER.warning(f"{TILER_URL_ENV} is set but not usable; the tiles link stays relative")
        return None
    return raw


def resolve_public_base(environ: Mapping[str, str] | None = None) -> str | None:
    """The platform's public base URL (M5-25), without a trailing slash; None if unset.

    The same form as :func:`resolve_tiler_base`, but an unusable value stops the start: the sitemap would otherwise
    announce addresses the operator did not mean. The error names the variable, never its value.
    """
    values = environ if environ is not None else os.environ
    raw = values.get(PUBLIC_URL_ENV, "").strip().rstrip("/")
    if not raw:
        return None
    match = _TILER_BASE.fullmatch(raw)
    if match is None or int(match["port"] or 0) > 65535:
        raise ValueError(f"{PUBLIC_URL_ENV} is set but not an http(s) address without query, fragment or credentials")
    return raw


def build_geocoder(environ: Mapping[str, str] | None = None) -> tuple[Gateway, GeocoderConfig] | None:
    """The geocoder's own gateway and its resolved settings, or None if place search
    is unset or not usable.

    A bad ``EARTHX_GEOCODER_URL`` disables place search rather than this whole
    process — nothing else in `api` depends on it. Checked once at startup, not on
    every request: only ``https``, no credentials, the standard port, and no query
    string of its own (appending our own request parameters to one would otherwise
    silently replace or merge with whatever was already there).
    """
    config = resolve_geocoder_config(environ)
    if config is None:
        return None
    try:
        if "?" in config.base_url:
            raise GatewayError(f"{GEOCODER_URL_ENV} must not carry a query string")
        policy = Policy(
            allowed_hosts=frozenset({host_of(config.base_url)}),
            max_response_bytes=_GEOCODER_MAX_RESPONSE_BYTES,
            max_connections_per_host=_GEOCODER_CONNECTIONS_PER_HOST,
            read_timeout_s=_GEOCODER_READ_TIMEOUT_S,
            group_by_address=True,
            kind="geocode",
        )
        inspect_url(config.base_url, policy)
    except GatewayError:
        # Never the value itself (KLAERUNGEN D "keine internen URLs ... in Logs"):
        # a GatewayError's own text never repeats the raw URL, only the reason
        # (gateway/errors.py), so `exc_info=True` here cannot leak it either.
        LOGGER.warning(f"{GEOCODER_URL_ENV} is set but not usable; place search stays off", exc_info=True)
        return None
    return Gateway(policy), config


def policy_from_registry(registry: DatasetRegistry, *, instances: int = 1) -> Policy:
    """The gateway's allowlist, from the sources the registry actually names.

    KLAERUNGEN B13 / the ``Policy`` docstring: from M1-04 on, the registry decides the
    allowlist, not an environment variable — a dataset added to the registry is
    automatically one the gateway may reach, and nothing else is.
    """
    hosts = {host_of(config.source.endpoint) for config in registry}
    # The assets lie on a different host from the catalogue, and without this line the
    # search works while every read of a COG is refused (adr/0006 §3.3, D12). The field
    # has no default: a dataset that names no asset host opens nothing, which is the
    # safe end of the range.
    hosts |= {host for config in registry for host in config.source.asset_hosts}
    # The caps per host of hosts.yaml (M5-36), this instance's share of them: ``instances`` processes `api` and `tiler`
    # share each cap until the egress proxy of M6 (G4). No interval: tiles and search keep none (G3), but see below.
    connections = {host: instance_share(limit.connections, instances) for host, limit in registry.host_limits.items()}
    if over := sorted(host for host, limit in registry.host_limits.items() if limit.connections < instances):
        LOGGER.warning(
            "%d instances share a cap smaller than their number on %s: each reads with one, together more than the cap",
            instances,
            ", ".join(over),
        )
    # The one exception to G3 (M5-47 S5): a source whose catalogue answers a burst with 429 keeps its spacing for all
    # instances together, so each takes ``instances`` times as long.
    intervals = {
        host: limit.search_interval_s * instances
        for host, limit in registry.host_limits.items()
        if limit.search_interval_s is not None
    }
    return Policy(
        allowed_hosts=frozenset(hosts),
        host_connections=connections,
        host_intervals=intervals,
        max_connections_per_host=instance_share(Policy.max_connections_per_host, instances),
        # Tiles of a host without a line would keep the places of its address (Takt je Adresse §12, M6-26 F6). Every
        # host of a full entry has a line and stays apart (§3.3), so today this groups none: it readies the route.
        group_by_address=True,
        address_separate=address_separate_of(registry.host_limits),
        kind="read",
        # The hosts a user's key may be signed for (M5-46 plan §3.2): the `credential` of their line in hosts.yaml.
        key_hosts={
            host: limit.credential for host, limit in registry.host_limits.items() if limit.credential and host in hosts
        },
    )


def build_gateway(policy: Policy, slots: ReadSlots) -> Gateway:
    """One gateway for the process, built once at startup like the DB pools are, on the process's counter per host."""
    return Gateway(policy, slots=slots)


@asynccontextmanager
async def vector_pool() -> AsyncIterator[AsyncConnectionPool]:
    """The connections of the vector arm of the dataset search, which runs beside the full text (M5-23 plan §4.5).

    A pool of its own (A3): a search holds one connection of the cache pool and one of this, never two of one pool, so
    searches under load cannot each hold one and wait for another.
    """
    async with cache_pool(max_size=_VECTOR_POOL_MAX_SIZE) as pool:
        yield pool


@asynccontextmanager
async def cache_pool(*, max_size: int = _CACHE_POOL_MAX_SIZE) -> AsyncIterator[AsyncConnectionPool]:
    """A small pool for the search cache, opened for the process lifetime.

    Connection details come from the standard ``PG*`` environment variables (libpq
    convention), the same ones ``earthx.catalog.load`` and CI already use — no
    second place to configure them.
    """
    pool = AsyncConnectionPool(
        conninfo="",
        min_size=_CACHE_POOL_MIN_SIZE,
        max_size=max_size,
        kwargs={"autocommit": True},
        open=False,
    )
    await pool.open(wait=True)
    try:
        yield pool
    finally:
        await pool.close()
