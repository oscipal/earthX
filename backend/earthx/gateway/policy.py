"""The allowlist, the limits, and every check that needs no network.

The host rules here answer a weakness the BIOMASS prototype's allowlist once
carried as an ``xfail``, removed with the prototype (adr/0008): a plain
``endswith`` let ``evilmaap.eo.esa.int`` through. A match is exact or ends at
a dot, and the host is normalized before it is compared at all.
"""

from __future__ import annotations

import functools
import ipaddress
import logging
import math
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from urllib.parse import urlsplit

import yaml

from earthx.gateway.errors import HostBlocked, UrlRejected, UrlTooLong
from earthx.gateway.sigv4 import PROVIDER_ID

ALLOWED_HOSTS_ENV = "EARTHX_ALLOWED_HOSTS"
USER_AGENT_ENV = "EARTHX_USER_AGENT"
SOURCE_INSTANCES_ENV = "EARTHX_SOURCE_INSTANCES"
LOG_PATHS_ENV = "EARTHX_GATEWAY_LOG_PATHS"
BLOCKED_HOSTS_ENV = "EARTHX_BLOCKED_HOSTS_FILE"
FORMER_TOKENS_ENV = "EARTHX_CRAWLER_AGENT_FORMER"
#: The switches of the stack probe (M5-46 G8; the delay: M5-48, Gesamtprobe J-K4): never on the server
#: (deploy/check-secrets.sh fails on them).
PROBE_HOSTS_ENV = "EARTHX_GATEWAY_PROBE_HOSTS"
PROBE_CA_FILE_ENV = "EARTHX_GATEWAY_PROBE_CA_FILE"
PROBE_DELAY_ENV = "EARTHX_GATEWAY_PROBE_DELAY_MS"
#: The longest wait the delay of the probe may ask for, per request.
MAX_PROBE_DELAY_MS = 60_000
#: The only names a switch of the probe may name (RFC 2606: never a real host).
PROBE_SUFFIX = ".invalid"

LOGGER = logging.getLogger("earthx.gateway.policy")
_PROBE_SWITCHES_TOLD: set[str] = set()
# Project name and repository, no person's mail address (adr/0025 F9).
DEFAULT_USER_AGENT = "EarthX/0.1 (+https://github.com/oscipal/earthX)"
MAX_USER_AGENT_CHARS = 256
# A spacing above this is a typo, not courtesy: one request every five minutes stalls a run.
MAX_INTERVAL_S = 300.0
# A cap above this is no cap: no source asks for more, and every waiter would still hold a thread or a socket.
MAX_CONNECTIONS_PER_HOST = 256
# Tokens we used before (M6-32): a few switches of a name, not a list of disguises.
MAX_FORMER_TOKENS = 8

_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
_DIGITS = re.compile(r"^[0-9]+$")
# RFC 9309 §2.2.1: a product token is letters, "_" and "-"; never "*", so no list of ours can claim the star group.
_TOKEN = re.compile(r"[A-Za-z_-]{1,32}")
#: What a request is for in its log line (``gateway_kind``): a short code, so no address, id or AOI can travel in it.
KIND_CODE = re.compile(r"[a-z][a-z_]{0,23}")


def normalize_host(host: str) -> str:
    """Return the host in the one spelling everything else compares against.

    Lower case, IDNA-encoded, without a trailing root dot — and never an IP
    address: the allowlist holds names, so an IP literal has no entry it could
    ever match. That closes the decimal and hexadecimal spellings of
    ``127.0.0.1`` and the cloud metadata address along with it.
    """
    host = host.strip().lower()
    if not host:
        raise UrlRejected("empty host")
    if host.startswith("[") or ":" in host:
        raise UrlRejected("IPv6 literal, the allowlist holds names", host=host)
    if host.endswith("."):
        host = host[:-1]
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise UrlRejected("IP literal, the allowlist holds names", host=host)
    if any(ord(char) > 127 for char in host):
        try:
            host = host.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise UrlRejected("host is not encodable as IDNA", host=host) from exc
    labels = host.split(".")
    if len(labels) < 2 or not all(_LABEL.match(label) for label in labels):
        raise UrlRejected("host is not a valid domain name", host=host)
    if _DIGITS.match(labels[-1]):
        raise UrlRejected("last label is all digits, so this is an address, not a name", host=host)
    return host


