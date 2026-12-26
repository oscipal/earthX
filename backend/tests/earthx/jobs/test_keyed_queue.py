"""The keyed runs in the queue (M5-48 plan §2.6, §2.9, §2.14; J4, J10, D9).

``submit`` gives a keyed order a run of the account's own and renews the grant of an active one it attaches to;
``withdraw_keys`` ends the runs of a removed key, waiting ones at once and running ones between two blocks, as
``credential_removed`` and without a second attempt; deleting the account takes its account out of every keyed run.
"""

from __future__ import annotations

import time

import psycopg
import pytest

from earthx.jobs import owners, queue
from earthx.jobs import submit as submit_module
from earthx.jobs.submit import KeyedOrder, job_status, submit
from tests.earthx.jobs.support import make_recipe, run_row

A = "AAAAAAAAAAAAAAAAAAAAAA"
B = "BBBBBBBBBBBBBBBBBBBBBB"


def keyed(owner: str = A, provider: str = "cdse", grant: bytes = b"\x01" * 32, until: int | None = None) -> KeyedOrder:
    return KeyedOrder(provider, owner, grant, until or int(time.time()) + 3600)


def place(db: psycopg.Connection, owner: str = A, item: str = "ITEM_A", **changes) -> str:
    return submit(db, make_recipe(item), owner=owner, keyed=keyed(owner, **changes))


def run_of(db: psycopg.Connection, job_id: str) -> int:
    return db.execute("SELECT run_id FROM public.earthx_job WHERE job_id = %s", (job_id,)).fetchone()[0]


def test_two_accounts_with_the_same_recipe_get_runs_of_their_own(db: psycopg.Connection) -> None:
    first, again, other = place(db), place(db), place(db, B)
    assert run_of(db, first) == run_of(db, again) != run_of(db, other)
    keys = [row[0] for row in db.execute("SELECT cache_key FROM public.earthx_run ORDER BY run_id").fetchall()]
    assert keys[0].endswith(":" + A) and keys[1].endswith(":" + B)


def test_a_keyless_order_never_meets_a_keyed_run(db: psycopg.Connection) -> None:
    assert run_of(db, place(db)) != run_of(db, submit(db, make_recipe(), owner=A))


def test_an_order_that_attaches_renews_the_grant(db: psycopg.Connection) -> None:
    first = place(db, grant=b"\x01" * 32, until=int(time.time()) + 60)
    later = int(time.time()) + 7200
    place(db, grant=b"\x02" * 32, until=later)
    signed, until = run_row(db, run_of(db, first), "key_grant", "extract(epoch FROM key_grant_until)::bigint")
    assert (bytes(signed), until) == (b"\x02" * 32, later)


def test_a_keyed_order_is_the_accounts_own() -> None:
    with pytest.raises(ValueError):
        submit(None, make_recipe(), owner=B, keyed=keyed(A))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        submit(None, make_recipe(), owner=None, keyed=keyed(A))  # type: ignore[arg-type]


def test_a_removed_key_ends_a_waiting_run_at_once(db: psycopg.Connection) -> None:
    job_id = place(db)
    other_provider = place(db, item="ITEM_B", provider="other")
    other_account = place(db, B)
    assert queue.withdraw_keys(db, A, "cdse") == 1
    status = job_status(db, job_id)
    assert (status.status, status.error_kind) == ("failed", "credential_removed")
    assert run_row(db, run_of(db, job_id), "key_grant", "key_owner") == (None, A)
    assert job_status(db, other_provider).status == job_status(db, other_account).status == "accepted"


def test_a_removed_key_ends_a_running_run_between_two_blocks(db: psycopg.Connection) -> None:
    job_id = place(db)
    claim = queue.claim(db, worker="w1", lease_seconds=60)
    assert claim is not None and claim.key_ticket
    assert queue.withdraw_keys(db, A) == 1
    run_id = run_of(db, job_id)
    assert run_row(db, run_id, "status", "cancel_requested", "key_ticket_sha", "report_ticket_sha") == (
        "running", True, None, None,
    )  # fmt: skip
    assert queue.finish_cancelled(db, run_id, claim.attempt) == "failed"
    assert run_row(db, run_id, "status", "error_kind", "attempt") == ("failed", "credential_removed", 1)


