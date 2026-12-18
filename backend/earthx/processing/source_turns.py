"""Places, spacing and read timeout per host from ``hosts.yaml``, and the guard's limits, as plain data (M6-26).

`jobs` imports no `catalog` (architekturplan.md 3.1): its entry point asks here once at start and hands the numbers to
the supervisor, which keeps the turns of every host in Postgres. The estimate of a run asks here for the spacing of its
hosts (§2.4), and the child of a run for their read timeouts (F7). A file is read, never a source or a database.

:func:`pace_reads` is that of `readers`, here for the child of a run, which imports no `readers`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import cache

from earthx.catalog.datasets import CATALOG_DIR
from earthx.catalog.hosts import HOSTS_FILE, HostLimit, load_address_separate, load_host_limits
from earthx.catalog.source_guard import load_source_guard
from earthx.readers.limits import pace_reads

__all__ = [
    "address_separate_hosts",
    "failed_connect_limits",
    "host_interval",
    "host_line",
    "pace_reads",
    "source_turn_limits",
]


@cache
def _limits() -> Mapping[str, HostLimit]:
    return load_host_limits(CATALOG_DIR / HOSTS_FILE)


def source_turn_limits(limits: Mapping[str, HostLimit] | None = None) -> dict[str, tuple[int, float]]:
    """Every host of ``hosts.yaml`` with its cap and spacing for the runs and copies; no spacing there is none."""
    rows = _limits() if limits is None else limits
    return {host: (limit.connections, limit.interval_s or 0.0) for host, limit in rows.items()}


def address_separate_hosts() -> frozenset[str]:
    """The hosts of ``address_separate`` in ``hosts.yaml``: without a line, but with a turn of their own and not of their
    address (Takt je Adresse §3.3), for the copies of the display way (M6-26 §2.5)."""
    return load_address_separate(CATALOG_DIR / HOSTS_FILE)


def failed_connect_limits() -> tuple[int, float, float]:
    """``max``, ``window_s`` and ``pause_s`` of the guard's failed connections (``source_guard.yaml``, M6-30 V2)."""
    guard = load_source_guard()
    return guard.failed_max, guard.failed_window_s, guard.failed_pause_s


def host_line(host: str, limits: Mapping[str, HostLimit] | None = None) -> HostLimit | None:
    """The line of ``host`` in ``hosts.yaml`` or of its nearest parent, as the gateway's allowlist matches a subdomain;
    ``None`` for a host with none (the object store behind a result, adr/0015 §14c: no source, no turn)."""
    rows = _limits() if limits is None else limits
    labels = host.split(".")
    for start in range(len(labels) - 1):
        limit = rows.get(".".join(labels[start:]))
        if limit is not None:
            return limit
    return None


def host_interval(hosts: Iterable[str], limits: Mapping[str, HostLimit] | None = None) -> float:
    """The longest spacing of ``hosts`` by their lines; 0 for none."""
    lines = (host_line(host, limits) for host in hosts)
    return max((line.interval_s or 0.0 for line in lines if line is not None), default=0.0)
