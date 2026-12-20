"""Which listed entries the public API names: only those that can be shown (A22, adr/0039 §18).

``listed_visible`` of ``display_rules.yaml`` is ``displayable`` (the file) or ``all``. With ``displayable`` a published
listed entry belongs to the Data catalogue, the search, ``numberMatched`` and the entry route only while it has a block
that a tile, legend or vector route may serve now: the rule of :func:`~earthx.catalog.display_checks.servable_sql`, so
that a kind that comes later (a table, A21; a vector service, A4b) needs no change here. A kind the map cannot show yet
(:data:`NOT_YET_SHOWN`; the table until A21d brings its route) does not count. Nothing is deleted: the entry
stays in Postgres, harvest, checks and imports run for it as before, and it is named again once its display passes.

Full entries of the registry are not touched.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from functools import cache
from typing import Any

from earthx.catalog.display import DisplayKind, DisplayRules, read_display_rules
from earthx.catalog.display_checks import servable_sql
from earthx.catalog.licences import LicenceTerm, load_licences
from earthx.catalog.listed import BlockScope, load_blocked
from earthx.catalog.sources import read_sources

__all__ = ["NOT_YET_SHOWN", "ListedShown", "listed_shown", "shown_listed"]

#: The kinds of block whose entries do not count yet, because the map has no route that shows them (Otto, 17.12.2026:
#: "anzeigbar" means the map shows it). Since A14b the tiler serves raster blocks, and an entry with a raster block
#: counts once that block passed (``servable_sql``, a direct one only in the version that was checked). A table block
#: (A21c) waits for the route of A21d.
NOT_YET_SHOWN: tuple[DisplayKind, ...] = (DisplayKind.TABLE,)


@dataclass(frozen=True, slots=True)
class ListedShown:
    """A condition over ``earthx_listed_entry`` (alias ``entry``) that holds for the entries that can be shown, with
    its named parameters."""

    condition: str
    params: Mapping[str, Any] = field(default_factory=dict)


def listed_shown(
    terms: Mapping[str, LicenceTerm], rules: DisplayRules, blocked_hosts: Collection[str], *, entry: str = "e"
) -> ListedShown | None:
    """The condition for ``rules``, or ``None`` where every published entry is named (``listed_visible: all``)."""
    if rules.listed_visible == "all":
        return None
    block = "shown_block"
    condition, params = servable_sql(terms, rules, blocked_hosts, block=block, entry=entry)
    return ListedShown(
        f"EXISTS (SELECT 1 FROM public.earthx_listed_display {block} WHERE {block}.dataset_id = {entry}.dataset_id "
        f"AND {block}.kind <> ALL(%(unshown_kinds)s::text[]) AND {condition})",
        {**params, "unshown_kinds": [kind.value for kind in NOT_YET_SHOWN]},
    )


@cache
def shown_listed() -> ListedShown | None:
    """:func:`listed_shown` over the files of the image (licences, ``display_rules.yaml``, ``blocked.yaml``), read once
    per process like the other files ``api`` answers from; a change takes effect with the next process."""
    rules = read_display_rules()
    if rules.listed_visible == "all":
        return None
    blocked = frozenset(line.host for line in load_blocked() if line.scope is BlockScope.HOST and line.host)
    return listed_shown(load_licences(read_sources()).terms, rules, blocked)
