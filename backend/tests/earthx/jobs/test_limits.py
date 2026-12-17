"""The jobs of an account and its limits against a real Postgres (M6-17b PR 2; plan §4.1, §4.3, §3.6 step 2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from earthx.jobs import bundles, limits, owners, permalinks
from earthx.jobs.cleanup import cleanup
from earthx.jobs.limits import LimitReached
from earthx.jobs.queue import claim, finish_cancelled, finish_failed, finish_successful, release, requeue_expired
from earthx.jobs.submit import dismiss, job_status, restore, submit
from tests.earthx.jobs.support import add_run, make_recipe, run_row, status_of

ALICE = "A" * 22
BOB = "B" * 22
GB = 1_000_000_000


def owned(conn: psycopg.Connection, owner: str | None, *, status: str = "accepted", jobs: int = 1, **kwargs):
    """A run and its jobs as `add_run` writes them, counted against ``owner`` and placed by it."""
    run_id, job_ids = add_run(conn, status=status, jobs=jobs, **kwargs)
    conn.execute("UPDATE public.earthx_run SET owner = %s WHERE run_id = %s", (owner, run_id))
    conn.execute("UPDATE public.earthx_job SET owner = %s WHERE run_id = %s", (owner, run_id))
    return run_id, job_ids


def spent(conn: psycopg.Connection, owner: str, seconds: int, *, finished_ago: str = "1 minute",
          size: int = 0, expires_in: str = "7 days") -> int:
    run_id, _ = owned(conn, owner, status="successful", result_id="R" * 22, expires_in=expires_in)
    conn.execute(
        "UPDATE public.earthx_run SET slot_seconds = %s, finished_at = clock_timestamp() - %s::interval,"
        " result = jsonb_build_object('bytes', %s::bigint) WHERE run_id = %s",
        (seconds, finished_ago, size, run_id),
    )
    return run_id


def pick(conn: psycopg.Connection):
    return claim(conn, worker="w1", lease_seconds=60.0)


# --- the queue: one running run per account, slot seconds at every end of an attempt ------------------------------


class TestOneRunAtATime:
    def test_a_second_run_of_the_account_waits_others_go_on(self, db: psycopg.Connection) -> None:
        first, _ = owned(db, ALICE, created_ago="3 minutes", hosts=("a.example.org",))
        second, _ = owned(db, ALICE, created_ago="2 minutes", hosts=("b.example.org",))
        other, _ = owned(db, BOB, created_ago="1 minute", hosts=("c.example.org",))
        free, _ = add_run(db, hosts=("d.example.org",))
        assert [pick(db).run_id for _ in range(3)] == [first, other, free]
        assert pick(db) is None
        assert status_of(db, second) == "accepted"

    def test_once_it_ends_the_next_one_starts(self, db: psycopg.Connection) -> None:
        owned(db, ALICE, created_ago="2 minutes", hosts=("a.example.org",))
        second, _ = owned(db, ALICE, created_ago="1 minute", hosts=("b.example.org",))
        first = pick(db)
        assert pick(db) is None
        assert finish_successful(db, first.run_id, first.attempt, "R" * 22, {"bytes": 1})
        assert pick(db).run_id == second

    def test_the_limit_is_read_from_the_row(self, db: psycopg.Connection) -> None:
        owned(db, ALICE, hosts=("a.example.org",))
        owned(db, ALICE, hosts=("b.example.org",))
        db.execute("UPDATE public.earthx_account_limits SET running = 2")
        assert pick(db) is not None and pick(db) is not None

    def test_a_run_of_nobody_or_of_an_operator_is_not_held(self, db: psycopg.Connection) -> None:
        for host in ("a.example.org", "b.example.org", "c.example.org"):
            owned(db, None, hosts=(host,))
        assert all(pick(db) is not None for _ in range(3))


class TestSlotSeconds:
    def _started(self, db: psycopg.Connection, ago: int, **kwargs):
        owned(db, ALICE, **kwargs)
        attempt = pick(db)
        db.execute(
            "UPDATE public.earthx_run SET started_at = clock_timestamp() - make_interval(secs => %s) WHERE run_id = %s",
            (ago, attempt.run_id),
        )
        return attempt

    def test_a_successful_attempt_adds_its_wall_clock(self, db: psycopg.Connection) -> None:
        attempt = self._started(db, 90)
        finish_successful(db, attempt.run_id, attempt.attempt, "R" * 22, {"bytes": 1})
        assert 90 <= run_row(db, attempt.run_id, "slot_seconds")[0] <= 92

    def test_every_attempt_counts_a_retry_and_the_failure_after_it(self, db: psycopg.Connection) -> None:
        attempt = self._started(db, 30)
        assert finish_failed(db, attempt.run_id, attempt.attempt, "source_timeout", backoff_seconds=0.0) == "accepted"
        again = pick(db)
        db.execute(
            "UPDATE public.earthx_run SET started_at = clock_timestamp() - interval '20 seconds' WHERE run_id = %s",
            (again.run_id,),
        )
        assert finish_failed(db, again.run_id, again.attempt, "unknown") == "failed"
        assert 50 <= run_row(db, attempt.run_id, "slot_seconds")[0] <= 53

    def test_a_cancelled_attempt_counts_too(self, db: psycopg.Connection) -> None:
        attempt = self._started(db, 40)
        db.execute("UPDATE public.earthx_job SET dismissed = true WHERE run_id = %s", (attempt.run_id,))
        assert finish_cancelled(db, attempt.run_id, attempt.attempt) == "dismissed"
        assert 40 <= run_row(db, attempt.run_id, "slot_seconds")[0] <= 42


class TestSlotSecondsAreCappedByTheLimit:
    """M6-36: the wall clock of an attempt that slept 3.5 h counts as the run's limit at most, whatever way it ends.

    The limit is kept on the monotonic clock of the supervisor, which stands still while the machine sleeps; the
    database's wall clock does not (a local run showed a wall clock of 13 192 s against a limit of 600 s).
    """

    SLEPT = 13_192

    def _slept(self, db: psycopg.Connection, *, max_seconds: int = 600, owner: str | None = ALICE):
        owned(db, owner, max_seconds=max_seconds)
        attempt = pick(db)
        db.execute(
            "UPDATE public.earthx_run SET started_at = clock_timestamp() - make_interval(secs => %s) WHERE run_id = %s",
            (self.SLEPT, attempt.run_id),
        )
        return attempt

    def _ends(self, db: psycopg.Connection, how: str, attempt) -> None:
        run_id, number = attempt.run_id, attempt.attempt
        if how == "successful":
            assert finish_successful(db, run_id, number, "R" * 22, {"bytes": 1})
        elif how == "failed":
            assert finish_failed(db, run_id, number, "unknown") == "failed"
        elif how == "retried":
            assert finish_failed(db, run_id, number, "source_timeout", backoff_seconds=0.0) == "accepted"
        elif how == "released":
            assert release(db, run_id, number) == "accepted"
        elif how == "swept":
            db.execute("UPDATE public.earthx_run SET lease_until = clock_timestamp() - interval '1 second'")
            assert requeue_expired(db, backoff_seconds=0.0) == 1
        else:
            db.execute("UPDATE public.earthx_job SET dismissed = true WHERE run_id = %s", (run_id,))
            assert finish_cancelled(db, run_id, number) == "dismissed"

    @pytest.mark.parametrize("how", ["successful", "failed", "retried", "released", "swept", "cancelled"])
    def test_an_attempt_costs_at_most_its_limit(self, db: psycopg.Connection, how: str) -> None:
        attempt = self._slept(db)
        self._ends(db, how, attempt)
        assert run_row(db, attempt.run_id, "slot_seconds") == (600,)

    def test_the_limit_of_the_run_is_the_cap_not_a_fixed_number(self, db: psycopg.Connection) -> None:
        attempt = self._slept(db, max_seconds=90)
        self._ends(db, "failed", attempt)
        assert run_row(db, attempt.run_id, "slot_seconds") == (90,)

    def test_a_run_of_nobody_is_capped_too(self, db: psycopg.Connection) -> None:
        attempt = self._slept(db, owner=None)
        self._ends(db, "failed", attempt)
        assert run_row(db, attempt.run_id, "slot_seconds", "owner") == (600, None)

    def test_each_attempt_is_capped_on_its_own(self, db: psycopg.Connection) -> None:
        first = self._slept(db)
        self._ends(db, "retried", first)
        second = pick(db)
        db.execute(
            "UPDATE public.earthx_run SET started_at = clock_timestamp() - make_interval(secs => %s) WHERE run_id = %s",
            (self.SLEPT, second.run_id),
        )
        self._ends(db, "failed", second)
        assert run_row(db, first.run_id, "slot_seconds") == (1200,)

    def test_a_run_that_slept_costs_the_account_its_limit_and_not_the_whole_day(self, db: psycopg.Connection) -> None:
        attempt = self._slept(db)
        self._ends(db, "failed", attempt)
        assert limits.usage(db, ALICE).slot_seconds_today == 600

    def test_an_attempt_under_its_limit_counts_what_it_took(self, db: psycopg.Connection) -> None:
        owned(db, ALICE)
        attempt = pick(db)
        db.execute(
            "UPDATE public.earthx_run SET started_at = clock_timestamp() - interval '599 seconds' WHERE run_id = %s",
            (attempt.run_id,),
        )
        self._ends(db, "failed", attempt)
        assert 599 <= run_row(db, attempt.run_id, "slot_seconds")[0] <= 600


# --- placing an order -------------------------------------------------------------------------------------------


class TestOwnerOfAnOrder:
    def test_the_job_names_its_account_and_a_new_run_counts_against_it(self, db: psycopg.Connection) -> None:
        job_id = submit(db, make_recipe(), owner=ALICE, counted=True)
        assert (job_status(db, job_id).owner, job_status(db, job_id).counted) == (ALICE, True)
        assert db.execute("SELECT owner FROM public.earthx_run").fetchall() == [(ALICE,)]

    def test_an_operator_has_a_job_but_no_counted_run(self, db: psycopg.Connection) -> None:
        job_id = submit(db, make_recipe(), owner=ALICE, counted=False)
        assert (job_status(db, job_id).owner, job_status(db, job_id).counted) == (ALICE, False)
        assert db.execute("SELECT owner FROM public.earthx_run").fetchall() == [(None,)]

    def test_a_job_on_the_run_of_another_account_costs_it_nothing(self, db: psycopg.Connection) -> None:
        submit(db, make_recipe(), owner=ALICE, counted=True)
        job_id = submit(db, make_recipe(), owner=BOB, counted=True)
        assert job_status(db, job_id).owner == BOB
        assert db.execute("SELECT owner FROM public.earthx_run").fetchall() == [(ALICE,)]
        assert limits.usage(db, BOB).waiting == 1 and limits.usage(db, ALICE).waiting == 1

    def test_without_accounts_nothing_changes(self, db: psycopg.Connection) -> None:
        job_id = submit(db, make_recipe(), counted=True)
        assert (job_status(db, job_id).owner, job_status(db, job_id).counted) == (None, False)
        assert db.execute("SELECT owner, slot_seconds FROM public.earthx_run").fetchall() == [(None, 0)]


# --- the limits, each at its edge and over it ---------------------------------------------------------------------


class TestCheck:
    def test_a_fresh_account_may_order(self, db: psycopg.Connection) -> None:
        limits.check(db, ALICE, 3600)

    def test_three_waiting_jobs_are_the_most(self, db: psycopg.Connection) -> None:
        owned(db, ALICE, jobs=2)
        limits.check(db, ALICE, 1)
        owned(db, ALICE)
        with pytest.raises(LimitReached, match="at most 3 jobs may wait") as refused:
            limits.check(db, ALICE, 1)
        assert (refused.value.until, refused.value.code) == (None, "waiting")
        limits.check(db, BOB, 1)

    def test_dismissed_and_deleted_jobs_do_not_wait(self, db: psycopg.Connection) -> None:
        _, jobs = owned(db, ALICE, jobs=3)
        dismiss(db, jobs[0])
        limits.check(db, ALICE, 1)

    def test_the_day_fits_exactly_and_not_a_second_more(self, db: psycopg.Connection) -> None:
        now = datetime.now(UTC)
        spent(db, ALICE, 3000)
        limits.check(db, ALICE, 600, now=now)
        with pytest.raises(LimitReached, match="compute time of today") as refused:
            limits.check(db, ALICE, 601, now=now)
        assert refused.value.until == now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        assert refused.value.code == "compute_today"

    def test_yesterday_counts_for_the_window_not_for_the_day(self, db: psycopg.Connection) -> None:
        spent(db, ALICE, 3600, finished_ago="1 day 1 hour")
        assert limits.usage(db, ALICE).slot_seconds_today == 0
        assert limits.usage(db, ALICE).slot_seconds_window == 3600
        limits.check(db, ALICE, 3600)

    def test_the_window_fits_exactly_and_frees_when_its_oldest_run_leaves(self, db: psycopg.Connection) -> None:
        oldest = spent(db, ALICE, 18000, finished_ago="20 days")
        spent(db, ALICE, 18000 - 600, finished_ago="2 days")
        limits.check(db, ALICE, 600)
        with pytest.raises(LimitReached, match="compute time of 30 days") as refused:
            limits.check(db, ALICE, 601)
        finished = run_row(db, oldest, "finished_at")[0]
        assert (refused.value.until, refused.value.code) == (finished + timedelta(days=30), "compute_window")
        spent(db, ALICE, 100_000, finished_ago="31 days")
        assert limits.usage(db, ALICE).slot_seconds_window == 36000 - 600

    def test_a_full_store_of_results_takes_no_order(self, db: psycopg.Connection) -> None:
        spent(db, ALICE, 0, size=10 * GB - 1)
        limits.check(db, ALICE, 1)
        spent(db, ALICE, 0, size=1, expires_in="2 days")
        with pytest.raises(LimitReached, match="results of the account") as refused:
            limits.check(db, ALICE, 1)
        assert refused.value.until is not None and refused.value.until - datetime.now(UTC) < timedelta(days=3)
        assert refused.value.code == "results"

    def test_an_expired_or_deleted_result_frees_its_bytes(self, db: psycopg.Connection) -> None:
        spent(db, ALICE, 0, size=10 * GB, expires_in="-1 second")
        run_id = spent(db, ALICE, 0, size=10 * GB)
        db.execute("UPDATE public.earthx_job SET deleted_until = clock_timestamp() + interval '1 day' WHERE run_id = %s",
                   (run_id,))
        assert limits.usage(db, ALICE).result_bytes == 0

    def test_egress_at_the_edge_and_over_it(self, db: psycopg.Connection) -> None:
        limits.record_egress(db, ALICE, 50 * GB - 10)
        limits.check_egress(db, ALICE, 10)
        with pytest.raises(LimitReached, match="downloads of 30 days") as refused:
            limits.check_egress(db, ALICE, 11)
        assert refused.value.until is not None and refused.value.code == "downloads"
        db.execute("UPDATE public.earthx_egress SET at = clock_timestamp() - interval '31 days'")
        limits.check_egress(db, ALICE, 50 * GB)
        limits.check_egress(db, BOB, 50 * GB)

    def test_fifty_permalinks_are_the_most(self, db: psycopg.Connection) -> None:
        for _ in range(49):
            permalinks.create(db, {"a": 1}, owner=ALICE)
        limits.check_permalink(db, ALICE)
        permalinks.create(db, {"a": 1}, owner=ALICE)
        with pytest.raises(LimitReached, match="at most 50 permalinks") as refused:
            limits.check_permalink(db, ALICE)
        assert refused.value.code == "permalinks"
        permalinks.create(db, {"a": 1})
        limits.check_permalink(db, BOB)

    def test_a_refusal_names_only_a_known_limit(self) -> None:
        assert set(limits.CODES) == {"compute_today", "compute_window", "waiting", "results", "downloads", "permalinks"}
        with pytest.raises(ValueError, match="unknown limit code"):
            LimitReached("over", None, "jobs")

    def test_the_numbers_come_from_the_row(self, db: psycopg.Connection) -> None:
        db.execute("UPDATE public.earthx_account_limits SET daily_slot_seconds = 10")
        with pytest.raises(LimitReached, match=r"\(10 s\)"):
            limits.check(db, ALICE, 11)

    def test_usage_shows_each_count_beside_its_limit(self, db: psycopg.Connection) -> None:
        owned(db, ALICE, status="running")
        spent(db, ALICE, 120, size=5)
        limits.record_egress(db, ALICE, 7)
        shown = limits.usage(db, ALICE).to_json(limits.limits(db))
        assert shown["running_jobs"] == {"used": 1, "limit": 1}
        assert shown["slot_seconds_today"] == {"used": 120, "limit": 3600}
        assert shown["result_bytes"] == {"used": 5, "limit": 10 * GB}
        assert shown["egress_bytes_window"] == {"used": 7, "limit": 50 * GB, "days": 30}


# --- the account's own: list, export, deletion --------------------------------------------------------------------


class TestJobsOfAnAccount:
    def test_only_its_own_live_jobs_newest_first(self, db: psycopg.Connection) -> None:
        _, old = owned(db, ALICE, created_ago="2 minutes")
        db.execute("UPDATE public.earthx_job SET created_at = clock_timestamp() - interval '2 minutes'")
        _, new = owned(db, ALICE)
        _, gone = owned(db, ALICE)
        dismiss(db, gone[0])
        owned(db, BOB)
        add_run(db)
        assert [job.job_id for job in owners.jobs_of(db, ALICE)] == [new[0], old[0]]
        assert [job.job_id for job in owners.jobs_of(db, ALICE, limit=1)] == [new[0]]

    def test_the_export_names_identifiers_and_times_only(self, db: psycopg.Connection) -> None:
        _, jobs = owned(db, ALICE)
        made = permalinks.create(db, {"aoi": "the area"}, owner=ALICE)
        bundle = bundles.create(db, jobs, datetime.now(UTC) + timedelta(days=1), owner=ALICE)
        document = owners.export(db, ALICE)
        assert [job["jobID"] for job in document["jobs"]] == jobs
        assert [link["id"] for link in document["permalinks"]] == [made.permalink_id]
        assert [item["id"] for item in document["bundles"]] == [bundle]
        assert "the area" not in str(document)
        assert owners.export(db, BOB) == {"jobs": [], "permalinks": [], "bundles": []}


class TestForget:
    def test_step_2_stops_deletes_and_frees_and_leaves_the_others_alone(self, db: psycopg.Connection, store) -> None:
        waiting, _ = owned(db, ALICE)
        running, _ = owned(db, ALICE, status="running", lease_seconds=60)
        shared, mine = owned(db, ALICE, status="successful", result_id="S" * 22)
        theirs = submit(db, make_recipe(), owner=BOB)
        db.execute("UPDATE public.earthx_job SET run_id = %s WHERE job_id = %s", (shared, theirs))
        permalinks.create(db, {"a": 1}, owner=ALICE)
        kept = permalinks.create(db, {"a": 1}, owner=BOB)
        bundles.create(db, mine, datetime.now(UTC) + timedelta(days=1), owner=ALICE)
        limits.record_egress(db, ALICE, 5)
        limits.record_egress(db, BOB, 5)

        assert owners.forget(db, ALICE) == 3
        assert status_of(db, waiting) == "dismissed"
        assert run_row(db, running, "cancel_requested") == (True,)
        assert db.execute("SELECT count(*) FROM public.earthx_job WHERE owner = %s", (ALICE,)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM public.earthx_run WHERE owner = %s", (ALICE,)).fetchone() == (0,)
        assert db.execute("SELECT owner FROM public.earthx_permalink").fetchall() == [(BOB,)]
        assert db.execute("SELECT count(*) FROM public.earthx_bundle").fetchone() == (0,)
        assert db.execute("SELECT owner FROM public.earthx_egress").fetchall() == [(BOB,)]
        assert owners.forget(db, ALICE) == 0

        db.execute("UPDATE public.earthx_job SET deleted_until = clock_timestamp() - interval '1 second'"
                   " WHERE deleted_until IS NOT NULL")
        cleanup(db, store)
        assert job_status(db, theirs).status == "successful", "the other account's job on the shared run stays"
        # The job of the run that still runs goes with the run once it has stopped (as any deleted job, NM4-27).
        left = {row[0] for row in db.execute("SELECT run_id FROM public.earthx_job").fetchall()}
        assert left == {shared, running}
        assert permalinks.read(db, kept.permalink_id) is not None

    def test_a_deleted_job_cannot_be_restored_after_it(self, db: psycopg.Connection) -> None:
        _, jobs = owned(db, ALICE, status="successful", result_id="S" * 22)
        dismiss(db, jobs[0])
        owners.forget(db, ALICE)
        assert restore(db, jobs[0]) is None


def test_the_cleanup_drops_egress_rows_after_30_days(db: psycopg.Connection, store) -> None:
    limits.record_egress(db, ALICE, 1)
    limits.record_egress(db, ALICE, 2)
    db.execute("UPDATE public.earthx_egress SET at = clock_timestamp() - interval '31 days' WHERE bytes = 1")
    assert cleanup(db, store).egress == 1
    assert db.execute("SELECT bytes FROM public.earthx_egress").fetchall() == [(2,)]
