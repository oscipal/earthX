"""The map image of a source, fetched through ``gateway`` for the tile and legend routes of the display way
(adr/0039 §4.2, §8.6; A3 plan §5).

The reader only fetches: which address to ask and whether the answer is an image decide ``access`` and ``catalog``.
Its gateway may reach exactly the hosts of the blocks that may be served now; a set the gateway lacks makes a new one,
and the one before is closed once the requests still on it are done. The policy is the one of the check step for tiles
(adr/0039 §8.6): two connections per host, no spacing, ``robots.txt`` obeyed, at most 2 MB, a ``429`` not tried again,
the lines of ``hosts.yaml`` where a host has one. The shell hands in how a gateway is made, so that turns, places and the
breaker per host can be shared with the harvest (A3 plan F3). The query of a click (A13 §4.2) uses a reader of its own
with the same policy but a smaller answer and a shorter read (``map_image_policy(max_bytes=…, read_timeout_s=…)``).
Nothing of a tile, its address or the path of a WMTS tile is logged.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from earthx.gateway import (
    AddressBusy,
    Gateway,
    GatewayError,
    HostResting,
    Policy,
    ResponseTooLarge,
    RobotsDisallowed,
    UpstreamError,
    UpstreamTimeout,
    UpstreamUnreachable,
)

__all__ = [
    "INFO_DEADLINE_S",
    "INFO_READ_TIMEOUT_S",
    "MAX_IMAGE_BYTES",
    "MapImage",
    "MapImageReader",
    "MapImageUnavailable",
    "map_image_policy",
]

#: The largest tile of a source (adr/0039 §4.2); a legend is held to its own, smaller limit by ``access``.
MAX_IMAGE_BYTES = 2 * 1024 * 1024
#: How long a tile may read.
TILE_READ_TIMEOUT_S = 15.0
#: How long the query of a click may read (A13 §4.2).
INFO_READ_TIMEOUT_S = 10.0
#: All the query may take, waiting for the shared turn of the host and its places included.
INFO_DEADLINE_S = 15.0
#: How long a gateway replaced by a new set of hosts stays open for the requests still on it.
LINGER_S = 60.0


@dataclass(frozen=True, slots=True)
class MapImage:
    """What the source answered: status, type, body, its ``Cache-Control`` and ``Age``."""

    status: int
    content_type: str | None
    body: bytes
    cache_control: str | None = None
    age: str | None = None


class MapImageUnavailable(Exception):
    """The source gave no answer to pass on; ``reason`` is a code, never an address. ``retry_after_s`` is set where the
    shell itself asks the caller to wait (the turn of the query, A13 §4.3)."""

    def __init__(self, reason: str, retry_after_s: float | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry_after_s = retry_after_s


def map_image_policy(
    hosts: frozenset[str],
    *,
    connections: Mapping[str, int] | None = None,
    intervals: Mapping[str, float] | None = None,
    read_timeouts: Mapping[str, float] | None = None,
    address_separate: Iterable[str] = (),
    max_bytes: int = MAX_IMAGE_BYTES,
    read_timeout_s: float = TILE_READ_TIMEOUT_S,
) -> Policy:
    """Exactly ``hosts``; two connections per host and no spacing unless ``hosts.yaml`` says otherwise (F13 = 1: the
    tiles of a user stay unspaced). A host without a line in ``hosts.yaml`` (``connections`` holds them all) and not in
    ``address_separate`` shares the places of its address with the others of it (Takt je Adresse). The query of a click
    asks for a smaller answer and a shorter read (A13 §4.2): ``max_bytes`` and ``read_timeout_s``."""
    return Policy(
        allowed_hosts=hosts,
        group_by_address=True,
        address_separate=frozenset(connections or ()) | frozenset(address_separate),
        max_connections_per_host=2,
        host_connections={h: n for h, n in (connections or {}).items() if h in hosts},
        host_intervals={h: s for h, s in (intervals or {}).items() if h in hosts},
        host_read_timeouts={h: s for h, s in (read_timeouts or {}).items() if h in hosts},
        min_interval_s=0.0,
        obey_robots=True,
        max_redirects=3,
        max_response_bytes=max_bytes,
        read_timeout_s=read_timeout_s,
        retry_rate_limited=False,
        log_paths=False,
        kind="map_image",
    )


def _reason(error: GatewayError) -> str:
    if isinstance(error, RobotsDisallowed):
        return "robots"
    if isinstance(error, AddressBusy):
        return "address_busy"
    if isinstance(error, HostResting):
        return "host_resting"
    if isinstance(error, ResponseTooLarge):
        return "too_large"
    if isinstance(error, UpstreamTimeout):
        return "timeout"
    if isinstance(error, UpstreamUnreachable):
        return "unreachable"
    return "gateway"


class MapImageReader:
    """Fetches map images; one gateway per set of hosts, replaced when the set grows or shrinks. ``retry=False`` for a
    caller whose request must not be repeated (the query of a click keeps the rhythm of its host, A13 §4.3)."""

    def __init__(
        self,
        make_gateway: Callable[[Policy], Gateway],
        policy_for: Callable[[frozenset[str]], Policy] = map_image_policy,
        *,
        linger_s: float = LINGER_S,
        retry: bool = True,
    ) -> None:
        self._make = make_gateway
        self._policy_for = policy_for
        self._linger = linger_s
        self._retry = retry
        self._current: tuple[frozenset[str], Gateway] | None = None
        self._closing: dict[asyncio.Task[None], Gateway] = {}
        self._lock = asyncio.Lock()

    async def _gateway(self, hosts: frozenset[str]) -> Gateway:
        async with self._lock:
            if self._current is None or self._current[0] != hosts:
                previous = self._current
                self._current = (hosts, self._make(self._policy_for(hosts)))
                if previous is not None:
                    task = asyncio.create_task(self._close_later(previous[1]))
                    self._closing[task] = previous[1]
                    task.add_done_callback(lambda done: self._closing.pop(done, None))
            return self._current[1]

    async def _close_later(self, gateway: Gateway) -> None:
        await asyncio.sleep(self._linger)
        await gateway.aclose()

    async def fetch(self, url: str, hosts: frozenset[str]) -> MapImage:
        """The answer of the source to ``url``, through a gateway that may reach ``hosts`` and nothing else."""
        gateway = await self._gateway(hosts)
        try:
            response = await gateway.get(url, retry=self._retry)
        except UpstreamError as error:
            return MapImage(error.status_code, None, b"")
        except GatewayError as error:
            raise MapImageUnavailable(_reason(error)) from None
        except Exception:  # the shared turns and places (Postgres) failed: no answer for this tile, the next one asks again
            raise MapImageUnavailable("coordinator") from None
        return MapImage(response.status_code, response.headers.get("content-type"), response.content,
                        response.headers.get("cache-control"), response.headers.get("age"))

    async def aclose(self) -> None:
        for task, gateway in list(self._closing.items()):
            task.cancel()
            await gateway.aclose()
        if self._current is not None:
            await self._current[1].aclose()
            self._current = None
