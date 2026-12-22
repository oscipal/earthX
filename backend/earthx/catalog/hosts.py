"""The limits per host, for all instances of the platform together (M5-36 §3.1, G1, G2).

One file, ``backend/catalog/hosts.yaml``, one entry per host: a limit is a rule of the source, and a host serves
several datasets. Read as strictly as the entries; whether every host of the registry has an entry, and every entry a
host, is checked where both meet (:class:`~earthx.catalog.registry.DatasetRegistry`). The shells turn the limits into a
:class:`~earthx.gateway.Policy`; `gateway` reads only the keys of ``blocked`` itself (``EARTHX_BLOCKED_HOSTS_FILE``,
M6-31), so that every policy of every service carries them. :func:`load_blocked` checks the rest of each line.
"""

from __future__ import annotations

import datetime
import math
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from earthx.catalog.entry_files import EntryFileError, read_yaml
from earthx.catalog.providers import PROVIDER_ID
from earthx.gateway import UrlRejected, normalize_host
from earthx.gateway.policy import MAX_CONNECTIONS_PER_HOST, MAX_INTERVAL_S, MAX_READ_TIMEOUT_S

__all__ = [
    "BLOCK_REASONS",
    "HARVEST_MIN_INTERVAL_S",
    "HOSTS_FILE",
    "BlockedHost",
    "HostLimit",
    "HostLimits",
    "address_separate_of",
    "harvest_interval",
    "harvest_intervals",
    "load_address_separate",
    "load_blocked",
    "load_host_limits",
]

HOSTS_FILE = "hosts.yaml"
_FIELDS = {"connections", "interval_s", "harvest_interval_s", "search_interval_s", "timeout_s", "reason", "credential"}
#: The least time between two requests to one host on every way of the harvest, whatever ``interval_s`` says (QS-4
#: F21 = 3, Otto 19.12.2026): the lines are made for the jobs of the worker and the tiles, the harvest asks at most one a
#: second. A line may ask more of the harvest with ``harvest_interval_s``, never less.
HARVEST_MIN_INTERVAL_S = 1.0
_KEYS = {"hosts", "address_separate", "blocked"}
#: Why a host is blocked (M6-31 §2.2): a code, never free text, a name or the wording of a request; the repository is
#: public. The targets of an abuse report never come here (M6-29 F10); the network block on the server takes them.
BLOCK_REASONS = frozenset({"provider_request", "misbehaving", "other"})


@dataclass(frozen=True, slots=True)
class BlockedHost:
    """A host no service asks (M6-31): why, as a code of :data:`BLOCK_REASONS`, and since which day."""

    reason: str
    blocked_on: datetime.date


@dataclass(frozen=True, slots=True)
class HostLimit:
    """What one host bears from the whole platform at once.

    ``connections``: requests or GDAL readers at the same time. ``interval_s``: the least time between the starts of
    two requests, ``None`` where the source sets no rule (the caller's own default then holds). ``reason``: why.
    """

    connections: int
    interval_s: float | None
    reason: str
    #: The read timeout of a request to the host, ``None`` for the gateway's default (Otto, 19.11.2026: a catalogue that
    #: answers slowly at times). Holds for the gateway's requests, not for GDAL's.
    timeout_s: float | None = None
    #: The provider of ``providers.yaml`` whose user keys may go to this host (adr/0034 §8.2), ``None`` for a host no
    #: key goes to.
    credential: str | None = None
    #: The least time between two requests of the harvest to the host, where it is more than
    #: :data:`HARVEST_MIN_INTERVAL_S` (QS-4 F21: 3 s for a host whose operator names 20 a minute as fair use); ``None``
    #: for the floor. The jobs of the worker and the tiles keep ``interval_s``.
    harvest_interval_s: float | None = None
    #: The least time between two requests of ``api`` and ``tiler`` to the host, all their instances together, where the
    #: source answers a burst of searches with ``429`` (M5-47 S5: CDSE's catalogue); ``None`` everywhere else, since
    #: tiles and search keep no interval (M5-36 G3).
    search_interval_s: float | None = None


