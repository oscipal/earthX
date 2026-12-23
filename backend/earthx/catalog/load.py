"""Command line entry point: bring a database up to date with the registry.

    python -m earthx.catalog.load

Runs the migrations this package owns, checks that pgstac matches the pin, writes
every registry entry as a collection, removes the federated collections the registry
no longer lists, removes the pyramid rows of prototype sources the registry does not carry (adr/0024 R6; the worker
deletes their objects), brings the index of the dataset search in line (M5-22b), writes the region outlines and the
hand entries of ``listed/`` into the table of listed entries and applies ``blocked.yaml`` to it (M5-40), copies the
boundary sets of ``boundaries.yaml`` into ``earthx_boundary_set`` for the worker's build (A21a), publishes
the stacks of the approved files under ``approvals/`` and hides again what a revoked one published (M5-20), sets the
display tier and state of every display block from the licences and ``display_rules.yaml`` (adr/0039 A1), makes the
stacks of the approved files under ``approvals/display/`` visible and hides blocks whose licence or publisher changed
(adr/0039 A2), marks the
listings a full entry names (``also_listed_as``) as its duplicates, brings the
rows of the published listed entries in the search index in line, and commits. After the commit it gives every row of
the index without a vector of the model one, a batch per transaction (M5-23), where the image has the model.
Idempotent from end to end: a second run migrates nothing, rewrites the same
collections and writes no row of the search index. At its end it prints the time
of each step (``time <step>: <seconds> s``), nothing of the entries (M5-66).

Not part of the four processes of architekturplan.md 3.2 — it is the step that
prepares the catalogue for them, like `pypgstac migrate` prepares the schema.
Connection details come from the environment (``PGHOST`` and friends).
"""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

from earthx.catalog.approvals import load_approvals, publish
from earthx.catalog.boundaries import load_boundaries
from earthx.catalog.boundary_store import write_boundary_sets
from earthx.catalog.datasets import registry
from earthx.catalog.display import read_display_rules
from earthx.catalog.display_approvals import read_display_approvals
from earthx.catalog.display_checks import apply_display_approvals, apply_display_changes
from earthx.catalog.display_store import apply_display_licences, apply_search_extents
from earthx.catalog.embedding import MODEL_ENV, load_embedder
from earthx.catalog.licences import load_licences
from earthx.catalog.listed import (
    BlockScope,
    load_blocked,
    load_catalog_tags,
    load_listed,
    load_region_tolerances,
    load_regions,
)
from earthx.catalog.listed_store import apply_blocklist, supersede, write_hand_entries, write_regions
from earthx.catalog.listing_store import mark_listings, withdraw
from earthx.catalog.municipalities import load_municipalities, write_municipalities
from earthx.catalog.pgstac import PgstacError, load_registry, remove_prototype_overviews
from earthx.catalog.registry import ConfigError
from earthx.catalog.schema import apply_migrations
from earthx.catalog.search_index import write_embeddings, write_listed_search_index, write_search_index
from earthx.catalog.sources import read_sources
from earthx.catalog.table_imports import built_levels, request_for_recipes
from earthx.catalog.table_recipes import load_table_recipes
from earthx.catalog.table_scope import TableScope


class _Steps:
    """The time of each step of a run, printed at its end (M5-66): names and seconds, nothing of the entries."""

    def __init__(self) -> None:
        self.times: list[tuple[str, float]] = []

    @contextmanager
    def __call__(self, name: str) -> Iterator[None]:
        started = time.perf_counter()
        try:
            yield
        finally:
            self.times.append((name, time.perf_counter() - started))

    def print(self) -> None:
        for name, seconds in self.times:
            print(f"time {name}: {seconds:.2f} s")
        print(f"time total: {sum(seconds for _, seconds in self.times):.2f} s")


