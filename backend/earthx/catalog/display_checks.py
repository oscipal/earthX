"""The display check in Postgres: results, guard, recheck, stack, approval, change, and what may be served (migration
``043``; adr/0039 §8.4, §8.6; A2 plan §6).

- :func:`record_checks` keeps the latest result per entry and art of block (migration ``058``: an entry has a block and
  a result for each of ``map``, ``vector`` and ``raster``); :func:`guard_checks` guards every result of a host or a
  profile that failed for a large share in this run (rule 2): such a result approves nothing and hides nothing.
- :func:`apply_rechecks` hides a visible block that failed its recheck (``check_failed``) and brings one back that
  passes again, directly in Postgres like the link check.
- :func:`stack_rows` is the stack of a run; :func:`apply_display_approvals` is the step of ``catalog-load`` that makes
  the stack of an approved file visible (only with its fingerprint) and takes back a revoked one;
  :func:`apply_display_changes` hides a visible block whose entry changed licence or publisher (``changed``).
- :func:`servable_blocks` is the one rule every way out to a browser uses (A1 plan §5): the block visible with tier and
  approval,
  its entry ``published`` with a licence whose class allows the kind *now* (``paid_offer`` included), and the host of
  the block not blocked. :func:`display_hosts` is the allowlist of the display routes made from it. The approval asks
  the same of a block, with the tier of the same ``catalog-load``.

Nothing here fetches. Only codes and numbers are stored, never a tile or the content of an entry.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

import psycopg

from earthx.catalog.display import DisplayKind, DisplayRules, DisplayTier, art_of_profile
from earthx.catalog.display_approvals import DisplayApproval, stack_fingerprint
from earthx.catalog.display_imports import CONFIRM_AFTER_DAYS, MIN_DAYS_BETWEEN_VERSIONS, artifact_of
from earthx.catalog.display_store import RASTER_READY, grant_of_ref
from earthx.catalog.display_tiles import BlockAddress, Bounds, check_bounds
from earthx.catalog.licences import LicenceTerm
from earthx.gateway import GatewayError, host_of

__all__ = [
    "Applied",
    "CheckResult",
    "DueBlock",
    "Group",
    "StackRow",
    "apply_display_approvals",
    "apply_display_changes",
    "apply_rechecks",
    "assign_batch",
    "display_hosts",
    "drop_legend",
    "due_blocks",
    "due_info_blocks",
    "NOT_UNANSWERED",
    "guard_checks",
    "mark_deep",
    "record_checks",
    "record_info",
    "remember_robots",
    "robots_memory",
    "servable_block",
    "servable_blocks",
    "servable_hosts",
    "servable_sql",
    "stack_rows",
    "used_stems",
    "visible_hosts_and_profiles",
    "write_block",
]

#: The profile of a block without a check yet, by its kind.
_PROFILE_OF_KIND = {
    DisplayKind.MAP_WMS: "map-wms", DisplayKind.MAP_WMTS: "map-wmts", DisplayKind.MAP_OGCAPI: "map-ogcapi",
    DisplayKind.VECTOR: "vector-file", DisplayKind.RASTER: "raster-file", DisplayKind.TABLE: "table-file",
}


@dataclass(frozen=True, slots=True)
class CheckResult:
    dataset_id: str
    profile: str
    host: str
    version: str | None
    outcome: str
    reason: str
    margin: float | None = None


_RECORD = """
            INSERT INTO public.earthx_display_check AS c
                (dataset_id, art, profile, host, version, outcome, reason, margin, checked_at, license_ref, publisher)
            SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s, e.license_ref, e.publisher
            FROM public.earthx_listed_entry e WHERE e.dataset_id = %s
            ON CONFLICT (dataset_id, art) DO UPDATE SET
                attempts = CASE
                    WHEN c.version IS DISTINCT FROM EXCLUDED.version THEN 1
                    WHEN EXCLUDED.outcome IN ('failed', 'noted') AND c.outcome IN ('failed', 'noted')
                        THEN least(c.attempts + 1, 32767)
                    WHEN EXCLUDED.outcome = 'unchecked' THEN c.attempts
                    ELSE 1 END,
                batch = CASE WHEN c.version IS NOT DISTINCT FROM EXCLUDED.version THEN c.batch END,
                profile = EXCLUDED.profile, host = EXCLUDED.host, version = EXCLUDED.version,
                outcome = EXCLUDED.outcome, reason = EXCLUDED.reason, margin = EXCLUDED.margin,
                checked_at = EXCLUDED.checked_at,
                -- The licence and publisher of the stack stay while it does: a change since is a change (changed).
                license_ref = CASE WHEN c.batch IS NOT NULL AND c.version IS NOT DISTINCT FROM EXCLUDED.version
                                   THEN c.license_ref ELSE EXCLUDED.license_ref END,
                publisher = CASE WHEN c.batch IS NOT NULL AND c.version IS NOT DISTINCT FROM EXCLUDED.version
                                 THEN c.publisher ELSE EXCLUDED.publisher END,
                deep = false, deep_outcome = NULL, guarded = false
