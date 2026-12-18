"""The certificate of the stack probe (M6-35; docs/plans/m6/m6-35-lokale-gesamtprobe.md §2.1, Auflage a).

    python tls.py --out DIR [--name earthx.localhost] [--days 365]

Makes a root of its own and one certificate for NAME signed by it, then forgets the root's key: it is never written,
so nobody can sign anything else with this root. The root carries a name constraint for NAME as a second guard, which
the probe does not rely on. Writes three files to DIR: root.crt (to trust on Otto's computer), NAME.crt and NAME.key
(for Caddy, mode 0600). Prints the SHA-1 thumbprint of the root, as Windows names it, and the end of the validity; no
key. Runs in a container of the probe without network; refuses a DIR that already holds any of the three files.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import os
import re
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

_NAME = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+")
# The root outlives its one certificate by a day, so the chain never ends before the leaf.
_ROOT_EXTRA = datetime.timedelta(days=1)
_BACKDATE = datetime.timedelta(hours=1)


def make(name: str, days: int, now: datetime.datetime) -> tuple[x509.Certificate, x509.Certificate, ec.EllipticCurvePrivateKey]:
    """The root and the certificate for ``name`` with its key; the root's key lives only in this function."""
    root_key = ec.generate_private_key(ec.SECP256R1())
    start = now - _BACKDATE
    end = now + datetime.timedelta(days=days)
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"EarthX stack probe root {now:%Y-%m-%d}")])
    root = (
        x509.CertificateBuilder()
        .subject_name(root_name)
        .issuer_name(root_name)
        .public_key(root_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(end + _ROOT_EXTRA)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False, content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.NameConstraints(permitted_subtrees=[x509.DNSName(name)], excluded_subtrees=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(root_key.public_key()), critical=False)
        .sign(root_key, hashes.SHA256())
    )
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
        .issuer_name(root_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(end)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()), critical=False)
        .sign(root_key, hashes.SHA256())
    )
    del root_key
    return root, leaf, key


def thumbprint(cert: x509.Certificate) -> str:
    """The SHA-1 of the certificate's DER, upper case: the thumbprint certutil and Cert:\\ show."""
    return hashlib.sha1(cert.public_bytes(serialization.Encoding.DER)).hexdigest().upper()  # noqa: S324


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--name", default="earthx.localhost")
    parser.add_argument("--days", default=365, type=int)
    args = parser.parse_args(argv)
    if not _NAME.fullmatch(args.name):
        print("tls: --name must be a host name with a dot", file=sys.stderr)
        return 2
    if not 1 <= args.days <= 397:
        print("tls: --days must be 1 to 397", file=sys.stderr)
        return 2
    files = {"root": args.out / "root.crt", "cert": args.out / f"{args.name}.crt", "key": args.out / f"{args.name}.key"}
    if not args.out.is_dir():
        print("tls: --out is not a directory", file=sys.stderr)
        return 2
    if any(path.exists() for path in files.values()):
        print("tls: --out already holds a certificate; remove it first", file=sys.stderr)
        return 2
    root, leaf, key = make(args.name, args.days, datetime.datetime.now(datetime.UTC))
    files["root"].write_bytes(root.public_bytes(serialization.Encoding.PEM))
    files["cert"].write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    descriptor = os.open(files["key"], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        )
    print(f"tls: root {thumbprint(root)}")
    print(f"tls: valid until {leaf.not_valid_after_utc:%Y-%m-%d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
