"""The load a run puts on one address (A13 F13, Otto 03.12.2026).

``gateway`` spaces requests per host name, not per address. Many names can lie on one address, and the run would then ask
that one server far more often than the spacing of any single name says. The run counts it, so that Otto can decide
from numbers whether ``gateway`` gets a spacing per address: how many host names fell on one address, how many requests
went to it in the whole run and in its densest minute. The run reports only the highest of each. The addresses
themselves are read from the gateways in memory and are neither stored nor printed, and neither is a host name.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping

__all__ = ["AddressLoad"]


class AddressLoad:
    """What the gateways of one run sent, by address (kept in memory only), reduced by :meth:`peaks` to three numbers."""

    def __init__(self) -> None:
        self._hosts: dict[str, set[str]] = defaultdict(set)
        self._requests: Counter[str] = Counter()
        self._minutes: Counter[tuple[str, int]] = Counter()

    def absorb(self, gateway: object) -> None:
        """Take what ``gateway`` sent until now (``address_load``); a gateway without it, such as a fake of a test, adds
        nothing. Take a gateway once, when it closes."""
        ask = getattr(gateway, "address_load", None)
        load: Mapping[tuple[str, str, int], int] = ask() if callable(ask) else {}
        for (address, host, minute), count in load.items():
            self._hosts[address].add(host)
            self._requests[address] += count
            self._minutes[(address, minute)] += count

    def peaks(self) -> dict[str, int]:
        """``hosts``: the most host names that fell on one address; ``requests``: the most requests to one address in
        the run; ``per_minute``: the most requests to one address in one minute. Zero for each without any request."""
        return {
            "hosts": max((len(hosts) for hosts in self._hosts.values()), default=0),
            "requests": max(self._requests.values(), default=0),
            "per_minute": max(self._minutes.values(), default=0),
        }
