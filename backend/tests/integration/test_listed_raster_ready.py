"""A14b: a raster block is served, found and counted only where a tile can be drawn — its values in the version of the
block, the files of a copy, and for a file read in place the job of that version (A14a F8, Otto 05.12.2026).

One rule for the tile route (``servable_block``), the allowlist of the tiler (``servable_hosts``), the search
(``servable_sql``), the catalogue (A22, ``listed_shown``) and ``earthx:display``. Invented rows under ``example.org`` on the
rolled-back connection of a test; nothing goes out.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace

import psycopg
import pytest

from earthx.api.listed_raster_check import _counts
from earthx.api.listed_raster_route import ListedRasters
from earthx.catalog.display_checks import servable_block, servable_hosts, servable_sql
from earthx.catalog.display_search import DisplayFilter, display_page, kinds_of
from earthx.catalog.listed_raster import listed_file
from earthx.catalog.listed_search import ListedFilter, listed_page
from earthx.catalog.listed_shown import listed_shown
from earthx.catalog.schema import MIGRATIONS_DIR, apply_migrations
from tests.integration.display_rows import OFF, RASTER_VERSION, TERMS, block, raster_ready, shown
from tests.integration.listed_rows import AsyncFace

RULES = replace(OFF, listed_visible="displayable", show_wms=False)


@pytest.fixture
def conn(conn: psycopg.Connection) -> psycopg.Connection:
    """Without the listed entries a ``catalog-load`` of another test committed: the tests compare whole lists."""
    conn.execute("DELETE FROM public.earthx_listed_entry")
    return conn


def _served(conn: psycopg.Connection, dataset_id: str = "dem") -> object:
    return asyncio.run(servable_block(AsyncFace(conn), dataset_id, "raster", TERMS, RULES, frozenset()))  # type: ignore[arg-type]


def _hosts(conn: psycopg.Connection) -> frozenset[str]:
    return asyncio.run(servable_hosts(AsyncFace(conn), TERMS, RULES, frozenset(), art="raster"))  # type: ignore[arg-type]


def _found(conn: psycopg.Connection) -> list[str]:
    where = DisplayFilter(kinds_of(("raster",)), servable_sql(TERMS, RULES, frozenset()))
    hits = asyncio.run(display_page(AsyncFace(conn), where, order="title", after=None, limit=100))  # type: ignore[arg-type]
    return [hit.row.dataset_id for hit in hits]


def _listed(conn: psycopg.Connection) -> list[str]:
    where = ListedFilter(shown=listed_shown(TERMS, RULES, frozenset()))
    return [row.dataset_id for row in asyncio.run(listed_page(AsyncFace(conn), where, after=None, limit=100))]


def _everywhere(conn: psycopg.Connection) -> tuple[bool, bool, bool, bool]:
    """Whether the block of ``dem`` is served, its host allowed, the search finds it and the catalogue names it."""
    return (_served(conn) is not None, "files.example.org" in _hosts(conn), _found(conn) == ["dem"],
            _listed(conn) == ["dem"])


def _raster(conn: psycopg.Connection) -> None:
    shown(conn, "dem", kind="raster", host="files.example.org")


def test_a_copy_with_its_values_is_served_found_and_counted(conn: psycopg.Connection) -> None:
    _raster(conn)
    raster_ready(conn, "dem")
    assert _everywhere(conn) == (True, True, True, True)
    assert _served(conn).version == RASTER_VERSION  # type: ignore[union-attr]


def test_a_raster_block_without_values_is_nowhere(conn: psycopg.Connection) -> None:
    _raster(conn)
    assert _everywhere(conn) == (False, False, False, False)


def test_values_of_another_version_are_none(conn: psycopg.Connection) -> None:
    _raster(conn)
    raster_ready(conn, "dem", values_version="ffff0000")
    assert _everywhere(conn) == (False, False, False, False)


def test_a_copy_without_its_files_is_nowhere(conn: psycopg.Connection) -> None:
    _raster(conn)
    raster_ready(conn, "dem")
    conn.execute("UPDATE public.earthx_listed_display SET artifact = NULL WHERE dataset_id = 'dem'")
    assert _everywhere(conn) == (False, False, False, False)


def test_a_file_read_in_place_is_served_in_the_version_its_job_checked(conn: psycopg.Connection) -> None:
    _raster(conn)
    raster_ready(conn, "dem", mode="direct")
    assert _everywhere(conn) == (True, True, True, True)


def test_a_file_read_in_place_whose_source_changed_is_hidden_until_checked(conn: psycopg.Connection) -> None:
    """F8 = 1: the run found a new version and asked for its job; until it passes GDAL would read an unchecked file."""
    _raster(conn)
    raster_ready(conn, "dem", mode="direct", job_version="ffff0000")
    assert _everywhere(conn) == (False, False, False, False)


def test_a_file_read_in_place_with_a_newer_version_noted_is_hidden_everywhere_until_it_is_gone(
    conn: psycopg.Connection,
) -> None:
    """F-A14b-3: the job may not be replaced yet (a week), but the source already names another version."""
    _raster(conn)
    raster_ready(conn, "dem", mode="direct")
    conn.execute("UPDATE public.earthx_display_convert SET newer_version = 'ffff0000', newer_seen_at = now()")
    assert _everywhere(conn) == (False, False, False, False)
    conn.execute("UPDATE public.earthx_display_convert SET newer_version = NULL, newer_seen_at = NULL")
    assert _everywhere(conn) == (True, True, True, True)


def test_a_note_equal_to_the_version_of_the_job_hides_nothing(conn: psycopg.Connection) -> None:
    """An image from before migration 064 replaces a job without clearing the note; the note then names the job's version."""
    _raster(conn)
    raster_ready(conn, "dem", mode="direct")
    conn.execute("UPDATE public.earthx_display_convert SET newer_version = version, newer_seen_at = now()")
    assert _everywhere(conn) == (True, True, True, True)