"""


def record_checks(conn: psycopg.Connection, results: Iterable[CheckResult], checked_at: datetime) -> int:
    """Keep the latest result per entry and art. ``attempts`` counts notes and failures of the same version (abort rule 17); a
    version that changes starts again, and so does a pass. The stack stays while the version does, and with it the
    licence and publisher the entry had when it went into the stack (:func:`assign_batch`); before that, those of
    now. An entry has one result for each art (``art_of_profile``): a result of another art leaves the others alone."""
    rows = [(r.dataset_id, art_of_profile(r.profile), r.profile, r.host, r.version, r.outcome, r.reason, r.margin,
             checked_at, r.dataset_id) for r in results]
    with conn.cursor() as cur:
        cur.executemany(_RECORD, rows)
    return len(rows)


@dataclass(frozen=True, slots=True)
class Group:
    """The results of one run for a host or a profile (``kind``), and whether they are guarded."""

    kind: str
    key: str
    passed: int
    failed: int
    unchecked: int
    guarded: bool


#: Results without an answer that say nothing of the host: a refusal of ``robots.txt`` (the provider's decision), a
#: vector block waiting for its import or for the extent of its data (A4: our own backlog, never the source's failure),
#: a request that waited too long for the turn of the address it shares with other hosts (``address_busy``; Takt je
#: Adresse §3.6: the host did not rest, it is the address that was busy) and one the guard of the run did not send
#: (``guard_closed``, M6-30 V2) or whose network rested (``net_resting``, V4).
NOT_UNANSWERED = (
    "robots", "import_pending", "extent_pending", "convert_pending", "address_busy", "guard_closed", "net_resting"
)


def guard_checks(conn: psycopg.Connection, since: datetime, rules: DisplayRules) -> list[Group]:
    """Guard every result of a host or a profile whose results since ``since`` failed for a large share (rule 2).

    A host: at least ``guard_min_checked`` results and ``guard_failed_share`` of them failed or without an answer. A
    whole profile only on broad failure: ``guard_profile_min_checked`` results, ``guard_profile_failed_share`` and
    failures at ``guard_profile_min_hosts`` hosts at least, so that one large host never guards it (A3 F14, Otto
    30.11.2026). Only checks of a block count, not a probe without an answer: it holds back no block and comes again
    next run (A3b F16, Otto 01.12.2026). What :data:`NOT_UNANSWERED` names never counts (``robots.txt``, a waiting
    import); other
    results without an answer count only from ``guard_min_unanswered`` in a group on. Notes count for neither. Returns
    every group, the guarded ones first, then by size."""
    groups: list[Group] = []
    with conn.cursor() as cur:
        for kind in ("host", "profile"):
            cur.execute(
                f"""
                SELECT {kind}, count(*) FILTER (WHERE outcome = 'passed'), count(*) FILTER (WHERE outcome = 'failed'),
                       count(*) FILTER (WHERE outcome = 'unchecked' AND NOT reason = ANY(%(waiting)s)),
                       count(DISTINCT host) FILTER (WHERE outcome = 'failed'
                           OR (outcome = 'unchecked' AND NOT reason = ANY(%(waiting)s)))
                FROM public.earthx_display_check
                WHERE checked_at >= %(since)s AND outcome <> 'noted' AND version IS NOT NULL GROUP BY {kind}
                """,
                {"since": since, "waiting": list(NOT_UNANSWERED)},
            )
            least, share, spread = ((rules.guard_min_checked, rules.guard_failed_share, 1) if kind == "host" else (
                rules.guard_profile_min_checked, rules.guard_profile_failed_share, rules.guard_profile_min_hosts))
            for key, passed, failed, unchecked, hosts in cur.fetchall():
                unanswered = unchecked if unchecked >= rules.guard_min_unanswered else 0
                asked = passed + failed + unanswered
                guarded = asked >= least and failed + unanswered >= share * asked and hosts >= spread
                groups.append(Group(kind, key, passed, failed, unchecked, guarded))
        hosts = [g.key for g in groups if g.guarded and g.kind == "host"]
        profiles = [g.key for g in groups if g.guarded and g.kind == "profile"]
        if hosts or profiles:
            # A guarded failure is more likely the check's than the block's: it counts for no attempt either.
            cur.execute(
                "UPDATE public.earthx_display_check SET guarded = true,"
                " attempts = CASE WHEN outcome = 'failed' THEN greatest(attempts - 1, 1) ELSE attempts END"
                " WHERE checked_at >= %s AND outcome <> 'noted' AND version IS NOT NULL"
                " AND (host = ANY(%s) OR profile = ANY(%s))",
                (since, hosts, profiles),
            )
    groups.sort(key=lambda g: (not g.guarded, -(g.passed + g.failed + g.unchecked), g.kind, g.key))
    return groups


def apply_rechecks(conn: psycopg.Connection, since: datetime) -> tuple[int, int]:
    """Hide visible blocks whose check of this run failed, unguarded (``check_failed``), and bring back those hidden so
    whose check of this run passed with their version; returns both numbers."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE public.earthx_listed_display d SET state = 'display_hidden', hidden_reason = 'check_failed'
            FROM public.earthx_display_check c
            WHERE c.dataset_id = d.dataset_id AND c.art = d.art AND c.checked_at >= %s AND c.outcome = 'failed'
              AND NOT c.guarded
              AND d.state = 'display_visible'
            """,
            (since,),
        )
        hidden = cur.rowcount
        cur.execute(
            """
            UPDATE public.earthx_listed_display d SET state = 'display_visible', hidden_reason = NULL
            FROM public.earthx_display_check c
            WHERE c.dataset_id = d.dataset_id AND c.art = d.art AND c.checked_at >= %s AND c.outcome = 'passed'
              AND NOT c.guarded
              AND c.version = d.version AND d.state = 'display_hidden' AND d.hidden_reason = 'check_failed'
              AND d.tier IS NOT NULL AND d.approved_on IS NOT NULL
            """,
            (since,),
        )
        return hidden, cur.rowcount


@dataclass(frozen=True, slots=True)
class DueBlock:
    """A block to check in this run, with the extent it is checked against (``None``: it waits, ``no_extent``)."""

    dataset_id: str
    source_id: str
    profile: str
    address: BlockAddress
    bounds: Bounds | None
    state: str
    #: Whether its last check was refused by the host's robots.txt (A3b F17).
    refused: bool = False
    #: The state of the block's query (``offered``, ``failed``; ``None``: not asked yet), its tier and the licence
    #: reference of its entry (A13; the run counts by licence class).
    info_state: str | None = None
    tier: str | None = None
    license_ref: str | None = None

    @property
    def host(self) -> str:
        return _host(self.address.endpoint) or "invalid"

    @property
    def art(self) -> str:
        return self.address.kind.art


def _host(url: str) -> str | None:
    try:
        return host_of(url) or None
    except (ValueError, GatewayError):  # a host the gateway refuses is no host either
        return None


def _box(values: Sequence[float | None]) -> Bounds | None:
    return None if any(v is None for v in values) else (values[0], values[1], values[2], values[3])  # type: ignore[return-value]


_DUE = """
    SELECT d.dataset_id, e.source_id, c.profile, d.kind, d.endpoint, d.version, d.layer, d.style, d.format,
           d.tile_matrix_set, d.legend, ST_XMin(d.bounds), ST_YMin(d.bounds), ST_XMax(d.bounds), ST_YMax(d.bounds),
           d.min_zoom, d.max_zoom, ST_XMin(e.footprint), ST_YMin(e.footprint), ST_XMax(e.footprint),
           ST_YMax(e.footprint), e.extent_basis,
           (SELECT array_agg(ARRAY[ST_XMin(r.outline), ST_YMin(r.outline), ST_XMax(r.outline), ST_YMax(r.outline)])
            FROM public.earthx_region r WHERE r.code = ANY(e.regions)),
           d.state, c.outcome = 'unchecked' AND c.reason = 'robots',
           d.info_endpoint, d.info_layers, d.info_format, d.info_state, d.tier, e.license_ref
    FROM public.earthx_listed_display d
    JOIN public.earthx_listed_entry e ON e.dataset_id = d.dataset_id
    LEFT JOIN public.earthx_display_check c ON c.dataset_id = d.dataset_id AND c.art = d.art
    WHERE e.state IN ('published', 'not_geodata') AND d.tier IS NOT NULL
      -- A table block of an entry hidden as not_geodata is checked too (A21c, F41): its pass is a geo signal for the
      -- next classification, nothing more; it is stacked and shown only once its entry is published.
      AND (e.state = 'published' OR d.kind = 'table')
      AND (%(wms)s OR d.kind <> 'map_wms')
      AND (
        -- Rotation of what is shown, or hidden by a failed recheck (about once a month).
        ((d.state = 'display_visible' OR (d.state = 'display_hidden' AND d.hidden_reason = 'check_failed'))
         AND (c.dataset_id IS NULL OR c.outcome = 'unchecked' OR c.guarded
              OR c.checked_at < %(now)s - make_interval(days => %(recheck)s)
              -- The files of a vector block live 30 days from their last confirmation (A4): the step confirms them
              -- before they run out, not only at the rotation.
              OR (d.kind = 'vector' AND EXISTS (
                  SELECT 1 FROM public.earthx_display_import i
                  WHERE i.dataset_id = d.dataset_id AND i.status = 'done' AND i.outcome = 'passed'
                    AND i.checked_at < %(now)s - make_interval(days => %(confirm)s)
                    AND (i.confirmed_at IS NULL OR i.confirmed_at <= i.checked_at)))
              -- The same for the copy of a raster block (A14 §4.4); a direct block has no files.
              OR (d.kind = 'raster' AND EXISTS (
                  SELECT 1 FROM public.earthx_display_convert i
                  WHERE i.dataset_id = d.dataset_id AND i.status = 'done' AND i.mode = 'convert'
                    AND i.outcome = 'passed' AND i.checked_at < %(now)s - make_interval(days => %(confirm)s)
                    AND (i.confirmed_at IS NULL OR i.confirmed_at <= i.checked_at)))
              -- The same for the file of values of a table block (A21c).
              OR (d.kind = 'table' AND EXISTS (
                  SELECT 1 FROM public.earthx_table_import i
                  WHERE i.dataset_id = d.dataset_id AND i.status = 'done' AND i.outcome = 'passed'
                    AND i.checked_at < %(now)s - make_interval(days => %(confirm)s)
                    AND (i.confirmed_at IS NULL OR i.confirmed_at <= i.checked_at)))
              -- A direct block shows the file where it lies, and GDAL reads whatever is there: one HEAD at most once in
              -- the days a new version waits for its job (QS-6, F-A14b-3, Otto 22.12.2026), so that a version that
              -- changed meanwhile hides the block (``newer_version``) before the rotation finds it.
              OR (d.kind = 'raster' AND d.state = 'display_visible'
                  AND c.checked_at < %(now)s - make_interval(days => %(direct)s)
                  AND EXISTS (
                      SELECT 1 FROM public.earthx_display_convert i
                      WHERE i.dataset_id = d.dataset_id AND i.mode = 'direct' AND i.status = 'done'
                        AND i.outcome = 'passed'))))
        -- What waits for an approval: every run, unless its last failure waits its days or came max_attempts times
        -- (abort rule 17: then only with a new version, which only a new probe brings, or pin), or Otto revoked or
        -- rejected its stack.
        OR ((d.state = 'display_review' OR (d.state = 'display_hidden' AND d.hidden_reason = 'changed'))
            AND (c.batch IS NULL OR NOT c.batch = ANY(%(revoked)s))
            AND (d.dataset_id = ANY(%(pinned)s) OR NOT coalesce(
                (c.outcome IN ('failed', 'noted')
                 AND (c.checked_at > %(now)s - make_interval(days => %(retry)s) OR c.attempts >= %(attempts)s))
                -- A stack pending for Otto keeps its file valid for retry_days before it is checked and stacked anew.
                OR (c.batch = ANY(%(pending)s) AND c.checked_at > %(now)s - make_interval(days => %(retry)s)),
                false)))
      )
    ORDER BY c.checked_at NULLS FIRST, d.dataset_id, d.art