def main() -> int:
    step = _Steps()
    try:
        with step("read files"):
            datasets = registry()
            # Every file is read and checked before the database is touched: a bad line stops the run with nothing
            # written.
            hand_entries = load_listed()
            blocklist = load_blocked()
            regions = load_regions()
            region_tolerances = load_region_tolerances()
            load_catalog_tags()
            sources = read_sources()
            # Checked like every file of the image, though only the report of the harvest reads them (adr/0033 §6.2).
            licences = load_licences(sources)
            boundaries = load_boundaries(licences.terms)
            # The reading recipes of tables (A28), checked like every file before the database is touched.
            recipes = load_table_recipes({source.country for source in boundaries})
            display_rules = read_display_rules()
            approvals = load_approvals()
            display_approvals = read_display_approvals()
            municipalities = load_municipalities()
            embedder = load_embedder()
    except ConfigError as error:
        print(f"load failed: {error}", file=sys.stderr)
        return 1
    try:
        # One transaction for the whole run: either the database ends up matching the
        # registry, or it is left exactly as it was.
        with psycopg.connect(autocommit=False) as conn:
            # Each statement runs once per run: compiling it costs more than it saves (0.85 s of the hashes of 10⁵
            # listed entries, M5-66).
            conn.execute("SET LOCAL jit = off")
            with step("migrations"):
                applied = apply_migrations(conn)
            with step("collections"):
                outcome = load_registry(conn, datasets)
                prototype_rows = remove_prototype_overviews(conn, [config.dataset_id for config in datasets])
            with step("search index of full entries"):
                index = write_search_index(conn, datasets)
            full_ids = [config.dataset_id for config in datasets] + [gone.dataset_id for gone in datasets.retired]
            with step("regions"):
                regions_changed = write_regions(conn, regions)
            with step("municipalities"):
                # After the regions: a municipality refers to its canton.
                municipalities_changed = write_municipalities(conn, municipalities)
            with step("boundary sets"):
                # The copy of boundaries.yaml the worker builds from (A21a); a changed file is built again.
                boundary_sets = write_boundary_sets(conn, boundaries)
            with step("table imports for recipes"):
                # Only requests, at most 500 a run (A28 F5): the worker fetches through the gateway at its spacing.
                # Of the entries the table queue takes (D2): published, or not_geodata of a statistics office.
                table_scope = TableScope.of(built_levels(conn), {key: source.country for key, source in sources.items()},
                                            display_rules.statistics_publishers)
                recipes_asked, recipes_left = request_for_recipes(
                    conn, [(recipe.country, recipe.print, recipe.ref) for recipe in recipes.recipes], table_scope)
            with step("hand entries and blocklist"):
                # First the rows a full entry took over: a hand entry that went full leaves listed/ in the same
                # commit, and its row is then superseded, not a tombstone (adr/0033 §11).
                superseded = supersede(conn, full_ids)
                listed, blocked_hand = write_hand_entries(conn, hand_entries, blocklist, full_ids=full_ids)
                tombstones = apply_blocklist(conn, blocklist)
            with step("listings of full entries"):
                # The listings a full entry names (also_listed_as) are its duplicates, whatever the last report knew
                # (§11).
                taken_over = mark_listings(conn, datasets.listings)
            with step("licence rules taken back"):
                # A licence rule Otto took back hides its entries at once (adr/0033 §9), before anything is published.
                withdrawn = withdraw(conn, licences.granted)
            with step("approvals"):
                published = publish(conn, approvals)
            with step("display blocks"):
                # After the approvals: a block follows the state of its entry; paid_offer takes effect here (adr/0039
                # §7.2), without a run and without a request to a source.
                display = apply_display_licences(conn, licences.terms, display_rules)
                # Then the approval files of the display way and the changes of licence or publisher (adr/0039 §8.4).
                blocked_hosts = [line.host for line in blocklist if line.scope is BlockScope.HOST and line.host]
                display_approved = apply_display_approvals(conn, display_approvals, blocked_hosts)
                display_changed = apply_display_changes(conn)
                # The area a search for map images meets (A12a, A12e): after the blocks of tombstones are gone.
                countries = {source_id: source.country for source_id, source in sources.items()}
                search_areas = apply_search_extents(conn, countries, region_tolerances)
            with step("search index of listed entries"):
                # Last: the listed entries of the index are the ones published now.
                listed_index = write_listed_search_index(conn, full_ids)
            with step("commit"):
                conn.commit()
            embedded = None
            if embedder is not None:
                # After the commit, a batch per transaction (M5-42 F6 = 1): an interrupted run keeps what it embedded,
                # and the next one embeds the rest.
                with step("embeddings"):
                    started = time.perf_counter()
                    embedded = write_embeddings(conn, embedder)
                    embedding_seconds = time.perf_counter() - started
    except (ConfigError, PgstacError, psycopg.Error) as error:
        print(f"load failed: {error}", file=sys.stderr)
        return 1

    print(f"migrations applied: {', '.join(applied) if applied else 'none'}")
    print(f"collections written: {', '.join(outcome.written)}")
    print(f"collections removed: {', '.join(outcome.removed) if outcome.removed else 'none'}")
    print(f"overview rows of prototype sources removed: {prototype_rows}")
    print(f"search index written: {', '.join(index.written) if index.written else 'none'}")
    print(f"search index removed: {', '.join(index.removed) if index.removed else 'none'}")
    print(f"search index rows of listed entries written: {listed_index.written}, removed: {listed_index.removed}")
    if embedded is None:
        print(f"embeddings: none, no model configured ({MODEL_ENV})")
    else:
        rate = embedded.written / embedding_seconds if embedded.written else 0.0
        print(f"embeddings written: {embedded.written} of {embedded.missing} in {embedding_seconds:.1f} s ({rate:.0f}/s)")
    print(f"region rows changed: {regions_changed}")
    print(f"municipality rows changed: {municipalities_changed}")
    print(
        f"boundary sets new: {boundary_sets.inserted}, updated: {boundary_sets.updated}, "
        f"to build again: {boundary_sets.rebuilt}, removed: {boundary_sets.removed}"
    )
    print(f"table recipes: {len(recipes.recipes)}")
    print(f"table imports requested again for recipes: {recipes_asked}, left for the next run: {recipes_left}")
    print(f"listed hand entries written: {', '.join(listed) if listed else 'none'}")
    print(f"listed hand entries left out as blocked: {', '.join(blocked_hand) if blocked_hand else 'none'}")
    print(f"listed entries superseded by a full entry: {', '.join(superseded) if superseded else 'none'}")
    print(f"listed entries taken over by a full entry (also_listed_as): {', '.join(taken_over) if taken_over else 'none'}")
    print(f"listed entries turned into tombstones by the blocklist: {tombstones}")
    print(f"listed entries back on the waiting list, their licence rule taken back: {withdrawn}")
    for name, count in sorted(published.published.items()):
        print(f"listed entries published by {name}: {count}")
    for name, count in sorted(published.revoked.items()):
        print(f"listed entries hidden again by the revoked {name}: {count}")
    for name in published.stale:
        print(f"approval not applied, its stack expired (a later report took it over): {name}")
    print(f"display blocks removed with their entry: {display.removed}, updated: {display.updated}")
    for reason, count in display.hidden.items():
        print(f"display blocks hidden by the licence ({reason}): {count}")
    for name, count in sorted(display_approved.published.items()):
        print(f"display blocks made visible by approvals/display/{name}.yaml: {count}")
    for name, count in sorted(display_approved.revoked.items()):
        print(f"display blocks taken back by the revoked approvals/display/{name}.yaml: {count}")
    for name in display_approved.stale:
        print(f"display approval not applied, its stack changed since: approvals/display/{name}.yaml")
    print(f"display blocks hidden for a change of licence or publisher: {display_changed}")
    print(f"display block search areas written: {search_areas.written}")
    print(f"display blocks searched by their region only (extent of the source beyond it): {search_areas.region_only}")
    step.print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