class HostLimits(Mapping[str, HostLimit]):
    """The limits by host, and the hosts that keep their own turn although they have no line (``address_separate``,
    Takt je Adresse §3.3). A mapping like any other; ``address_separate`` only matters to those who build a
    :class:`~earthx.gateway.Policy` that groups by address (:func:`address_separate_of`)."""

    __slots__ = ("_limits", "address_separate")

    def __init__(self, limits: Mapping[str, HostLimit], address_separate: frozenset[str] = frozenset()) -> None:
        self._limits: Mapping[str, HostLimit] = MappingProxyType(dict(limits))
        self.address_separate = frozenset(address_separate)

    def __getitem__(self, host: str) -> HostLimit:
        return self._limits[host]

    def __iter__(self) -> Iterator[str]:
        return iter(self._limits)

    def __len__(self) -> int:
        return len(self._limits)


def address_separate_of(hosts: Mapping[str, HostLimit]) -> frozenset[str]:
    """The hosts a policy that groups by address leaves out: every host with a line of its own (its limits were agreed
    with the source one by one: S3 buckets, STAC APIs, CKAN catalogues) and those ``hosts.yaml`` names in
    ``address_separate``, with their subdomains (Takt je Adresse §3.3). A plain mapping has no list of its own."""
    return frozenset(hosts) | getattr(hosts, "address_separate", frozenset())


def harvest_interval(limit: HostLimit | None) -> float:
    """The spacing of the harvest for a host with ``limit`` (``None``: a host without a line): the line's
    ``interval_s`` or ``harvest_interval_s``, whichever is longer, and never less than :data:`HARVEST_MIN_INTERVAL_S`."""
    if limit is None:
        return HARVEST_MIN_INTERVAL_S
    return max(HARVEST_MIN_INTERVAL_S, limit.interval_s or 0.0, limit.harvest_interval_s or 0.0)


def harvest_intervals(limits: Mapping[str, HostLimit]) -> dict[str, float]:
    """:func:`harvest_interval` of every host of ``limits``, for ``Policy.host_intervals`` on a way of the harvest; a
    host without a line takes the policy's ``min_interval_s``, which such a way sets to the same floor."""
    return {host: harvest_interval(limit) for host, limit in limits.items()}


def _read(path: Path) -> dict[str, object]:
    data = read_yaml(path)
    if (
        not isinstance(data, dict)
        or "hosts" not in data
        or not set(data) <= _KEYS
        or not isinstance(data["hosts"], dict)
        or not data["hosts"]
    ):
        raise EntryFileError(
            f"{path.name}: one key 'hosts', a mapping of host names to their limits, and the optional keys "
            "'address_separate' and 'blocked'"
        )
    return data


def load_host_limits(path: Path) -> Mapping[str, HostLimit]:
    """The limits of ``path`` by host, or :class:`EntryFileError` naming the file, the host and the field."""
    data = _read(path)
    return MappingProxyType({host: _limit(path.name, host, value) for host, value in data["hosts"].items()})  # type: ignore[attr-defined]


def load_address_separate(path: Path) -> frozenset[str]:
    """The hosts of ``address_separate`` in ``path`` (a list of host names, absent or empty at first), or
    :class:`EntryFileError`. A name is written in the spelling of the gateway, appears once, is no IP address and no
    pattern, and names no host that has a line of its own already (nor a subdomain of one): such a host is kept apart
    anyway, and a second place for it would only hide which of the two decides."""
    data = _read(path)
    listed = data.get("address_separate", [])
    if not isinstance(listed, list):
        raise EntryFileError(f"{path.name}: address_separate is a list of host names")
    own = set(data["hosts"])  # type: ignore[arg-type]
    found: list[str] = []
    for host in listed:
        where = f"{path.name}: address_separate"
        if not isinstance(host, str):
            raise EntryFileError(f"{where}: a host name is text")
        try:
            spelled = normalize_host(host)
        except UrlRejected as error:
            raise EntryFileError(f"{where}: not a host name ({error.reason})") from None
        if spelled != host:
            raise EntryFileError(f"{where}: write the host as {spelled}")
        if host in found:
            raise EntryFileError(f"{where}: {host} stands twice")
        if any(host == line or host.endswith("." + line) for line in own):
            raise EntryFileError(f"{where}: {host} has a line in hosts already and is kept apart for that")
        found.append(host)
    return frozenset(found)


