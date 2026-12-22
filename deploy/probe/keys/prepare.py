"""The catalogue of the stack probe with the overlay keys (M5-45; docs/plans/m5/m5-45-keys-am-konto.md §8.2, §13).

    python prepare.py <catalogue of the image> <copy> <certificates> <trust>

Copies the catalogue of the image and adds the synthetic provider ``probe`` (Probe Space Agency, key host
``data.probe.invalid``), the line of that host in ``hosts.yaml`` and the dataset ``probe-keyed`` with W3. The step
``prepare-keys`` runs it without network before ``catalog-load``; ``catalog-load`` and ``api`` mount the copy over
``/app/catalog``. Nothing here is a real provider, host or key, and ``backend/catalog`` stays as it is. The providers
the catalogue already names (since M5-47 ``cdse``) stay in the copy as they are; the probe never reads with them.

Since M5-46 (docs/plans/m5/m5-46-gateway-nachweis.md §7.1) the key host is Silo in the network of the probe: this step
also writes a throwaway certificate for ``data.probe.invalid`` into ``<certificates>`` (the volume ``s3-certs``, only
Silo mounts it) and the certificate alone into ``<trust>`` (the volume ``s3-trust``), which ``api`` trusts for that host
and no other (``EARTHX_GATEWAY_PROBE_CA_FILE``). Its key never leaves ``s3-certs``.
"""

from __future__ import annotations

import datetime
import shutil
import sys
from pathlib import Path

import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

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
    "create_key_url": "https://www.probe.invalid/keys",
    "terms_url": "https://www.probe.invalid/terms",
    "results_shareable": False,
    "path_checked_at": None,
}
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


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print("usage: prepare.py <catalogue of the image> <copy> <certificates> <trust>", file=sys.stderr)
        return 2
    prepare(Path(argv[0]), Path(argv[1]))
    certificate(Path(argv[2]), Path(argv[3]))
    print(f"prepare-keys: provider {PROVIDER_ID} and dataset probe-keyed in the copy of the catalogue, certificate of {KEY_HOST}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
