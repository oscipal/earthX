"""The results of the health check of full entries and how a collection shows them (M5-24;
docs/plans/m5/m5-24-takt-und-health.md §3.2, §3.3; adr/0025 §6.6; migration ``040``).

One row per entry, the latest check; a failed check keeps the time of the last pass. ``api`` adds the row to the
collection under ``earthx:health`` (:func:`health_of`), so the date never stands in the registry. Nothing here fetches;
``discovery.health`` does, through ``gateway``. A reason names a step and a cause, never an address: one that holds
``://`` is replaced before it is stored.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import psycopg

__all__ = ["LISTED_HEALTH", "HealthResult", "health_of", "record_results"]

MAX_REASON = 200
WITHHELD = "the reason named an address and is withheld"

#: ``earthx:health`` of a listed entry, as a fragment of a query over ``earthx_listed_entry e``: the time of the pass of
#: its current link (M5-67), not a guarded one, as ``link_checks.PASSED`` counts it; nothing where there is none (plan F6).
LISTED_HEALTH = """
    coalesce((SELECT jsonb_build_object('earthx:health', jsonb_build_object(
                  'checked_at', to_char(c.checked_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
                  'result', 'passed'))
              FROM public.earthx_link_check c
              WHERE c.dataset_id = e.dataset_id AND c.outcome = 'passed' AND NOT c.guarded
                AND c.url = e.content -> 'earthx:listing' ->> 'source_url'), jsonb_build_object())
"""


@dataclass(frozen=True, slots=True)
class HealthResult:
    """The check of one entry: passed, or failed with the step and the cause."""

    dataset_id: str
    passed: bool
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.passed != (self.reason is None):
            raise ValueError("a passed check has no reason, a failed one has one")


def _clean(reason: str | None) -> str | None:
    if reason is None:
        return None
    if "://" in reason:
        return WITHHELD
    return reason.strip()[:MAX_REASON] or WITHHELD


def record_results(conn: psycopg.Connection, results: Iterable[HealthResult], checked_at: datetime) -> int:
    """Write the checks of one run; returns how many. The caller commits."""
    rows = [(r.dataset_id, "passed" if r.passed else "failed", _clean(r.reason), checked_at) for r in results]
    if not rows:
        return 0
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO public.earthx_health_check (dataset_id, outcome, reason, checked_at, last_passed_at)
            VALUES (%s, %s, %s, %s, CASE WHEN %s = 'passed' THEN %s::timestamptz END)
            ON CONFLICT (dataset_id) DO UPDATE SET
                outcome = EXCLUDED.outcome,
                reason = EXCLUDED.reason,
                checked_at = EXCLUDED.checked_at,
                last_passed_at = coalesce(EXCLUDED.last_passed_at, earthx_health_check.last_passed_at)
            """,
            [(dataset_id, outcome, reason, at, outcome, at) for dataset_id, outcome, reason, at in rows],
        )
    return len(rows)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


async def health_of(conn: Any, ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    """The fields of the latest check of each of ``ids`` that has one, as ``earthx:health`` carries them."""
    if not ids:
        return {}
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT dataset_id, outcome, reason, checked_at, last_passed_at FROM public.earthx_health_check"
            " WHERE dataset_id = ANY(%s)",
            (list(ids),),
        )
        rows = await cur.fetchall()
    return {
        dataset_id: {
            "checked_at": _iso(checked_at),
            "result": outcome,
            "reason": reason,
            "last_passed_at": _iso(last_passed_at),
        }
        for dataset_id, outcome, reason, checked_at, last_passed_at in rows
    }
