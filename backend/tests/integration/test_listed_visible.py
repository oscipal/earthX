"""T-C: only listed entries that can be shown are named (A22, adr/0039 §18, F1 = 1, F2 = 1).

The readers run on the rolled-back connections of the tests, with invented rows under ``example.org`` and a made-up
licence catalogue, so that no grade of Otto's changes what these tests expect. Nothing is committed, nothing goes out.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import date

import psycopg
import pytest

from earthx.catalog import listed_shown as listed_shown_module
from earthx.catalog.display import DisplayKind
from earthx.catalog.listed import HAND_SOURCE, BlockReason, BlockRule, BlockScope
from earthx.catalog.listed_search import (
    Gone,
    ListedFilter,
    count_listed,
    listed_documents,
    listed_entry,
    listed_page,
)
from earthx.catalog.listed_shown import ListedShown, listed_shown
from earthx.catalog.listed_store import apply_blocklist
from earthx.catalog.search import Kept, search_datasets
from earthx.catalog.search_index import write_listed_search_index
from tests.integration.display_rows import OFF, TERMS, area_of, block, entry, raster_ready, shown
from tests.integration.listed_rows import AsyncFace, insert_row

RULES = replace(OFF, listed_visible="displayable", show_wms=False)
BLOCKED = frozenset({"blocked.example.org"})
SHOWN = ("vector-file", "vector-two")
HIDDEN = (
    "raster-file",
    "not-checked",
    "in-review",
    "check-failed",
    "hidden-licence",
    "blocked-host",
    "wms-service",
    "other-licence",
)
BAVARIA = area_of(11.2, 48.2, 11.6, 48.4)


@pytest.fixture
def conn(conn: psycopg.Connection) -> psycopg.Connection:
    """The rolled-back connection without the listed entries a ``catalog-load`` of another test committed (the hand
    entries of ``backend/catalog/listed/``): these tests compare whole lists. Taken out inside the transaction only."""
    conn.execute("DELETE FROM public.earthx_listed_entry")
    return conn


def _shown(**values: object) -> ListedShown:
    found = listed_shown(TERMS, replace(RULES, **values), BLOCKED)
    assert found is not None
    return found


def _rows(conn: psycopg.Connection) -> None:
    """Two entries that can be shown and, one for each way out, entries that cannot."""
    shown(conn, "vector-two", kind="vector", bounds=None, host="files.example.org")
    shown(conn, "raster-file", kind="raster", host="files.example.org")
    shown(conn, "vector-file", kind="vector", bounds=None)
    entry(conn, "not-checked", title="Entry not-checked")
    shown(conn, "in-review", state="display_review", approved=False)
    shown(conn, "check-failed", state="display_hidden", approved=False)
    shown(conn, "hidden-licence", licence="lic-k6")
    shown(conn, "blocked-host", host="blocked.example.org", kind="raster")
    shown(conn, "wms-service", kind="map_wms")
    shown(conn, "other-licence", licence="lic-unknown")


def _page(conn: psycopg.Connection, shown_: ListedShown | None, **where: object) -> list[str]:
    rows = asyncio.run(listed_page(AsyncFace(conn), ListedFilter(shown=shown_, **where), after=None, limit=100))
    return [row.dataset_id for row in rows]


def _count(conn: psycopg.Connection, shown_: ListedShown | None, **where: object) -> int:
    return asyncio.run(count_listed(AsyncFace(conn), ListedFilter(shown=shown_, **where), cap=1000))


def test_the_catalogue_page_and_its_count_name_only_the_entries_with_a_block_that_can_be_served(conn):
    _rows(conn)
    found = _shown()
    assert sorted(_page(conn, found)) == ["vector-file", "vector-two"]
    assert _count(conn, found) == 2


def test_listed_visible_all_names_every_published_entry_as_before(conn):
    _rows(conn)
    assert listed_shown(TERMS, replace(RULES, listed_visible="all"), BLOCKED) is None
    assert sorted(_page(conn, None)) == sorted((*SHOWN, *HIDDEN))
    assert _count(conn, None) == len(SHOWN) + len(HIDDEN)


def test_a_wms_block_counts_once_wms_is_shown_and_not_while_it_is_off(conn):
    _rows(conn)
    assert "wms-service" not in _page(conn, _shown(show_wms=False))
    found = _page(conn, _shown(show_wms=True))
    assert "wms-service" in found and _count(conn, _shown(show_wms=True)) == len(found) == 3


def test_a_k4_entry_stays_named_until_there_is_a_paid_offer(conn):
    shown(conn, "noncommercial", licence="lic-k4")
    assert _page(conn, _shown(show_wms=True)) == ["noncommercial"]
    assert _page(conn, _shown(show_wms=True, paid_offer=True)) == []


def test_an_entry_appears_with_the_approval_of_its_block_and_goes_with_its_removal_without_a_hand(conn):
    entry(conn, "later", title="Entry later")
    found = _shown()
    assert _page(conn, found) == [] and _count(conn, found) == 0
    block(conn, "later", kind="vector", bounds=None, state="display_review", approved=False)
    assert _page(conn, found) == []
    conn.execute(
        "UPDATE public.earthx_listed_display SET state = 'display_visible', approved_on = current_date "
        "WHERE dataset_id = 'later'"
    )
    assert _page(conn, found) == ["later"] and _count(conn, found) == 1
    conn.execute(
        "UPDATE public.earthx_listed_display SET state = 'display_hidden', hidden_reason = 'check_failed' "
        "WHERE dataset_id = 'later'"
    )
    assert _page(conn, found) == []


def test_the_filters_of_the_catalogue_apply_within_the_entries_that_can_be_shown(conn):
    shown(conn, "munich", kind="vector", bounds=None, bbox=(11.3, 48.25, 11.4, 48.3))
    shown(conn, "elsewhere", kind="vector", bounds=None, bbox=(100.0, 10.0, 101.0, 11.0))
    entry(conn, "munich-no-block", bbox=(11.3, 48.25, 11.4, 48.3), title="Entry munich-no-block")
    found = _shown()
    assert _page(conn, found, area=BAVARIA) == ["munich"] and _count(conn, found, area=BAVARIA) == 1
    assert _page(conn, None, area=BAVARIA) == ["munich", "munich-no-block"]


def test_a_page_after_a_key_goes_on_among_the_entries_that_can_be_shown(conn):
    for name in ("a-one", "b-two", "c-three"):
        shown(conn, name, kind="vector", bounds=None)
    entry(conn, "b-skipped", title="Entry b-skipped")
    found = _shown()
    rows = asyncio.run(listed_page(AsyncFace(conn), ListedFilter(shown=found), after=("entry a-one", "a-one"), limit=1))
    assert [row.dataset_id for row in rows] == ["b-two"]


def test_the_documents_of_ids_leave_out_an_entry_that_cannot_be_shown(conn):
    _rows(conn)
    ids = [*SHOWN, "not-checked"]
    assert sorted(asyncio.run(listed_documents(AsyncFace(conn), ids, shown=_shown()))) == sorted(SHOWN)
    assert sorted(asyncio.run(listed_documents(AsyncFace(conn), ids))) == sorted(ids)


def test_one_entry_that_cannot_be_shown_is_no_entry_and_not_a_gone_one(conn):
    _rows(conn)
    found = _shown()
    assert isinstance(asyncio.run(listed_entry(AsyncFace(conn), "vector-file", shown=found)), dict)
    assert asyncio.run(listed_entry(AsyncFace(conn), "not-checked", shown=found)) is None
    assert isinstance(asyncio.run(listed_entry(AsyncFace(conn), "not-checked")), dict)


def test_a_tombstone_stays_gone_whatever_the_switch_says(conn):
    insert_row(conn, "removed", source_id=HAND_SOURCE)
    apply_blocklist(
        conn,
        [
            BlockRule(
                BlockScope.ENTRY, BlockReason.LEGAL, date(2026, 11, 1), source_id=HAND_SOURCE, source_key="removed"
            )
        ],
    )
    for found in (_shown(), None):
        answer = asyncio.run(listed_entry(AsyncFace(conn), "removed", shown=found))
        assert answer == Gone("legal")


def test_an_entry_that_is_not_published_is_not_named_either_way(conn):
    shown(conn, "in-review-entry", kind="vector", bounds=None)
    conn.execute("UPDATE public.earthx_listed_entry SET state = 'link_hidden' WHERE dataset_id = 'in-review-entry'")
    assert _page(conn, _shown()) == [] and _page(conn, None) == []
    assert asyncio.run(listed_entry(AsyncFace(conn), "in-review-entry", shown=_shown())) is None


def test_the_text_search_finds_only_entries_that_can_be_shown(conn):
    shown(conn, "found-vector", kind="vector", bounds=None)
    entry(conn, "found-plain", title="Entry found-plain")
    write_listed_search_index(conn, [])
    where = Kept(shown=_shown())
    both = asyncio.run(search_datasets(AsyncFace(conn), "Entry", kept=Kept()))
    only = asyncio.run(search_datasets(AsyncFace(conn), "Entry", kept=where))
    assert {"found-vector", "found-plain"} <= set(both.ids)
    assert "found-vector" in only.ids and "found-plain" not in only.ids
    assert only.listed == frozenset({"found-vector"})
    assert only.matched is not None and both.matched is not None and only.matched < both.matched


def test_the_text_search_in_an_area_keeps_to_the_entries_that_can_be_shown(conn):
    shown(conn, "munich-vector", kind="vector", bounds=None, bbox=(11.3, 48.25, 11.4, 48.3))
    entry(conn, "munich-plain", bbox=(11.3, 48.25, 11.4, 48.3), title="Entry munich-plain")
    write_listed_search_index(conn, [])
    area = {"type": "Polygon", "coordinates": BAVARIA["coordinates"]}
    found = asyncio.run(search_datasets(AsyncFace(conn), "Entry", area=area, kept=Kept(shown=_shown())))
    assert "munich-vector" in found.ids and "munich-plain" not in found.ids


@pytest.mark.parametrize("value", ["displayable", "all"])
def test_a_condition_made_by_hand_reads_the_rules_it_is_given(value):
    found = listed_shown(TERMS, replace(RULES, listed_visible=value), BLOCKED)
    assert (found is None) is (value == "all")


def test_a_raster_block_counts_once_a_tile_can_be_drawn_of_it(conn):
    """A14b: the tiler serves raster blocks; one counts with its values in its version (and the files of a copy)."""
    shown(conn, "raster-only", kind="raster", host="files.example.org")
    assert _page(conn, _shown()) == [] and _count(conn, _shown()) == 0
    raster_ready(conn, "raster-only")
    assert _page(conn, _shown()) == ["raster-only"] and _count(conn, _shown()) == 1


def test_a_kind_the_map_cannot_show_yet_does_not_count(conn, monkeypatch):
    shown(conn, "vector-only", kind="vector", bounds=None)
    monkeypatch.setattr(listed_shown_module, "NOT_YET_SHOWN", (DisplayKind.VECTOR,))
    assert _page(conn, _shown()) == []
