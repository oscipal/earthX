"""The catalogue of the stack probe with the overlay keys (M5-45; docs/plans/m5/m5-45-keys-am-konto.md §8.2, §13).

    python prepare.py <catalogue of the image> <copy> <certificates> <trust> <scene>

Copies the catalogue of the image and adds the synthetic provider ``probe`` (Probe Space Agency, key host
``data.probe.invalid``), the line of that host in ``hosts.yaml`` and the dataset ``probe-keyed`` with W3. The step
``prepare-keys`` runs it without network before ``catalog-load``; ``catalog-load`` and ``api`` mount the copy over
``/app/catalog``. Nothing here is a real provider, host or key, and ``backend/catalog`` stays as it is. The providers
the catalogue already names (since M5-47 ``cdse``) stay in the copy as they are; the probe never reads with them.

Since M5-46 (docs/plans/m5/m5-46-gateway-nachweis.md §7.1) the key host is Silo in the network of the probe: this step
also writes a throwaway certificate for ``data.probe.invalid`` into ``<certificates>`` (the volume ``s3-certs``, only
Silo mounts it) and the certificate alone into ``<trust>`` (the volume ``s3-trust``), which ``api`` trusts for that host
and no other (``EARTHX_GATEWAY_PROBE_CA_FILE``). Its key never leaves ``s3-certs``.

Since M5-47 (docs/plans/m5/m5-47-kacheln-mit-key.md §4.3) it writes the one scene of ``probe-keyed`` into ``<scene>`` (the
volume ``keyed-scene``): ``scene.tif``, a COG located by GCPs alone with its own overviews, as CDSE's are, made of
numbers, and ``item.json``, its item. ``setup-keys`` puts the file into Silo, ``load-keyed`` the item into pgstac.
"""

from __future__ import annotations

import datetime
import json
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlunsplit

import numpy as np
import rasterio
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from rasterio.control import GroundControlPoint
from rasterio.crs import CRS
from rasterio.shutil import copy as copy_raster

HERE = Path(__file__).resolve().parent
PROVIDER_ID = "probe"
KEY_HOST = "data.probe.invalid"
CATALOGUE_HOST = "catalogue.probe.invalid"
PROVIDER = {
    "title": "Probe Space Agency",
    "credential": "s3",
    "fields": ["access_key_id", "secret_access_key", "expires_on"],
    "check": "s3_range",
    "s3_region": "default",
    "check_object": "probe-keyed/check.bin",
    "key_hosts": [KEY_HOST],
    "connections_per_key": 2,
    # One for the runs of the worker, one for the tiles of api (M5-48 J6).
    "job_connections_per_key": 1,
    "create_key_url": "https://www.probe.invalid/keys",
    "terms_url": "https://www.probe.invalid/terms",
    "results_shareable": False,
    # Above the tier catalog a path needs its check (adr/0034 §8.1); the synthetic one is the day M5-47 made it readable.
    "path_checked_at": "2026-12-23",
}
BUCKET = "probe-keyed"
SCENE_KEY = "scenes/probe-keyed-scene.tif"
SCENE_ID = "probe-keyed-scene"
SCENE_SIZE = 2048
# A quadrilateral like a radar scene's, a little sheared, over open sea: lon, lat of the four corners from top left on.
SCENE_CORNERS = ((1.0, 2.0), (2.0, 2.1), (2.1, 1.1), (1.1, 1.0))
HOST_LINES = (
    f"  {CATALOGUE_HOST}:\n    connections: 1\n    reason: stack probe, synthetic (M5-45)\n"
    f"  {KEY_HOST}:\n    connections: 1\n    reason: stack probe, Silo in its network (M5-46)\n    credential: {PROVIDER_ID}\n"
)


def prepare(source: Path, target: Path) -> None:
    shutil.copytree(source, target, dirs_exist_ok=True)
    providers_file = target / "providers.yaml"
    named = (yaml.safe_load(providers_file.read_text(encoding="utf-8")) or {}).get("providers") or {}
    hosts_file = target / "hosts.yaml"
    hosts = hosts_file.read_text(encoding="utf-8")
    if PROVIDER_ID in named or KEY_HOST in hosts or CATALOGUE_HOST in hosts:
        raise SystemExit(f"prepare-keys: the catalogue already names {PROVIDER_ID}; the probe adds only its own")
    providers_file.write_text(
        yaml.safe_dump({"providers": {**named, PROVIDER_ID: PROVIDER}}, sort_keys=False), encoding="utf-8"
    )
    hosts_file.write_text(hosts.rstrip("\n") + "\n" + HOST_LINES, encoding="utf-8")
    shutil.copy(HERE / "probe-keyed.yaml", target / "datasets" / "probe-keyed.yaml")