def check_user_agent(value: str) -> str:
    """Return ``value`` if it may go out as the ``User-Agent``, else raise ``ValueError``.

    Printable ASCII only, so no line break can smuggle a header in; no ``@``, so no
    mail address of a person goes to every source (adr/0025 F9). The message never
    repeats the value: it may come from the environment.
    """
    if not value or value != value.strip():
        raise ValueError("the User-Agent is empty or has leading or trailing spaces")
    if len(value) > MAX_USER_AGENT_CHARS:
        raise ValueError(f"the User-Agent is longer than {MAX_USER_AGENT_CHARS} characters")
    if any(not (32 <= ord(char) < 127) for char in value):
        raise ValueError("the User-Agent holds a character that is not printable ASCII")
    if "@" in value:
        raise ValueError("the User-Agent holds an '@'; a mail address does not belong in it")
    return value


def user_agent_from_env(environ: Mapping[str, str] | None = None) -> str:
    """The instance's one ``User-Agent``: ``EARTHX_USER_AGENT``, or the default if unset or empty.

    Every process calls this at start, so a bad value stops it there (M5-18 §3.1); the
    error names the variable, never the value.
    """
    raw = (environ if environ is not None else os.environ).get(USER_AGENT_ENV, "")
    if not raw.strip():
        return DEFAULT_USER_AGENT
    try:
        return check_user_agent(raw)
    except ValueError as error:
        raise ValueError(f"{USER_AGENT_ENV}: {error}") from None


def log_paths_from_env(environ: Mapping[str, str] | None = None) -> bool:
    """``EARTHX_GATEWAY_LOG_PATHS``: whether a request's line in the log names its path; only ``on`` says yes.

    Off unless set (M6-16 E2, L9 = 1): a process that fetches for users logs an HMAC of the path instead. Only the
    harvester and the steps of a harvest run, which fetch for no one, set it (``compose.prod.yaml``).
    """
    return (environ if environ is not None else os.environ).get(LOG_PATHS_ENV, "").strip() == "on"


def blocked_hosts_from_env(environ: Mapping[str, str] | None = None) -> frozenset[str]:
    """The hosts no request may reach (M6-31): the keys of ``blocked`` in the YAML file ``EARTHX_BLOCKED_HOSTS_FILE``
    names, ``backend/catalog/hosts.yaml`` in the image (``Dockerfile``). Nothing when the variable is unset or empty (tests,
    a checkout without the image). Read once per process and file; ``catalog`` checks the rest of each line.

    A file that cannot be read, or a ``blocked`` that is no mapping of host names, stops the process at its first policy;
    the error names the variable, never the value.
    """
    raw = (environ if environ is not None else os.environ).get(BLOCKED_HOSTS_ENV, "").strip()
    return _blocked_hosts_in(raw) if raw else frozenset()


def _told_probe_switch(name: str) -> None:
    """One warning per process and switch, naming the switch and never its value (M5-46 G8, Otto 19.12.2026)."""
    if name not in _PROBE_SWITCHES_TOLD:
        _PROBE_SWITCHES_TOLD.add(name)
        LOGGER.warning("a switch of the stack probe is on", extra={"gateway_probe_switch": name})