"""


def due_blocks(
    conn: psycopg.Connection, rules: DisplayRules, now: datetime, revoked: Collection[str] = (), *,
    pending: Collection[str] = (), pinned: Collection[str] = (), blocked_hosts: Collection[str] = (),
    held: Callable[[DueBlock], bool] | None = None,
) -> list[DueBlock]:
    """The blocks this run checks: the rotation of visible ones, and every block waiting for an approval. ``revoked``:
    stacks Otto revoked or rejected; ``pending``: stacks waiting for Otto; ``pinned``: Otto's ``pin``. A block on a
    blocked host is never asked for (``blocked.yaml``, scope ``host``); no WMS block is due while ``rules.show_wms`` is
    off (A20). An entry with blocks of two arts has one of them due per run, the one checked longest ago (A23): a run
    holds one block per entry, so the other comes at the next run. ``held`` tells a block the run will not ask (a
    refusal of robots.txt that stands): it is passed over for a block of the entry that can be asked, else it is the
    one of the entry, so the run can say it holds it."""
    with conn.cursor() as cur:
        cur.execute(_DUE, {"now": now, "recheck": rules.recheck_days, "retry": rules.retry_days, "confirm": CONFIRM_AFTER_DAYS,
                           "direct": MIN_DAYS_BETWEEN_VERSIONS,
                           "attempts": rules.max_attempts, "revoked": list(revoked), "pending": list(pending),
                           "pinned": list(pinned), "wms": rules.show_wms})
        rows = cur.fetchall()
    one_each: dict[str, DueBlock] = {}
    for row in rows:
        block = _due_block(row, blocked_hosts)
        if block is None:
            continue
        chosen = one_each.get(row[0])
        if chosen is None or (held is not None and held(chosen) and not held(block)):
            one_each[row[0]] = block
    return list(one_each.values())


def _due_block(row: Sequence[Any], blocked_hosts: Collection[str]) -> DueBlock | None:
    """A row of :data:`_DUE` as a block; ``None`` where its host or its legend's is blocked."""
    kind = DisplayKind(row[3])
    address = BlockAddress(kind, row[4], row[5], row[6], row[7], row[8], row[9], row[10], _box(row[11:15]),
                           row[15], row[16], info_endpoint=row[25], info_layers=row[26], info_format=row[27])
    regions = [tuple(box) for box in row[22] or () if None not in box]
    bounds = check_bounds(_box(row[17:21]), row[21], address.bounds, regions)  # type: ignore[arg-type]
    # The profile of a check of another art than the block (a vector block whose check an image of before A23 wrote with
    # the profile of the map image) is not the profile of this block: the kind says which one.
    profile = row[2] if row[2] and art_of_profile(row[2]) == kind.art else _PROFILE_OF_KIND[kind]
    block = DueBlock(row[0], row[1], profile, address, bounds, row[23], bool(row[24]),
                     row[28], row[29], row[30])
    legend = _host(address.legend) if address.legend and address.legend != "style" else None
    return None if block.host in blocked_hosts or legend in blocked_hosts else block


