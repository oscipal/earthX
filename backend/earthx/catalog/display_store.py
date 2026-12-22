"""The display blocks of listed entries in Postgres (migration ``042``; adr/0039 §3, §7.2; A1 plan §3).

:func:`apply_display_licences` is the step of ``catalog-load`` that brings every block in line with the licence
catalogue and ``display_rules.yaml``: one statement over all blocks, no row written where nothing changes.
:data:`LISTED_DISPLAY` is the field ``earthx:display`` of a served listed entry, without any address.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

import psycopg

from earthx.catalog.display import DisplayGrant, DisplayKind, DisplayRules, display_grant
from earthx.catalog.display_tiles import MISMATCH_FACTOR
from earthx.catalog.licences import LicenceTerm

__all__ = [
    "LISTED_DISPLAY",
    "PREFERENCE",
    "RASTER_READY",
    "DisplayChanges",
    "SearchAreas",
    "apply_display_licences",
    "apply_search_extents",
    "grant_of_ref",
    "listed_display",
]

#: A raster block shows only what its values describe (migration 050, same version) and only where the file it reads is
#: the one checked (A14a F8, Otto 05.12.2026): a copy is ours and stays; a direct block whose source the run found in a
#: new version (the job of the entry names another one, or the run noted one as ``newer_version`` while the job may not
#: be replaced yet, F-A14b-3; a note equal to the job's version means nothing) is hidden until that version passed. As a condition over the block ``{d}``; true for every
#: other kind.
RASTER_READY = """({d}.kind <> 'raster' OR EXISTS (
        SELECT 1 FROM public.earthx_display_raster r
        WHERE r.dataset_id = {d}.dataset_id AND r.version = {d}.version
          AND ((r.mode = 'convert' AND {d}.artifact IS NOT NULL)
               OR (r.mode = 'direct' AND EXISTS (SELECT 1 FROM public.earthx_display_convert c
                                                 WHERE c.dataset_id = {d}.dataset_id AND c.version = {d}.version
                                                   AND (c.newer_version IS NULL OR c.newer_version = c.version))))))"""

#: ``earthx:display`` of a listed entry, as a fragment of a query over ``earthx_listed_entry e``: what a map needs to
#: name and place the layer, only for a visible block, and of a raster block the format of its file by the first bytes
#: (``cog``, ``geotiff`` …, migration 050), which the badge of the row names (A14 F9); a raster block only where a tile
#: can be drawn (:data:`RASTER_READY`). The address, the layer and the files stay with the server (B8).
#: ``{wms}`` is empty, or leaves out the WMS block while ``show_wms`` is off (A20). An entry with visible blocks of more
#: than one art names one (A23): ``{wanted}`` puts the kinds a search asked for first, then the data before the image
#: (:data:`PREFERENCE`).
_LISTED_DISPLAY = """
    coalesce((SELECT jsonb_build_object('earthx:display', jsonb_strip_nulls(jsonb_build_object(
                  'kind', d.kind,
                  'tier', d.tier,
                  'attribution', d.attribution,
                  'legend', d.legend IS NOT NULL,
                  'info', CASE WHEN d.info_state = 'offered' AND d.tier = 'display' AND d.kind = 'map_wms'
                               THEN true END,
                  'bounds', CASE WHEN d.bounds IS NOT NULL THEN jsonb_build_array(
                      ST_XMin(d.bounds), ST_YMin(d.bounds), ST_XMax(d.bounds), ST_YMax(d.bounds)) END,
                  'min_zoom', d.min_zoom,
                  'max_zoom', d.max_zoom,
                  'format', CASE WHEN d.kind = 'raster' THEN (
                      SELECT r.format FROM public.earthx_display_raster r
                      WHERE r.dataset_id = d.dataset_id AND r.version = d.version) END)))
              FROM public.earthx_listed_display d
              WHERE d.dataset_id = e.dataset_id AND d.state = 'display_visible' AND """ + RASTER_READY.format(d="d") + """{wms}{servable}
              ORDER BY {wanted}array_position(ARRAY[{preference}]::text[], d.kind) LIMIT 1), jsonb_build_object())
