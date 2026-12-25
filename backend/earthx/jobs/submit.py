"""What `api` calls: place an order, read its state, dismiss or delete it (architekturplan.md 7.5 `JobRunner`).

`api` reaches the queue only through here (adr/0013 §5): what stands behind it, today the
tables of migration 006, can change without `api` noticing. Every function takes a
connection from the caller and runs in READ COMMITTED, the server's default; under
REPEATABLE READ the attach to an active run could not see the run another order
committed a moment earlier.

**Job and run (F6).** An order becomes a *job* with a random ``job_id`` and its own
``recipe_id``. Equal orders placed at the same time share one internal *run*; a job that
is dismissed cancels the run only if no live job hangs on it, so nobody can cancel
another's job by knowing the same recipe. Nothing returned here carries a run number,
a cache key, a hash or an address (Q8).

**Deleting (NM4-27).** ``DELETE`` on a job whose run has finished does not dismiss it but deletes it with a term:
``deleted_until`` is a day from now, or the end of the run if that comes first. Until then the job reads as
dismissed, serves no cache hit once no live job hangs on its run, and :func:`restore` takes it back; the hourly
cleanup removes it afterwards (:mod:`earthx.jobs.cleanup`). A run is only ever locked before its jobs, here and
there, so the two cannot wait for each other.
"""

from __future__ import annotations

import math
import re
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal

import psycopg
from psycopg.types.json import Jsonb

from earthx.jobs.queue import CACHE_MIN_REMAINING, WAKE_CHANNEL, notify_progress
from earthx.objectstore.results import RESULT_TTL
from earthx.processing.export import Attachments
from earthx.processing.operators import REGISTRY, OperatorRegistry
from earthx.processing.plan import disk_needed, estimate
from earthx.processing.recipe import CropOutput, Recipe, cache_key, recipe_hosts, run_key

__all__ = [
    "MIN_RUNTIME_SECONDS",
    "DELETE_TERM",
    "RUNTIME_FACTOR",
    "JobStatus",
    "KeyedOrder",
    "RecipeIdTaken",
    "dismiss",
    "is_job_id",
    "job_recipe",
    "job_run",
    "job_status",
    "owns_keyed_result",
    "restore",
    "run_jobs",
    "submit",
]

#: The most a run may take: twice the estimate, at least ten minutes (adr/0013 §5.6).
#: The factor is a starting value; M4-08a leaves calibrating it on real runs open.
RUNTIME_FACTOR = 2.0
MIN_RUNTIME_SECONDS = 600

#: How long a deleted job can be restored (NM4-27), counted from the deletion and never past the end of its run.
DELETE_TERM = timedelta(days=1)

# `secrets.token_urlsafe(16)`: 128 bits, 22 characters (adr/0014 F15).
_ID = re.compile(r"^[A-Za-z0-9_-]{22}\Z")  # `\Z`: `$` also takes a newline at the end

Status = Literal["accepted", "running", "successful", "failed", "dismissed"]


def is_job_id(value: object) -> bool:
    """Whether ``value`` has the form of a ``jobID``; says nothing of whether the job exists."""
    return isinstance(value, str) and _ID.match(value) is not None


class RecipeIdTaken(ValueError):
    """The ``recipe_id`` the caller gave belongs to another recipe; the text names no value."""


@dataclass(frozen=True, slots=True)
class JobStatus:
    """The state of one job as OGC API Processes names it, plus what a result link needs."""

    job_id: str
    recipe_id: str
    status: Status
    progress: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    #: When the job's rows and result go (7 days after the finish, Q10); for a deleted job the end of its term.
    expires_at: datetime
    #: A short name such as ``source_5xx``, never a text with an address.
    error_kind: str | None
    #: Only for a successful, not dismissed job: where the result lies and what is known about it.
    result_id: str | None
    result: dict[str, Any] | None
    #: The UTC day of acquisition of the order's scenes, if they share one (Otto, 14.10.2026); `api` names downloads by it.
    acquired_on: date | None = None
    #: The first and last calendar year (UTC) the order's scenes were acquired in, if its attribution names a year
    #: (NM4-01); `api` builds the attribution of every download from them, never from the clock.
    acquired_years: tuple[int, int] | None = None
    #: The order named whole scenes and no area: the AOI of its recipe is the union of their footprints (M4-30).
    scene_aoi: bool = False
    #: Where a place-search AOI of a raster order came from (M4-30); the ZIP of the job names it.
    aoi_provenance: dict[str, str] | None = None
    #: The end of the term in which a deleted job can be restored, ``None`` for a job that is not deleted (NM4-27).
    deleted_until: datetime | None = None
    #: The account that placed the job (M6-17b PR 2), ``None`` for one placed without accounts.
    owner: str | None = None
    #: Whether that account has limits, so the job's result links count against them (an operator's do not).
    counted: bool = False
    #: The provider whose key the job's run read with (M5-48), ``None`` without one: such a result is its owner's alone.
    keyed: str | None = None