def test_the_local_check_counts_a_block_held_for_a_newer_version_as_waiting(conn: psycopg.Connection) -> None:
    from earthx.api.listed_raster_check import _WAITING

    _raster(conn)
    raster_ready(conn, "dem", mode="direct")
    conn.execute("UPDATE public.earthx_listed_display SET state = 'display_visible'")
    assert conn.execute(_WAITING).fetchone() == (0,)
    conn.execute("UPDATE public.earthx_display_convert SET newer_version = 'ffff0000', newer_seen_at = now()")
    assert conn.execute(_WAITING).fetchone() == (1,)


def test_a_file_read_in_place_without_a_job_is_hidden(conn: psycopg.Connection) -> None:
    _raster(conn)
    raster_ready(conn, "dem", mode="direct")
    conn.execute("DELETE FROM public.earthx_display_convert WHERE dataset_id = 'dem'")
    assert _everywhere(conn) == (False, False, False, False)


def test_a_raster_block_under_review_is_nowhere(conn: psycopg.Connection) -> None:
    shown(conn, "dem", kind="raster", host="files.example.org", state="display_review", approved=False)
    raster_ready(conn, "dem")
    assert _everywhere(conn) == (False, False, False, False)


def _display(conn: psycopg.Connection) -> dict:
    (row,) = asyncio.run(listed_page(AsyncFace(conn), ListedFilter(shown=None), after=None, limit=100))
    return row.content["earthx:display"]


def test_earthx_display_names_the_format_of_a_raster_block(conn: psycopg.Connection) -> None:
    _raster(conn)
    raster_ready(conn, "dem")
    assert (_display(conn)["kind"], _display(conn)["format"]) == ("raster", "geotiff")


def test_earthx_display_never_names_a_raster_block_that_cannot_be_drawn(conn: psycopg.Connection) -> None:
    shown(conn, "dem", kind="map_wmts", host="maps.example.org")
    block(conn, "dem", kind="raster", host="files.example.org")
    assert _display(conn)["kind"] == "map_wmts", "the raster block is preferred only once a tile can be drawn"
    raster_ready(conn, "dem")
    assert _display(conn)["kind"] == "raster"


def test_the_local_check_counts_what_a_tile_can_be_drawn_of(conn: psycopg.Connection) -> None:
    _raster(conn)
    raster_ready(conn, "dem")
    shown(conn, "dem-moved", kind="raster", host="files.example.org")
    raster_ready(conn, "dem-moved", mode="direct", job_version="ffff0000")

    class Pool:
        @asynccontextmanager
        async def connection(self):  # noqa: ANN202
            yield AsyncFace(conn)

    service = ListedRasters(Pool(), TERMS, RULES, frozenset(), None)
    lines = asyncio.run(_counts(service))
    assert lines == [
        "Raster-Blöcke je Zustand: display_visible 2",
        "sichtbar, aber ohne Werte der Fassung oder ungeprüfte Fassung (F8): 1",
        "Kacheln möglich (zählen für A22): 1",
        "  convert geotiff grey: 1",
    ]


def test_the_migration_of_the_newer_version_goes_back_and_forth(conn: psycopg.Connection) -> None:
    columns = "SELECT column_name FROM information_schema.columns WHERE table_name = 'earthx_display_convert' ORDER BY 1"
    before = conn.execute(columns).fetchall()
    assert ("newer_version",) in before and ("newer_seen_at",) in before
    conn.execute((MIGRATIONS_DIR / "down" / "064_display_convert_newer.sql").read_text(encoding="utf-8"))
    after = conn.execute(columns).fetchall()
    assert ("newer_version",) not in after and ("newer_seen_at",) not in after and len(after) == len(before) - 2
    assert conn.execute("SELECT 1 FROM public.earthx_migrations WHERE version = '064'").fetchone() is None
    assert apply_migrations(conn) == ("064",)
    assert conn.execute(columns).fetchall() == before


@pytest.mark.parametrize(("licence", "export"), [("lic-k1", True), ("lic-k2", True), ("lic-k3", False),
                                                 ("lic-k4", False)])
def test_a_served_block_says_whether_its_licence_allows_a_download_through_earthx(
    conn: psycopg.Connection, licence: str, export: bool
) -> None:
    """A27 F1: the copy and the crop only for an export (K1, K2), worked out from the licence at each request."""
    shown(conn, "dem", kind="raster", host="files.example.org", licence=licence)
    raster_ready(conn, "dem")
    assert _served(conn).export is export  # type: ignore[union-attr]


def test_the_download_names_the_entry_its_page_and_the_size_of_the_source(conn: psycopg.Connection) -> None:
    """A27: title, publisher, licence, the page of the link "Source" and the size the probe wrote for the version."""
    _raster(conn)
    raster_ready(conn, "dem", mode="direct")
    conn.execute("UPDATE public.earthx_display_convert SET source_bytes = 4096 WHERE dataset_id = 'dem'")
    found = asyncio.run(listed_file(AsyncFace(conn), "dem", RASTER_VERSION))  # type: ignore[arg-type]
    assert found is not None and found.title == "Entry dem" and found.license_ref == "lic-k1"
    assert found.source_bytes == 4096
    assert asyncio.run(listed_file(AsyncFace(conn), "dem", "other")).source_bytes is None  # type: ignore[arg-type, union-attr]
    assert asyncio.run(listed_file(AsyncFace(conn), "unknown", RASTER_VERSION)) is None  # type: ignore[arg-type]
