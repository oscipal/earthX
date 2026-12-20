"""The probe of a table of a statistics office: one ``HEAD`` (A21c; plan §8.2, F32 = 1). Addresses lie under
``example.org``; no source is asked."""

from __future__ import annotations

import asyncio

import pytest

from earthx.catalog.display import DisplayKind
from earthx.catalog.display_profiles import read_display_profiles
from earthx.discovery.display_fetch import Answer, Unanswered
from earthx.discovery.display_probe import PROBES, Draft, Note, judge_table_head, probe_table_file, vector_version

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


def test_a_server_without_head_or_marks_versions_the_table_by_its_address() -> None:
    by_address = vector_version(HREF, {})
    assert judge_table_head(HREF, 405, {"ETag": "y"}, None, LIMIT).address.version == by_address
    assert judge_table_head(HREF, 501, {}, None, LIMIT).address.version == by_address
    assert judge_table_head(HREF, 200, {}, "text/csv", LIMIT).address.version == by_address
    # A mark changes the version: the recheck can tell a new table without reading it (Otto, 20.12.2026).
    assert judge_table_head(HREF, 200, {"Last-Modified": "Mon"}, None, LIMIT).address.version != by_address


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
