"""A request that waited too long for its address is no answer of the host: every caller names it, none counts it as a
resting host (Takt je Adresse §3.6)."""

from __future__ import annotations

import pytest

from earthx.discovery import linkcheck, propose
from earthx.gateway import AddressBusy, HostResting
from earthx.readers.mapimage import MapImageReader, MapImageUnavailable

HOST = "maps.example.org"


def test_a_link_that_met_a_busy_address_is_unchecked_and_not_a_resting_host() -> None:
    assert linkcheck._error(AddressBusy(host=HOST)) == ("unchecked", "address_busy", None)
    assert linkcheck._error(HostResting("rests", host=HOST)) == ("unchecked", "host_resting", None)


def test_a_file_that_met_a_busy_address_is_unchecked_with_that_code() -> None:
    check = propose._failed("https://maps.example.org/a.tif", AddressBusy(host=HOST))
    assert (check.outcome, check.reason) == ("unchecked", "address_busy")
    assert "maps.example.org" not in repr(check.reason)


@pytest.mark.anyio
async def test_a_map_image_that_met_a_busy_address_is_unavailable_with_that_code() -> None:
    class Busy:
        async def get(self, url: str, **_: object) -> object:
            raise AddressBusy(host=HOST)

    reader = MapImageReader.__new__(MapImageReader)
    reader._retry = False

    async def gateway(hosts: frozenset[str]) -> Busy:
        return Busy()

    reader._gateway = gateway  # type: ignore[method-assign]
    with pytest.raises(MapImageUnavailable) as raised:
        await reader.fetch(f"https://{HOST}/wms", frozenset({HOST}))
    assert raised.value.reason == "address_busy"