def certificate(target: Path, trust: Path) -> None:
    """A self-signed certificate for :data:`KEY_HOST`, 30 days, as ``public.crt`` and ``private.key`` (Silo's names) in
    ``target``, and ``public.crt`` alone in ``trust``. The volumes live as long as the project."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, KEY_HOST)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(KEY_HOST)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    target.mkdir(parents=True, exist_ok=True)
    (target / "private.key").write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    (target / "public.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    for name in ("private.key", "public.crt"):
        (target / name).chmod(0o644)
    trust.mkdir(parents=True, exist_ok=True)
    (trust / "public.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (trust / "public.crt").chmod(0o644)


def _corner(row: float, col: float) -> tuple[float, float]:
    """lon, lat at a pixel, bilinear between :data:`SCENE_CORNERS`."""
    (a, b, c, d), u, v = SCENE_CORNERS, col / SCENE_SIZE, row / SCENE_SIZE
    top = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)
    bottom = (d[0] + (c[0] - d[0]) * u, d[1] + (c[1] - d[1]) * u)
    return top[0] + (bottom[0] - top[0]) * v, top[1] + (bottom[1] - top[1]) * v


def scene(target: Path) -> None:
    """``scene.tif`` and ``item.json`` of :data:`SCENE_ID` in ``target``: UInt16, NoData 0, blocks of 512, ZSTD, its
    overviews, 9 GCPs in EPSG:4326 and no geotransform (M5-47 §2, the form of CDSE's GRD-COG at a smaller size)."""
    steps = (0, SCENE_SIZE // 2, SCENE_SIZE)
    gcps = [GroundControlPoint(row=r, col=c, x=_corner(r, c)[0], y=_corner(r, c)[1]) for r in steps for c in steps]
    rows, cols = np.mgrid[0:SCENE_SIZE, 0:SCENE_SIZE]
    data = (1 + (rows // 64 + cols // 64) % 2 * 1500 + (rows + cols) % 1499).astype("uint16")
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        plain = Path(work) / "plain.tif"
        profile = {"driver": "GTiff", "width": SCENE_SIZE, "height": SCENE_SIZE, "count": 1, "dtype": "uint16", "nodata": 0}
        with rasterio.open(plain, "w", **profile, gcps=gcps, crs=CRS.from_epsg(4326)) as out:
            out.write(data, 1)
        copy_raster(plain, target / "scene.tif", driver="COG", BLOCKSIZE=512, COMPRESS="ZSTD", OVERVIEWS="AUTO")
    ring = [list(_corner(r, c)) for r, c in ((0, 0), (0, SCENE_SIZE), (SCENE_SIZE, SCENE_SIZE), (SCENE_SIZE, 0), (0, 0))]
    lons, lats = [point[0] for point in ring], [point[1] for point in ring]
    item = {
        "type": "Feature",
        "stac_version": "1.0.0",
        "id": SCENE_ID,
        "collection": BUCKET,
        "bbox": [min(lons), min(lats), max(lons), max(lats)],
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": {"datetime": "2024-06-01T10:00:00Z"},
        "links": [],
        "assets": {
            "data": {
                "href": urlunsplit(("https", KEY_HOST, f"/{BUCKET}/{SCENE_KEY}", "", "")),
                "type": "image/tiff; application=geotiff; profile=cloud-optimized",
                "roles": ["data"],
                # As CDSE's GRD: no gsd, no CRS and no spacing, only the shape of the raster (M5-47 S1-S6); the estimate
                # sizes its pixels from the footprint (M5-48, Otto 25.12.2026).
                "proj:code": None,
                "proj:shape": [SCENE_SIZE, SCENE_SIZE],
            }
        },
    }
    (target / "item.json").write_text(json.dumps(item, indent=2), encoding="utf-8")
    for name in ("scene.tif", "item.json"):
        (target / name).chmod(0o644)


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print("usage: prepare.py <catalogue of the image> <copy> <certificates> <trust> <scene>", file=sys.stderr)
        return 2
    prepare(Path(argv[0]), Path(argv[1]))
    certificate(Path(argv[2]), Path(argv[3]))
    scene(Path(argv[4]))
    print(f"prepare-keys: provider {PROVIDER_ID} and dataset probe-keyed in the copy of the catalogue, certificate of {KEY_HOST}, one scene")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