def _runtime_limit(recipe: Recipe, operators: OperatorRegistry) -> int:
    seconds = estimate(recipe, operators).seconds * RUNTIME_FACTOR
    return max(MIN_RUNTIME_SECONDS, math.ceil(seconds))


#: What a run without a user's key writes into the columns of keyed runs.
_KEYLESS = (None, None, None, None)


@dataclass(frozen=True)
class KeyedOrder:
    """An order read with the key of ``owner`` for ``provider`` (M5-48 plan §2.1, §2.9), with the grant `api` signed
    for it until ``grant_until`` (seconds since the epoch). Plain data: `jobs` checks no grant, `api` does."""

    provider: str
    owner: str
    grant: bytes = field(repr=False)
    grant_until: int


def submit(
    conn: psycopg.Connection,
    recipe: Recipe,
    *,
    operators: OperatorRegistry = REGISTRY,
    attachments: Attachments | None = None,
    acquired_on: date | None = None,
    acquired_years: tuple[int, int] | None = None,
    scene_aoi: bool = False,
    aoi_provenance: Mapping[str, str] | None = None,
    owner: str | None = None,
    counted: bool = False,
    keyed: KeyedOrder | None = None,
) -> str:
    """Place the order and return its ``job_id``.

    In one transaction: the recipe row, then a job on a finished run of the same cache key
    if one exists with at least 24 hours of life left (Q11, adr/0013 §5.8), else on the
    active run of the same key, else on a new run. A recipe without a ``recipe_id`` gets a
    new one; every order has its own (adr/0013 §9 point 2). ``operators`` is the registry the
    runtime limit is estimated with: the one the recipe was validated with (`api` hands it in).

    **An export (output ``crop``) always gets a run of its own** (M4-11 F3): its key holds
    its own ``recipe_id``, it is never ``cacheable``, nothing attaches to it, and it carries
    the ``attachments`` `api` built for it — its ZIP holds this order's ``recipe_id`` and the
    origin of its AOI, which no other order may see. Every other order comes without.

    ``acquired_on`` is the day of acquisition of the order's scenes, as `api` found it (Otto,
    14.10.2026): kept on the job and handed back by :func:`job_status`, never read here. So are
    ``acquired_years``, the first and last year of acquisition (NM4-01), ``scene_aoi``, whether the order named whole scenes and no area (M4-30), and ``aoi_provenance``,
    where the area of a raster order came from: both belong to the job, never to the run it shares.

    ``owner`` is the account that placed the order (M6-17b PR 2), ``None`` outside the stage ``accounts``. With
    ``counted`` a run this order creates counts against its quota (``earthx_run.owner``); an operator's does not, and
    a job on a run that already exists never does (plan §4.3).

    ``keyed`` is an order that reads with the key of its account (M5-48 plan §2.9): its run's key and cache key hold the
    account, so no two accounts share a run or a result, and the run carries the grant `api` signed; a job that attaches
    to the account's active run renews it.
    """
    if keyed is not None and keyed.owner != owner:
        raise ValueError("a keyed order is placed by the account whose key it reads with")
    export = isinstance(recipe.output, CropOutput)
    if export != (attachments is not None):
        raise ValueError("an export comes with its attachments, any other order without")
    if export and aoi_provenance is not None:
        raise ValueError("the origin of an export's area is in its attachments")
    recipe_id = recipe.recipe_id or secrets.token_urlsafe(16)
    stored = recipe.model_copy(update={"recipe_id": recipe_id})
    key = f"{run_key(stored)}:{recipe_id}" if export else run_key(stored)
    if keyed is not None:
        key = f"{key}:{keyed.owner}"
    cacheable = not export and cache_key(stored) is not None
    hosts = list(recipe_hosts(stored))
    max_seconds = _runtime_limit(stored, operators)
    disk_bytes = disk_needed(stored, operators)
    job_id = secrets.token_urlsafe(16)
    with conn.transaction():
        try:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO public.earthx_recipe (recipe_id, body) VALUES (%s, %s)",
                    (recipe_id, Jsonb(stored.model_dump(mode="json"))),
                )
        except psycopg.errors.UniqueViolation:
            # Not the database's text: it would name the identifier that was refused.
            raise RecipeIdTaken("a recipe with this recipe_id exists") from None
        run_id, created = _run_for(
            conn,
            key,
            cacheable,
            recipe_id,
            hosts,
            max_seconds,
            disk_bytes,
            None if attachments is None else attachments.to_json(),
            owner if counted else None,
            keyed,
        )
        conn.execute(
            "INSERT INTO public.earthx_job (job_id, run_id, recipe_id, acquired_on, scene_aoi, aoi_provenance, "
            "acquired_first_year, acquired_last_year, owner, counted) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                job_id,
                run_id,
                recipe_id,
                acquired_on,
                scene_aoi,
                None if aoi_provenance is None else Jsonb(dict(aoi_provenance)),
                *(acquired_years or (None, None)),
                owner,
                owner is not None and counted,
            ),
        )
        if created:
            conn.execute("SELECT pg_notify(%s, '')", (WAKE_CHANNEL,))
    return job_id


