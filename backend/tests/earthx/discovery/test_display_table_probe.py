"""The probe of a table of a statistics office: one ``HEAD`` (A21c; plan §8.2, F32 = 1). Addresses lie under
``example.org``; no source is asked."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import pytest

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_profiles import read_display_profiles
from earthx.discovery import display_run
from earthx.discovery.display_fetch import Answer, Unanswered
from earthx.discovery.display_probe import (
    PROBES,
    Draft,
    Note,
    judge_table_head,
    probe_table_file,
    table_version,
    vector_version,
)
from earthx.discovery.display_queue import DisplayCandidate, ListedRow

PROFILE = read_display_profiles()["table-file"]
HREF = "https://stat.example.org/tables/t1.csv"
LIMIT = PROFILE.max_bytes


def _probe(status: int = 200, content_type: str | None = "text/csv", headers: dict | None = None):
    asked: list[tuple[str, bool]] = []

    async def fetch(url: str, *, head: bool = False, **_: object) -> Answer:
        asked.append((url, head))
        return Answer(status, content_type, b"", headers if headers is not None else {"ETag": '"x"'})

    return asyncio.run(probe_table_file({"href": f" {HREF} "}, PROFILE, fetch)), asked


def test_a_table_is_asked_with_one_head_and_becomes_a_table_block() -> None:
    found, asked = _probe(headers={"ETag": '"x"', "Content-Length": "1200"})
    assert asked == [(HREF, True)]
    assert isinstance(found, Draft)
    assert (found.address.kind, found.address.endpoint, found.address.legend) == (DisplayKind.TABLE, HREF, "style")
    assert found.address.version == vector_version(HREF, {"etag": '"x"', "content-length": "1200"})
    assert PROBES["table-file"] is probe_table_file


def test_a_server_without_head_or_marks_versions_the_table_by_its_address_and_the_month() -> None:
    """F35 (Otto, 20.12.2026): without HEAD, or without ETag, Last-Modified and size, the version is the address and the
    month, so the recheck imports such a table anew about every 30 days; a mark versions it by the mark (F32)."""
    december = table_version(HREF, {}, "2026-12")
    assert judge_table_head(HREF, 405, {"ETag": "y"}, None, LIMIT, "2026-12").address.version == december
    assert judge_table_head(HREF, 501, {}, None, LIMIT, "2026-12").address.version == december
    assert judge_table_head(HREF, 200, {}, "text/csv", LIMIT, "2026-12").address.version == december
    assert judge_table_head(HREF, 200, {}, "text/csv", LIMIT, "2027-01").address.version != december
    assert december != vector_version(HREF, {}), "not the version of a vector file by its address alone"
    marked = judge_table_head(HREF, 200, {"Last-Modified": "Mon"}, None, LIMIT, "2026-12").address.version
    assert marked == judge_table_head(HREF, 200, {"Last-Modified": "Mon"}, None, LIMIT, "2027-01").address.version
    assert marked == vector_version(HREF, {"last-modified": "Mon"}) != december
    for name in ("ETag", "Content-Length"):
        assert table_version(HREF, {name.lower(): "7"}, "2026-12") != december


def test_without_a_month_the_current_one_counts() -> None:
    from datetime import UTC, datetime

    now = datetime.now(UTC).strftime("%Y-%m")
    assert judge_table_head(HREF, 200, {}, "text/csv", LIMIT).address.version == table_version(HREF, {}, now)


@pytest.mark.parametrize(
    ("status", "content_type", "headers", "reason", "detail"),
    [
        (404, "text/html", {}, "http_404", ()),
        (403, None, {}, "http_403", ()),
        (200, "text/html; charset=utf-8", {}, "not_a_table", ("html",)),
        (200, None, {"content-type": "application/xhtml+xml"}, "not_a_table", ("html",)),
        (200, "application/pdf", {}, "not_a_table", ("pdf",)),
        (200, "text/csv", {"content-length": str(LIMIT + 1)}, "too_large", ()),
    ],
)
def test_what_is_no_table_or_too_large_is_a_note(
    status: int, content_type: str | None, headers: dict, reason: str, detail: tuple[str, ...]
) -> None:
    found = judge_table_head(HREF, status, headers, content_type, LIMIT)
    assert isinstance(found, Note) and (found.reason, found.detail) == (reason, detail)


@pytest.mark.parametrize(
    "headers",
    [
        {"content-length": str(LIMIT)},
        # The size of a packed answer is not that of the table; nonsense is no size.
        {"content-length": str(LIMIT * 4), "content-encoding": "gzip"},
        {"content-length": "many"},
        {"content-length": "-5"},
    ],
)
def test_a_size_within_the_limit_or_none_known_still_goes(headers: dict) -> None:
    assert isinstance(judge_table_head(HREF, 200, headers, "application/octet-stream", LIMIT), Draft)


def test_a_host_that_does_not_answer_is_left_to_the_step() -> None:
    async def fetch(url: str, **_: object) -> Answer:
        raise Unanswered("host_resting")

    with pytest.raises(Unanswered):
        asyncio.run(probe_table_file({"href": HREF}, PROFILE, fetch))


def _bound_of(profiles: list[str]) -> int:
    """The byte bound of the gateway of a run whose due candidates have ``profiles``."""
    every = read_display_profiles()
    bounds: list[int] = []

    @asynccontextmanager
    async def open_gateway(policy):  # type: ignore[no-untyped-def]
        bounds.append(policy.max_response_bytes)
        raise RuntimeError("only the policy is wanted")
        yield  # pragma: no cover

    due = [DisplayCandidate(ListedRow(f"src.{n}", "src", str(n), None, None, None, None, None, ()), every[name], "K1",
                            resource={"href": f"https://stat.example.org/{n}"}) for n, name in enumerate(profiles)]
    with pytest.raises(RuntimeError):
        asyncio.run(display_run._probe_all(due, open_gateway, {}, float("inf"), lambda: 0.0, 1.0))
    return bounds[0]


def test_a_table_does_not_raise_the_byte_bound_of_the_other_probes() -> None:
    # The table is asked by HEAD alone: its 50 MB weigh Content-Length, never what the gateway reads for a map.
    smaller = read_display_profiles()["map-wms"].max_bytes
    assert smaller < LIMIT
    assert _bound_of(["map-wms", "table-file"]) == smaller
    assert _bound_of(["table-file"]) == LIMIT