def probe_hosts_from_env(environ: Mapping[str, str] | None = None) -> frozenset[str]:
    """The hosts under ``.invalid`` that may resolve to a private address (M5-46 G8): the comma-separated names of
    ``EARTHX_GATEWAY_PROBE_HOSTS``, only in the stack probe, where a service of the probe's network stands in for a
    source. Nothing when the variable is unset or empty. A name outside ``.invalid`` stops the process at its first
    policy; the error names the variable, never the value."""
    raw = (environ if environ is not None else os.environ).get(PROBE_HOSTS_ENV, "").strip()
    if not raw:
        return frozenset()
    hosts = _probe_hosts(raw.split(","), PROBE_HOSTS_ENV)
    _told_probe_switch(PROBE_HOSTS_ENV)
    return hosts


def probe_ca_file_from_env(environ: Mapping[str, str] | None = None) -> str | None:
    """The certificate the probe hosts are verified against, instead of the usual roots (M5-46 G8): the file
    ``EARTHX_GATEWAY_PROBE_CA_FILE`` names, only in the stack probe; ``None`` when unset or empty."""
    raw = (environ if environ is not None else os.environ).get(PROBE_CA_FILE_ENV, "").strip()
    if not raw:
        return None
    _told_probe_switch(PROBE_CA_FILE_ENV)
    return raw


def probe_delay_from_env(environ: Mapping[str, str] | None = None) -> float:
    """The wait before each request to a probe host, in seconds (M5-48, Gesamtprobe J-K4): the whole milliseconds of
    ``EARTHX_GATEWAY_PROBE_DELAY_MS``, only in the stack probe, so that a job there runs long enough to be stopped while
    it reads. ``0`` when unset or empty. A value that is no number from 0 to :data:`MAX_PROBE_DELAY_MS` stops the
    process at its first policy; the error names the variable, never the value."""
    raw = (environ if environ is not None else os.environ).get(PROBE_DELAY_ENV, "").strip()
    if not raw:
        return 0.0
    if not _DIGITS.fullmatch(raw) or int(raw) > MAX_PROBE_DELAY_MS:
        raise ValueError(f"{PROBE_DELAY_ENV}: want whole milliseconds from 0 to {MAX_PROBE_DELAY_MS}")
    _told_probe_switch(PROBE_DELAY_ENV)
    return int(raw) / 1000


def _probe_hosts(names: Iterable[str], source: str) -> frozenset[str]:
    hosts = set()
    for name in names:
        try:
            host = normalize_host(name.strip() if isinstance(name, str) else "")
        except UrlRejected:
            raise ValueError(f"{source}: names something that is no host name") from None
        if not host.endswith(PROBE_SUFFIX):
            raise ValueError(f"{source}: names a host outside {PROBE_SUFFIX}")
        hosts.add(host)
    return frozenset(hosts)


@functools.lru_cache(maxsize=8)
def _blocked_hosts_in(path: str) -> frozenset[str]:
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        raise ValueError(f"{BLOCKED_HOSTS_ENV}: the file cannot be read as YAML") from None
    blocked = data.get("blocked") if isinstance(data, dict) else ()
    if blocked is None:
        return frozenset()
    if not isinstance(blocked, dict):
        raise ValueError(f"{BLOCKED_HOSTS_ENV}: blocked is a mapping of host names")
    hosts = set()
    for host in blocked:
        try:
            hosts.add(normalize_host(host if isinstance(host, str) else ""))
        except UrlRejected:
            raise ValueError(f"{BLOCKED_HOSTS_ENV}: blocked holds a key that is no host name") from None
    return frozenset(hosts)


def source_instances_from_env(environ: Mapping[str, str] | None = None) -> int:
    """``EARTHX_SOURCE_INSTANCES``: how many processes ``api`` and ``tiler`` may run at once, together; 1 if unset or empty.

    They share each source's cap per host by this number until the egress proxy of M6 keeps it centrally (M5-36 §5.1,
    G4). Every such process calls this at start, so a bad value stops it there; the error names the variable, never
    the value.
    """
    raw = (environ if environ is not None else os.environ).get(SOURCE_INSTANCES_ENV, "").strip()
    if not raw:
        return 1
    if not _DIGITS.match(raw) or not 1 <= int(raw) <= MAX_CONNECTIONS_PER_HOST:
        raise ValueError(f"{SOURCE_INSTANCES_ENV}: a whole number from 1 to {MAX_CONNECTIONS_PER_HOST}")
    return int(raw)


