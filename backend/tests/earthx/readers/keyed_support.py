"""A gateway on a loop of its own, for the reads with a key (M5-46): GDAL reads in the test's thread, the gateway's
requests run on the loop, as in a tile request of ``api`` (plan §3.3)."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import numpy
import rasterio
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from rio_cogeo.cogeo import cog_translate
from rio_cogeo.profiles import cog_profiles

from earthx.gateway import Policy
from earthx.gateway.client import Gateway

KEY_HOST = "data.example.invalid"
FOREIGN = "foreign.example.invalid"
PLAIN_HOST = "plain.example.invalid"
PROVIDER = "probe"
REGION = "default"


def keyed_policy(**changes: object) -> Policy:
    values: dict[str, object] = {
        "allowed_hosts": frozenset({KEY_HOST, FOREIGN, PLAIN_HOST}),
        "key_hosts": {KEY_HOST: PROVIDER},
        "user_agent": "EarthX-test/0.1",
    }
    return Policy(**(values | changes))  # type: ignore[arg-type]


@contextmanager
def gateway_on_loop(
    transport: httpx.AsyncBaseTransport, policy: Policy | None = None
) -> Iterator[tuple[Gateway, asyncio.AbstractEventLoop]]:
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()

    async def no_sleep(_: float) -> None:
        return None

    async def build() -> Gateway:
        return Gateway(
            policy or keyed_policy(),
            transport=transport,
            resolve=lambda host, port: ("93.184.216.34",),
            sleep=no_sleep,
        )

    gateway = asyncio.run_coroutine_threadsafe(build(), loop).result(timeout=5)
    try:
        yield gateway, loop
    finally:
        asyncio.run_coroutine_threadsafe(gateway.aclose(), loop).result(timeout=5)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=5)
        loop.close()


def random_cog(size: int, block: int, seed: int = 20261219) -> bytes:
    """A COG of noise (so its blocks do not shrink when compressed), ``size`` pixels square in ``block`` tiles, with
    overviews, in Web Mercator at the origin; synthetic like ``mini_cog``."""
    data = numpy.random.default_rng(seed).integers(1, 256, (1, size, size)).astype("uint8")
    profile = {
        "driver": "GTiff",
        "dtype": "uint8",
        "count": 1,
        "height": size,
        "width": size,
        "crs": "EPSG:3857",
        "transform": from_origin(0.0, size * 10.0, 10.0, 10.0),
        "nodata": 0,
    }
    cog_profile = cog_profiles.get("deflate")
    cog_profile.update({"blockxsize": block, "blockysize": block})
    with MemoryFile() as plain, MemoryFile() as out:
        with plain.open(**profile) as dataset:
            dataset.write(data)
        with rasterio.open(plain.name) as source:
            cog_translate(source, out.name, cog_profile, overview_resampling="average", quiet=True, in_memory=True)
        return out.read()
