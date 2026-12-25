"""What belongs to an account in the tables of the jobs (M6-17b PR 2; plan §4.2, §3.6 step 2; adr/0043 §7.3).

`jobs` knows an account only as the string in ``owner``; `api` hands it in from the session. Three things here:
the list of an account's jobs (``GET /processing/jobs``), what the export of the account shows of them, and step 2
of deleting an account: stop what runs or waits, delete the jobs with an ended term so the hourly cleanup takes them
and their results as it does with any deleted job (NM4-27), drop the account's permalinks and bundles, and free the
counters. Every step can run twice.
"""

from __future__ import annotations

from typing import Any

import psycopg

from earthx.jobs.submit import _STATUS_SQL, JobStatus, _cancel, _status

__all__ = ["MAX_LISTED", "export", "forget", "jobs_of"]

#: The most jobs one page of the list shows (OGC API – Processes, "Job list", ``limit``).
MAX_LISTED = 100


def jobs_of(conn: psycopg.Connection, owner: str, limit: int = MAX_LISTED) -> list[JobStatus]:
    """The account's jobs that are not dismissed or deleted, newest first."""
    rows = conn.execute(
        _STATUS_SQL.replace(
            "WHERE j.job_id = %s",
            "WHERE j.owner = %s AND NOT j.dismissed AND j.deleted_until IS NULL"
            " AND r.expires_at > clock_timestamp() ORDER BY j.created_at DESC, j.job_id LIMIT %s",
        ),
        (owner, max(1, min(limit, MAX_LISTED))),
    ).fetchall()
    return [_status(row) for row in rows]


def export(conn: psycopg.Connection, owner: str) -> dict[str, Any]:
    """The account's jobs, permalinks and bundles for the export of the account: identifiers and times, no area."""
    jobs = conn.execute(
        """
        SELECT j.job_id, j.created_at, r.status, r.finished_at, r.expires_at
        FROM public.earthx_job j JOIN public.earthx_run r ON r.run_id = j.run_id
        WHERE j.owner = %s AND NOT j.dismissed AND j.deleted_until IS NULL ORDER BY j.created_at
        """,
        (owner,),
    ).fetchall()
    permalinks = conn.execute(
        "SELECT permalink_id, created_at, expires_at FROM public.earthx_permalink"
        " WHERE owner = %s AND expires_at > clock_timestamp() ORDER BY created_at",
        (owner,),
    ).fetchall()
    bundles = conn.execute(
        "SELECT bundle_id, created_at, expires_at FROM public.earthx_bundle"
        " WHERE owner = %s AND expires_at > clock_timestamp() ORDER BY created_at",
        (owner,),
    ).fetchall()
    return {
        "jobs": [
            {"jobID": job_id, "created": _iso(created), "status": status, "finished": _iso(finished),
             "expires": _iso(expires)}
            for job_id, created, status, finished, expires in jobs
        ],
        "permalinks": [
            {"id": key, "created": _iso(created), "expires": _iso(expires)} for key, created, expires in permalinks
        ],
        "bundles": [{"id": key, "created": _iso(created), "expires": _iso(expires)} for key, created, expires in bundles],
    }


def _iso(moment: Any) -> str | None:
    return None if moment is None else moment.isoformat()


def forget(conn: psycopg.Connection, owner: str) -> int:
    """Step 2 of deleting an account (plan §3.6); returns how many jobs it took. Runs twice without harm."""
    with conn.transaction():
        run_ids = [
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT run_id FROM public.earthx_job WHERE owner = %s ORDER BY run_id", (owner,)
            ).fetchall()
        ]
        # The runs first, in the order of their number, as dismiss and the cleanup lock them.
        runs = conn.execute(
            "SELECT run_id, status, progress FROM public.earthx_run WHERE run_id = ANY(%s) ORDER BY run_id FOR UPDATE",
            (run_ids,),
        ).fetchall()
        for run_id, status, progress in runs:
            if status in ("accepted", "running"):
                for (job_id,) in conn.execute(
                    "SELECT job_id FROM public.earthx_job WHERE run_id = %s AND owner = %s AND NOT dismissed",
                    (run_id, owner),
                ).fetchall():
                    _cancel(conn, job_id, run_id, status, progress)
        jobs = conn.execute(
            "UPDATE public.earthx_job SET deleted_until = clock_timestamp(), owner = NULL WHERE owner = %s",
            (owner,),
        ).rowcount
        conn.execute("DELETE FROM public.earthx_permalink WHERE owner = %s", (owner,))
        conn.execute("DELETE FROM public.earthx_bundle WHERE owner = %s", (owner,))
        conn.execute("UPDATE public.earthx_run SET owner = NULL WHERE owner = %s", (owner,))
        # The runs read with the account's key (M5-48 §2.14): no grant, no ticket, and the account out of their keys;
        # a running one ends as `credential_removed` once its child stops.
        conn.execute(
            "UPDATE public.earthx_run SET key_owner = NULL, key_grant = NULL, key_grant_until = NULL,"
            " key_ticket_sha = NULL, key_ticket_until = NULL, report_ticket_sha = NULL,"
            " cache_key = 'forgotten:' || run_id WHERE key_owner = %s",
            (owner,),
        )
        conn.execute("DELETE FROM public.earthx_egress WHERE owner = %s", (owner,))
    return jobs