def _run_for(
    conn: psycopg.Connection,
    key: str,
    cacheable: bool,
    recipe_id: str,
    hosts: list[str],
    max_seconds: int,
    disk_bytes: int,
    attachments: dict[str, Any] | None,
    run_owner: str | None,
    keyed: KeyedOrder | None = None,
) -> tuple[int, bool]:
    """The run the new job hangs on, and whether this call created it."""
    # A concurrent order may finish the active run between the two looks; a second round finds
    # the result instead. Three rounds are far more than one such race needs.
    # The hit is locked until the job hangs on it, so the cleanup cannot delete the result in between.
    for _ in range(3):
        if cacheable:
            hit = conn.execute(
                """
                SELECT r.run_id FROM public.earthx_run r
                WHERE r.cache_key = %s AND r.cacheable AND r.status = 'successful'
                  AND r.expires_at >= clock_timestamp() + %s
                  -- A result that only deleted jobs hang on is no hit (NM4-27); one with a job that lives is.
                  AND (NOT EXISTS (SELECT 1 FROM public.earthx_job d WHERE d.run_id = r.run_id AND d.deleted_until IS NOT NULL)
                       OR EXISTS (SELECT 1 FROM public.earthx_job l
                                  WHERE l.run_id = r.run_id AND NOT l.dismissed AND l.deleted_until IS NULL))
                ORDER BY r.finished_at DESC LIMIT 1
                FOR SHARE OF r
                """,
                (key, CACHE_MIN_REMAINING),
            ).fetchone()
            if hit is not None:
                return hit[0], False
        created = conn.execute(
            """
            INSERT INTO public.earthx_run
                (cache_key, cacheable, recipe_id, status, hosts, max_seconds, expires_at, disk_bytes, attachments, owner,
                 key_provider, key_owner, key_grant, key_grant_until)
            VALUES (%s, %s, %s, 'accepted', %s, %s, clock_timestamp() + %s, %s, %s, %s, %s, %s, %s, to_timestamp(%s))
            ON CONFLICT (cache_key) WHERE status IN ('accepted', 'running') DO NOTHING
            RETURNING run_id
            """,
            (
                key,
                cacheable,
                recipe_id,
                hosts,
                max_seconds,
                RESULT_TTL,
                disk_bytes,
                None if attachments is None else Jsonb(attachments),
                run_owner,
                *(_KEYLESS if keyed is None else (keyed.provider, keyed.owner, keyed.grant, keyed.grant_until)),
            ),
        ).fetchone()
        if created is not None:
            return created[0], True
        # An order that attaches to a run being cancelled wants its result after all.
        active = conn.execute(
            """
            UPDATE public.earthx_run SET cancel_requested = false,
                key_grant = coalesce(%s, key_grant), key_grant_until = coalesce(to_timestamp(%s), key_grant_until)
            WHERE cache_key = %s AND status IN ('accepted', 'running')
            RETURNING run_id
            """,
            (*((None, None) if keyed is None else (keyed.grant, keyed.grant_until)), key),
        ).fetchone()
        if active is not None:
            return active[0], False
    raise RuntimeError("the queue could not place the order; try again")


_STATUS_SQL = """
SELECT j.job_id, j.recipe_id, j.dismissed, j.created_at,
       r.status, r.progress, r.started_at, r.finished_at, r.expires_at, r.error_kind, r.result_id, r.result,
       j.acquired_on, j.scene_aoi, j.aoi_provenance, j.acquired_first_year, j.acquired_last_year, j.deleted_until,
       j.owner, j.counted, r.key_provider
FROM public.earthx_job j
JOIN public.earthx_run r ON r.run_id = j.run_id
WHERE j.job_id = %s
"""