#: The visible map images of a WMS that have not been asked for their query for ``recheck_days`` (A13 §2.4, F9), with
#: the columns of :data:`_DUE`. K5 (``display_unmodified``) has no query (F1).
_INFO_DUE = _DUE.split("    WHERE e.state")[0] + """    WHERE e.state = 'published' AND d.kind = 'map_wms' AND d.state = 'display_visible' AND d.tier = 'display'
      AND (d.info_checked_at IS NULL OR d.info_checked_at < %(now)s - make_interval(days => %(recheck)s))
    ORDER BY d.info_checked_at NULLS FIRST, d.dataset_id
"""


def due_info_blocks(
    conn: psycopg.Connection, rules: DisplayRules, now: datetime, *, blocked_hosts: Collection[str] = ()
) -> list[DueBlock]:
    """The visible WMS blocks to ask for their query this run, the ones never asked first. A block on a blocked host is
    never asked (``blocked.yaml``, scope ``host``). None while ``rules.show_wms`` is off (A20)."""
    if not rules.show_wms:
        return []
    with conn.cursor() as cur:
        cur.execute(_INFO_DUE, {"now": now, "recheck": rules.recheck_days})
        rows = cur.fetchall()
    return [block for row in rows if (block := _due_block(row, blocked_hosts)) is not None]


