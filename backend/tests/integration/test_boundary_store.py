"""T-C: the copy of ``boundaries.yaml`` that ``catalog-load`` writes (A21a; plan §4.2, F13; migration 055).

Invented sources under ``example.org`` at stands no ``boundaries.yaml`` holds (1950, 1951), on the rolled-back
connection of the tests; the rows of the shipped file that another test's ``catalog-load`` left are taken out first,
inside the same transaction.
"""

from __future__ import annotations

import dataclasses
from datetime import date

import psycopg
import pytest

from earthx.catalog.boundaries import BoundaryLevel, BoundarySource, BoundaryStand, load_boundaries
from earthx.catalog.boundary_store import BoundaryWrite, boundary_rows, write_boundary_sets
from earthx.catalog.licences import load_licences
from earthx.catalog.sources import read_sources

HASH = "a" * 64
_RANGE = {"first": "099990000001", "last": "099990000001", "count": 1}
DISTRICT = BoundaryLevel("district", "vg250_krs", "ARS", "GEN", {"GF": 4}, 357588.0)
STATE = BoundaryLevel("state", "vg250_lan", "ARS", "GEN", {"GF": 4}, 357588.0)
SOURCE = BoundarySource(
    "de-vg250", "DE", "BKG VG250", "dl-de-by-2.0", "© GeoBasis-DE / BKG ({year}) dl-de/by-2-0", (DISTRICT, STATE),
    (BoundaryStand("1950-12-31", "https://data.example.org/vg250.zip", None, None),
     BoundaryStand("1951-12-31", "https://data.example.org/vg250-1951.zip", HASH, "vg250.gpkg")),
)


@pytest.fixture
def clean(conn: psycopg.Connection) -> psycopg.Connection:
    conn.execute("DELETE FROM public.earthx_boundary_set")
    return conn


def _rows(conn: psycopg.Connection) -> dict[tuple[str, str], tuple]:
    rows = conn.execute(
        "SELECT set_id, stand::text, status, sha256, attribution, source, where_equal FROM public.earthx_boundary_set"
    ).fetchall()
    return {(row[0], row[1]): row[2:] for row in rows}


def _build(conn: psycopg.Connection, set_id: str, stand: str, digest: str) -> None:
    """What the worker leaves: a built row and one key."""
    conn.execute(
        "UPDATE public.earthx_boundary_set SET status = 'built', built_sha256 = %s, pinned = sha256 IS NULL, areas = 1,"
        " area_sum_km2 = 1, tiles = 1, tiles_bytes = 1, largest_tile_bytes = 1, west = 0, south = 0, east = 1,"
        " north = 1, min_zoom = 0, max_zoom = 11, built_at = now() WHERE set_id = %s AND stand = %s",
        (digest, set_id, stand),
    )
    conn.execute(
        "INSERT INTO public.earthx_boundary_key VALUES (%s, %s, '099990000001', 'Alpha', 1, 0, 0, 1, 1, 0.5, 0.5)",
        (set_id, stand),
    )


def _keys(conn: psycopg.Connection) -> int:
    return conn.execute("SELECT count(*) FROM public.earthx_boundary_key").fetchone()[0]


def test_every_level_and_stand_is_a_row_and_a_second_run_writes_nothing(clean: psycopg.Connection) -> None:
    assert write_boundary_sets(clean, [SOURCE]) == BoundaryWrite(inserted=4)
    rows = _rows(clean)
    assert set(rows) == {("de-district", "1950-12-31"), ("de-state", "1950-12-31"), ("de-district", "1951-12-31"),
                         ("de-state", "1951-12-31")}
    assert rows[("de-district", "1950-12-31")] == (
        "pending", None, "© GeoBasis-DE / BKG (1950) dl-de/by-2-0", "https://data.example.org/vg250.zip", {"GF": 4}
    )
    assert write_boundary_sets(clean, [SOURCE]) == BoundaryWrite()


_GENERATIONS = "SELECT set_id, stand, written_at FROM public.earthx_boundary_set ORDER BY 1, 2"


def test_a_new_attribution_or_licence_keeps_the_build(clean: psycopg.Connection) -> None:
    write_boundary_sets(clean, [SOURCE])
    _build(clean, "de-district", "1951-12-31", HASH)
    generations = clean.execute(_GENERATIONS).fetchall()
    changed = dataclasses.replace(SOURCE, attribution="© BKG ({year}) dl-de/by-2-0")
    assert write_boundary_sets(clean, [changed]) == BoundaryWrite(updated=4)
    assert _rows(clean)[("de-district", "1951-12-31")][:3] == ("built", HASH, "© BKG (1951) dl-de/by-2-0")
    linked = dataclasses.replace(changed, attribution_links={"BKG": "https://www.bkg.bund.de"})
    assert write_boundary_sets(clean, [linked]) == BoundaryWrite(updated=4)
    assert write_boundary_sets(clean, [linked]) == BoundaryWrite()
    stored = clean.execute(
        "SELECT status, attribution_links FROM public.earthx_boundary_set WHERE set_id = 'de-district'"
        " AND stand = '1951-12-31'"
    ).fetchone()
    assert stored == ("built", {"BKG": "https://www.bkg.bund.de"})
    assert _keys(clean) == 1
    # An update is no new generation: a build running meanwhile still closes its row.
    assert clean.execute(_GENERATIONS).fetchall() == generations