def test_a_finished_run_keeps_its_result_and_loses_its_grant(db: psycopg.Connection) -> None:
    job_id = place(db)
    run_id = run_of(db, job_id)
    db.execute("UPDATE public.earthx_run SET status = 'successful', finished_at = now() WHERE run_id = %s", (run_id,))
    assert queue.withdraw_keys(db, A) == 1
    assert run_row(db, run_id, "status", "key_grant") == ("successful", None)
    assert queue.withdraw_keys(db, A) == 0


def test_a_cancel_of_a_keyed_run_with_its_grant_is_a_cancel(db: psycopg.Connection) -> None:
    """Only a removed key turns the end of a cancelled attempt into ``credential_removed``."""
    place(db)
    claim = queue.claim(db, worker="w1", lease_seconds=60)
    db.execute("UPDATE public.earthx_run SET cancel_requested = true")
    queue.finish_cancelled(db, claim.run_id, claim.attempt)
    assert run_row(db, claim.run_id, "error_kind")[0] != "credential_removed"
    assert run_row(db, claim.run_id, "key_grant")[0] is not None


def test_deleting_the_account_takes_it_out_of_its_keyed_runs(db: psycopg.Connection) -> None:
    mine, theirs = place(db), place(db, B)
    owners.forget(db, A)
    row = run_row(db, run_of(db, theirs), "key_owner", "key_grant")
    assert row[0] == B and row[1] is not None
    rows = db.execute(
        "SELECT key_owner, key_grant, key_ticket_sha, cache_key FROM public.earthx_run WHERE cache_key LIKE 'forgotten:%'"
    ).fetchall()
    assert len(rows) == 1 and rows[0][:3] == (None, None, None)
    text = " ".join(str(value) for row in db.execute("SELECT * FROM public.earthx_run").fetchall() for value in row)
    assert A not in text
    assert job_status(db, mine) is not None


# --- the owner of a result read with a key (§2.10) --------------------------------------------------------------------

RESULT = "RRRRRRRRRRRRRRRRRRRRRR"


def finished(db: psycopg.Connection, owner: str = A, keyed_order: bool = True) -> str:
    """A job of ``owner`` whose run finished with :data:`RESULT`, read with a key or (``keyed_order=False``) without."""
    job_id = place(db, owner) if keyed_order else submit(db, make_recipe(), owner=owner)
    claim = queue.claim(db, worker="w1", lease_seconds=60)
    assert claim is not None
    assert queue.finish_successful(db, claim.run_id, claim.attempt, RESULT, {"files": ["result.tif"]})
    return job_id


def test_the_owner_of_a_keyed_result_is_the_account_of_its_job(db: psycopg.Connection) -> None:
    finished(db)
    assert submit_module.owns_keyed_result(db, A, RESULT)
    assert not submit_module.owns_keyed_result(db, B, RESULT)


def test_a_result_read_without_a_key_has_no_owner_here(db: psycopg.Connection) -> None:
    finished(db, keyed_order=False)
    assert not submit_module.owns_keyed_result(db, A, RESULT)


def test_a_dismissed_or_deleted_job_owns_its_result_no_more(db: psycopg.Connection) -> None:
    job_id = finished(db)
    db.execute("UPDATE public.earthx_job SET deleted_until = now() + interval '1 day' WHERE job_id = %s", (job_id,))
    assert not submit_module.owns_keyed_result(db, A, RESULT)
    db.execute("UPDATE public.earthx_job SET deleted_until = NULL, dismissed = true WHERE job_id = %s", (job_id,))
    assert not submit_module.owns_keyed_result(db, A, RESULT)


def test_a_waiting_or_expired_run_owns_no_result(db: psycopg.Connection) -> None:
    job_id = place(db)
    db.execute("UPDATE public.earthx_run SET result_id = %s WHERE run_id = %s", (RESULT, run_of(db, job_id)))
    assert not submit_module.owns_keyed_result(db, A, RESULT), "not finished"
    db.execute("DELETE FROM public.earthx_job")
    db.execute("DELETE FROM public.earthx_run")
    finished(db)
    db.execute("UPDATE public.earthx_run SET expires_at = now() - interval '1 second'")
    assert not submit_module.owns_keyed_result(db, A, RESULT)


@pytest.mark.parametrize(("owner", "result_id"), [("", RESULT), (A, ""), (A, "x" * 23), (A, "../" + RESULT[:19]), (None, RESULT)])
def test_a_malformed_question_reaches_no_database(owner, result_id) -> None:
    assert not submit_module.owns_keyed_result(None, owner, result_id)  # type: ignore[arg-type]