def record_info(conn: psycopg.Connection, items: Mapping[str, tuple[str | None, str | None, str | None, str | None]],
                checked_at: datetime) -> int:
    """Write what the query step found, per entry: ``(endpoint, layers, format, state)``, where ``state`` is ``offered``
    or ``failed`` (the three first ``None`` for a source that offers no query, then ``state`` is ``None`` too), and the
    time of the request. An entry the step could not ask is not among ``items`` and keeps its columns."""
    with conn.cursor() as cur:
        cur.executemany(
            """
            UPDATE public.earthx_listed_display
            SET info_endpoint = %s, info_layers = %s, info_format = %s, info_state = %s, info_checked_at = %s
            WHERE dataset_id = %s AND kind = 'map_wms'
            """,
            [(*values, checked_at, dataset_id) for dataset_id, values in sorted(items.items())],
        )
        return cur.rowcount


def robots_memory(conn: psycopg.Connection) -> dict[str, str]:
    """The fingerprint of the robots.txt per host that refused the display step (A3b F17)."""
    with conn.cursor() as cur:
        cur.execute("SELECT host, fingerprint FROM public.earthx_display_robots")
        return dict(cur.fetchall())


def remember_robots(
    conn: psycopg.Connection, refused: Mapping[str, str], cleared: Collection[str], at: datetime
) -> None:
    """Remember the robots.txt of each host that refused something in this run, and forget the hosts whose changed
    robots.txt refused nothing (A3b F17)."""
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO public.earthx_display_robots (host, fingerprint, refused_at) VALUES (%s, %s, %s)"
            " ON CONFLICT (host) DO UPDATE SET fingerprint = EXCLUDED.fingerprint, refused_at = EXCLUDED.refused_at",
            [(host, fingerprint, at) for host, fingerprint in sorted(refused.items())],
        )
        cur.execute("DELETE FROM public.earthx_display_robots WHERE host = ANY(%s)",
                    (sorted(set(cleared) - set(refused)),))


def write_block(
    conn: psycopg.Connection, dataset_id: str, address: BlockAddress, attribution: str | None, tier: str,
    checked_at: datetime,
) -> None:
    """A new block from a probe, waiting for its check and approval (``display_review``). A vector or table block names
    the files its import will write (``artifact``, A4, A21c)."""
    bounds = address.bounds
    artifact = (artifact_of(dataset_id, address.version) if address.kind in (DisplayKind.VECTOR, DisplayKind.TABLE)
                else None)
    conn.execute(
        """
        INSERT INTO public.earthx_listed_display (dataset_id, kind, endpoint, layer, style, format, tile_matrix_set,
            legend, attribution, version, artifact, bounds, min_zoom, max_zoom, checked_at, tier, state,
            info_endpoint, info_layers, info_format)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                CASE WHEN %s::float8 IS NOT NULL THEN ST_MakeEnvelope(%s, %s, %s, %s, 4326) END,
                %s, %s, %s, %s, 'display_review', %s, %s, %s)
        """,
        (dataset_id, address.kind.value, address.endpoint, address.layer, address.style, address.format,
         address.tile_matrix_set, address.legend, attribution, address.version, artifact,
         *((bounds[0], *bounds) if bounds else (None,) * 5), address.min_zoom, address.max_zoom, checked_at, tier,
         address.info_endpoint, address.info_layers, address.info_format),
    )


def drop_legend(conn: psycopg.Connection, dataset_ids: Sequence[str]) -> int:
    """A legend that failed its check is left out, not an error (adr/0039 §8.4). Only the legend of a map image is the
    source's own: a vector or raster block of the same entry keeps its ``style`` (A23)."""
    with conn.cursor() as cur:
        cur.execute("UPDATE public.earthx_listed_display SET legend = NULL WHERE dataset_id = ANY(%s)"
                    " AND legend IS NOT NULL AND art = 'map'", (list(dataset_ids),))
        return cur.rowcount


@dataclass(frozen=True, slots=True)
class StackRow:
    dataset_id: str
    version: str
    source_id: str
    profile: str
    host: str
    margin: float
    art: str = "map"


def stack_rows(
    conn: psycopg.Connection, since: datetime, *, revoked: Collection[str] = (), blocked_hosts: Collection[str] = ()
) -> list[StackRow]:
    """The stack of this run: blocks waiting for an approval whose check of this run passed unguarded with their
    version, their entry published with a tier, not in a revoked stack, the host not blocked."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT c.dataset_id, c.version, e.source_id, c.profile, c.host, coalesce(c.margin, 0), c.art
            FROM public.earthx_display_check c
            JOIN public.earthx_listed_display d ON d.dataset_id = c.dataset_id AND d.art = c.art
            JOIN public.earthx_listed_entry e ON e.dataset_id = c.dataset_id
            WHERE c.checked_at >= %s AND c.outcome = 'passed' AND NOT c.guarded AND c.version = d.version
              AND e.state = 'published' AND d.tier IS NOT NULL
              AND (d.state = 'display_review' OR (d.state = 'display_hidden' AND d.hidden_reason = 'changed'))
              AND (c.batch IS NULL OR NOT c.batch = ANY(%s)) AND NOT c.host = ANY(%s)
            ORDER BY c.dataset_id, c.art
            """,
            (since, list(revoked), list(blocked_hosts)),
        )
        return [StackRow(*row) for row in cur.fetchall()]