def _status(row: tuple[Any, ...]) -> JobStatus:
    (
        job_id,
        recipe_id,
        dismissed,
        created_at,
        status,
        progress,
        started,
        finished,
        expires,
        kind,
        result_id,
        result,
        day,
        scene_aoi,
        provenance,
        first_year,
        last_year,
        deleted_until,
        owner,
        counted,
        keyed,
    ) = row
    if dismissed or deleted_until is not None:
        status = "dismissed"
    visible = status == "successful"
    return JobStatus(
        job_id=job_id,
        recipe_id=recipe_id,
        status=status,
        progress=100 if visible else int(progress),
        created_at=created_at,
        started_at=started,
        finished_at=finished,
        expires_at=expires if deleted_until is None else deleted_until,
        error_kind=kind if status == "failed" else None,
        result_id=result_id if visible else None,
        result=result if visible else None,
        acquired_on=day,
        scene_aoi=scene_aoi,
        aoi_provenance=provenance,
        acquired_years=None if first_year is None else (first_year, last_year),
        deleted_until=deleted_until,
        owner=owner,
        counted=counted,
        keyed=keyed,
    )


def job_status(conn: psycopg.Connection, job_id: str) -> JobStatus | None:
    """The state of a job, or ``None`` for an identifier that is malformed or unknown.

    Reads only: looking at a job never changes a row, so it never extends the life of a
    recipe (adr/0015 F13). A malformed identifier does not reach the database.
    """
    if not isinstance(job_id, str) or not _ID.match(job_id):
        return None
    row = conn.execute(_STATUS_SQL, (job_id,)).fetchone()
    return None if row is None else _status(row)


_OWNS_KEYED_RESULT_SQL = """
SELECT 1
FROM public.earthx_job j
JOIN public.earthx_run r ON r.run_id = j.run_id
WHERE j.owner = %s AND r.result_id = %s AND r.key_provider IS NOT NULL AND r.status = 'successful'
  AND NOT j.dismissed AND j.deleted_until IS NULL AND r.expires_at > now()
LIMIT 1
"""


def owns_keyed_result(conn: psycopg.Connection, owner: str, result_id: str) -> bool:
    """Whether ``owner`` has a live job on the result ``result_id`` of a run read with a key (M5-48 §2.10).

    Such a result is its owner's alone: a job dismissed or deleted, or one of another account, does not count. Reads
    only; the jobs of the owner come by their index, so a made-up ``result_id`` costs no scan of the runs.
    """
    if not isinstance(owner, str) or not owner or not isinstance(result_id, str) or not _ID.match(result_id):
        return False
    return conn.execute(_OWNS_KEYED_RESULT_SQL, (owner, result_id)).fetchone() is not None


def job_recipe(conn: psycopg.Connection, job_id: str) -> dict[str, Any] | None:
    """The recipe the job was placed with: its own, with its own ``recipe_id`` (M4-08b).

    Never the recipe of the run another job may have caused: two equal orders share a run
    but not a recipe, so ``recipe.json`` of one never shows the ``recipe_id`` of the other.
    Reads only, like :func:`job_status`; ``None`` for an identifier that is malformed or unknown.
    """
    if not isinstance(job_id, str) or not _ID.match(job_id):
        return None
    row = conn.execute(
        "SELECT r.body FROM public.earthx_job j JOIN public.earthx_recipe r ON r.recipe_id = j.recipe_id "
        "WHERE j.job_id = %s",
        (job_id,),
    ).fetchone()
    return None if row is None else row[0]


def job_run(conn: psycopg.Connection, job_id: str) -> int | None:
    """The number of the run a job hangs on, for the process that maps progress messages to jobs.

    The number is internal (Q8): it travels in the progress messages of the database and is never
    handed to a client. Reads only.
    """
    if not isinstance(job_id, str) or not _ID.match(job_id):
        return None
    row = conn.execute("SELECT run_id FROM public.earthx_job WHERE job_id = %s", (job_id,)).fetchone()
    return None if row is None else row[0]


def run_jobs(conn: psycopg.Connection, run_id: int, job_ids: Sequence[str]) -> list[JobStatus]:
    """The state of the given jobs of one run, in one query: what a progress message needs to fan out.

    Only jobs that hang on ``run_id`` come back, so a caller cannot read another run's job
    through here. Reads only.
    """
    valid = [job_id for job_id in job_ids if isinstance(job_id, str) and _ID.match(job_id)]
    if not valid:
        return []
    rows = conn.execute(
        _STATUS_SQL.replace("WHERE j.job_id = %s", "WHERE j.run_id = %s AND j.job_id = ANY(%s)"),
        (run_id, valid),
    ).fetchall()
    return [_status(row) for row in rows]