def instance_share(connections: int, instances: int) -> int:
    """One instance's part of a cap that ``instances`` processes share: rounded down, never below 1 (M5-36 §5.1).

    Below 1 a process could not read the host at all and an image would vanish; with a cap smaller than the number
    of instances the processes together then hold more than the cap, which the caller reports at start.
    """
    return max(1, connections // instances)


def product_token(user_agent: str) -> str:
    """The name ``robots.txt`` groups are matched against: the text before the first ``/`` or space."""
    return re.split(r"[/ ]", user_agent, maxsplit=1)[0]


def check_crawler_token(value: object) -> str:
    """Return ``value`` if it may name us in ``robots.txt`` (RFC 9309 §2.2.1: 1 to 32 of ``A-Z a-z _ -``), else raise
    ``ValueError``; the message never repeats the value."""
    if not isinstance(value, str) or not _TOKEN.fullmatch(value):
        raise ValueError("a crawler token is 1 to 32 of A-Z a-z _ - (RFC 9309 §2.2.1)")
    return value


def former_tokens_from_env(environ: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """``EARTHX_CRAWLER_AGENT_FORMER``: the tokens the platform fetched under before (M6-32 F1), comma separated; none
    if unset or empty. At most :data:`MAX_FORMER_TOKENS`, each a crawler token, none twice in any spelling. Every
    process reads it at start through its first policy, so a bad value stops it there; the error names the variable,
    never the value."""
    raw = (environ if environ is not None else os.environ).get(FORMER_TOKENS_ENV, "")
    if not raw.strip():
        return ()
    tokens = [part.strip(" ") for part in raw.split(",")]
    try:
        for token in tokens:
            check_crawler_token(token)
    except ValueError as error:
        raise ValueError(f"{FORMER_TOKENS_ENV}: {error}") from None
    if len(tokens) > MAX_FORMER_TOKENS:
        raise ValueError(f"{FORMER_TOKENS_ENV}: at most {MAX_FORMER_TOKENS} tokens")
    if len({token.lower() for token in tokens}) != len(tokens):
        raise ValueError(f"{FORMER_TOKENS_ENV}: a token is named twice")
    return tuple(tokens)


def _check_interval(seconds: float) -> float:
    if not isinstance(seconds, (int, float)) or math.isnan(seconds) or not 0 <= seconds <= MAX_INTERVAL_S:
        raise ValueError(f"an interval per host lies between 0 and {MAX_INTERVAL_S:g} seconds")
    return float(seconds)


def _check_connections(count: int) -> int:
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_CONNECTIONS_PER_HOST:
        raise ValueError(f"a cap of connections per host is a whole number from 1 to {MAX_CONNECTIONS_PER_HOST}")
    return count


@dataclass(frozen=True)
class Policy:
    """Allowlist and limits. A value, handed in by the caller.

    Until M1-04 the caller is :func:`policy_from_env`; from M1-04 on it is the
    dataset registry. The gateway never looks the allowlist up itself — it runs
    in the local runner too, where there is no platform service (KLAERUNGEN B9).
    """

    allowed_hosts: frozenset[str]
    max_url_bytes: int = 8192  # adr/0004 §3.4: upstream answers 414 somewhere above 5.4 kB
    max_response_bytes: int = 8 * 1024 * 1024  # adr/0005 §6
    max_connections_per_host: int = 6  # adr/0005 §6
    max_redirects: int = 3
    connect_timeout_s: float = 5.0
    read_timeout_s: float = 15.0
    # On every request, never set by a caller (adr/0025 F9). The instance's value unless a test names one.
    user_agent: str = field(default_factory=user_agent_from_env)
    # The least time between the starts of two requests to one host (adr/0025 §6.2). 0 waits never.
    min_interval_s: float = 0.0
    # Per host, overriding ``min_interval_s``; a subdomain takes its parent's value, as in the allowlist.
    host_intervals: Mapping[str, float] = field(default_factory=dict, hash=False)
    # Ask robots.txt before a host is fetched (RFC 9309). Only the harvester's catalogue fetch sets it.
    obey_robots: bool = False
    # Per host, overriding ``max_connections_per_host``, matched like ``host_intervals`` (M5-36, the registry's hosts.yaml).
    host_connections: Mapping[str, int] = field(default_factory=dict, hash=False)
    # Per host (that host only, no subdomain), path prefixes whose Disallow in robots.txt is waived: the documented
    # metadata API of a harvest source (Otto, 18.11.2026; adr/0025 §6.2). robots.txt is still read and its Crawl-delay
    # still kept; every other path of the host stays as robots.txt says.
    robots_exceptions: Mapping[str, tuple[str, ...]] = field(default_factory=dict, hash=False)
    # Whether a 429 is tried again here, at most a few seconds later. A harvest says no: its source asks it to slow
    # down, so it waits minutes on its own, by Retry-After or doubling (Otto, 18.11.2026; adr/0025 §6.2).
    retry_rate_limited: bool = True
    # Per host, overriding ``read_timeout_s`` for the requests of the gateway, matched like ``host_intervals``: a
    # catalogue that answers slowly at times (opendata.swiss, Otto 19.11.2026; hosts.yaml ``timeout_s``).
    host_read_timeouts: Mapping[str, float] = field(default_factory=dict, hash=False)
    # Whether a request's line in the log names its path, or an HMAC of it under the key of the day (M6-16 E2). Off
    # unless the process sets EARTHX_GATEWAY_LOG_PATHS=on; a path names a scene or a map tile, which tells where
    # someone looks (A3 plan §5). A map image's or vector source's gateway says off whatever the process says.
    log_paths: bool = field(default_factory=log_paths_from_env)
    # Takt je Adresse (docs/plans/querschnitt/takt-je-adresse.md §3.1, §3.3): a request to a grouped host also takes a
    # place and a turn of the address it connects to, with the host's own cap and interval. Every way to a source sets
    # it (QS-4, guarded by ``tests/earthx/test_every_way_paced.py``); off by default for tests and bare policies. Hosts
    # in ``address_separate`` (and their subdomains) are never grouped.
    group_by_address: bool = False
    address_separate: frozenset[str] = frozenset()
    # The guard against the pattern of a scan (M6-30 §2.1): a first attempt of the run to a new address of a host
    # without a line of its own (not in ``address_separate``) waits while the guard pauses. Only the harvest's checks of
    # foreign hosts set it; the gateway needs limits and a coordinator that keeps the guard for it to hold.
    guard: bool = False
    # Hosts no request reaches, with their subdomains, whatever ``allowed_hosts`` says (M6-31): the instance's list from
    # EARTHX_BLOCKED_HOSTS_FILE unless a test names one, so every policy of every service carries it.
    blocked_hosts: frozenset[str] = field(default_factory=blocked_hosts_from_env)
    # The tokens we fetched under before (M6-32): robots.txt groups for them count as ours. The instance's list from
    # EARTHX_CRAWLER_AGENT_FORMER unless a test names one; the token of the local default User-Agent always joins it
    # and the current token never stays in it (``__post_init__``).
    former_tokens: tuple[str, ...] = field(default_factory=former_tokens_from_env)
    # The way the requests under this policy belong to (``catalog``, ``link`` …), logged as ``gateway_kind`` where the
    # request names no kind of its own (QS-4): every line of the log says which way sent it. A short code only;
    # ``robots`` is the gateway's own, for robots.txt on every way.
    kind: str | None = None
    # Per host, the provider whose user key a request to it may be signed with (M5-46 plan §3.2, ``credential`` in
    # hosts.yaml): that host only, no subdomain, and only a host the allowlist allows. Every other host gets no key.
    key_hosts: Mapping[str, str] = field(default_factory=dict, hash=False)
    # The stack probe only (M5-46 G8): hosts under .invalid that may resolve to a private address, the certificate
    # they are verified against instead of the usual roots, and the seconds each request to them waits first (M5-48,
    # J-K4). The instance's switches unless a test names them; never set on the server (deploy/check-secrets.sh).
    probe_hosts: frozenset[str] = field(default_factory=probe_hosts_from_env)
    probe_ca_file: str | None = field(default_factory=probe_ca_file_from_env)
    probe_delay_s: float = field(default_factory=probe_delay_from_env)

    def __post_init__(self) -> None:
        if self.kind is not None and (not isinstance(self.kind, str) or not KIND_CODE.fullmatch(self.kind)):
            raise ValueError("kind is a short code of lower-case letters")
        if self.kind == "robots":
            raise ValueError("kind robots is the gateway's own")
        if not isinstance(self.group_by_address, bool):
            raise ValueError("group_by_address is True or False")
        if not isinstance(self.guard, bool):
            raise ValueError("guard is True or False")
        if isinstance(self.address_separate, str):
            raise ValueError("address_separate is a set of host names, not one string")
        object.__setattr__(self, "address_separate", frozenset(normalize_host(h) for h in self.address_separate))
        if isinstance(self.blocked_hosts, str):
            raise ValueError("blocked_hosts is a set of host names, not one string")
        object.__setattr__(self, "blocked_hosts", frozenset(normalize_host(h) for h in self.blocked_hosts))
        object.__setattr__(self, "allowed_hosts", frozenset(normalize_host(h) for h in self.allowed_hosts))
        check_user_agent(self.user_agent)
        object.__setattr__(self, "former_tokens", _former(self.former_tokens, product_token(self.user_agent)))
        object.__setattr__(self, "min_interval_s", _check_interval(self.min_interval_s))
        intervals = {normalize_host(host): _check_interval(value) for host, value in self.host_intervals.items()}
        object.__setattr__(self, "host_intervals", MappingProxyType(intervals))
        _check_connections(self.max_connections_per_host)
        connections = {normalize_host(host): _check_connections(value) for host, value in self.host_connections.items()}
        object.__setattr__(self, "host_connections", MappingProxyType(connections))
        timeouts = {normalize_host(host): _check_read_timeout(value) for host, value in self.host_read_timeouts.items()}
        object.__setattr__(self, "host_read_timeouts", MappingProxyType(timeouts))
        exceptions = {
            normalize_host(host): tuple(check_robots_exception_path(path) for path in paths)
            for host, paths in self.robots_exceptions.items()
        }
        object.__setattr__(self, "robots_exceptions", MappingProxyType(exceptions))
        object.__setattr__(self, "key_hosts", MappingProxyType(self._key_hosts()))
        if isinstance(self.probe_hosts, str):
            raise ValueError("probe_hosts is a set of host names, not one string")
        object.__setattr__(self, "probe_hosts", _probe_hosts(self.probe_hosts, "probe_hosts"))
        if self.probe_ca_file is not None and not self.probe_hosts:
            raise ValueError(f"{PROBE_CA_FILE_ENV} needs {PROBE_HOSTS_ENV}")
        delay = self.probe_delay_s
        if isinstance(delay, bool) or not isinstance(delay, int | float) or not 0 <= delay <= MAX_PROBE_DELAY_MS / 1000:
            raise ValueError(f"probe_delay_s is from 0 to {MAX_PROBE_DELAY_MS / 1000:g} seconds")
        if delay and not self.probe_hosts:
            raise ValueError(f"{PROBE_DELAY_ENV} needs {PROBE_HOSTS_ENV}")

    def _key_hosts(self) -> dict[str, str]:
        if not isinstance(self.key_hosts, Mapping):
            raise ValueError("key_hosts maps host names to provider ids")
        hosts: dict[str, str] = {}
        for name, provider in self.key_hosts.items():
            host = normalize_host(name)
            if not isinstance(provider, str) or not PROVIDER_ID.fullmatch(provider):
                raise ValueError(f"key host {host!r} names no provider id")
            if self.blocks_host(host) or not self.allows_host(host):
                raise ValueError(f"key host {host!r} is not on the allowlist")
            hosts[host] = provider
        return hosts

    def host_interval(self, host: str) -> float | None:
        """The entry of ``host`` in ``host_intervals`` or of its nearest parent, ``None`` if there is none."""
        labels = host.split(".")
        for start in range(len(labels) - 1):
            value = self.host_intervals.get(".".join(labels[start:]))
            if value is not None:
                return value
        return None

    def interval_for(self, host: str) -> float:
        """The spacing for ``host``: its own entry, the nearest parent's, else ``min_interval_s``."""
        value = self.host_interval(host)
        return self.min_interval_s if value is None else value

    def read_timeout_for(self, host: str) -> float:
        """The read timeout for ``host``: its own entry, the nearest parent's, else ``read_timeout_s``."""
        labels = host.split(".")
        for start in range(len(labels) - 1):
            value = self.host_read_timeouts.get(".".join(labels[start:]))
            if value is not None:
                return value
        return self.read_timeout_s

    def connections_for(self, host: str) -> int:
        """The cap for ``host``: its own entry in ``host_connections``, the nearest parent's, else ``max_connections_per_host``."""
        labels = host.split(".")
        for start in range(len(labels) - 1):
            value = self.host_connections.get(".".join(labels[start:]))
            if value is not None:
                return value
        return self.max_connections_per_host

    def robots_waived(self, host: str, path: str) -> bool:
        """Whether a Disallow of robots.txt is waived for ``path`` (decoded, without query) on ``host``: it starts with
        one of the host's exception prefixes and has no ``.`` or ``..`` segment that could climb out of it."""
        prefixes = self.robots_exceptions.get(host, ())
        if not prefixes or any(segment in (".", "..") for segment in path.split("/")):
            return False
        return any(path.startswith(prefix) for prefix in prefixes)

    def groups_by_address(self, host: str) -> bool:
        """Whether a request to ``host`` also keeps the turn and places of its address: the policy groups, and the
        host is neither in ``address_separate`` nor a subdomain of one there."""
        return self.group_by_address and not any(
            host == separate or host.endswith("." + separate) for separate in self.address_separate
        )

    def guards(self, host: str) -> bool:
        """Whether a first attempt to a new address of ``host`` waits for the guard (M6-30): the policy guards, and the
        host is neither in ``address_separate`` nor a subdomain of one there (every host of ``hosts.yaml`` is)."""
        return self.guard and not any(
            host == separate or host.endswith("." + separate) for separate in self.address_separate
        )

    def blocks_host(self, host: str) -> bool:
        """True for a host of ``blocked_hosts`` and its real subdomains."""
        return any(host == blocked or host.endswith("." + blocked) for blocked in self.blocked_hosts)

    def allows_host(self, host: str) -> bool:
        """True for the host itself and for its real subdomains, nothing else."""
        return any(host == allowed or host.endswith("." + allowed) for allowed in self.allowed_hosts)


def _former(tokens: object, current: str) -> tuple[str, ...]:
    """The tokens whose robots.txt groups count as ours besides ``current``: ``tokens`` in order, then the token of the
    local default User-Agent (M6-32 F1), each once in any spelling and never ``current``. A second spelling is dropped
    here; the variable refuses it (:func:`former_tokens_from_env`)."""
    if isinstance(tokens, str) or not isinstance(tokens, (tuple, list, frozenset, set)):
        raise ValueError("former_tokens is a sequence of crawler tokens, not one string")
    default = product_token(DEFAULT_USER_AGENT)
    # The default joins on top of the limit, so that a finished policy passes again (``dataclasses.replace``).
    if len([token for token in tokens if not (isinstance(token, str) and token.lower() == default.lower())]) > MAX_FORMER_TOKENS:
        raise ValueError(f"former_tokens holds at most {MAX_FORMER_TOKENS} tokens")
    kept: list[str] = []
    seen = {current.lower()}
    for token in (*tokens, default):
        check_crawler_token(token)
        if token.lower() not in seen:
            seen.add(token.lower())
            kept.append(token)
    return tuple(kept)


#: The longest read timeout a host may have: a source that answers later than that is down for a harvest.
MAX_READ_TIMEOUT_S = 300.0


def _check_read_timeout(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 1 <= value <= MAX_READ_TIMEOUT_S:
        raise ValueError(f"a read timeout is a number of seconds from 1 to {MAX_READ_TIMEOUT_S:g}")
    return float(value)


_EXCEPTION_PATH = re.compile(r"(?:/[A-Za-z0-9_~-][A-Za-z0-9._~-]*)+/")


def check_robots_exception_path(path: object) -> str:
    """A path prefix a robots.txt exception may name: absolute, ending in ``/``, plain segments only, never ``/``."""
    if not isinstance(path, str) or not _EXCEPTION_PATH.fullmatch(path) or any(
        segment in (".", "..") for segment in path.split("/")
    ):
        raise ValueError("a robots.txt exception is a path of plain segments that starts and ends with '/'")
    return path


def host_of(url: str) -> str:
    """The normalized host of a URL that is already trusted (M1-07).

    Not one of the request-time checks: those trust nothing until ``inspect_url``
    has looked at it. This is how ``api`` turns the registry's own, already-known
    source endpoints into the gateway's allowlist without importing ``urllib``
    itself (KLAERUNGEN B8) — the parsing stays in the one module allowed to do it.
    """
    return normalize_host(urlsplit(url).hostname or "")


def policy_from_env(environ: dict[str, str] | None = None, **limits: object) -> Policy:
    """Build a policy from ``EARTHX_ALLOWED_HOSTS`` (comma separated).

    An unset or empty variable allows nothing, which is the safe end of the
    range: the gateway then refuses every request instead of every host.
    """
    raw = (environ if environ is not None else os.environ).get(ALLOWED_HOSTS_ENV, "")
    hosts: Iterable[str] = (part.strip() for part in raw.split(",") if part.strip())
    return Policy(allowed_hosts=frozenset(hosts), **limits)  # type: ignore[arg-type]


@dataclass(frozen=True)
class UrlParts:
    """A URL that passed every check that works without a network."""

    url: str
    host: str
    port: int


def inspect_url(url: str, policy: Policy) -> UrlParts:
    """Check scheme, credentials, port, host and length; resolve nothing.

    The order is deliberate: a URL we would never call is refused whatever its
    length, and the length limit only means something for a host that would
    otherwise be called. A blocked host is refused before the allowlist is asked,
    so no allowlist lets it through (M6-31).
    """
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise UrlRejected(f"scheme {parts.scheme or '(none)'!r} is not https")
    if parts.username or parts.password:
        raise UrlRejected("credentials in the URL")
    host = normalize_host(parts.hostname or "")
    try:
        port = parts.port or 443
    except ValueError as exc:
        raise UrlRejected("port is not a number", host=host) from exc
    if port != 443:
        raise UrlRejected(f"port {port} is not 443", host=host)
    if policy.blocks_host(host):
        raise HostBlocked(host=host)
    if not policy.allows_host(host):
        raise UrlRejected("host is not on the allowlist", host=host)
    length = len(url.encode("utf-8"))
    if length > policy.max_url_bytes:
        raise UrlTooLong(length, policy.max_url_bytes)
    return UrlParts(url=url, host=host, port=port)
