"""T-C: vector files through the display step (adr/0039 §5.2, §8.4; A4 plan §3, F3).

The step probes a file with a ``HEAD``, writes the block and the request of its import, and later takes the import's
result as the verdict. The worker is played by the test, which writes the row of the import as the worker would. The
gateway is faked; addresses lie under ``example.org``.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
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
from tests.integration.listed_rows import insert_row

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


def _worker_failed(conn: psycopg.Connection, dataset_id: str, code: str) -> None:
    conn.execute("UPDATE public.earthx_display_import SET status = 'failed', reason = %s WHERE dataset_id = %s",
                 (code, dataset_id))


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
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "requested", "a new version takes the row"
    row = _import(conn, "roads")
    assert (row["status"], row["attempts"], row["worker"], row["claim"]) == ("queued", 0, None, None)
    _worker_done(conn, "roads")
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "confirmed"
    conn.execute("UPDATE public.earthx_display_import SET status = 'expired'")
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "requested"
    _worker_failed(conn, "roads", "zip_many")
    assert request_import(conn, "roads", version="bbbb2222", **ask) == "kept"