def load_blocked(path: Path) -> Mapping[str, BlockedHost]:
    """The hosts of ``blocked`` in ``path`` (a mapping of host names to ``reason`` and ``blocked_on``, absent or empty
    at first), or :class:`EntryFileError`. A name is written in the spelling of the gateway and is no IP address and
    no pattern. A blocked host may keep its line in ``hosts``: an entry of the host then fails until it is retired."""
    data = _read(path)
    listed = data.get("blocked") or {}
    if not isinstance(listed, dict):
        raise EntryFileError(f"{path.name}: blocked is a mapping of host names to reason and blocked_on")
    found: dict[str, BlockedHost] = {}
    for host, value in listed.items():
        where = f"{path.name}: blocked"
        if not isinstance(host, str):
            raise EntryFileError(f"{where}: a host name is text")
        try:
            spelled = normalize_host(host)
        except UrlRejected as error:
            raise EntryFileError(f"{where}: not a host name ({error.reason})") from None
        if spelled != host:
            raise EntryFileError(f"{where}: write the host as {spelled}")
        where = f"{where}: {host}"
        if not isinstance(value, dict) or set(value) != {"reason", "blocked_on"}:
            raise EntryFileError(f"{where}: needs reason and blocked_on, nothing else")
        if value["reason"] not in BLOCK_REASONS:
            raise EntryFileError(f"{where}: reason is one of {', '.join(sorted(BLOCK_REASONS))}")
        day = value["blocked_on"]
        try:
            if not isinstance(day, str) or len(day) != 10:
                raise ValueError
            found[host] = BlockedHost(value["reason"], datetime.date.fromisoformat(day))
        except ValueError:
            raise EntryFileError(f"{where}: blocked_on is a day (YYYY-MM-DD)") from None
    return MappingProxyType(found)


def _limit(name: str, host: str, value: object) -> HostLimit:
    where = f"{name}: {host}"
    try:
        spelled = normalize_host(host)
    except UrlRejected as error:
        raise EntryFileError(f"{where}: not a host name ({error.reason})") from None
    if spelled != host:
        raise EntryFileError(f"{where}: write the host as {spelled}")
    if not isinstance(value, dict) or not {"connections", "reason"} <= set(value) <= _FIELDS:
        raise EntryFileError(
            f"{where}: needs connections and reason, may have interval_s, harvest_interval_s, timeout_s and credential,"
            " nothing else"
        )
    connections, interval, reason = value["connections"], value.get("interval_s"), value["reason"]
    if (
        isinstance(connections, bool)
        or not isinstance(connections, int)
        or not 1 <= connections <= MAX_CONNECTIONS_PER_HOST
    ):
        raise EntryFileError(f"{where}: connections is a whole number from 1 to {MAX_CONNECTIONS_PER_HOST}")
    if interval is not None and (
        isinstance(interval, bool)
        or not isinstance(interval, (int, float))
        or math.isnan(interval)
        or not 0 <= interval <= MAX_INTERVAL_S
    ):
        raise EntryFileError(f"{where}: interval_s is a number of seconds from 0 to {MAX_INTERVAL_S:g}")
    harvest = value.get("harvest_interval_s")
    if harvest is not None and (
        isinstance(harvest, bool)
        or not isinstance(harvest, (int, float))
        or math.isnan(harvest)
        or not HARVEST_MIN_INTERVAL_S < harvest <= MAX_INTERVAL_S
    ):
        raise EntryFileError(
            f"{where}: harvest_interval_s is a number of seconds above {HARVEST_MIN_INTERVAL_S:g} (the floor of every"
            f" harvest) up to {MAX_INTERVAL_S:g}"
        )
    search = value.get("search_interval_s")
    if search is not None and (
        isinstance(search, bool)
        or not isinstance(search, (int, float))
        or math.isnan(search)
        or not 0 < search <= MAX_INTERVAL_S
    ):
        raise EntryFileError(f"{where}: search_interval_s is a number of seconds above 0 up to {MAX_INTERVAL_S:g}")
    if not isinstance(reason, str) or not reason.strip():
        raise EntryFileError(f"{where}: reason is text")
    timeout = value.get("timeout_s")
    if timeout is not None and (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or math.isnan(timeout)
        or not 1 <= timeout <= MAX_READ_TIMEOUT_S
    ):
        raise EntryFileError(f"{where}: timeout_s is a number of seconds from 1 to {MAX_READ_TIMEOUT_S:g}")
    return HostLimit(
        connections,
        None if interval is None else float(interval),
        reason,
        None if timeout is None else float(timeout),
        _credential(where, value.get("credential")),
        None if harvest is None else float(harvest),
        None if search is None else float(search),
    )


def _credential(where: str, credential: object) -> str | None:
    """The provider named by ``credential``; whether ``providers.yaml`` knows it is checked by the registry."""
    if credential is None:
        return None
    if not isinstance(credential, str) or not PROVIDER_ID.fullmatch(credential):
        raise EntryFileError(f"{where}: credential is the id of a provider of providers.yaml")
    return credential
