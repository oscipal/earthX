"""What a tile costs read through the keyed opener, against ``/vsicurl/`` (M5-46 G1, Otto 19.12.2026).

Not a test: run it from ``backend/`` with ``python -m tests.earthx.readers.measure_keyed_cost``. Both ways read the same
synthetic COG (2048 px, 256 px blocks, three overviews) from the same S3 fixture server on the loopback address; the
opener through ``gateway`` with a key, ``/vsicurl/`` unsigned with the tile options of ``gateway.gdal``. Per tile the
median of six reads: requests, bytes the server sent, milliseconds.

*cold*: a file no read has touched. *warm*: ``/vsicurl/`` has read the header of the same file before (its cache for
the process, which key data does not get in M5-46, G1); the opener has no such state, so for it warm is cold.
"""

from __future__ import annotations

import statistics
import time

import rasterio
from rio_tiler.io import Reader

from earthx.gateway.gdal import tile_gdal_options
from earthx.readers.credential import Credential
from earthx.readers.keyed import keyed_dataset
from tests.earthx.readers.keyed_support import KEY_HOST, gateway_on_loop, keyed_policy, random_cog
from tests.s3_fixture import LoopbackTransport, S3Fixture, serve

KEY_ID, SECRET = "AKIAMESSUNG000000001", "messung-secret-0000"
TILES = [(2048, 2046, 12), (2049, 2046, 12), (2048, 2047, 12), (2049, 2047, 12), (1024, 1023, 11), (512, 511, 10)]
REPEATS = 6


def main() -> None:
    cog = random_cog(2048, 256)
    fixture = S3Fixture(secrets={KEY_ID: SECRET})
    credential = Credential("probe", "s3", {"access_key_id": KEY_ID, "secret_access_key": SECRET})
    policy = keyed_policy()
    options = tile_gdal_options(policy)
    rows = []
    with serve(fixture) as port, gateway_on_loop(LoopbackTransport(port), policy) as (gateway, loop):

        def vsicurl(name: str) -> str:
            return f"/vsicurl/http://127.0.0.1:{port}/b/{name}.tif"

        for mode in ("cold", "warm"):
            for number, tile in enumerate(TILES):
                for way in ("vsicurl", "opener"):
                    requests, sent, millis = [], [], []
                    for repeat in range(REPEATS):
                        name = f"{mode}-{way}-{repeat}-{number}"
                        fixture.put(KEY_HOST, f"/b/{name}.tif", cog, KEY_ID)
                        fixture.put("127.0.0.1", f"/b/{name}.tif", cog, None)
                        if mode == "warm" and way == "vsicurl":
                            with rasterio.Env(**options), Reader(vsicurl(name)) as reader:
                                reader.info()
                        before = len(fixture.seen)
                        started = time.perf_counter()
                        if way == "vsicurl":
                            with rasterio.Env(**options), Reader(vsicurl(name)) as reader:
                                reader.tile(*tile)
                            host = "127.0.0.1"
                        else:
                            url = f"https://{KEY_HOST}/b/{name}.tif"
                            with keyed_dataset(url, credential, region="default", gateway=gateway, loop=loop) as ds:
                                with Reader(ds.name, dataset=ds) as reader:
                                    reader.tile(*tile)
                            host = KEY_HOST
                        millis.append((time.perf_counter() - started) * 1000)
                        seen = [entry for entry in fixture.seen[before:] if entry.host == host]
                        requests.append(len(seen))
                        sent.append(sum(entry.sent_bytes for entry in seen))
                    rows.append((mode, tile, way, *(statistics.median(v) for v in (requests, sent, millis))))
    print(f"{'mode':5} {'tile z/x/y':14} {'way':8} {'requests':>8} {'bytes':>9} {'ms':>6}")
    for mode, (x, y, z), way, requests, sent, millis in rows:
        print(f"{mode:5} {f'{z}/{x}/{y}':14} {way:8} {requests:8.0f} {sent:9.0f} {millis:6.1f}")


if __name__ == "__main__":
    main()
