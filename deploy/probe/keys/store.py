"""The object store of the stack probe with the overlay keys (M5-48 PR 2; docs/plans/m5/m5-48-jobs-mit-key.md §3, §2.10):
the second Silo, store.probe.invalid, where worker puts the results of the browser steps and api reads them.

    python store.py results

The step ``store-results`` (block ``m5-48-keys-results``, after J-K2) counts the results and checks each: every file
carries the mark of data read with the key of ``probe`` and nothing else, and every ``export.zip`` holds
``ATTRIBUTION.txt``. ``check.py`` reads every object with :func:`objects` for the canaries. Prints fixed words and
counts only, never a key, an address or a name of a file; exits 1 where a check fails.
"""

from __future__ import annotations

import io
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path

import botocore.session
from botocore.config import Config

ENDPOINT = "http://store.probe.invalid:9000"
BUCKET = "earthx-probe"
SECRETS = Path("/run/secrets/store")
RESULTS = "results/"
PROVIDER = "probe"
NOTICE = "ATTRIBUTION.txt"
#: Above this the probe has nothing of its own (the scene is 2048 x 2048 pixels); larger is read in part only.
LARGEST = 64 * 1024 * 1024


def client():  # noqa: ANN201 - a botocore client
    """A client of ``botocore``, which every stage of the image carries; ``boto3`` it never does (requirements.txt)."""
    return botocore.session.Session().create_client(
        "s3",
        endpoint_url=ENDPOINT,
        region_name="probe",
        aws_access_key_id=(SECRETS / "access_key").read_text(encoding="utf-8").strip(),
        aws_secret_access_key=(SECRETS / "secret_key").read_text(encoding="utf-8").strip(),
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"mode": "standard", "total_max_attempts": 3},
            proxies={},
        ),
    )


def keys(s3, prefix: str = "") -> Iterator[str]:  # noqa: ANN001 - a botocore client
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=prefix):
        for entry in page.get("Contents", []):
            yield entry["Key"]


def objects(s3, prefix: str = "") -> Iterator[tuple[str, dict[str, str], bytes]]:  # noqa: ANN001 - a botocore client
    """Each object with its user metadata and at most :data:`LARGEST` bytes of it."""
    for key in keys(s3, prefix):
        found = s3.get_object(Bucket=BUCKET, Key=key, Range=f"bytes=0-{LARGEST - 1}")
        yield key, dict(found.get("Metadata") or {}), found["Body"].read()


def results(found: Iterator[tuple[str, dict[str, str], bytes]]) -> list[tuple[bool, str]]:
    files = marked = zips = noticed = 0
    seen: set[str] = set()
    for key, metadata, body in found:
        files += 1
        seen.add(key[len(RESULTS):].split("/", 1)[0])
        marked += metadata == {"keyed": PROVIDER}
        if key.endswith("/export.zip"):
            zips += 1
            try:
                names = zipfile.ZipFile(io.BytesIO(body)).namelist()
            except zipfile.BadZipFile:
                names = []
            noticed += NOTICE in names
    return [
        (len(seen) >= 2, f"{len(seen)} Ergebnisse mit {files} Dateien (erwartet mindestens 2: J-K1 und J-K2)"),
        (marked == files, f"{marked} von {files} Dateien als gelesen mit dem Key von {PROVIDER} markiert"),
        (zips >= 1 and noticed == zips, f"{noticed} von {zips} export.zip mit {NOTICE} (erwartet mindestens 1)"),
    ]


def main(argv: list[str]) -> int:
    if argv != ["results"]:
        print("usage: store.py results", file=sys.stderr)
        return 2
    try:
        lines = results(objects(client(), RESULTS))
    except Exception as error:  # noqa: BLE001 - the class only: the text of an S3 error can carry an address
        lines = [(False, f"Objektspeicher nicht lesbar ({type(error).__name__})")]
    for good, said in lines:
        print(f"{'ok' if good else 'FEHLER'} store: {said}")
    return 0 if all(good for good, _ in lines) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
