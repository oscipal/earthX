"""T-D: does the source of every full entry still answer? (V4, adr/0031 §6.6, F15; docs/plans/m5/v4-live-smoke.md)

One file for every entry of the registry instead of one file per dataset, so that a new entry changes neither this
directory nor ``.github/`` (adr/0031 §9 case 11). Runs on the schedule of the live smokes in GitHub Actions, never in a
pull request and never in a cloud session (adr/0002 §2).

The three requests per entry, the rotation, the courtesy and the rows are the platform's own health check
(:mod:`earthx.discovery.health`, M5-24); this file adds only the job's table and the JSON report. It writes nothing into
the platform: "Last checked" comes from the health check alone (V4 F2 = 1).
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import AsyncIterator, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime

import pytest

from earthx.catalog.datasets import registry
from earthx.discovery.health import Row, check_entries, policy_for
from earthx.gateway import Gateway

pytestmark = pytest.mark.anyio

#: ``rotation`` (the default) or ``all``; set by the manual run's input ``share``.
SHARE_ENV = "EARTHX_LIVE_SMOKE_SHARE"
#: Where the JSON report goes, if set (the workflow uploads it as an artifact).
REPORT_ENV = "EARTHX_LIVE_SMOKE_REPORT"
SUMMARY_ENV = "GITHUB_STEP_SUMMARY"
#: The gateway writes one line per request with its path; at WARNING pytest has none to show on a failure.
QUIET_LOGGERS = ("earthx.gateway",)


def summary(rows: Iterable[Row]) -> str:
    """The table of the job's summary: a row per entry, each step with status and time."""
    lines = ["| Entry | Catalogue | Item | Range | Result |", "|---|---|---|---|---|"]
    for row in rows:
        cells = {step.name: f"{step.status or 'ok'} · {step.ms} ms" for step in row.steps}
        result = row.result + (f": {row.reason}" if row.reason else "")
        lines.append(
            f"| {row.dataset_id} | {cells.get('catalog', '–')} | {cells.get('item', '–')} | {cells.get('range', '–')} "
            f"| {result} |"
        )
    return "\n".join(lines) + "\n"


def write_report(rows: list[Row], *, started: datetime, environ: Mapping[str, str]) -> None:
    if path := environ.get(SUMMARY_ENV):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("## Live smoke over the registry\n\n" + summary(rows))
    if path := environ.get(REPORT_ENV):
        report = {"started": started.isoformat(), "rows": [asdict(row) for row in rows]}
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)


@asynccontextmanager
async def open_gateway() -> AsyncIterator[Gateway]:
    async with Gateway(policy_for(registry())) as gateway:
        yield gateway


@pytest.fixture
async def gateway() -> AsyncIterator[Gateway]:
    async with open_gateway() as gateway:
        yield gateway


async def test_every_full_entry_answers_three_requests(gateway: Gateway) -> None:
    """Every full entry of the registry, or today's seventh of them; a red entry ends only its own row."""
    levels = {name: logging.getLogger(name).level for name in QUIET_LOGGERS}
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    started = datetime.now(UTC)
    rows: list[Row] = []
    try:
        rows = await check_entries(registry(), gateway=gateway, day=started.date(), share=os.environ.get(SHARE_ENV))
    finally:
        write_report(rows, started=started, environ=os.environ)
        for name, level in levels.items():
            logging.getLogger(name).setLevel(level)
    failed = [f"{row.dataset_id}: {row.reason}" for row in rows if row.result == "failed"]
    assert not failed, "\n".join(failed)