"""

#: Which block ``earthx:display`` names where an entry has visible blocks of several arts and no search names a kind: the
#: data before the image (adr/0039 §3, §19).
PREFERENCE = tuple(kind.value for kind in (DisplayKind.VECTOR, DisplayKind.RASTER, DisplayKind.MAP_WMS,
                                           DisplayKind.MAP_WMTS, DisplayKind.MAP_OGCAPI))


def listed_display(*, wms: bool, wanted: bool = False, servable: str | None = None) -> str:
    """The fragment ``earthx:display`` of a listed entry, without the block of a WMS where ``wms`` is false
    (``show_wms`` of ``display_rules.yaml``, A20): the entry stays as it was before A1. With ``wanted`` it names the
    parameter ``kinds``, the kinds of block a search asked for, which come first (A23). ``servable`` is the condition of
    :func:`~earthx.catalog.display_checks.servable_sql` (aliases ``d`` and ``e``, its parameters in the statement): the
    document then names a block a tile can be asked for, never one on a blocked host."""
    return _LISTED_DISPLAY.format(
        wms="" if wms else " AND d.kind <> 'map_wms'",
        servable="" if servable is None else f" AND ({servable})",
        wanted="(d.kind = ANY(%(kinds)s::text[])) DESC, " if wanted else "",
        preference=", ".join(f"'{kind}'" for kind in PREFERENCE),
    )


#: ``earthx:display`` with every kind of block, in the order of :data:`PREFERENCE`.
LISTED_DISPLAY = listed_display(wms=True)

#: Hidden by the licence alone: the reasons this step sets and takes back. Any other reason stays until A2 lifts it.
_LICENCE_REASONS = ("licence", "licence_switch")

_GONE = """
    DELETE FROM public.earthx_listed_display d USING public.earthx_listed_entry e
    WHERE e.dataset_id = d.dataset_id AND e.state IN ('tombstone', 'superseded')
"""

_REFS = """
    SELECT DISTINCT e.license_ref FROM public.earthx_listed_display d
    JOIN public.earthx_listed_entry e USING (dataset_id) WHERE e.license_ref IS NOT NULL
"""

#: ``allowed``: the licences give a tier, and the tier allows the kind (K5 only map images). A block they do not allow
#: is hidden with their reason, unless something else hid it already; a block hidden by them alone comes back to where
#: its approval puts it.
_APPLY = """
    WITH g AS (SELECT * FROM unnest(%(refs)s::text[], %(tiers)s::text[], %(reasons)s::text[])
               AS g(license_ref, tier, reason)),
    n AS (
        SELECT d.dataset_id, d.art, d.state, d.hidden_reason,
               CASE WHEN g.tier = 'display' OR (g.tier = 'display_unmodified' AND d.kind LIKE 'map\\_%%')
                    THEN g.tier END AS tier,
               coalesce(CASE WHEN g.tier IS NOT NULL THEN NULL ELSE g.reason END, 'licence') AS reason,
               d.approved_on
        FROM public.earthx_listed_display d
        JOIN public.earthx_listed_entry e USING (dataset_id)
        LEFT JOIN g ON g.license_ref = e.license_ref
    ),
    t AS (
        SELECT dataset_id, art, tier,
               CASE WHEN tier IS NULL THEN 'display_hidden'
                    WHEN state = 'display_hidden' AND hidden_reason IN ('licence', 'licence_switch')
                    THEN CASE WHEN approved_on IS NULL THEN 'display_review' ELSE 'display_visible' END
                    ELSE state END AS state,
               CASE WHEN tier IS NULL AND (hidden_reason IS NULL OR hidden_reason IN ('licence', 'licence_switch'))
                    THEN reason
                    WHEN tier IS NULL THEN hidden_reason
                    WHEN state = 'display_hidden' AND hidden_reason IN ('licence', 'licence_switch') THEN NULL
                    ELSE hidden_reason END AS hidden_reason
        FROM n
    )
    UPDATE public.earthx_listed_display d
    SET tier = t.tier, state = t.state, hidden_reason = t.hidden_reason
    FROM t
    WHERE d.dataset_id = t.dataset_id AND d.art = t.art
      AND (d.tier, d.state, d.hidden_reason) IS DISTINCT FROM (t.tier, t.state, t.hidden_reason)
    RETURNING t.state, t.hidden_reason
