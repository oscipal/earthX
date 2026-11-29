"""The one test of the onboarding check (V5): every new or changed entry of the pull request against its real source.

Run by ``.github/workflows/onboarding-check.yml`` after ``pypgstac migrate`` and ``python -m earthx.catalog.load``
filled the throwaway database of the job with the registry of the pull request. Environment:

* ``EARTHX_ONBOARDING_BASE`` — the commit the pull request is compared with;
* ``EARTHX_ONBOARDING_CACHE`` — the file of passed rows kept between runs of the same pull request (optional);
* ``EARTHX_ONBOARDING_REPORT`` — where the JSON report goes (optional);
* ``GITHUB_STEP_SUMMARY`` — where the table goes (set by Actions).
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from fastapi.testclient import TestClient

from earthx.api.tiler import build_app
from earthx.catalog.datasets import registry
from earthx.discovery.health import policy_for
from earthx.discovery.source_gateway import open_source_gateway
from tests_onboarding import onboarding_check as check

REPO = Path(__file__).resolve().parents[2]


def _write_summary(text: str) -> None:
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as summary:
            summary.write(text)


async def _run(ids: list[str], hashes: dict[str, str], cache: dict) -> list[check.Row]:
    datasets = registry()
    entries = [config for config in datasets if config.dataset_id in ids]
    with psycopg.connect(autocommit=False) as conn, TestClient(build_app(datasets)) as tiler:
        async with open_source_gateway(policy_for(entries)) as gateway:
            seams = check.real_seams(conn, registry=datasets, source_gateway=gateway, tiler=tiler)
            return await check.check_all(ids, registry=datasets, hashes=hashes, cache=cache, seams=seams)


def test_every_new_or_changed_entry_passes_the_onboarding_check() -> None:
    started = datetime.now(UTC)
    ids = check.changed_entries(os.environ["EARTHX_ONBOARDING_BASE"], repo=REPO)
    if len(ids) > check.MAX_ENTRIES:
        _write_summary(check.summary([], note=f"{len(ids)} entries, more than {check.MAX_ENTRIES}: too many entries."))
        raise AssertionError(f"{len(ids)} entries, more than {check.MAX_ENTRIES}: too many entries for one run")
    hashes = {dataset_id: check.file_hash(REPO, dataset_id) for dataset_id in ids}
    cache_path = check.env_path("EARTHX_ONBOARDING_CACHE")
    with check.silenced_logs():
        rows = asyncio.run(_run(ids, hashes, check.read_cache(cache_path))) if ids else []

    _write_summary(check.summary(rows))
    if (report := check.env_path("EARTHX_ONBOARDING_REPORT")) is not None:
        check.write_report(report, rows, started=started)
    if cache_path is not None:
        check.write_cache(cache_path, rows)
    failed = [f"{row.dataset_id}: {row.reason}" for row in rows if row.result == "failed"]
    assert not failed, "; ".join(failed)