def assign_batch(conn: psycopg.Connection, blocks: Sequence[tuple[str, str]], stem: str) -> None:
    """Put blocks (entry and art) in the stack of ``stem`` with the licence and publisher their entries have now: the
    stand that the approval approves, and against which a later change is told (``changed``)."""
    conn.execute(
        "UPDATE public.earthx_display_check c SET batch = %s, license_ref = e.license_ref, publisher = e.publisher"
        " FROM public.earthx_listed_entry e, unnest(%s::text[], %s::text[]) AS b(dataset_id, art)"
        " WHERE e.dataset_id = c.dataset_id AND c.dataset_id = b.dataset_id AND c.art = b.art",
        (stem, [dataset_id for dataset_id, _ in blocks], [art for _, art in blocks]),
    )


def used_stems(conn: psycopg.Connection, day: date) -> frozenset[str]:
    """The stems of ``day`` that rows already carry, also of a file only on an unmerged branch of an earlier run."""
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT batch FROM public.earthx_display_check WHERE batch LIKE %s",
                    (f"{day.isoformat()}-%",))
        return frozenset(row[0] for row in cur.fetchall())


def mark_deep(conn: psycopg.Connection, outcomes: Mapping[tuple[str, str], str]) -> None:
    """Write the result of the deeper check of the blocks (entry and art) in the sample."""
    with conn.cursor() as cur:
        cur.executemany(
            "UPDATE public.earthx_display_check SET deep = true, deep_outcome = %s WHERE dataset_id = %s AND art = %s",
            [(outcome, dataset_id, art) for (dataset_id, art), outcome in outcomes.items()],
        )


