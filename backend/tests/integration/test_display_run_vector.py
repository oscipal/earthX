"""T-C: vector files through the display step (adr/0039 §5.2, §8.4; A4 plan §3, F3).

The step probes a file with a ``HEAD``, writes the block and the request of its import, and later takes the import's
result as the verdict. The worker is played by the test, which writes the row of the import as the worker would. The
gateway is faked; addresses lie under ``example.org``.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from types import MappingProxyType

import psycopg
import pytest

from earthx.catalog.display import DisplayRules
from earthx.catalog.display_imports import request_import
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.licences import LicenceTerm
from earthx.catalog.registry import LicenseInfo, LicenseTier
from earthx.discovery.display_run import run_display, run_numbers, summary_text
from earthx.discovery.steering import Steering
from earthx.gateway import GatewayResponse, UpstreamError
from tests.integration.display_rows import block as wms_block
from tests.integration.listed_rows import insert_row
from tests.integration.wide_keys import widen

RULES = DisplayRules(paid_offer=False)
DAY = date(2026, 12, 1)
BOX = (11.2, 48.2, 11.6, 48.4)
PROFILES = read_display_profiles()


def _term(ref: str, licence_class: str) -> LicenceTerm:
    licence = LicenseInfo(
        spdx_id=None, name=f"Licence {ref}", url=f"https://licence.example.org/{ref}", commercial_use=True,
        distribution=True, derivatives=True, share_alike=False, attribution_required=True, tier=LicenseTier.CATALOG,
        attribution_modified=None, attribution_unmodified=None, terms=None,
    )
    return LicenceTerm(ref, licence_class, (f"statement {ref}",), licence, date(2026, 11, 1))


TERMS = MappingProxyType({f"lic-{c.lower()}": _term(f"lic-{c.lower()}", c) for c in ("K1", "K5")})


@dataclass
class _Files:
    """What the fake source answers to a ``HEAD``: per file its status and headers."""

    etag: str = '"a1"'
    status: int = 200
    content_type: str = "application/geo+json"
    length: int = 1000
    asked: list[tuple[str, str]] = field(default_factory=list)

    def head(self, url: str) -> GatewayResponse:
        self.asked.append(("HEAD", url.split("/")[2]))
        if self.status >= 400:
            raise UpstreamError(self.status)
        return GatewayResponse(self.status, {"etag": self.etag, "content-type": self.content_type,
                                             "content-length": str(self.length)}, b"")


def _open(files: _Files) -> Callable:
    @asynccontextmanager
    async def open_gateway(policy) -> AsyncIterator:
        class _Gateway:
            async def head(self, url: str, **_: object) -> GatewayResponse:
                assert url.split("/")[2] in policy.allowed_hosts
                return files.head(url)

            async def get(self, url: str, **_: object) -> GatewayResponse:
                raise AssertionError("a vector file is never fetched by the step")

            def crawl_delay(self, host: str) -> None:
                return None

        yield _Gateway()

    return open_gateway


def _entry(conn: psycopg.Connection, dataset_id: str, *, licence: str = "lic-k1", fmt: str = "GeoJSON") -> None:
    insert_row(conn, dataset_id, bbox=BOX)
    resources = [{"format": fmt, "href": f"https://data.example.org/{dataset_id}/roads.geojson"}]
    conn.execute(
        "UPDATE public.earthx_listed_entry SET license_ref = %s,"
        " content = content || jsonb_build_object('earthx:distributions', %s::jsonb) WHERE dataset_id = %s",
        (licence, json.dumps(resources), dataset_id),
    )


def _run(conn: psycopg.Connection, tmp_path: Path, files: _Files):
    return run_display(conn, rules=RULES, profiles=PROFILES, terms=TERMS, blocked=(), steering=Steering(), hosts={},
                       approvals=tmp_path, day=DAY, dry_run=False, open_gateway=_open(files))


def _worker_done(conn: psycopg.Connection, dataset_id: str, *, outcome: str = "passed", check_reason: str = "ok",
                 bounds: tuple[float, float, float, float] = (11.25, 48.22, 11.55, 48.38)) -> None:
    conn.execute(
        "UPDATE public.earthx_display_import SET status = 'done', outcome = %s, check_reason = %s, geometry = 'line',"
        " features = 40, west = %s, south = %s, east = %s, north = %s, min_zoom = 0, max_zoom = 14,"
        " checked_at = now() WHERE dataset_id = %s",
        (outcome, check_reason, *bounds, dataset_id),
    )


def _worker_failed(conn: psycopg.Connection, dataset_id: str, code: str, detail: list[str] | None = None) -> None:
    conn.execute("UPDATE public.earthx_display_import SET status = 'failed', reason = %s, detail = %s"
                 " WHERE dataset_id = %s", (code, detail, dataset_id))


def _import(conn: psycopg.Connection, dataset_id: str) -> dict:
    cursor = conn.execute("SELECT * FROM public.earthx_display_import WHERE dataset_id = %s", (dataset_id,))
    return dict(zip([c.name for c in cursor.description], cursor.fetchone(), strict=True))


def _block(conn: psycopg.Connection, dataset_id: str) -> dict:
    cursor = conn.execute(
        "SELECT kind, version, artifact, legend, state, min_zoom, max_zoom, ST_XMin(bounds) AS west"
        " FROM public.earthx_listed_display WHERE dataset_id = %s", (dataset_id,))
    return dict(zip([c.name for c in cursor.description], cursor.fetchone(), strict=True))


def _check(conn: psycopg.Connection, dataset_id: str) -> tuple[str, str]:
    return conn.execute("SELECT outcome, reason FROM public.earthx_display_check WHERE dataset_id = %s",
                        (dataset_id,)).fetchone()


def test_a_file_is_probed_requested_imported_and_stacked(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "roads")
    files = _Files()
    first = _run(conn, tmp_path, files)
    block = _block(conn, "roads")
    version = block["version"]
    assert (block["kind"], block["legend"], block["state"]) == ("vector", "style", "display_review")
    assert block["artifact"] == f"display/roads/{version}/" and len(version) == 16
    request = _import(conn, "roads")
    assert (request["status"], request["version"], request["profile"], request["host"]) == (
        "queued", version, "vector-file", "data.example.org"
    )
    assert request["source"] == "https://data.example.org/roads/roads.geojson"
    assert first.imports["requested"] == 1 and _check(conn, "roads") == ("unchecked", "import_pending")
    assert first.decision is None and all(method == "HEAD" for method, _ in files.asked)

    _worker_done(conn, "roads")
    second = _run(conn, tmp_path, files)
    block = _block(conn, "roads")
    assert (block["min_zoom"], block["max_zoom"], block["west"]) == (0, 14, 11.25)
    assert _check(conn, "roads") == ("passed", "ok")
    assert _import(conn, "roads")["confirmed_at"] is not None, "the worker may extend the files"
    assert second.imports["confirmed"] == 1 and second.imports["taken"] == 1
    assert second.decision == "pending" and second.file, "the first stack is the trial"
    sample = {row["dataset_id"]: row["check"] for row in second.sample}
    assert sample.get("roads", {"outcome": "passed"})["outcome"] == "passed"
    assert "Vektor-Importe" in summary_text(second) and run_numbers(second)["imports"]["taken"] == 1


def test_a_new_version_at_the_source_asks_again_and_the_block_keeps_the_old_one(
    conn: psycopg.Connection, tmp_path: Path
) -> None:
    _entry(conn, "roads")
    files = _Files()
    _run(conn, tmp_path, files)
    old = _block(conn, "roads")["version"]
    _worker_done(conn, "roads")
    _run(conn, tmp_path, files)
    conn.execute("UPDATE public.earthx_display_check SET checked_at = checked_at - interval '40 days'")
    files.etag = '"a2"'
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()")
    # A new version replaces a request at most once a week (a download that dates itself now would ask every run).
    assert _run(conn, tmp_path, files).imports["requested"] == 0
    conn.execute("UPDATE public.earthx_display_import SET checked_at = checked_at - interval '8 days'")
    conn.execute("UPDATE public.earthx_display_check SET checked_at = checked_at - interval '40 days'")
    third = _run(conn, tmp_path, files)
    assert third.imports["requested"] == 1
    request = _import(conn, "roads")
    assert request["status"] == "queued" and request["version"] != old
    assert _block(conn, "roads")["version"] == old, "the old files serve until the new import passed"
    assert _check(conn, "roads") == ("unchecked", "import_pending")


@pytest.mark.parametrize(
    ("worker", "verdict"),
    [
        (lambda conn: _worker_failed(conn, "roads", "redirect_offhost"), ("failed", "redirect_offhost")),
        (lambda conn: _worker_failed(conn, "roads", "layers_many"), ("failed", "layers_many")),
        (lambda conn: _worker_done(conn, "roads", outcome="failed", check_reason="empty"), ("failed", "empty")),
        (lambda conn: _worker_done(conn, "roads", bounds=(5.0, 40.0, 6.0, 41.0)), ("failed", "outside_extent")),
    ],
)
def test_what_the_import_found_is_the_verdict(conn: psycopg.Connection, tmp_path: Path, worker, verdict) -> None:
    _entry(conn, "roads")
    files = _Files()
    _run(conn, tmp_path, files)
    worker(conn)
    run = _run(conn, tmp_path, files)
    assert _check(conn, "roads") == verdict
    assert run.decision is None, "nothing that failed is stacked"
    assert ("vector-file", *verdict) in run.checked


@pytest.mark.parametrize(
    ("files", "note"),
    [
        (_Files(content_type="text/html; charset=utf-8"), "landing_page"),
        (_Files(length=2 * 1024**3), "too_large"),
        (_Files(status=404), "http_404"),
    ],
)
def test_a_head_that_shows_no_file_is_a_note_and_no_request(
    conn: psycopg.Connection, tmp_path: Path, files: _Files, note: str
) -> None:
    _entry(conn, "roads")
    run = _run(conn, tmp_path, files)
    assert run.notes[("vector-file", note)] == 1
    assert conn.execute("SELECT count(*) FROM public.earthx_display_import").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM public.earthx_listed_display").fetchone()[0] == 0


def test_the_details_of_a_failed_import_are_counted_like_those_of_a_note(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "roads")
    files = _Files()
    _run(conn, tmp_path, files)
    _worker_failed(conn, "roads", "zip_none", ["ext:.xtf", "dir:yes"])
    run = _run(conn, tmp_path, files)
    assert run.note_details[("vector-file", "zip_none", "ext:.xtf")] == 1
    assert run.note_details[("vector-file", "zip_none", "dir:yes")] == 1


def test_k5_gets_no_vector_block(conn: psycopg.Connection, tmp_path: Path) -> None:
    """adr/0039 F9: a licence without derivatives shows only an unchanged map image."""
    _entry(conn, "roads", licence="lic-k5")
    _run(conn, tmp_path, _Files())
    assert conn.execute("SELECT count(*) FROM public.earthx_display_import").fetchone()[0] == 0


def test_a_request_keeps_confirms_or_starts_again(conn: psycopg.Connection) -> None:
    insert_row(conn, "roads")
    ask = dict(profile="vector-file", source="https://data.example.org/r.zip", host="data.example.org")
    assert request_import(conn, "roads", version="aaaa1111", **ask) == "requested"
    assert request_import(conn, "roads", version="aaaa1111", **ask) == "kept"
    conn.execute("UPDATE public.earthx_display_import SET status = 'running', attempts = 1, worker = 'w',"
                 " lease_until = now() + interval '1 minute', claim = gen_random_uuid()")
    assert request_import(conn, "roads", version="aaaa1111", **ask) == "kept"
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "kept", "not twice in a week"
    conn.execute("UPDATE public.earthx_display_import SET requested_at = now() - interval '8 days'")
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "requested", "a new version takes the row"
    row = _import(conn, "roads")
    assert (row["status"], row["attempts"], row["worker"], row["claim"]) == ("queued", 0, None, None)
    _worker_done(conn, "roads")
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "confirmed"
    conn.execute("UPDATE public.earthx_display_import SET status = 'expired'")
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "requested"
    _worker_failed(conn, "roads", "zip_many")
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "kept"
    _worker_failed(conn, "roads", "memory_limit")
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "kept", "a failure of the run waits retry_days"
    conn.execute("UPDATE public.earthx_display_import SET updated_at = now() - interval '8 days'")
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "requested"


def test_waiting_imports_do_not_guard_their_host(conn: psycopg.Connection, tmp_path: Path) -> None:
    """Review of A4: our backlog is no failure of the host; the passed ones of the same host are stacked."""
    for index in range(25):
        _entry(conn, f"roads-{index:02d}")
    files = _Files()
    _run(conn, tmp_path, files)
    for index in range(10):
        _worker_done(conn, f"roads-{index:02d}")
    run = _run(conn, tmp_path, files)
    assert not [group for group in run.groups if group.guarded]
    assert sum(run.stack.values()) == 10
    assert not [key for key in run.missed if key[2] == "import_pending"]


def test_a_new_version_of_a_visible_block_keeps_its_stack_and_licence(conn: psycopg.Connection, tmp_path: Path) -> None:
    """Review of A4 (adr/0039 §8.4: a new version needs no new approval): Otto's revoked_on and a change of licence
    must still reach the block after its version changed."""
    _entry(conn, "roads")
    files = _Files()
    _run(conn, tmp_path, files)
    _worker_done(conn, "roads")
    _run(conn, tmp_path, files)
    batch = conn.execute("SELECT batch FROM public.earthx_display_check WHERE dataset_id = 'roads'").fetchone()[0]
    assert batch is not None
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()")
    files.etag = '"a2"'
    conn.execute("UPDATE public.earthx_display_import SET checked_at = checked_at - interval '25 days'")
    _run(conn, tmp_path, files)
    new = _import(conn, "roads")["version"]
    _worker_done(conn, "roads")
    _run(conn, tmp_path, files)
    assert _block(conn, "roads")["version"] == new and _block(conn, "roads")["state"] == "display_visible"
    row = conn.execute("SELECT version, batch, outcome FROM public.earthx_display_check WHERE dataset_id = 'roads'"
                       ).fetchone()
    assert row == (new, batch, "passed")
    _run(conn, tmp_path, files)
    assert conn.execute("SELECT batch FROM public.earthx_display_check WHERE dataset_id = 'roads'").fetchone()[0] == batch


def test_a_visible_block_is_confirmed_before_its_files_run_out(conn: psycopg.Connection, tmp_path: Path) -> None:
    """Review of A4: files live 30 days; the rotation of 30 days would always come too late."""
    _entry(conn, "roads")
    files = _Files()
    _run(conn, tmp_path, files)
    _worker_done(conn, "roads")
    _run(conn, tmp_path, files)
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = now()")
    conn.execute("UPDATE public.earthx_display_import SET checked_at = now() - interval '21 days', confirmed_at = NULL")
    before = len(files.asked)
    run = _run(conn, tmp_path, files)
    assert len(files.asked) == before + 1 and run.imports["confirmed"] == 1
    assert _import(conn, "roads")["confirmed_at"] is not None


def test_a_dry_run_leaves_no_request(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "roads")
    run_display(conn, rules=RULES, profiles=PROFILES, terms=TERMS, blocked=(), steering=Steering(), hosts={},
                approvals=tmp_path, day=DAY, dry_run=True, open_gateway=_open(_Files()))
    assert conn.execute("SELECT count(*) FROM public.earthx_display_import").fetchone()[0] == 0


def test_a_waiting_import_is_not_asked_again(conn: psycopg.Connection, tmp_path: Path) -> None:
    _entry(conn, "roads")
    files = _Files()
    _run(conn, tmp_path, files)
    asked = len(files.asked)
    _run(conn, tmp_path, files)
    assert len(files.asked) == asked, "no HEAD while the import of the block's version waits"
    assert _check(conn, "roads") == ("unchecked", "import_pending")


def _blocks(conn: psycopg.Connection, dataset_id: str) -> dict[str, tuple[str, str | None, bool]]:
    rows = conn.execute("SELECT art, state, version, approved_on IS NOT NULL FROM public.earthx_listed_display"
                        " WHERE dataset_id = %s", (dataset_id,)).fetchall()
    return {art: (state, version, approved) for art, state, version, approved in rows}


def test_an_entry_with_a_map_block_gets_its_vector_as_a_second_block_and_the_map_block_stays(
    conn: psycopg.Connection, tmp_path: Path
) -> None:
    """A23 (Otto, 17.12.2026, A4b F12 = 2): the image of an entry does not keep its vector out. While ``show_wms`` is
    off the WMS block is not asked, not checked and not changed. On the keys of migration A23b."""
    widen(conn)
    _entry(conn, "roads")
    wms_block(conn, "roads", kind="map_wms")
    before = _blocks(conn, "roads")["map"]
    quiet = replace(RULES, show_wms=False)
    files = _Files()

    def run():
        return run_display(conn, rules=quiet, profiles=PROFILES, terms=TERMS, blocked=(), steering=Steering(), hosts={},
                           approvals=tmp_path, day=DAY, dry_run=False, open_gateway=_open(files))

    first = run()
    assert first.imports["requested"] == 1 and first.blocks_made["vector-file"] == 1
    blocks = _blocks(conn, "roads")
    assert set(blocks) == {"map", "vector"} and blocks["map"] == before and blocks["vector"][0] == "display_review"
    assert conn.execute("SELECT art, outcome, reason FROM public.earthx_display_check").fetchall() == [
        ("vector", "unchecked", "import_pending")]
    assert {host for _, host in files.asked} == {"data.example.org"}, "the WMS host was not asked"

    _worker_done(conn, "roads")
    second = run()
    assert second.decision == "pending" and second.imports["taken"] == 1
    assert conn.execute("SELECT art, outcome FROM public.earthx_display_check").fetchall() == [("vector", "passed")]
    assert _blocks(conn, "roads")["map"] == before, "the WMS block is as it was"
    assert [(row["dataset_id"], row["profile"]) for row in second.sample] == [("roads", "vector-file")]


def test_while_the_old_keys_stand_a_map_block_still_holds_its_entry_and_the_run_asks_for_no_vector(
    conn: psycopg.Connection, tmp_path: Path
) -> None:
    """Before migration A23b the database refuses a second block: the run does not plan one (A23 F4)."""
    _entry(conn, "roads")
    wms_block(conn, "roads", kind="map_wms")
    files = _Files()
    result = run_display(conn, rules=replace(RULES, show_wms=False), profiles=PROFILES, terms=TERMS, blocked=(),
                         steering=Steering(), hosts={}, approvals=tmp_path, day=DAY, dry_run=False,
                         open_gateway=_open(files))
    assert result.imports["requested"] == 0 and not files.asked
    assert set(_blocks(conn, "roads")) == {"map"}
