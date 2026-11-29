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

from earthx.catalog.display import DisplayGrant, DisplayRules, display_grant
from earthx.catalog.licences import LicenceTerm

__all__ = ["LISTED_DISPLAY", "DisplayChanges", "apply_display_licences", "grant_of_ref"]

#: ``earthx:display`` of a listed entry, as a fragment of a query over ``earthx_listed_entry e``: what a map needs to
#: name and place the layer, only for a visible block. The address, the layer and the files stay with the server (B8).
LISTED_DISPLAY = """
    coalesce((SELECT jsonb_build_object('earthx:display', jsonb_strip_nulls(jsonb_build_object(
                  'kind', d.kind,
                  'tier', d.tier,
                  'attribution', d.attribution,
                  'legend', d.legend IS NOT NULL,
                  'bounds', CASE WHEN d.bounds IS NOT NULL THEN jsonb_build_array(
                      ST_XMin(d.bounds), ST_YMin(d.bounds), ST_XMax(d.bounds), ST_YMax(d.bounds)) END,
                  'min_zoom', d.min_zoom,
                  'max_zoom', d.max_zoom)))
              FROM public.earthx_listed_display d
              WHERE d.dataset_id = e.dataset_id AND d.state = 'display_visible'), jsonb_build_object())
"""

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
        SELECT d.dataset_id, d.state, d.hidden_reason,
               CASE WHEN g.tier = 'display' OR (g.tier = 'display_unmodified' AND d.kind LIKE 'map\\_%%')
                    THEN g.tier END AS tier,
               coalesce(CASE WHEN g.tier IS NOT NULL THEN NULL ELSE g.reason END, 'licence') AS reason,
               d.approved_on
        FROM public.earthx_listed_display d
        JOIN public.earthx_listed_entry e USING (dataset_id)
        LEFT JOIN g ON g.license_ref = e.license_ref
    ),
    t AS (
        SELECT dataset_id, tier,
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
    WHERE d.dataset_id = t.dataset_id
      AND (d.tier, d.state, d.hidden_reason) IS DISTINCT FROM (t.tier, t.state, t.hidden_reason)
    RETURNING t.state, t.hidden_reason
"""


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