def test_the_pinned_hash_written_into_git_keeps_the_build(clean: psycopg.Connection) -> None:
    """F13: a ``--pin`` run built without a hash; its hash in ``boundaries.yaml`` is no reason to fetch again."""
    write_boundary_sets(clean, [SOURCE])
    _build(clean, "de-district", "1950-12-31", "b" * 64)
    pinned = dataclasses.replace(SOURCE, stands=(dataclasses.replace(SOURCE.stands[0], sha256="b" * 64),
                                                  SOURCE.stands[1]))
    # The level not built yet has no hash of a build, so the hash in Git writes it anew (pending again).
    assert write_boundary_sets(clean, [pinned]) == BoundaryWrite(updated=1, rebuilt=1)
    assert _rows(clean)[("de-district", "1950-12-31")][:2] == ("built", "b" * 64)
    assert _keys(clean) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"stands": (dataclasses.replace(SOURCE.stands[0], sha256="c" * 64), SOURCE.stands[1])},
        {"stands": (dataclasses.replace(SOURCE.stands[0], url="https://data.example.org/other.zip"),
                    SOURCE.stands[1])},
        {"stands": (dataclasses.replace(SOURCE.stands[0], member="other.gpkg"), SOURCE.stands[1])},
        {"levels": (dataclasses.replace(DISTRICT, where={"GF": 2}), STATE)},
        {"levels": (dataclasses.replace(DISTRICT, layer="vg250_rbz"), STATE)},
        {"levels": (dataclasses.replace(DISTRICT, area_km2=357000.0), STATE)},
        {"levels": (dataclasses.replace(DISTRICT, selection={"omit": [_RANGE]}), STATE)},
    ],
)
def test_a_changed_file_or_cut_is_built_again_without_its_old_keys(clean: psycopg.Connection, change: dict) -> None:
    write_boundary_sets(clean, [SOURCE])
    _build(clean, "de-district", "1950-12-31", "b" * 64)
    written = write_boundary_sets(clean, [dataclasses.replace(SOURCE, **change)])
    assert written.rebuilt >= 1
    assert written.inserted == written.removed == 0
    assert _rows(clean)[("de-district", "1950-12-31")][:2] == ("pending", change.get("stands", SOURCE.stands)[0].sha256)
    assert _keys(clean) == 0


def test_a_stand_or_level_the_file_no_longer_names_goes_with_its_keys(clean: psycopg.Connection) -> None:
    write_boundary_sets(clean, [SOURCE])
    _build(clean, "de-state", "1950-12-31", "b" * 64)
    fewer = dataclasses.replace(SOURCE, levels=(DISTRICT,), stands=SOURCE.stands[1:])
    assert write_boundary_sets(clean, [fewer]) == BoundaryWrite(removed=3)
    assert set(_rows(clean)) == {("de-district", "1951-12-31")}
    assert _keys(clean) == 0
    assert write_boundary_sets(clean, []) == BoundaryWrite(removed=1)


def test_the_shipped_file_makes_rows_the_table_accepts(clean: psycopg.Connection) -> None:
    sources = load_boundaries(load_licences(read_sources()).terms)
    written = write_boundary_sets(clean, sources)
    assert written.inserted == len(boundary_rows(sources)) > 0
    austria = {row[0] for row in clean.execute("SELECT set_id FROM public.earthx_boundary_set WHERE country = 'AT'")}
    assert austria == {"at-municipality", "at-municipality_wien_whole", "at-state", "at-district",
                       "at-district_wien_split"}
    stands = {row[1] for row in _rows(clean)}
    assert all(date.fromisoformat(stand) for stand in stands)


def test_a_variant_and_its_selection_are_a_row_of_their_own(clean: psycopg.Connection) -> None:
    """A21f: Vienna whole and split side by side, the selection copied for the build; a new selection builds again."""
    split = dataclasses.replace(DISTRICT, variant="wien_split", selection={"omit": [_RANGE]})
    write_boundary_sets(clean, [dataclasses.replace(SOURCE, levels=(DISTRICT, split))])
    found = {row[0]: row[1:] for row in clean.execute(
        "SELECT set_id, level, variant, selection FROM public.earthx_boundary_set WHERE stand = '1950-12-31'")}
    assert found == {"de-district": ("district", None, {}),
                     "de-district_wien_split": ("district", "wien_split", {"omit": [_RANGE]})}
    _build(clean, "de-district_wien_split", "1950-12-31", "b" * 64)
    other = dataclasses.replace(split, selection={"omit": [{**_RANGE, "count": 2}]})
    written = write_boundary_sets(clean, [dataclasses.replace(SOURCE, levels=(DISTRICT, other))])
    # The variant at both stands, the level beside it unchanged.
    assert written == BoundaryWrite(rebuilt=2) and _keys(clean) == 0
