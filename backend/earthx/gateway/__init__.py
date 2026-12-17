"""The only way out.

`gateway` decides whether a URL may be fetched, and it is the only module that
fetches (architekturplan.md 6.5, KLAERUNGEN B8). It knows nothing about
datasets: the allowlist and the limits are handed in as a :class:`Policy`.

The GDAL configuration follows in M1-03c.
"""

from earthx.gateway.checks import CheckedUrl, check_url
from earthx.gateway.client import AddressGroup, Gateway, GatewayResponse
from earthx.gateway.coordinator import (
    ADDRESS_KEY_PREFIX,
    MAX_SHARED_WAIT_S,
    HostCoordinator,
    address_key,
    check_address_key,
)
from earthx.gateway.errors import (
    AddressBusy,
    AddressRejected,
    GatewayError,
    GuardClosed,
    HostBlocked,
    HostResting,
    NameNotResolved,
    ResponseTooLarge,
    RobotsDisallowed,
    SourcesStopped,
    TooManyRedirects,
    UpstreamError,
    UpstreamTimeout,
    UpstreamUnreachable,
    UrlRejected,
    UrlTooLong,
)
from earthx.gateway.guard import (
    FAILED_CONNECTION_KINDS,
    FAILED_CONNECTS_KEY,
    GUARD_KEYS,
    Admission,
    GuardCoordinator,
    GuardLimits,
)
from earthx.gateway.pacer import OVERVIEW_HOST_INTERVAL_ENV, HostPacer, overview_interval_from_env
from earthx.gateway.policy import (
    ALLOWED_HOSTS_ENV,
    BLOCKED_HOSTS_ENV,
    DEFAULT_USER_AGENT,
    LOG_PATHS_ENV,
    SOURCE_INSTANCES_ENV,
    USER_AGENT_ENV,
    Policy,
    UrlParts,
    blocked_hosts_from_env,
    check_robots_exception_path,
    host_of,
    inspect_url,
    instance_share,
    log_paths_from_env,
    normalize_host,
    policy_from_env,
    source_instances_from_env,
    user_agent_from_env,
)
from earthx.gateway.resolver import CachingResolver, Resolver, resolve_host
from earthx.gateway.robots import RobotsRules
from earthx.gateway.slots import ReadSlots

__all__ = [
    "ADDRESS_KEY_PREFIX",
    "ALLOWED_HOSTS_ENV",
    "BLOCKED_HOSTS_ENV",
    "DEFAULT_USER_AGENT",
    "FAILED_CONNECTION_KINDS",
    "FAILED_CONNECTS_KEY",
    "GUARD_KEYS",
    "MAX_SHARED_WAIT_S",
    "OVERVIEW_HOST_INTERVAL_ENV",
    "LOG_PATHS_ENV",
    "SOURCE_INSTANCES_ENV",
    "USER_AGENT_ENV",
    "Admission",
    "AddressBusy",
    "AddressGroup",
    "AddressRejected",
    "CachingResolver",
    "CheckedUrl",
    "Gateway",
    "GatewayError",
    "GatewayResponse",
    "GuardClosed",
    "GuardCoordinator",
    "GuardLimits",
    "HostBlocked",
    "HostCoordinator",
    "HostPacer",
    "HostResting",
    "NameNotResolved",
    "Policy",
    "ReadSlots",
    "Resolver",
    "ResponseTooLarge",
    "RobotsDisallowed",
    "RobotsRules",
    "SourcesStopped",
    "TooManyRedirects",
    "UpstreamError",
    "UpstreamTimeout",
    "UpstreamUnreachable",
    "UrlParts",
    "UrlRejected",
    "UrlTooLong",
    "address_key",
    "blocked_hosts_from_env",
    "check_address_key",
    "check_robots_exception_path",
    "check_url",
    "host_of",
    "inspect_url",
    "instance_share",
    "log_paths_from_env",
    "normalize_host",
    "overview_interval_from_env",
    "policy_from_env",
    "resolve_host",
    "source_instances_from_env",
    "user_agent_from_env",
]