def visible_hosts_and_profiles(conn: psycopg.Connection) -> tuple[frozenset[str], frozenset[str]]:
    """The hosts and profiles of the blocks shown now: the sample aims at the others (new hosts, new profiles)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT c.host, c.profile FROM public.earthx_display_check c JOIN public.earthx_listed_display d"
            " ON d.dataset_id = c.dataset_id AND d.art = c.art WHERE d.state = 'display_visible'"
        )
        rows = cur.fetchall()
    return frozenset(r[0] for r in rows), frozenset(r[1] for r in rows)


# --- catalog-load ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Applied:
    """What the approval files did in one ``catalog-load``: blocks made visible and taken back per file, and files
    whose stack no longer matches their fingerprint."""

    published: Mapping[str, int]
    revoked: Mapping[str, int]
    stale: tuple[str, ...]


def _batch_pairs(conn: psycopg.Connection, stem: str) -> list[tuple[str, str]]:
    with conn.cursor() as cur:
        cur.execute("SELECT dataset_id, version FROM public.earthx_display_check WHERE batch = %s", (stem,))
        return [(row[0], row[1] or "") for row in cur.fetchall()]


def apply_display_approvals(
    conn: psycopg.Connection, approvals: Sequence[DisplayApproval], blocked_hosts: Collection[str] = ()
) -> Applied:
    """Make the stack of every approved file visible where its fingerprint is that of the stack in Postgres; take
    back the stack of every revoked file. A block becomes visible only waiting for it, with the version approved,
    its last check passed, its entry published with the licence and publisher of that check, and its host not
    blocked. Idempotent."""
    published: dict[str, int] = {}
    revoked: dict[str, int] = {}
    stale: list[str] = []
    with conn.cursor() as cur:
        for approval in approvals:
            if approval.decision != "approved":
                continue
            if approval.revoked_on is not None:
                cur.execute(
                    """
                    UPDATE public.earthx_listed_display d
                    SET state = CASE WHEN d.state = 'display_hidden' AND d.hidden_reason IN ('licence', 'licence_switch')
                                     THEN d.state ELSE 'display_review' END,
                        hidden_reason = CASE WHEN d.hidden_reason IN ('licence', 'licence_switch')
                                             THEN d.hidden_reason END,
                        approved_on = NULL
                    FROM public.earthx_display_check c
                    WHERE c.dataset_id = d.dataset_id AND c.art = d.art AND c.batch = %s
                      AND d.approved_on IS NOT NULL
                    """,
                    (approval.stem,),
                )
                if cur.rowcount:
                    revoked[approval.stem] = cur.rowcount
                continue
            if stack_fingerprint(_batch_pairs(conn, approval.stem)) != approval.fingerprint:
                stale.append(approval.stem)
                continue
            cur.execute(
                """
                UPDATE public.earthx_listed_display d
                SET state = 'display_visible', hidden_reason = NULL, approved_on = %s
                FROM public.earthx_display_check c, public.earthx_listed_entry e
                WHERE c.dataset_id = d.dataset_id AND c.art = d.art AND e.dataset_id = d.dataset_id AND c.batch = %s
                  AND c.outcome = 'passed' AND NOT c.guarded AND c.version = d.version AND e.state = 'published'
                  AND d.tier IS NOT NULL
                  AND e.license_ref IS NOT DISTINCT FROM c.license_ref AND e.publisher IS NOT DISTINCT FROM c.publisher
                  AND NOT c.host = ANY(%s)
                  AND (d.state = 'display_review' OR (d.state = 'display_hidden' AND d.hidden_reason = 'changed'))
                """,
                (approval.decided_on, approval.stem, list(blocked_hosts)),
            )
            if cur.rowcount:
                published[approval.stem] = cur.rowcount
    return Applied(published, revoked, tuple(stale))


def apply_display_changes(conn: psycopg.Connection) -> int:
    """Hide every visible block, and turn every block hidden by a failed recheck, whose entry's licence or publisher is
    no longer that of its stack (adr/0039 §8.4, adr/0033 §11): ``changed``, until a new check and approval; a pass of
    the recheck alone no longer brings it back."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE public.earthx_listed_display d SET state = 'display_hidden', hidden_reason = 'changed'
            FROM public.earthx_display_check c, public.earthx_listed_entry e
            WHERE c.dataset_id = d.dataset_id AND c.art = d.art AND e.dataset_id = d.dataset_id
              AND (d.state = 'display_visible' OR (d.state = 'display_hidden' AND d.hidden_reason = 'check_failed'))
              AND (e.license_ref IS DISTINCT FROM c.license_ref OR e.publisher IS DISTINCT FROM c.publisher)
            """
        )
        return cur.rowcount


# --- What may be served -----------------------------------------------------------------------------------------------


_SERVABLE = """
    SELECT d.dataset_id, d.kind, d.endpoint, d.version, d.layer, d.style, d.format, d.tile_matrix_set, d.legend,
           ST_XMin(d.bounds), ST_YMin(d.bounds), ST_XMax(d.bounds), ST_YMax(d.bounds), d.min_zoom, d.max_zoom,
           e.license_ref, d.info_endpoint, d.info_layers, d.info_format, d.info_state
    FROM public.earthx_listed_display d
    JOIN public.earthx_listed_entry e ON e.dataset_id = d.dataset_id
    WHERE d.state = 'display_visible' AND d.tier IS NOT NULL AND d.approved_on IS NOT NULL
      AND e.state = 'published' AND e.license_ref IS NOT NULL
      -- A table has no route before A21d (F42): it is served nowhere, also where its block is visible.
      AND d.kind <> 'table'
      AND (%(id)s::text IS NULL OR d.dataset_id = %(id)s) AND (%(art)s::text IS NULL OR d.art = %(art)s)
      AND """ + RASTER_READY.format(d="d")


def _servable(
    rows: Iterable[Sequence[Any]], terms: Mapping[str, LicenceTerm], rules: DisplayRules, blocked_hosts: Collection[str]
) -> dict[tuple[str, str], BlockAddress]:
    found = {}
    for row in rows:
        kind = DisplayKind(row[1])
        if kind is DisplayKind.MAP_WMS and not rules.show_wms:
            continue
        grant = grant_of_ref(row[15], terms, rules)
        tier = grant.tier
        host = _host(row[2])
        if tier is None or not tier.allows(kind) or host is None or host in blocked_hosts:
            continue
        legend = row[8] if row[8] == "style" or (row[8] and _host(row[8]) not in blocked_hosts) else None
        # The query of a click (A13 §4.1, §5): only a block that passed the trial request, and only under the tier
        # ``display`` (K5 allows the unchanged image alone, F1 = 1); a tier that lost the query leaves the fields empty.
        asks = (row[19] == "offered" and tier is DisplayTier.DISPLAY and kind is DisplayKind.MAP_WMS
                and row[16] is not None and _host(row[16]) == host)
        found[(row[0], kind.art)] = BlockAddress(kind, row[2], row[3], row[4], row[5], row[6], row[7], legend, _box(row[9:13]),
                                     row[13], row[14], *(row[16:19] if asks else (None, None, None)),
                                     export=grant.export)
    return found


#: The host of an ``endpoint`` as :func:`_host` spells it for every address a block can hold (``https``, no user, no port
#: worth a name of its own, migration ``042``): lower case, without the dot of the root.
_ENDPOINT_HOST = r"regexp_replace(lower(substring({d}.endpoint FROM '^https://([^/?#:]*)')), '\.$', '')"


def servable_sql(
    terms: Mapping[str, LicenceTerm], rules: DisplayRules, blocked_hosts: Collection[str], *, block: str = "d",
    entry: str = "e",
) -> tuple[str, dict[str, Any]]:
    """The rule of :func:`servable_blocks` as a condition of a statement over ``earthx_listed_display`` (alias ``block``)
    and ``earthx_listed_entry`` (alias ``entry``), with its named parameters, for a search that must find exactly the
    blocks a tile can be asked for (A12a plan §2.2).

    The licences are worked out here, not in SQL: a stored ``license_ref`` is one reference or several joined by ``+``,
    and its grant is the narrowest of its parts (:func:`~earthx.catalog.display.display_grant`). A kind of map image
    needs every part to give a tier; any other kind needs every part to give the full tier, because a K5 part allows
    only the unchanged map image of the source (``DisplayTier.allows``). A reference ``terms`` does not know is in
    neither list, so it allows nothing.

    The host is the one :func:`_host` finds for every address a block holds in practice: lower case ASCII without port or
    dot of the root, a name with a dot, no IP literal (the gateway refuses both of the others). A blocked host is taken
    in both spellings, the IDNA one of the blocklist and the one in Unicode. SQL does not know the IDNA 2003 mapping of
    ``normalize_host`` (``straße`` to ``strasse``) and a name in capitals outside ASCII depends on the collation of
    ``lower()``: a block on such a host that is blocked by the other spelling can show up as a hit whose tile is a ``404``.
    ``tests/integration/test_display_search.py`` holds both rules to each other for every combination of licence classes
    and for the hosts above. A raster block also needs its values and, read in place, the file checked in its version
    (``RASTER_READY``, A14a F8): the same condition in both. A table block is never servable before
    the route of A21d (F42), in both as well."""
    tiers = {ref: grant_of_ref(ref, terms, rules).tier for ref in terms}
    host = _ENDPOINT_HOST.format(d=block)
    blocked = set(blocked_hosts)
    for name in tuple(blocked):
        try:
            blocked.add(name.encode("ascii").decode("idna"))
        except UnicodeError:  # a name that is no IDNA host has only its own spelling
            pass
    condition = f"""
        {block}.state = 'display_visible' AND {block}.tier IS NOT NULL AND {block}.approved_on IS NOT NULL
        AND {entry}.state = 'published' AND {entry}.license_ref IS NOT NULL
        AND (SELECT coalesce(bool_and(part = ANY(CASE WHEN {block}.kind = ANY(%(map_kinds)s::text[])
                                                     THEN %(tier_any)s::text[] ELSE %(tier_full)s::text[] END)), false)
             FROM unnest(string_to_array({entry}.license_ref, '+')) AS part)
        AND {host} ~ '[.]' AND {host} !~ '^[0-9.]+$'
        AND NOT ({host} = ANY(%(blocked_hosts)s::text[]))
        AND {block}.kind <> 'table'
        AND {RASTER_READY.format(d=block)}"""
    if not rules.show_wms:
        condition += f"\n        AND {block}.kind <> 'map_wms'"
    return condition, {
        "tier_any": sorted(ref for ref, tier in tiers.items() if tier is not None),
        "tier_full": sorted(ref for ref, tier in tiers.items() if tier is DisplayTier.DISPLAY),
        "blocked_hosts": sorted(blocked),
        "map_kinds": [kind.value for kind in DisplayKind if kind.is_map_image],
    }


def servable_blocks(
    conn: psycopg.Connection,
    terms: Mapping[str, LicenceTerm],
    rules: DisplayRules,
    blocked_hosts: Collection[str],
    *,
    dataset_id: str | None = None,
    art: str | None = None,
) -> dict[tuple[str, str], BlockAddress]:
    """Every block that may be served, by entry and art (A1 plan §5, A23): visible with tier and approval, its entry
    published with a licence whose class allows the kind under ``rules`` now, its host not blocked. With ``dataset_id``
    or ``art`` only those; a legend on a blocked host is left out. The allowlist and the tile and legend routes (:func:`servable_block`)
    ask the same; the approval in ``catalog-load`` asks it of a block, with the tier the step before worked out."""
    with conn.cursor() as cur:
        cur.execute(_SERVABLE, {"id": dataset_id, "art": art})
        rows = cur.fetchall()
    return _servable(rows, terms, rules, blocked_hosts)


async def servable_block(
    conn: Any, dataset_id: str, art: str, terms: Mapping[str, LicenceTerm], rules: DisplayRules,
    blocked_hosts: Collection[str],
) -> BlockAddress | Literal["gone"] | None:
    """The block of ``art`` of one entry for the tile, legend and click routes (A3, A13; each route asks for its own
    art, A23), on an async connection of ``api``: by the rule of :func:`servable_blocks`; ``"gone"`` for a tombstone
    (``410``), ``None`` where nothing may be served (``404``)."""
    async with conn.cursor() as cur:
        await cur.execute("SELECT state FROM public.earthx_listed_entry WHERE dataset_id = %s", (dataset_id,))
        state = await cur.fetchone()
        if state is not None and state[0] == "tombstone":
            return "gone"
        await cur.execute(_SERVABLE, {"id": dataset_id, "art": art})
        rows = await cur.fetchall()
    return _servable(rows, terms, rules, blocked_hosts).get((dataset_id, art))


async def servable_hosts(
    conn: Any, terms: Mapping[str, LicenceTerm], rules: DisplayRules, blocked_hosts: Collection[str],
    *, art: str | None = None,
) -> frozenset[str]:
    """:func:`display_hosts` on an async connection of ``api``: the allowlist of the display routes; with ``art`` that of
    the blocks of one art (the raster files the tiler reads in place, A14b)."""
    async with conn.cursor() as cur:
        await cur.execute(_SERVABLE, {"id": None, "art": art})
        rows = await cur.fetchall()
    return _hosts(_servable(rows, terms, rules, blocked_hosts).values(), blocked_hosts)


def display_hosts(
    conn: psycopg.Connection, terms: Mapping[str, LicenceTerm], rules: DisplayRules, blocked_hosts: Collection[str]
) -> frozenset[str]:
    """The allowlist of the display routes (adr/0039 §8.6): the hosts of the servable blocks, and of their legends."""
    return _hosts(servable_blocks(conn, terms, rules, blocked_hosts).values(), blocked_hosts)


def _hosts(blocks: Iterable[BlockAddress], blocked_hosts: Collection[str]) -> frozenset[str]:
    hosts = set()
    for block in blocks:
        legend = _host(block.legend) if block.legend and block.legend != "style" else None
        hosts.update(h for h in (_host(block.endpoint), legend) if h)
    return frozenset(hosts - set(blocked_hosts))