def dismiss(conn: psycopg.Connection, job_id: str) -> JobStatus | None:
    """Dismiss the job (OGC ``dismiss``); returns its state afterwards, ``None`` if unknown.

    A job whose run has not finished is cancelled: the run only if no live job hangs on it, waiting
    at once, running through the flag the supervisor reads (adr/0013 §5.5). A job whose run has
    finished is deleted with a term instead (:data:`DELETE_TERM`, NM4-27): its result stays, since it
    may serve other jobs as a cache hit (plan F5), and goes with the cleanup once no live job hangs on it.
    A job that is dismissed or deleted already is left as it is and returned as dismissed; ``api`` turns it away
    before it gets here.
    """
    if not isinstance(job_id, str) or not _ID.match(job_id):
        return None
    with conn.transaction():
        job = conn.execute("SELECT run_id FROM public.earthx_job WHERE job_id = %s", (job_id,)).fetchone()
        if job is None:
            return None
        run_id = job[0]
        # The run is locked first: it orders concurrent dismissals of jobs that share it (the second one
        # waits, then counts the first one's flag too) and keeps the cleanup from removing it meanwhile.
        run = conn.execute(
            "SELECT status, progress, expires_at FROM public.earthx_run WHERE run_id = %s FOR UPDATE", (run_id,)
        ).fetchone()
        if run is None:
            return None
        if run[0] in ("successful", "failed"):
            conn.execute(
                """
                UPDATE public.earthx_job
                SET deleted_until = least(clock_timestamp() + %s, %s)
                WHERE job_id = %s AND NOT dismissed AND deleted_until IS NULL
                """,
                (DELETE_TERM, run[2], job_id),
            )
        else:
            _cancel(conn, job_id, run_id, run[0], run[1])
    return job_status(conn, job_id)


def _cancel(conn: psycopg.Connection, job_id: str, run_id: int, status: str, progress: int) -> None:
    """Mark the job dismissed, and stop its run if that was the last live job on it. The run is locked."""
    conn.execute("UPDATE public.earthx_job SET dismissed = true WHERE job_id = %s", (job_id,))
    live = conn.execute(
        "SELECT count(*) FROM public.earthx_job WHERE run_id = %s AND NOT dismissed AND deleted_until IS NULL",
        (run_id,),
    ).fetchone()
    told = False
    if live is not None and live[0] == 0:
        if status == "accepted":
            done = conn.execute(
                """
                UPDATE public.earthx_run SET status = 'dismissed', finished_at = clock_timestamp()
                WHERE run_id = %s AND status = 'accepted'
                RETURNING progress
                """,
                (run_id,),
            ).fetchone()
            if done is not None:
                notify_progress(conn, run_id, done[0], "dismissed")
                told = True
        elif status == "running":
            conn.execute("UPDATE public.earthx_run SET cancel_requested = true WHERE run_id = %s", (run_id,))
            conn.execute("SELECT pg_notify(%s, '')", (WAKE_CHANNEL,))
    if not told:
        # The run goes on, or has long finished, but this job's own state changed: whoever follows
        # the job (SSE in `api`) is told through the run's channel, which is the only one there is.
        notify_progress(conn, run_id, progress, status)


def restore(conn: psycopg.Connection, job_id: str) -> JobStatus | None:
    """Take a deleted job back within its term; returns its state, ``None`` if there is nothing to restore.

    The job then reads as before, with the end of its run as its expiry: the term never changed that. A job
    that is not deleted and has not expired is returned as it is, so a second press does no harm. ``None``
    for an identifier that is malformed, unknown, dismissed, past its term or expired, all the same.
    """
    if not isinstance(job_id, str) or not _ID.match(job_id):
        return None
    with conn.transaction():
        job = conn.execute("SELECT run_id FROM public.earthx_job WHERE job_id = %s", (job_id,)).fetchone()
        if job is None:
            return None
        run = conn.execute(
            "SELECT 1 FROM public.earthx_run WHERE run_id = %s AND expires_at > clock_timestamp() FOR UPDATE", (job[0],)
        ).fetchone()
        if run is None:
            return None
        conn.execute(
            "UPDATE public.earthx_job SET deleted_until = NULL WHERE job_id = %s AND deleted_until > clock_timestamp()",
            (job_id,),
        )
    status = job_status(conn, job_id)
    return None if status is None or status.status == "dismissed" else status
