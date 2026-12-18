"""The probe and the verdict of a vector file in the display step (adr/0039 §5.4, §8.4; A4 plan §3.1, §6)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_checks import DueBlock
from earthx.catalog.display_imports import ImportRow
from earthx.catalog.display_profiles import read_display_profiles
from earthx.catalog.display_tiles import BlockAddress
from earthx.discovery.display_fetch import Answer, Unanswered
from earthx.discovery.display_probe import MAX_SOURCE_BYTES, Draft, Note, probe_vector_file, vector_version
from earthx.discovery.display_vector import (
    MIN_SHARE_INSIDE,
    PageBudget,
    head_vectors,
    needs_head,
    renewed_version,
    service_fassung,
    share_inside,
    vector_verdict,
)

PROFILE = read_display_profiles()["vector-file"]
HREF = "https://data.example.org/files/roads.zip"
BOX = (11.0, 48.0, 12.0, 49.0)


def _probe(status: int = 200, headers: dict | None = None, content_type: str | None = "application/zip"):
    asked: list[tuple[str, bool]] = []

    async def fetch(url: str, *, head: bool = False) -> Answer:
        asked.append((url, head))
        return Answer(status, content_type, b"", headers if headers is not None else {"ETag": '"x"'})

    return asyncio.run(probe_vector_file({"href": f"  {HREF} "}, PROFILE, fetch)), asked


def test_a_file_is_asked_with_a_head_and_becomes_a_vector_block() -> None:
    found, asked = _probe(headers={"ETag": '"x"', "Content-Length": "12"})
    assert asked == [(HREF, True)]
    assert isinstance(found, Draft)
    assert (found.address.kind, found.address.endpoint, found.address.legend) == (DisplayKind.VECTOR, HREF, "style")
    assert found.address.version == vector_version(HREF, {"etag": '"x"', "content-length": "12"})


def test_the_version_follows_etag_date_size_and_address() -> None:
    base = vector_version(HREF, {"etag": "a"})
    assert len(base) == 16 and base.isalnum() and base == base.lower()
    assert base != vector_version(HREF, {"etag": "b"}) != vector_version(HREF + "?x", {"etag": "a"})
    assert vector_version(HREF, {"etag": "a", "last-modified": "Mon"}) != base


@pytest.mark.parametrize(
    ("status", "headers", "content_type", "note"),
    [
        (200, {"Content-Type": "text/html"}, None, "landing_page"),
        (200, {}, "application/xhtml+xml; charset=utf-8", "landing_page"),
        (200, {"Content-Length": str(MAX_SOURCE_BYTES + 1)}, "application/zip", "too_large"),
        (404, {}, None, "http_404"),
        (403, {}, None, "http_403"),
    ],
)
def test_a_head_that_shows_no_file_to_import_is_a_note(status, headers, content_type, note) -> None:
    found, _ = _probe(status, headers, content_type)
    assert found == Note(note)


def test_a_server_without_head_versions_by_the_address() -> None:
    found, _ = _probe(405, {"ETag": "ignored"})
    assert isinstance(found, Draft) and found.address.version == vector_version(HREF, {})


def test_no_answer_is_raised_for_the_run() -> None:
    async def fetch(url: str, *, head: bool = False) -> Answer:
        raise Unanswered("host_resting")

    with pytest.raises(Unanswered):
        asyncio.run(probe_vector_file({"href": HREF}, PROFILE, fetch))


@pytest.mark.parametrize(
    ("data", "share"),
    [
        ((11.2, 48.2, 11.8, 48.8), 1.0),
        ((10.95, 48.0, 12.05, 49.0), 1.0),  # within the 10 % growth
        ((12.0, 48.0, 14.0, 49.0), 0.05),
        ((20.0, 40.0, 21.0, 41.0), 0.0),
        ((11.5, 48.5, 11.5, 48.5), 1.0),  # a point inside
        ((30.0, 48.5, 30.0, 48.5), 0.0),
        ((170.0, 48.0, -170.0, 49.0), 1.0),  # across the antimeridian: not compared
    ],
)
def test_the_share_of_the_data_inside_the_grown_extent(data, share) -> None:
    assert share_inside(data, BOX) == pytest.approx(share, abs=1e-9)


def _block(bounds=BOX, version: str = "aaaa1111") -> DueBlock:
    address = BlockAddress(DisplayKind.VECTOR, HREF, version, legend="style")
    return DueBlock("roads", "src-1", "vector-file", address, bounds, "display_review")


def _row(**values) -> ImportRow:
    row = dict(version="aaaa1111", status="done", reason=None, outcome="passed", check_reason="ok",
               bounds=(11.2, 48.2, 11.8, 48.8), min_zoom=0, max_zoom=14)
    return ImportRow(**{**row, **values})


FOUND = Draft(BlockAddress(DisplayKind.VECTOR, HREF, "aaaa1111", legend="style"))


@pytest.mark.parametrize(
    ("found", "row", "outcome", "reason", "action"),
    [
        (Note("host_resting"), None, "unchecked", "host_resting", "none"),
        (Note("http_503"), None, "unchecked", "http_503", "none"),
        (Note("http_404"), _row(), "failed", "http_404", "none"),
        (Note("landing_page"), _row(), "failed", "landing_page", "none"),
        (FOUND, None, "unchecked", "import_pending", "request"),
        (FOUND, _row(version="bbbb2222"), "unchecked", "import_pending", "request"),
        (FOUND, _row(status="expired"), "unchecked", "import_pending", "request"),
        (FOUND, _row(status="queued", outcome=None, check_reason=None), "unchecked", "import_pending", "none"),
        (FOUND, _row(status="running", outcome=None, check_reason=None), "unchecked", "import_pending", "none"),
        (FOUND, _row(status="failed", reason="redirect_offhost"), "failed", "redirect_offhost", "none"),
        (FOUND, _row(outcome="failed", check_reason="empty"), "failed", "empty", "none"),
        (FOUND, _row(status="failed", reason="memory_limit"), "unchecked", "memory_limit", "request"),
        (FOUND, _row(status="failed", reason="lease_lost"), "unchecked", "lease_lost", "request"),
        (Note("redirect_offhost"), _row(), "failed", "redirect_offhost", "none"),
        (Note("gateway"), _row(), "unchecked", "gateway", "none"),
        (FOUND, _row(bounds=(30.0, 10.0, 31.0, 11.0)), "failed", "outside_extent", "confirm"),
        (FOUND, _row(), "passed", "ok", "take"),
    ],
)
def test_the_verdict_and_what_the_step_does_with_the_import(found, row, outcome, reason, action) -> None:
    verdict, done = vector_verdict(_block(), found, row)
    assert (verdict.outcome, verdict.reason, done) == (outcome, reason, action)


def test_a_pass_keeps_its_margin_and_a_block_without_extent_takes_the_data_first() -> None:
    verdict, _ = vector_verdict(_block(), FOUND, _row())
    assert verdict.margin == pytest.approx(1.0 - MIN_SHARE_INSIDE)
    verdict, action = vector_verdict(_block(bounds=None), FOUND, _row())
    assert (verdict.outcome, verdict.reason, action) == ("unchecked", "extent_pending", "take")


def test_a_block_that_knows_its_data_but_the_entry_no_extent_is_a_note_not_a_wait_for_ever() -> None:
    """Review of A4: `extent_pending` once; after that abort rule 17 counts."""
    block = _block(bounds=None)
    block = DueBlock(block.dataset_id, block.source_id, block.profile,
                     BlockAddress(DisplayKind.VECTOR, HREF, "aaaa1111", legend="style", bounds=(11.2, 48.2, 11.8, 48.8)),
                     None, "display_review")
    verdict, action = vector_verdict(block, FOUND, _row())
    assert (verdict.outcome, verdict.reason, action) == ("noted", "no_extent", "none")


def test_a_point_footprint_counts_with_a_least_size() -> None:
    """Review of A4: data around a town whose footprint is a point lie where the entry lies."""
    assert share_inside((11.48, 48.48, 11.52, 48.52), (11.5, 48.5, 11.5, 48.5)) == pytest.approx(1.0)
    assert share_inside((13.0, 48.48, 13.1, 48.52), (11.5, 48.5, 11.5, 48.5)) == 0.0


def test_no_head_while_the_import_of_the_blocks_version_waits_or_runs() -> None:
    assert not needs_head(_block(), _row(status="queued", outcome=None, check_reason=None))
    assert not needs_head(_block(), _row(status="running", outcome=None, check_reason=None))
    assert needs_head(_block(), _row(status="queued", version="bbbb2222", outcome=None, check_reason=None))
    assert needs_head(_block(), _row()) and needs_head(_block(), None)


# --- Feature services (A4b) ------------------------------------------------------------------------------------------


def test_the_budget_takes_pages_per_host_and_the_first_import_of_a_host_always_fits() -> None:
    budget = PageBudget(10)
    assert budget.refuses("a.example.org", 25) is None
    assert budget.refuses("a.example.org", 1) == "pages_held"
    assert budget.refuses("b.example.org", 6) is None
    assert budget.refuses("b.example.org", 4) is None
    assert budget.refuses("b.example.org", 1) == "pages_held"


def test_hosts_that_share_an_address_take_one_import_per_address_and_run() -> None:
    # F13 (Otto, 17.12.2026), option 3: the first import of the address fits, every other one of its hosts waits.
    budget = PageBudget(10, {"a.example.org": "one", "b.example.org": "one", "c.example.org": "two"})
    assert budget.refuses("a.example.org", 1) is None
    assert budget.refuses("b.example.org", 1) == "address_shared"
    assert budget.refuses("a.example.org", 1) == "address_shared", "also another import of the same host"
    assert budget.refuses("c.example.org", 1) is None, "another address has its own import"
    assert budget.refuses("d.example.org", 1) is None and budget.refuses("d.example.org", 1) is None, "alone: no limit"


def test_an_address_found_later_holds_its_second_host_from_then_on() -> None:
    budget = PageBudget(10)
    assert budget.refuses("a.example.org", 1) is None
    budget.share({"a.example.org": "one", "b.example.org": "one"})
    assert budget.refuses("b.example.org", 1) is None, "the import a took before it was known to share is not counted"
    assert budget.refuses("a.example.org", 1) == "address_shared"


def test_an_import_held_for_its_pages_or_its_spacing_does_not_use_up_the_address() -> None:
    budget = PageBudget(2, {"a.example.org": "one", "b.example.org": "one", "slow.example.org": "one"},
                        slower=frozenset({"slow.example.org"}))
    assert budget.refuses("slow.example.org", 1) == "host_interval"
    assert budget.refuses("a.example.org", 5) is None
    assert budget.refuses("b.example.org", 1) == "address_shared"


def test_a_service_block_is_probed_as_a_service_and_a_block_of_an_unknown_profile_waits() -> None:
    profiles = read_display_profiles()
    service = DueBlock("lakes", "src-1", "vector-service",
                       BlockAddress(DisplayKind.VECTOR, "https://wfs.example.org/wfs?SERVICE=WFS&REQUEST=GetFeature"
                                    "&TYPENAMES=seen", "aaaa1111", legend="style"), BOX, "display_review")
    unknown = DueBlock("other", "src-1", "vector-lost", service.address, BOX, "display_review")
    asked: list[tuple[str, bool, str | None]] = []

    async def fetch(url: str, *, head: bool = False, first: int | None = None, accept: str | None = None) -> Answer:
        asked.append((url, head, accept))
        return Answer(503, None, b"")

    found = asyncio.run(head_vectors([service, unknown], {"vector-service": profiles["vector-service"]}, fetch,
                                     deadline=float("inf"), clock=lambda: 0.0, crawl_delay=lambda host: 0.0,
                                     max_crawl_delay=1.0, parallel=2))
    assert set(found) == {"lakes"} and found["lakes"] == Note("capabilities_http")
    assert len(asked) == 1 and not asked[0][1] and asked[0][2] is not None
    assert "REQUEST=GetCapabilities" in asked[0][0]


def test_hosts_that_ask_for_more_than_the_workers_spacing_hold_their_service_imports() -> None:
    from earthx.catalog.hosts import HostLimit
    from earthx.discovery.display_vector import WORKER_SPACING_S, slower_hosts
    from earthx.jobs.display_import import SPACING_S

    assert WORKER_SPACING_S == SPACING_S
    hosts = {"slow.example.org": HostLimit(1, 16.0, "rule"), "one.example.org": HostLimit(1, 1.0, "rule"),
             "free.example.org": HostLimit(2, None, "rule")}
    slower = slower_hosts(hosts)
    assert slower == frozenset({"slow.example.org"})
    budget = PageBudget(10, slower=slower)
    assert budget.refuses("slow.example.org", 1) == "host_interval"
    assert budget.refuses("one.example.org", 1) is None


# --- The longest age of a feature service's import (A4b F6) ----------------------------------------------------------

NOW = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)
SERVICE_HREF = "https://wfs.example.org/wfs?SERVICE=WFS&REQUEST=GetFeature&TYPENAMES=seen"
FASSUNG = "0123456789abcdef"


def _service_block(version: str = FASSUNG) -> DueBlock:
    address = BlockAddress(DisplayKind.VECTOR, SERVICE_HREF, version, legend="style", bounds=(11.2, 48.2, 11.8, 48.8))
    return DueBlock("seen", "src-1", "vector-service", address, BOX, "display_visible")


def _service_row(age_days: float, version: str = FASSUNG, **values) -> ImportRow:
    return _row(version=version, **{"requested_at": NOW - timedelta(days=age_days), **values})


SERVICE_FOUND = Draft(BlockAddress(DisplayKind.VECTOR, SERVICE_HREF, FASSUNG, legend="style"))


@pytest.mark.parametrize(
    ("age_days", "action"),
    [(10, "take"), (180, "take"), (180.1, "renew"), (400, "renew")],
)
def test_a_service_import_older_than_the_longest_age_is_made_anew_also_with_the_same_version(age_days, action) -> None:
    verdict, done = vector_verdict(_service_block(), SERVICE_FOUND, _service_row(age_days), max_age_days=180, now=NOW)
    assert done == action
    assert (verdict.outcome, verdict.reason) == (("unchecked", "import_pending") if action == "renew" else ("passed", "ok"))


def test_a_service_block_renews_from_a_renewed_version_too_and_a_changed_description_is_a_new_version() -> None:
    renewed = f"{FASSUNG}r2"
    verdict, action = vector_verdict(_service_block(renewed), SERVICE_FOUND, _service_row(200, renewed),
                                     max_age_days=180, now=NOW)
    assert action == "renew"
    changed = Draft(BlockAddress(DisplayKind.VECTOR, SERVICE_HREF, "fedcba9876543210", legend="style"))
    assert vector_verdict(_service_block(renewed), changed, _service_row(10, renewed),
                          max_age_days=180, now=NOW)[1] == "request"
    assert vector_verdict(_service_block(renewed), SERVICE_FOUND, _service_row(10, renewed),
                          max_age_days=180, now=NOW)[1] == "take", "the mark of a renewal is not a new version"


@pytest.mark.parametrize(
    "case",
    [
        "no limit given", "no clock", "an import that was never requested", "a failed check", "a block on older files",
        "a file, not a service", "a failed import", "an import that runs", "expired files",
    ],
)
def test_nothing_is_renewed_where_the_age_does_not_say_so(case: str) -> None:
    block, row, found, kwargs = _service_block(), _service_row(400), SERVICE_FOUND, {"max_age_days": 180, "now": NOW}
    if case == "no limit given":
        kwargs["max_age_days"] = None
    elif case == "no clock":
        kwargs["now"] = None
    elif case == "an import that was never requested":
        row = _service_row(400, requested_at=None)
    elif case == "a failed check":
        row = _service_row(400, outcome="failed", check_reason="empty")
    elif case == "a block on older files":
        block = _service_block("aaaaaaaaaaaaaaaa")
    elif case == "a file, not a service":
        block = _block(bounds=BOX, version="aaaa1111")
        row, found = _row(requested_at=NOW - timedelta(days=400)), FOUND
    elif case == "a failed import":
        row = _service_row(400, status="failed", reason="http_404")
    elif case == "an import that runs":
        row = _service_row(400, status="running", outcome=None, check_reason=None)
    else:
        row = _service_row(400, status="expired")
    _, action = vector_verdict(block, found, row, **kwargs)
    assert action != "renew"


@pytest.mark.parametrize(
    ("version", "renewed"),
    [(FASSUNG, f"{FASSUNG}r1"), (f"{FASSUNG}r1", f"{FASSUNG}r2"), (f"{FASSUNG}r9", f"{FASSUNG}r10"),
     (f"{FASSUNG}rx", f"{FASSUNG}r1"), (f"{FASSUNG}r", f"{FASSUNG}r1")],
)
def test_a_renewed_version_counts_the_renewals_and_keeps_the_description(version: str, renewed: str) -> None:
    assert renewed_version(version) == renewed and service_fassung(renewed) == FASSUNG
    import re
    assert re.fullmatch(r"[a-z0-9]{4,64}", renewed), "the table of the imports takes it"
