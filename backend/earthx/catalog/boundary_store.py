"""The copy of ``boundaries.yaml`` in Postgres, written by ``catalog-load`` (A21a; plan §4.2, migration 055).

One row of ``earthx_boundary_set`` per set and stand. A row the file no longer names goes, with its keys. A row whose
file or cut changed (address, member, layer, fields, filter, variant, selection, area, or a hash other than the one
built) is written anew as ``pending``, so the worker builds it again; its keys go with the old row. A change of licence
or attribution only (also of the words it links), or a hash in Git equal to the one built (the step after a ``--pin``
run, plan F13), keeps the build.

A separate module from :mod:`earthx.catalog.boundaries`: the worker core reads that one, and must reach no database
(KLAERUNGEN B9).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from earthx.catalog.boundaries import BoundarySource

__all__ = ["BoundaryWrite", "boundary_rows", "write_boundary_sets"]

#: The columns of the cut: a change builds the set again.
_BUILD = ("source_id", "country", "level", "variant", "source", "member", "layer", "key_field", "name_field",
          "key_form", "where_equal", "selection", "area_km2")
#: The columns the map shows only.
_SHOWN = ("licence_ref", "attribution", "attribution_links")
_COLUMNS = ("set_id", "stand", *_BUILD, "sha256", *_SHOWN)


@dataclass(frozen=True, slots=True)
class BoundaryWrite:
    """What a run changed: rows new, rows whose licence, attribution or hash changed, rows to build again, rows gone."""

    inserted: int = 0
    updated: int = 0
    rebuilt: int = 0
    removed: int = 0


def boundary_rows(sources: Iterable[BoundarySource]) -> dict[tuple[str, str], dict[str, Any]]:
    """The rows the file asks for, by set and stand."""
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for source in sources:
        for stand in source.stands:
            for level in source.levels:
                set_id = source.set_id(level)
                rows[(set_id, stand.stand)] = {
                    "set_id": set_id, "stand": stand.stand, "source_id": source.source_id, "country": source.country,
                    "level": level.level, "variant": level.variant, "source": stand.url, "member": stand.member, "layer": level.layer,
                    "key_field": level.key_field, "name_field": level.name_field, "key_form": source.key_form,
                    "where_equal": dict(level.where), "selection": dict(level.selection),
                    "area_km2": level.area_km2, "sha256": stand.sha256,
                    "licence_ref": source.licence, "attribution": source.attribution_for(stand.stand),
                    "attribution_links": dict(source.attribution_links),
                }
    return rows


def _insert(conn: psycopg.Connection, row: dict[str, Any]) -> None:
    values = {**row, "where_equal": Jsonb(row["where_equal"]), "selection": Jsonb(row["selection"]),
              "attribution_links": Jsonb(row["attribution_links"])}
    conn.execute(
        f"INSERT INTO public.earthx_boundary_set ({', '.join(_COLUMNS)}) "
        f"VALUES ({', '.join(f'%({name})s' for name in _COLUMNS)})",
        values,
    )


def write_boundary_sets(conn: psycopg.Connection, sources: Iterable[BoundarySource]) -> BoundaryWrite:
    """Bring ``earthx_boundary_set`` in line with ``sources``; in the caller's transaction."""
    wanted = boundary_rows(sources)
    cursor = conn.execute(
        f"SELECT set_id, stand::text, {', '.join(_BUILD)}, sha256, {', '.join(_SHOWN)}, built_sha256 "
        "FROM public.earthx_boundary_set"
    )
    names = [column.name for column in cursor.description or ()]
    present = {(row[0], row[1]): dict(zip(names, row, strict=True)) for row in cursor.fetchall()}
    inserted = updated = rebuilt = removed = 0
    for place in sorted(set(present) - set(wanted)):
        conn.execute("DELETE FROM public.earthx_boundary_set WHERE set_id = %s AND stand = %s", place)
        removed += 1
    for place, row in sorted(wanted.items()):
        old = present.get(place)
        if old is None:
            _insert(conn, row)
            inserted += 1
            continue
        hash_built = row["sha256"] is None or row["sha256"] in (old["sha256"], old["built_sha256"])
        if any(old[name] != row[name] for name in _BUILD) or not hash_built:
            conn.execute("DELETE FROM public.earthx_boundary_set WHERE set_id = %s AND stand = %s", place)
            _insert(conn, row)
            rebuilt += 1
        elif any(old[name] != row[name] for name in ("sha256", *_SHOWN)):
            conn.execute(
                "UPDATE public.earthx_boundary_set SET sha256 = %(sha256)s, licence_ref = %(licence_ref)s, "
                "attribution = %(attribution)s, attribution_links = %(attribution_links)s, updated_at = now() "
                "WHERE set_id = %(set_id)s AND stand = %(stand)s",
                {**row, "attribution_links": Jsonb(row["attribution_links"])},
            )
            updated += 1
    return BoundaryWrite(inserted, updated, rebuilt, removed)