"""


#: The area a search for map images meets (migrations ``046``, ``047``; A12a plan §2.6, A12e §10d), worked out per block:
#:
#: * the base: the entry's own footprint (an entry has one exactly where ``extent_basis`` is ``source``, ``place`` or
#:   empty, migration ``032``), else the extent ``bounds`` the source names for the block;
#: * the region: the outlines of the entry's ``regions``, a state left out where one of its subdivisions stands beside
#:   it, and where its source has a state (``country``) only the codes of that state, each outline grown by the
#:   tolerance it was simplified with (A12e-F1, F2);
#: * ``search_area``: the base cut to the region; an extent of the source that does not fit the region (more than
#:   ``factor`` times the box of the region, or beside it) gives way to the region alone, noted ``region_only``; without
#:   a region, or where a footprint misses it, the base as it is. ``search_extent`` is the envelope of the area.
#:
#: Only a row whose values change is written.
_SEARCH_AREA = """
    WITH src AS (SELECT * FROM unnest(%(sources)s::text[], %(countries)s::text[]) AS s(source_id, country)),
    reg AS MATERIALIZED (
        SELECT code, ST_Buffer(outline, CASE level WHEN 'state' THEN %(state_tolerance)s::float8
                                                   ELSE %(subdivision_tolerance)s::float8 END) AS outline
        FROM public.earthx_region
    ),
    codes AS (
        SELECT DISTINCT e.dataset_id, c.code
        FROM public.earthx_listed_display d
        JOIN public.earthx_listed_entry e USING (dataset_id)
        LEFT JOIN src ON src.source_id = e.source_id
        CROSS JOIN LATERAL unnest(e.regions) AS c(code)
        WHERE (src.country IS NULL OR split_part(c.code, '-', 1) = src.country)
          AND (strpos(c.code, '-') > 0 OR NOT EXISTS (
                   SELECT 1 FROM unnest(e.regions) AS o(code) WHERE o.code LIKE c.code || '-%%'))
    ),
    region AS (
        SELECT codes.dataset_id, ST_Union(reg.outline) AS outline
        FROM codes JOIN reg USING (code) GROUP BY codes.dataset_id
    ),
    base AS (
        SELECT d.dataset_id, d.art, e.footprint IS NOT NULL AS own, coalesce(e.footprint, d.bounds) AS g, r.outline
        FROM public.earthx_listed_display d
        JOIN public.earthx_listed_entry e USING (dataset_id)
        LEFT JOIN region r USING (dataset_id)
    ),
    cut AS (
        SELECT dataset_id, art,
               CASE WHEN g IS NULL OR outline IS NULL THEN 'base'
                    WHEN NOT own AND (NOT ST_Intersects(g, outline)
                                      OR {box_area_g} > %(factor)s::float8 * {box_area_outline}) THEN 'region'
                    WHEN ST_Intersects(g, outline) THEN 'cut'
                    ELSE 'base' END AS how,
               g, outline
        FROM base
    ),
    n AS (
        SELECT dataset_id, art, area, CASE WHEN how = 'region' THEN 'region_only' END AS note
        FROM (SELECT dataset_id, art, how,
                     CASE how WHEN 'base' THEN g
                              WHEN 'region' THEN outline
                              ELSE ST_Intersection(g, outline) END AS area
              FROM cut) a
    )
    UPDATE public.earthx_listed_display d
    SET search_area = n.area,
        search_extent = CASE WHEN n.area IS NOT NULL THEN ST_MakeEnvelope(
            ST_XMin(n.area), ST_YMin(n.area), ST_XMax(n.area), ST_YMax(n.area), 4326) END,
        search_note = n.note
    FROM n
    WHERE d.dataset_id = n.dataset_id AND d.art = n.art
      AND (d.search_area IS DISTINCT FROM n.area OR d.search_note IS DISTINCT FROM n.note
           OR d.search_extent IS DISTINCT FROM CASE WHEN n.area IS NOT NULL THEN ST_MakeEnvelope(
               ST_XMin(n.area), ST_YMin(n.area), ST_XMax(n.area), ST_YMax(n.area), 4326) END)
