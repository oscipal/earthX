"""Placing, reading and dismissing jobs against a real Postgres (adr/0013 §5.1, §5.5; plan M4-08a §3.3).

The queue tables are real and committed, in a database of the session's own
(`conftest.py`); the several connections of the concurrency tests are real too.
"""

from __future__ import annotations

import dataclasses
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from earthx.jobs import queue
from earthx.jobs.submit import (
    DELETE_TERM,
    MIN_RUNTIME_SECONDS,
    JobStatus,
    RecipeIdTaken,
    dismiss,
    is_job_id,
    job_recipe,
    job_run,
    job_status,
    restore,
    run_jobs,
    submit,
)
from earthx.processing.errors import UnknownOperator
from earthx.processing.operators import REGISTRY
from earthx.processing.plan import DISK_RESERVE_BYTES, disk_needed
from earthx.processing.recipe import cache_key, run_key
from tests.earthx.jobs.support import ATTACHMENTS, HOST, add_run, make_export, make_recipe, run_row, status_of
from tests.earthx.processing.recipes import recipe_data, recipe_of_data
from tests.earthx.processing.test_estimate_bands import NEAR_THE_CAP, wide_job
from tests.earthx.processing.testops import OPERATORS

ID = re.compile(r"^[A-Za-z0-9_-]{22}$")


def _run_of(conn: psycopg.Connection) -> int:
    row = conn.execute("SELECT run_id FROM public.earthx_run").fetchone()
    assert row is not None
    return row[0]


def _count(conn: psycopg.Connection, table: str) -> int:
    row = conn.execute(f"SELECT count(*) FROM public.{table}").fetchone()
    assert row is not None
    return row[0]


