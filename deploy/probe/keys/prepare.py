"""The catalogue of the stack probe with the overlay keys (M5-45; docs/plans/m5/m5-45-keys-am-konto.md §8.2, §13).

    python prepare.py <catalogue of the image> <copy>

Copies the catalogue of the image and adds the synthetic provider ``probe`` (Probe Space Agency, key host
``data.probe.invalid``), the line of that host in ``hosts.yaml`` and the dataset ``probe-keyed`` with W3. The step
``prepare-keys`` runs it without network before ``catalog-load``; ``catalog-load`` and ``api`` mount the copy over
``/app/catalog``. Nothing here is a real provider, host or key, and ``backend/catalog`` stays as it is.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import yaml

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
    f"  {KEY_HOST}:\n    connections: 1\n    reason: stack probe, synthetic (M5-45)\n    credential: {PROVIDER_ID}\n"
)


def prepare(source: Path, target: Path) -> None:
    shutil.copytree(source, target, dirs_exist_ok=True)
    providers_file = target / "providers.yaml"
    providers = yaml.safe_load(providers_file.read_text(encoding="utf-8"))
    if providers.get("providers"):
        raise SystemExit("prepare-keys: providers.yaml already names a provider; the probe adds only its own")
    providers_file.write_text(yaml.safe_dump({"providers": {PROVIDER_ID: PROVIDER}}, sort_keys=False), encoding="utf-8")
    hosts_file = target / "hosts.yaml"
    hosts = hosts_file.read_text(encoding="utf-8")
    hosts_file.write_text(hosts.rstrip("\n") + "\n" + HOST_LINES, encoding="utf-8")
    shutil.copy(HERE / "probe-keyed.yaml", target / "datasets" / "probe-keyed.yaml")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: prepare.py <catalogue of the image> <copy>", file=sys.stderr)
        return 2
    prepare(Path(argv[0]), Path(argv[1]))
    print(f"prepare-keys: provider {PROVIDER_ID} and dataset probe-keyed in the copy of the catalogue")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