""".format(
    # Square degrees of a box, shrunk by the cosine of its middle latitude, as ``display_tiles._area``.
    box_area_g="((ST_XMax(g) - ST_XMin(g)) * (ST_YMax(g) - ST_YMin(g)) * cos(radians((ST_YMin(g) + ST_YMax(g)) / 2)))",
    box_area_outline=(
        "((ST_XMax(outline) - ST_XMin(outline)) * (ST_YMax(outline) - ST_YMin(outline))"
        " * cos(radians((ST_YMin(outline) + ST_YMax(outline)) / 2)))"
    ),
)

_REGION_ONLY = "SELECT count(*) FROM public.earthx_listed_display WHERE search_note = 'region_only'"


@dataclass(frozen=True, slots=True)
class SearchAreas:
    """What one run wrote of the search areas: blocks rewritten, and the blocks that hold the region alone."""

    written: int
    region_only: int


def apply_search_extents(
    conn: psycopg.Connection,
    countries: Mapping[str, str | None],
    tolerances: Mapping[str, float],
    *,
    factor: float = MISMATCH_FACTOR,
) -> SearchAreas:
    """Brings ``search_area``, ``search_note`` and ``search_extent`` of every block in line with its entry's footprint,
    regions and source and with its own bounds (A12a, A12e). ``countries`` is the state of each source (``None`` for
    none), ``tolerances`` the simplification of the outlines per level. In effect for a search at the next
    ``catalog-load``, like the licences."""
    with conn.cursor() as cur:
        cur.execute(
            _SEARCH_AREA,
            {
                "sources": list(countries),
                "countries": list(countries.values()),
                "state_tolerance": tolerances["state"],
                "subdivision_tolerance": tolerances["subdivision"],
                "factor": factor,
            },
        )
        written = cur.rowcount
        cur.execute(_REGION_ONLY)
        return SearchAreas(written=written, region_only=int(cur.fetchone()[0]))


def grant_of_ref(license_ref: str, terms: Mapping[str, LicenceTerm], rules: DisplayRules) -> DisplayGrant:
    """The grant of a stored ``license_ref`` (``a`` or ``a+b``); a licence the catalogue no longer knows allows none."""
    classes = [term.licence_class if (term := terms.get(ref)) else None for ref in license_ref.split("+")]
    return display_grant(classes, rules)


@dataclass(frozen=True, slots=True)
class DisplayChanges:
    """What one run changed: blocks removed with their entry, blocks rewritten, and of those the ones the licence hid
    now, by reason."""

    removed: int
    updated: int
    hidden: Mapping[str, int]


def apply_display_licences(
    conn: psycopg.Connection, terms: Mapping[str, LicenceTerm], rules: DisplayRules
) -> DisplayChanges:
    """Removes the blocks of tombstones and superseded entries and sets the tier and state of every other block from
    its entry's licences and ``rules`` (adr/0039 §7.2: in effect at the next ``catalog-load``)."""
    with conn.cursor() as cur:
        cur.execute(_GONE)
        removed = cur.rowcount
        cur.execute(_REFS)
        refs = [row[0] for row in cur.fetchall()]
        grants = [grant_of_ref(ref, terms, rules) for ref in refs]
        cur.execute(
            _APPLY,
            {
                "refs": refs,
                "tiers": [None if g.tier is None else g.tier.value for g in grants],
                "reasons": [g.reason for g in grants],
            },
        )
        changed = cur.fetchall()
    hidden = Counter(reason for state, reason in changed if state == "display_hidden" and reason in _LICENCE_REASONS)
    return DisplayChanges(removed, len(changed), dict(sorted(hidden.items())))