class TestSubmit:
    def test_an_order_becomes_a_recipe_a_run_and_a_job(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        job_id = submit(db, recipe)
        assert ID.match(job_id)
        assert (_count(db, "earthx_recipe"), _count(db, "earthx_run"), _count(db, "earthx_job")) == (1, 1, 1)
        row = db.execute(
            "SELECT status, hosts, cacheable, cache_key, max_seconds, attempt, expires_at > now() + interval '6 days' "
            "FROM public.earthx_run"
        ).fetchone()
        assert row is not None
        status, hosts, cacheable, key, max_seconds, attempt, expires = row
        assert (status, hosts, cacheable, attempt, expires) == ("accepted", [HOST], True, 0, True)
        assert key == cache_key(recipe) == run_key(recipe)
        assert max_seconds >= MIN_RUNTIME_SECONDS

    def test_a_job_with_many_bands_gets_a_time_limit_above_the_floor(self, db: psycopg.Connection) -> None:
        """17 bands near the cap on the output: about 70 million pixels, which the floor of 600 s would cut off
        (adr/0020 §3.2 Befund 9); the limit follows the estimate, and the estimate counts the bands."""
        recipe = wide_job(17, aoi=NEAR_THE_CAP)
        submit(db, recipe)
        row = db.execute("SELECT max_seconds FROM public.earthx_run").fetchone()
        assert row is not None
        assert row[0] > MIN_RUNTIME_SECONDS

    def test_every_order_gets_a_recipe_id_of_its_own(self, db: psycopg.Connection) -> None:
        first = submit(db, make_recipe())
        second = submit(db, make_recipe())
        ids = {job_status(db, job).recipe_id for job in (first, second)}  # type: ignore[union-attr]
        assert len(ids) == 2 and all(ID.match(recipe_id) for recipe_id in ids)

    def test_the_recipe_id_the_caller_gave_is_kept(self, db: psycopg.Connection) -> None:
        job_id = submit(db, make_recipe(recipe_id="A" * 22))
        status = job_status(db, job_id)
        assert status is not None and status.recipe_id == "A" * 22
        body = db.execute("SELECT body FROM public.earthx_recipe").fetchone()
        assert body is not None and body[0]["recipe_id"] == "A" * 22

    def test_the_stored_recipe_reads_back_as_the_recipe_that_was_given(self, db: psycopg.Connection) -> None:
        from earthx.processing.operators import REGISTRY

        recipe = make_recipe()
        submit(db, recipe)
        body = db.execute("SELECT body FROM public.earthx_recipe").fetchone()
        assert body is not None
        again = recipe_of_data(body[0], REGISTRY)
        assert run_key(again) == run_key(recipe)

    def test_a_recipe_id_that_exists_is_refused_without_naming_it_and_leaves_nothing_behind(
        self, db: psycopg.Connection
    ) -> None:
        submit(db, make_recipe(recipe_id="B" * 22))
        with pytest.raises(RecipeIdTaken) as caught:
            submit(db, make_recipe("ITEM_OTHER", recipe_id="B" * 22))
        assert "B" * 22 not in str(caught.value) and caught.value.__cause__ is None
        assert (_count(db, "earthx_recipe"), _count(db, "earthx_run"), _count(db, "earthx_job")) == (1, 1, 1)

    def test_equal_orders_placed_one_after_the_other_share_the_active_run(self, db: psycopg.Connection) -> None:
        first, second = submit(db, make_recipe()), submit(db, make_recipe())
        assert first != second
        assert (_count(db, "earthx_recipe"), _count(db, "earthx_run"), _count(db, "earthx_job")) == (2, 1, 2)

    def test_different_orders_get_runs_of_their_own(self, db: psycopg.Connection) -> None:
        submit(db, make_recipe("ITEM_A"))
        submit(db, make_recipe("ITEM_B"))
        assert _count(db, "earthx_run") == 2

    def test_eight_orders_at_the_same_time_make_one_run(self, db: psycopg.Connection) -> None:
        barrier = threading.Barrier(8)

        def place(_: int) -> str:
            with psycopg.connect(autocommit=True) as conn:
                barrier.wait()
                return submit(conn, make_recipe())

        with ThreadPoolExecutor(8) as pool:
            jobs = list(pool.map(place, range(8)))
        assert len(set(jobs)) == 8
        assert (_count(db, "earthx_recipe"), _count(db, "earthx_run"), _count(db, "earthx_job")) == (8, 1, 8)

    def test_an_order_without_versions_attaches_to_the_active_run_but_is_not_cacheable(
        self, db: psycopg.Connection
    ) -> None:
        recipe = make_recipe(versioned=False)
        assert cache_key(recipe) is None
        submit(db, recipe)
        submit(db, recipe)
        row = db.execute("SELECT count(*), bool_or(cacheable) FROM public.earthx_run").fetchone()
        assert row == (1, False)

    def test_the_run_names_the_hosts_it_reads(self, db: psycopg.Connection) -> None:
        submit(db, make_recipe(host="data.example.invalid"))
        row = db.execute("SELECT hosts FROM public.earthx_run").fetchone()
        assert row == (["data.example.invalid"],)

    def test_an_order_is_announced_to_the_workers_only_when_it_made_a_run(self, db: psycopg.Connection) -> None:
        with psycopg.connect(autocommit=True) as listener:
            listener.execute("LISTEN earthx_jobs_wake")
            submit(db, make_recipe())
            first = list(listener.notifies(timeout=0.3, stop_after=1))
            submit(db, make_recipe())
            second = list(listener.notifies(timeout=0.3, stop_after=1))
        assert len(first) == 1 and second == []

    def test_a_failed_order_leaves_no_rows_behind(
        self, db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("earthx.jobs.submit._run_for", lambda *args: (_ for _ in ()).throw(RuntimeError("x")))
        with pytest.raises(RuntimeError):
            submit(db, make_recipe())
        assert (_count(db, "earthx_recipe"), _count(db, "earthx_run"), _count(db, "earthx_job")) == (0, 0, 0)


class TestCacheHit:
    """A finished, cacheable run serves later equal orders with at least 24 hours of life left (Q11, F9)."""

    def _finished(self, db: psycopg.Connection, recipe, *, expires_in: str, status: str = "successful", cacheable=True):
        key = cache_key(recipe) or run_key(recipe)
        return add_run(db, status=status, key=key, cacheable=cacheable, expires_in=expires_in, result_id="R" * 22)[0]

    def test_a_hit_hangs_the_new_job_on_the_finished_run(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        run_id = self._finished(db, recipe, expires_in="25 hours")
        job_id = submit(db, recipe)
        row = db.execute("SELECT run_id FROM public.earthx_job WHERE job_id = %s", (job_id,)).fetchone()
        assert row == (run_id,)
        assert _count(db, "earthx_run") == 1
        assert _count(db, "earthx_recipe") == 2  # the new order has a recipe of its own

    def test_with_less_than_24_hours_left_it_is_computed_again(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        run_id = self._finished(db, recipe, expires_in="23 hours")
        job_id = submit(db, recipe)
        row = db.execute("SELECT run_id FROM public.earthx_job WHERE job_id = %s", (job_id,)).fetchone()
        assert row is not None and row[0] != run_id
        assert _count(db, "earthx_run") == 2

    @pytest.mark.parametrize("status", ["failed", "dismissed"])
    def test_a_run_that_did_not_succeed_is_no_hit(self, db: psycopg.Connection, status: str) -> None:
        recipe = make_recipe()
        self._finished(db, recipe, expires_in="6 days", status=status)
        submit(db, recipe)
        assert _count(db, "earthx_run") == 2

    def test_a_result_without_versions_is_no_hit(self, db: psycopg.Connection) -> None:
        recipe = make_recipe(versioned=False)
        self._finished(db, recipe, expires_in="6 days", cacheable=False)
        submit(db, recipe)
        assert _count(db, "earthx_run") == 2

    def test_a_changed_input_version_is_no_hit(self, db: psycopg.Connection) -> None:
        old = make_recipe()
        self._finished(db, old, expires_in="6 days")
        data = old.model_dump(mode="json")
        data["inputs"][0]["resolved"][0]["version"] = {"kind": "etag", "value": "newer"}
        from earthx.processing.operators import REGISTRY

        submit(db, recipe_of_data(data, REGISTRY))
        assert _count(db, "earthx_run") == 2


class TestStatus:
    def test_a_waiting_job_is_accepted_with_no_progress(self, db: psycopg.Connection) -> None:
        status = job_status(db, submit(db, make_recipe()))
        assert status is not None
        assert (status.status, status.progress, status.started_at, status.finished_at) == ("accepted", 0, None, None)
        assert status.error_kind is None and status.result_id is None and status.result is None

    def test_the_day_of_the_scenes_is_kept_with_the_job_and_handed_back_untouched(self, db: psycopg.Connection) -> None:
        """M4-11b-1 (Otto, 14.10.2026): `jobs` stores what `api` found out and never reads it."""
        from datetime import date

        status = job_status(db, submit(db, make_recipe(), acquired_on=date(2025, 7, 5)))
        assert status is not None and status.acquired_on == date(2025, 7, 5)

    def test_the_years_of_the_scenes_are_kept_with_the_job_and_two_orders_on_one_run_keep_their_own(
        self, db: psycopg.Connection
    ) -> None:
        """NM4-01: the years the attribution names are `api`'s to find and the job's to keep; `jobs` never reads them."""
        none = job_status(db, submit(db, make_recipe()))
        one = job_status(db, submit(db, make_recipe(), acquired_years=(2025, 2025)))
        span = job_status(db, submit(db, make_recipe(), acquired_years=(2024, 2025)))
        assert none is not None and one is not None and span is not None
        assert (none.acquired_years, one.acquired_years, span.acquired_years) == (None, (2025, 2025), (2024, 2025))
        assert db.execute("SELECT count(DISTINCT run_id) FROM public.earthx_job").fetchone() == (1,)

    def test_the_database_refuses_years_that_are_not_a_pair_in_order(self, db: psycopg.Connection) -> None:
        with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
            submit(db, make_recipe(), acquired_years=(2026, 2025))
        submit(db, make_recipe())
        with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
            db.execute("UPDATE public.earthx_job SET acquired_first_year = 2025, acquired_last_year = NULL")

    def test_without_a_day_the_job_has_none_and_two_orders_on_one_run_keep_their_own(
        self, db: psycopg.Connection
    ) -> None:
        from datetime import date

        none = job_status(db, submit(db, make_recipe()))
        first = job_status(db, submit(db, make_recipe(), acquired_on=date(2025, 7, 5)))
        second = job_status(db, submit(db, make_recipe(), acquired_on=date(2025, 7, 6)))
        assert none is not None and first is not None and second is not None
        assert none.acquired_on is None
        assert (first.acquired_on, second.acquired_on) == (date(2025, 7, 5), date(2025, 7, 6))
        assert db.execute("SELECT count(DISTINCT run_id) FROM public.earthx_job").fetchone() == (1,)

    def test_whether_the_order_named_whole_scenes_is_kept_with_the_job_and_two_orders_on_one_run_keep_their_own(
        self, db: psycopg.Connection
    ) -> None:
        """M4-30: `jobs` stores what `api` found out and never reads it; the default is no."""
        plain = job_status(db, submit(db, make_recipe()))
        scenes = job_status(db, submit(db, make_recipe(), scene_aoi=True))
        assert plain is not None and scenes is not None
        assert (plain.scene_aoi, scenes.scene_aoi) == (False, True)
        assert db.execute("SELECT count(DISTINCT run_id) FROM public.earthx_job").fetchone() == (1,)

    def test_the_origin_of_the_area_is_kept_with_the_job_and_two_orders_on_one_run_keep_their_own(
        self, db: psycopg.Connection
    ) -> None:
        """M4-30: stored, never read, never part of the run or its key."""
        place = {"attribution": "© OpenStreetMap contributors", "source": "Nominatim"}
        none = job_status(db, submit(db, make_recipe()))
        placed = job_status(db, submit(db, make_recipe(), aoi_provenance=place))
        assert none is not None and placed is not None
        assert (none.aoi_provenance, placed.aoi_provenance) == (None, place)
        assert db.execute("SELECT count(DISTINCT run_id) FROM public.earthx_job").fetchone() == (1,)
        assert "OpenStreetMap" not in str(db.execute("SELECT to_jsonb(r) FROM public.earthx_run r").fetchone())

    def test_an_export_keeps_its_origin_in_its_attachments_not_here(self, db: psycopg.Connection) -> None:
        with pytest.raises(ValueError, match="attachments"):
            submit(db, make_export(), attachments=ATTACHMENTS, aoi_provenance={"source": "x"})

    def test_a_running_job_shows_its_progress(self, db: psycopg.Connection) -> None:
        run_id, (job_id,) = add_run(db, status="running")
        db.execute("UPDATE public.earthx_run SET progress = 42 WHERE run_id = %s", (run_id,))
        status = job_status(db, job_id)
        assert status is not None and (status.status, status.progress) == ("running", 42)

    def test_a_successful_job_carries_where_its_result_lies(self, db: psycopg.Connection) -> None:
        run_id, (job_id,) = add_run(db, status="successful", result_id="R" * 22)
        db.execute(
            "UPDATE public.earthx_run SET result = '{\"blocks\": 3}', progress = 100 WHERE run_id = %s", (run_id,)
        )
        status = job_status(db, job_id)
        assert status is not None
        assert (status.status, status.progress, status.result_id, status.result) == (
            "successful",
            100,
            "R" * 22,
            {"blocks": 3},
        )

    def test_a_successful_job_shows_a_result_that_names_no_address_and_no_run(self, db: psycopg.Connection) -> None:
        job_id = submit(db, make_recipe())
        db.execute(
            "UPDATE public.earthx_run SET status = 'successful', result_id = %s, progress = 100, result = %s",
            ("R" * 22, json.dumps({"blocks": 3, "width": 4, "properties": {"gsd": 10.0}})),
        )
        status = job_status(db, job_id)
        assert status is not None
        assert status.result == {"blocks": 3, "width": 4, "properties": {"gsd": 10.0}}
        text = repr(status)
        assert "c1:" not in text and HOST not in text and "run_id" not in text

    def test_a_failed_job_names_its_error_kind_and_nothing_else(self, db: psycopg.Connection) -> None:
        run_id, (job_id,) = add_run(db, status="failed")
        db.execute("UPDATE public.earthx_run SET error_kind = 'source_4xx' WHERE run_id = %s", (run_id,))
        status = job_status(db, job_id)
        assert status is not None and (status.status, status.error_kind) == ("failed", "source_4xx")

    def test_the_error_of_a_run_that_will_be_tried_again_is_not_shown(self, db: psycopg.Connection) -> None:
        run_id, (job_id,) = add_run(db, status="accepted")
        db.execute("UPDATE public.earthx_run SET error_kind = 'source_5xx' WHERE run_id = %s", (run_id,))
        status = job_status(db, job_id)
        assert status is not None and status.error_kind is None

    def test_a_dismissed_job_hides_a_result_that_is_there(self, db: psycopg.Connection) -> None:
        _, (job_id,) = add_run(db, status="successful", result_id="R" * 22)
        db.execute("UPDATE public.earthx_job SET dismissed = true")
        status = job_status(db, job_id)
        assert status is not None
        assert (status.status, status.result_id, status.result) == ("dismissed", None, None)

    @pytest.mark.parametrize(
        "job_id",
        ["", "x", "A" * 21, "A" * 23, "A" * 22, "../" + "A" * 19, "A" * 21 + " ", "A" * 21 + "\n", "ä" * 22, None, 5],
    )
    def test_an_identifier_that_is_foreign_or_malformed_is_unknown(self, db: psycopg.Connection, job_id) -> None:
        add_run(db)
        assert job_status(db, job_id) is None
        assert dismiss(db, job_id) is None

    def test_a_malformed_identifier_never_reaches_the_database(self) -> None:
        class Refuses:
            def execute(self, *args: object, **kwargs: object) -> None:
                raise AssertionError("the database was asked")

            transaction = execute

        assert job_status(Refuses(), "not-an-id") is None  # type: ignore[arg-type]
        assert dismiss(Refuses(), "not-an-id") is None  # type: ignore[arg-type]

    def test_what_is_returned_names_no_run_hash_or_address(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        status = job_status(db, submit(db, recipe))
        assert status is not None
        assert {field.name for field in dataclasses.fields(JobStatus)} == {
            "job_id",
            "recipe_id",
            "status",
            "progress",
            "created_at",
            "started_at",
            "finished_at",
            "expires_at",
            "error_kind",
            "result_id",
            "result",
            "acquired_on",
            "acquired_years",
            "scene_aoi",
            "aoi_provenance",
            "deleted_until",
            "owner",
            "counted",
            "keyed",
        }
        text = repr(status)
        assert "c1:" not in text and HOST not in text and "run_id" not in text

    def test_looking_at_a_job_writes_nothing(self, db: psycopg.Connection) -> None:
        """Adr/0015 F13: only a run or a hit lengthens a recipe's life, looking never does."""
        job_id = submit(db, make_recipe())
        add_run(db, status="successful", result_id="R" * 22)

        def snapshot() -> list[tuple]:
            return db.execute(
                """
                SELECT 'recipe', xmin::text, recipe_id FROM public.earthx_recipe
                UNION ALL SELECT 'run', xmin::text, run_id::text FROM public.earthx_run
                UNION ALL SELECT 'job', xmin::text, job_id FROM public.earthx_job
                ORDER BY 1, 3
                """
            ).fetchall()

        before = snapshot()
        for _ in range(3):
            assert job_status(db, job_id) is not None
        assert job_status(db, "A" * 22) is None
        assert snapshot() == before


class TestTheRegistryTheLimitIsEstimatedWith:
    """`api` validates an order with a registry and hands the same one to `submit` (M4-08b)."""

    def test_a_recipe_with_an_operator_of_the_given_registry_is_placed(self, db: psycopg.Connection) -> None:
        step = {"op": "scale", "op_version": 1, "params": {"factor": 2.0, "label": None}}
        recipe = recipe_of_data(recipe_data(steps=[step]), OPERATORS)
        job_id = submit(db, recipe, operators=OPERATORS)
        assert job_status(db, job_id) is not None
        assert db.execute("SELECT max_seconds FROM public.earthx_run").fetchone() is not None

    def test_the_platforms_registry_is_the_default_and_does_not_know_a_test_operator(
        self, db: psycopg.Connection
    ) -> None:
        step = {"op": "scale", "op_version": 1, "params": {"factor": 2.0, "label": None}}
        recipe = recipe_of_data(recipe_data(steps=[step]), OPERATORS)
        with pytest.raises(UnknownOperator):
            submit(db, recipe)
        assert _count(db, "earthx_run") == 0, "nothing was written"


class TestReadingForTheJobApi:
    """What M4-08b reads besides the status: the job's own recipe, its run, the jobs of one run."""

    def test_two_equal_orders_share_a_run_but_each_job_reads_its_own_recipe(self, db: psycopg.Connection) -> None:
        first = submit(db, make_recipe())
        second = submit(db, make_recipe())
        assert _count(db, "earthx_run") == 1
        bodies = [job_recipe(db, job) for job in (first, second)]
        assert all(body is not None for body in bodies)
        ids = {body["recipe_id"] for body in bodies if body is not None}
        assert ids == {job_status(db, first).recipe_id, job_status(db, second).recipe_id}  # type: ignore[union-attr]
        assert len(ids) == 2

    def test_the_run_of_a_job_is_the_run_the_progress_messages_name(self, db: psycopg.Connection) -> None:
        first = submit(db, make_recipe())
        second = submit(db, make_recipe())
        assert job_run(db, first) == job_run(db, second) == _run_of(db)

    def test_run_jobs_gives_the_state_of_the_named_jobs_of_that_run_only(self, db: psycopg.Connection) -> None:
        first = submit(db, make_recipe())
        second = submit(db, make_recipe())
        other = submit(db, make_recipe("ITEM_B"))
        run = job_run(db, first)
        assert run is not None
        states = run_jobs(db, run, [first, second, other])
        assert sorted(state.job_id for state in states) == sorted([first, second])
        assert run_jobs(db, run, [second])[0].job_id == second

    @pytest.mark.parametrize("bad", ["", "short", "A" * 21, "A" * 23, "A" * 21 + "/", "../" * 8])
    def test_a_malformed_identifier_finds_nothing(self, db: psycopg.Connection, bad: str) -> None:
        submit(db, make_recipe())
        assert job_recipe(db, bad) is None
        assert job_run(db, bad) is None
        assert run_jobs(db, 1, [bad]) == []

    def test_a_newline_after_an_identifier_is_not_an_identifier(self, db: psycopg.Connection) -> None:
        job_id = submit(db, make_recipe())
        for call in (job_status, dismiss, job_recipe, job_run):
            assert call(db, job_id + "\n") is None, call.__name__
        assert job_status(db, job_id) is not None, "and the job itself is still there, untouched"
        assert not db.execute("SELECT dismissed FROM public.earthx_job").fetchone()[0]

    def test_an_unknown_identifier_finds_nothing(self, db: psycopg.Connection) -> None:
        assert job_recipe(db, "A" * 22) is None
        assert job_run(db, "A" * 22) is None
        assert run_jobs(db, 1, ["A" * 22]) == []

    def test_none_of_them_writes(self, db: psycopg.Connection) -> None:
        job_id = submit(db, make_recipe())
        before = db.execute("SELECT xmin::text, job_id FROM public.earthx_job").fetchall()
        before_run = db.execute("SELECT xmin::text FROM public.earthx_run").fetchall()
        run = job_run(db, job_id)
        assert run is not None
        job_recipe(db, job_id)
        run_jobs(db, run, [job_id])
        assert db.execute("SELECT xmin::text, job_id FROM public.earthx_job").fetchall() == before
        assert db.execute("SELECT xmin::text FROM public.earthx_run").fetchall() == before_run


class TestTheFormOfAJobId:
    @pytest.mark.parametrize("value", ["A" * 22, "a-_" * 7 + "x", "0" * 22])
    def test_22_characters_of_the_url_safe_alphabet_are_one(self, value: str) -> None:
        assert is_job_id(value)

    @pytest.mark.parametrize(
        "value", ["", "A" * 21, "A" * 23, "A" * 21 + "%", "A" * 22 + "\n", None, 7, ["A" * 22], b"A" * 22]
    )
    def test_anything_else_is_none(self, value: object) -> None:
        assert not is_job_id(value)


class TestDismiss:
    def test_a_waiting_run_is_dismissed_at_once_and_frees_its_key(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        job_id = submit(db, recipe)
        status = dismiss(db, job_id)
        assert status is not None and status.status == "dismissed"
        assert db.execute("SELECT status FROM public.earthx_run").fetchone() == ("dismissed",)
        submit(db, recipe)  # the same order again starts a new run
        assert _count(db, "earthx_run") == 2

    def test_dismissing_a_waiting_run_tells_those_who_listen_to_its_progress(self, db: psycopg.Connection) -> None:
        job_id = submit(db, make_recipe())
        with psycopg.connect(autocommit=True) as listener:
            listener.execute("LISTEN earthx_job_progress")
            dismiss(db, job_id)
            messages = [json.loads(n.payload) for n in listener.notifies(timeout=0.3)]
        assert messages == [{"run": _run_of(db), "p": 0, "s": "dismissed"}]

    def test_a_running_run_is_asked_to_cancel_and_the_workers_are_woken(self, db: psycopg.Connection) -> None:
        run_id, (job_id,) = add_run(db, status="running")
        with psycopg.connect(autocommit=True) as listener:
            listener.execute("LISTEN earthx_jobs_wake")
            dismiss(db, job_id)
            woken = list(listener.notifies(timeout=0.3, stop_after=1))
        assert run_row(db, run_id, "status", "cancel_requested") == ("running", True)
        assert len(woken) == 1

    def test_another_live_job_keeps_the_run_going(self, db: psycopg.Connection) -> None:
        run_id, (first, second) = add_run(db, status="running", jobs=2)
        status = dismiss(db, first)
        assert status is not None and status.status == "dismissed"
        assert run_row(db, run_id, "cancel_requested") == (False,)
        other = job_status(db, second)
        assert other is not None and other.status == "running"

    def test_a_dismissal_that_leaves_the_run_going_still_tells_those_who_follow_the_job(
        self, db: psycopg.Connection
    ) -> None:
        run_id, (first, _second) = add_run(db, status="running", jobs=2)
        with psycopg.connect(autocommit=True) as listener:
            listener.execute("LISTEN earthx_job_progress")
            dismiss(db, first)
            messages = [json.loads(n.payload) for n in listener.notifies(timeout=0.3)]
        assert messages == [{"run": run_id, "p": 0, "s": "running"}]

    def test_the_last_dismissal_cancels_the_run(self, db: psycopg.Connection) -> None:
        run_id, (first, second) = add_run(db, status="running", jobs=2)
        dismiss(db, first)
        dismiss(db, second)
        assert run_row(db, run_id, "cancel_requested") == (True,)

    def test_two_jobs_dismissed_at_the_same_time_still_cancel_the_run_once(self, db: psycopg.Connection) -> None:
        run_id, jobs = add_run(db, status="running", jobs=2)
        barrier = threading.Barrier(2)

        def work(job_id: str) -> None:
            with psycopg.connect(autocommit=True) as conn:
                barrier.wait()
                dismiss(conn, job_id)

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(work, jobs))
        assert run_row(db, run_id, "cancel_requested") == (True,)

    def test_a_job_dismissed_twice_stays_dismissed(self, db: psycopg.Connection) -> None:
        _, (job_id,) = add_run(db, status="running")
        assert dismiss(db, job_id) is not None
        again = dismiss(db, job_id)
        assert again is not None and again.status == "dismissed"

    def test_a_finished_job_counts_as_dismissed_and_its_result_stays(self, db: psycopg.Connection) -> None:
        run_id, (job_id,) = add_run(db, status="successful", result_id="R" * 22)
        status = dismiss(db, job_id)
        assert status is not None and status.status == "dismissed" and status.result_id is None
        assert run_row(db, run_id, "status", "result_id", "cancel_requested") == ("successful", "R" * 22, False)
        assert db.execute("SELECT dismissed FROM public.earthx_job").fetchone() == (False,), "deleted, not dismissed"

    def test_a_finished_run_serves_a_later_order_although_one_job_was_dismissed(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        key = cache_key(recipe)
        run_id, (job_id,) = add_run(db, status="successful", key=key, result_id="R" * 22, expires_in="6 days")
        db.execute("UPDATE public.earthx_job SET dismissed = true WHERE job_id = %s", (job_id,))
        new = submit(db, recipe)
        status = job_status(db, new)
        assert status is not None and status.status == "successful" and status.result_id == "R" * 22
        assert _count(db, "earthx_run") == 1
        assert run_id

    def test_someone_who_knows_the_recipe_cannot_cancel_anothers_job(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        mine, theirs = submit(db, recipe), submit(db, recipe)
        dismiss(db, mine)
        assert status_of(db, run_row(db, 1, "run_id")[0]) == "accepted"
        other = job_status(db, theirs)
        assert other is not None and other.status == "accepted"

    def test_a_new_equal_order_revives_a_run_that_was_being_cancelled(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        run_id, (job_id,) = add_run(db, status="running", key=cache_key(recipe))
        dismiss(db, job_id)
        assert run_row(db, run_id, "cancel_requested") == (True,)
        submit(db, recipe)
        assert run_row(db, run_id, "cancel_requested") == (False,)


class TestDeleting:
    """NM4-27: a finished job is deleted with a term, not dismissed; until the term ends it can be restored."""

    def _deleted_until(self, db: psycopg.Connection, job_id: str):
        return db.execute("SELECT deleted_until FROM public.earthx_job WHERE job_id = %s", (job_id,)).fetchone()[0]

    def _in(self, db: psycopg.Connection, moment) -> float:
        """Seconds from now to ``moment``, by the database's clock."""
        return float(
            db.execute("SELECT extract(epoch FROM %s::timestamptz - clock_timestamp())", (moment,)).fetchone()[0]
        )

    @pytest.mark.parametrize("status", ["successful", "failed"])
    def test_the_term_is_a_day_when_the_run_lives_longer(self, db: psycopg.Connection, status: str) -> None:
        _, (job_id,) = add_run(db, status=status, expires_in="6 days")
        deleted = dismiss(db, job_id)
        assert deleted is not None and deleted.status == "dismissed"
        assert abs(self._in(db, deleted.deleted_until) - DELETE_TERM.total_seconds()) < 30
        assert deleted.expires_at == deleted.deleted_until, "a deleted job lives to the end of its term"

    def test_the_term_ends_with_the_run_when_that_comes_first(self, db: psycopg.Connection) -> None:
        run_id, (job_id,) = add_run(db, status="successful", result_id="R" * 22, expires_in="5 hours")
        expires = run_row(db, run_id, "expires_at")[0]
        assert self._deleted_until(db, job_id) is None
        dismiss(db, job_id)
        assert self._deleted_until(db, job_id) == expires

    def test_a_deletion_leaves_the_run_and_its_expiry_alone(self, db: psycopg.Connection) -> None:
        run_id, (job_id,) = add_run(db, status="successful", result_id="R" * 22, expires_in="3 days")
        before = run_row(db, run_id, "status", "result_id", "expires_at", "cancel_requested")
        dismiss(db, job_id)
        assert run_row(db, run_id, "status", "result_id", "expires_at", "cancel_requested") == before

    def test_it_is_not_a_dismissal(self, db: psycopg.Connection) -> None:
        _, (job_id,) = add_run(db, status="successful", result_id="R" * 22)
        dismiss(db, job_id)
        assert db.execute("SELECT dismissed FROM public.earthx_job").fetchone() == (False,)

    def test_the_job_reads_as_dismissed_and_shows_no_result(self, db: psycopg.Connection) -> None:
        _, (job_id,) = add_run(db, status="successful", result_id="R" * 22)
        dismiss(db, job_id)
        status = job_status(db, job_id)
        assert status is not None
        assert (status.status, status.result_id, status.result) == ("dismissed", None, None)

    def test_deleting_twice_keeps_the_first_term(self, db: psycopg.Connection) -> None:
        _, (job_id,) = add_run(db, status="successful", result_id="R" * 22)
        dismiss(db, job_id)
        first = self._deleted_until(db, job_id)
        dismiss(db, job_id)
        assert self._deleted_until(db, job_id) == first

    def test_a_waiting_job_is_cancelled_not_deleted(self, db: psycopg.Connection) -> None:
        job_id = submit(db, make_recipe())
        dismiss(db, job_id)
        assert self._deleted_until(db, job_id) is None
        assert db.execute("SELECT dismissed FROM public.earthx_job").fetchone() == (True,)

    def test_a_job_of_another_is_not_touched(self, db: psycopg.Connection) -> None:
        _, (mine, theirs) = add_run(db, status="successful", result_id="R" * 22, jobs=2)
        dismiss(db, mine)
        assert self._deleted_until(db, theirs) is None
        other = job_status(db, theirs)
        assert other is not None and other.status == "successful" and other.result_id == "R" * 22

    @pytest.mark.parametrize("bad", ["", "short", "A" * 23, "A" * 21 + "\n", "../" * 8])
    def test_a_job_that_is_malformed_or_unknown_is_not_deleted(self, db: psycopg.Connection, bad: str) -> None:
        add_run(db, status="successful", result_id="R" * 22)
        assert dismiss(db, bad) is None
        assert dismiss(db, "A" * 22) is None
        assert db.execute("SELECT count(*) FROM public.earthx_job WHERE deleted_until IS NOT NULL").fetchone() == (0,)


class TestRestoring:
    def test_within_the_term_the_job_is_as_it_was(self, db: psycopg.Connection) -> None:
        run_id, (job_id,) = add_run(db, status="successful", result_id="R" * 22, expires_in="4 days")
        expires = run_row(db, run_id, "expires_at")[0]
        before = job_status(db, job_id)
        dismiss(db, job_id)
        restored = restore(db, job_id)
        assert restored == before
        assert restored is not None and restored.expires_at == expires and restored.deleted_until is None
        assert run_row(db, run_id, "expires_at") == (expires,)

    def test_a_failed_job_comes_back_as_failed(self, db: psycopg.Connection) -> None:
        _, (job_id,) = add_run(db, status="failed")
        dismiss(db, job_id)
        restored = restore(db, job_id)
        assert restored is not None and restored.status == "failed"

    def test_after_the_term_it_does_not(self, db: psycopg.Connection) -> None:
        _, (job_id,) = add_run(db, status="successful", result_id="R" * 22)
        dismiss(db, job_id)
        db.execute("UPDATE public.earthx_job SET deleted_until = clock_timestamp() - interval '1 second'")
        assert restore(db, job_id) is None
        assert db.execute("SELECT deleted_until IS NOT NULL FROM public.earthx_job").fetchone() == (True,)

    def test_once_the_run_has_expired_it_does_not(self, db: psycopg.Connection) -> None:
        run_id, (job_id,) = add_run(db, status="successful", result_id="R" * 22, expires_in="2 hours")
        dismiss(db, job_id)
        db.execute("UPDATE public.earthx_run SET expires_at = clock_timestamp() - interval '1 second'")
        assert restore(db, job_id) is None

    def test_a_dismissed_job_is_not_restored(self, db: psycopg.Connection) -> None:
        job_id = submit(db, make_recipe())
        dismiss(db, job_id)
        assert restore(db, job_id) is None
        assert db.execute("SELECT dismissed FROM public.earthx_job").fetchone() == (True,)

    def test_a_job_that_is_not_deleted_is_returned_as_it_is(self, db: psycopg.Connection) -> None:
        _, (job_id,) = add_run(db, status="successful", result_id="R" * 22)
        status = restore(db, job_id)
        assert status is not None and status.status == "successful"
        assert restore(db, job_id) == status

    def test_restoring_twice_does_no_harm(self, db: psycopg.Connection) -> None:
        _, (job_id,) = add_run(db, status="successful", result_id="R" * 22)
        dismiss(db, job_id)
        assert restore(db, job_id) == restore(db, job_id)

    @pytest.mark.parametrize("bad", ["", "short", "A" * 23, "A" * 21 + "\n", None, 5])
    def test_an_identifier_that_is_malformed_or_unknown_restores_nothing(
        self, db: psycopg.Connection, bad: object
    ) -> None:
        _, (job_id,) = add_run(db, status="successful", result_id="R" * 22)
        dismiss(db, job_id)
        assert restore(db, bad) is None  # type: ignore[arg-type]
        assert restore(db, "A" * 22) is None
        assert db.execute("SELECT deleted_until IS NOT NULL FROM public.earthx_job").fetchone() == (True,)

    def test_a_malformed_identifier_never_reaches_the_database(self) -> None:
        class Refuses:
            def execute(self, *args: object, **kwargs: object) -> None:
                raise AssertionError("the database was asked")

            transaction = execute

        assert restore(Refuses(), "not-an-id") is None  # type: ignore[arg-type]


class TestDeletedJobsAndTheCache:
    """NM4-27 question 4: a result only deleted jobs hang on is no hit; a live job keeps it one."""

    def _hit(self, db: psycopg.Connection, recipe) -> bool:
        runs = _count(db, "earthx_run")
        job_id = submit(db, recipe)
        return (
            _count(db, "earthx_run") == runs and job_status(db, job_id) is not None and job_run(db, job_id) is not None
        )

    def _finished(self, db: psycopg.Connection, recipe, jobs: int = 1) -> tuple[int, list[str]]:
        return add_run(
            db, status="successful", key=cache_key(recipe), result_id="R" * 22, expires_in="6 days", jobs=jobs
        )

    def test_the_only_job_deleted_the_result_is_no_hit(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        _, (job_id,) = self._finished(db, recipe)
        dismiss(db, job_id)
        assert not self._hit(db, recipe)
        assert _count(db, "earthx_run") == 2

    def test_restored_the_result_is_a_hit_again(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        _, (job_id,) = self._finished(db, recipe)
        dismiss(db, job_id)
        restore(db, job_id)
        assert self._hit(db, recipe)

    def test_a_job_that_lives_keeps_the_result_a_hit(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        _, (deleted, _alive) = self._finished(db, recipe, jobs=2)
        dismiss(db, deleted)
        assert self._hit(db, recipe)

    def test_a_job_placed_after_the_deletion_does_not_hang_on_the_deleted_result(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        old_run, (job_id,) = self._finished(db, recipe)
        dismiss(db, job_id)
        new = submit(db, recipe)
        assert job_run(db, new) != old_run

    def test_a_result_with_only_dismissed_jobs_is_a_hit_as_before(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        _, (job_id,) = self._finished(db, recipe)
        db.execute("UPDATE public.earthx_job SET dismissed = true WHERE job_id = %s", (job_id,))
        assert self._hit(db, recipe)

    def test_a_result_with_a_deleted_and_a_dismissed_job_and_none_alive_is_no_hit(self, db: psycopg.Connection) -> None:
        recipe = make_recipe()
        _, (deleted, dismissed) = self._finished(db, recipe, jobs=2)
        db.execute("UPDATE public.earthx_job SET dismissed = true WHERE job_id = %s", (dismissed,))
        dismiss(db, deleted)
        assert not self._hit(db, recipe)


class TestAnExportHasARunOfItsOwn:
    """M4-11 F3: an export never shares a run and never comes from the cache; it carries what `api` built."""

    def test_two_equal_exports_make_two_runs_that_are_not_cacheable(self, db: psycopg.Connection) -> None:
        submit(db, make_export(), attachments=ATTACHMENTS)
        submit(db, make_export(), attachments=ATTACHMENTS)
        rows = db.execute("SELECT cacheable FROM public.earthx_run ORDER BY run_id").fetchall()
        assert rows == [(False,), (False,)]

    def test_a_finished_equal_export_is_no_hit(self, db: psycopg.Connection) -> None:
        recipe = make_export(recipe_id="X" * 22)
        add_run(db, status="successful", key=run_key(recipe), cacheable=True, expires_in="6 days", result_id="R" * 22)
        submit(db, make_export(), attachments=ATTACHMENTS)
        assert _count(db, "earthx_run") == 2

    def test_a_raster_order_still_shares_its_run(self, db: psycopg.Connection) -> None:
        submit(db, make_recipe())
        submit(db, make_recipe())
        assert _count(db, "earthx_run") == 1

    def test_the_attachments_lie_with_the_run_and_reach_the_claim(self, db: psycopg.Connection) -> None:
        submit(db, make_export(), attachments=ATTACHMENTS)
        assert run_row(db, _run_of(db), "attachments") == (ATTACHMENTS.to_json(),)
        claim = queue.claim(db, worker="test", lease_seconds=30)
        assert claim is not None and claim.attachments == ATTACHMENTS.to_json()

    def test_a_raster_run_has_none(self, db: psycopg.Connection) -> None:
        submit(db, make_recipe())
        claim = queue.claim(db, worker="test", lease_seconds=30)
        assert claim is not None and claim.attachments is None

    def test_an_export_without_attachments_is_refused_and_leaves_nothing(self, db: psycopg.Connection) -> None:
        with pytest.raises(ValueError, match="attachments"):
            submit(db, make_export())
        assert _count(db, "earthx_recipe") == 0

    def test_a_raster_order_with_attachments_is_refused(self, db: psycopg.Connection) -> None:
        with pytest.raises(ValueError, match="attachments"):
            submit(db, make_recipe(), attachments=ATTACHMENTS)
        assert _count(db, "earthx_run") == 0


class TestTheDiskARunNeeds:
    """Otto, 08.10.2026: the run carries its estimated need, for the supervisor's check before it starts."""

    def test_an_export_and_a_raster_run_carry_their_need(self, db: psycopg.Connection) -> None:
        export = make_export()
        submit(db, export, attachments=ATTACHMENTS)
        raster = make_recipe()
        submit(db, raster)
        rows = db.execute("SELECT disk_bytes FROM public.earthx_run ORDER BY run_id").fetchall()
        assert rows == [(disk_needed(export.model_copy(), REGISTRY),), (disk_needed(raster, REGISTRY),)]
        assert all(need > DISK_RESERVE_BYTES for (need,) in rows)
