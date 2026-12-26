"""T-C: the migration runner against a real Postgres.

pgstac keeps its own migrations; this runner is only for what EarthX adds next to it.
What it has to get right is the part that is easy to get wrong: applying a file and
recording it together, noticing a file that changed after it was applied, and doing
nothing on a second run.
"""

from __future__ import annotations

import psycopg
import pytest

from earthx.catalog.schema import (
    MIGRATIONS_DIR,
    MigrationError,
    applied_migrations,
    apply_migrations,
    discover_migrations,
    ensure_bookkeeping,
)
from tests.integration.conftest import SHIPPED_TABLES, is_local_host, missing_postgres_env


def _forget_migrations(conn) -> None:
    """Start from a database that has never seen these migrations.

    Every table, because ``earthx.catalog.load`` commits: after a full run the
    database really has the bookkeeping rows of the shipped migrations and the tables
    they created, and a test that reuses version 002 for a file of its own would
    otherwise read that row as "the same migration, edited".
    """
    conn.execute("DROP TABLE IF EXISTS earthx_migrations")
    for table in SHIPPED_TABLES:
        conn.execute(f"DROP TABLE IF EXISTS {table}")


class TestDiscovery:
    def test_the_shipped_migrations_are_what_earthx_adds_next_to_pgstac(self) -> None:
        """pgstac holds the collections; our own tables are the application caches
        (the search cache of M1-06/E4, the statistics cache of M2-04, adr/0006 §5),
        the materialize run log of M3-11b (plan §3.5), the place-search cache and
        rate slot of M3-07a, the job queue of M4-08a (adr/0013 §5.1) the side files of an export and a run's disk need (M4-11a), the day of acquisition of a job's scenes (M4-11b-1), whether its area is the scenes' union and where a place-search area came from (M4-30), the permalink of an order (M4-19e), the years a job's scenes were acquired in (NM4-01), the jobs behind a bundle download (UI-01e), the deletion term of a job (NM4-27), the index of the dataset search (M5-22b), the requests for and the state of the overview pyramids (M5-30b part 8b), the turns of their upkeep (M5-38), the listed entries and the region outlines (M5-40), the shared turns, places and breaker per host and the charge of a file read to the turn (M5-37), the state of a source per unit (M5-58; 026–028 are M5-19 PR 2's), the stacks of harvested listed entries and their approval the municipalities of their place texts and the delivery through the provider's page (M5-20), the health check of every full entry and the schedule of the harvester (M5-24), the display block of a listed entry (adr/0039 A1), the check of the display way (adr/0039 A2), the accounts of `identity` (M6-17b) and the boundary sets of the statistics map (A21a) and the keys of the display tables per art (A23b) and the keys of the users at their account (M5-45) and the table blocks and their imports (A21c)."""
        assert [(m.version, m.name) for m in discover_migrations()] == [
            ("002", "search_cache"),
            ("003", "stats_cache"),
            ("004", "materialize_runs"),
            ("005", "geocode"),
            ("006", "jobs"),
            ("007", "run_attachments"),
            ("008", "run_disk"),
            ("009", "job_acquired_on"),
            ("010", "job_scene_aoi"),
            ("011", "job_aoi_provenance"),
            ("012", "permalink"),
            ("013", "job_acquisition_years"),
            ("014", "bundle"),
            ("015", "job_deleted"),
            ("016", "dataset_search"),
            ("017", "mosaic_selection"),
            ("018", "overview"),
            ("019", "overview_upkeep"),
            ("020", "overview_omitted"),
            ("021", "listed_entry"),
            ("022", "source_host"),
            ("023", "source_account"),
            ("024", "harvest"),
            ("025", "extractor_version"),
            ("026", "harvest_listing_moved"),
            ("027", "harvest_pass"),
            ("028", "harvest_budget_rest"),
            ("029", "materialize_units"),
            ("030", "harvest_keyset"),
            ("031", "materialize_unit_expires"),
            ("032", "listing_approval"),
            ("033", "municipality"),
            ("034", "delivery_page"),
            ("035", "listed_search"),
            ("036", "listed_search_without_box"),
            ("037", "link_check"),
            ("038", "search_geometry"),
            ("039", "search_embedding"),
            ("040", "health_check"),
            ("041", "schedule_run"),
            ("042", "listed_display"),
            ("043", "display_check"),
            ("044", "display_import"),
            ("045", "display_robots"),
            ("046", "display_search_extent"),
            ("047", "display_search_area"),
            ("048", "display_info"),
            ("049", "display_convert"),
            ("050", "display_raster"),
            ("051", "identity"),
            ("052", "job_owner"),
            ("053", "source_guard"),
            ("054", "source_guard_run"),
            ("055", "boundary"),
            ("056", "account_terms"),
            ("057", "display_block_per_art"),
            ("058", "display_keys_per_art"),
            ("059", "user_keys"),
            ("060", "key_check_tried"),
            ("061", "table_import"),
            ("062", "display_import_types"),
            ("063", "display_import_mixed"),
            ("064", "display_convert_newer"),
            ("065", "key_confirmation"),
            ("066", "table_print"),
            ("067", "keyed_runs"),
            ("068", "account_browser_tag"),
            ("069", "boundary_austria"),
        ]

    def test_a_missing_directory_is_an_error_not_an_empty_run(self, tmp_path) -> None:
        """A typo in a path must not read as "nothing to apply"."""
        with pytest.raises(MigrationError, match="not a directory"):
            discover_migrations(tmp_path / "typo")

    def test_a_badly_named_file_is_an_error_not_a_skip(self, tmp_path) -> None:
        """A migration nobody notices is exactly what this guards against."""
        (tmp_path / "add_cache.sql").write_text("SELECT 1;")
        with pytest.raises(MigrationError, match="nnn"):
            discover_migrations(tmp_path)

    def test_two_files_with_the_same_number_are_an_error(self, tmp_path) -> None:
        (tmp_path / "001_a.sql").write_text("SELECT 1;")
        (tmp_path / "001_b.sql").write_text("SELECT 2;")
        with pytest.raises(MigrationError, match="duplicate"):
            discover_migrations(tmp_path)


class TestApplying:
    def test_a_fresh_database_gets_every_migration(self, conn, tmp_path) -> None:
        _forget_migrations(conn)
        (tmp_path / "001_first.sql").write_text("CREATE TEMP TABLE first_step (id int);")
        (tmp_path / "002_second.sql").write_text("CREATE TEMP TABLE second_step (id int);")

        assert apply_migrations(conn, tmp_path) == ("001", "002")
        assert set(applied_migrations(conn)) == {"001", "002"}

    def test_a_second_run_applies_nothing(self, conn, tmp_path) -> None:
        _forget_migrations(conn)
        (tmp_path / "001_first.sql").write_text("CREATE TEMP TABLE first_step (id int);")
        apply_migrations(conn, tmp_path)
        assert apply_migrations(conn, tmp_path) == ()

    def test_the_runner_brings_its_own_bookkeeping_table(self, conn) -> None:
        """It is the runner's, not a migration — otherwise every directory needs a copy."""
        _forget_migrations(conn)
        assert applied_migrations(conn) == {}

        apply_migrations(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('earthx_migrations')")
            assert cur.fetchone()[0] is not None

    def test_ensure_bookkeeping_runs_twice_without_complaint(self, conn) -> None:
        _forget_migrations(conn)
        ensure_bookkeeping(conn)
        ensure_bookkeeping(conn)
        assert applied_migrations(conn) == {}

    def test_an_edited_migration_is_refused(self, conn, tmp_path) -> None:
        """Editing an applied migration would leave databases silently different."""
        (tmp_path / "001_thing.sql").write_text("CREATE TEMP TABLE thing (id int);")
        apply_migrations(conn, tmp_path)

        (tmp_path / "001_thing.sql").write_text("CREATE TEMP TABLE thing (id bigint);")
        with pytest.raises(MigrationError, match="changed after it was applied"):
            apply_migrations(conn, tmp_path)

    def test_a_failing_migration_records_nothing(self, conn, tmp_path) -> None:
        """File and bookkeeping row go in one transaction, or neither does.

        No rollback here on purpose: rolling back would also undo the bookkeeping
        table and make ``applied_migrations`` return {} whatever the runner did — the
        assertion would then hold even without a transaction around the migration.
        The savepoint is what leaves the connection usable after the failure, so
        reading the bookkeeping straight afterwards is the actual test.
        """
        (tmp_path / "001_broken.sql").write_text("CREATE TEMP TABLE ok (id int); SELECT no_such_function();")
        with pytest.raises(psycopg.errors.UndefinedFunction):
            apply_migrations(conn, tmp_path)

        assert "001" not in applied_migrations(conn)

    def test_a_failure_leaves_the_migrations_before_it_applied(self, conn, tmp_path) -> None:
        """Each migration is its own savepoint, so the run stops where it broke."""
        _forget_migrations(conn)
        (tmp_path / "001_first.sql").write_text("CREATE TEMP TABLE first_step (id int);")
        (tmp_path / "002_broken.sql").write_text("SELECT no_such_function();")

        with pytest.raises(psycopg.errors.UndefinedFunction):
            apply_migrations(conn, tmp_path)

        applied = applied_migrations(conn)
        assert "001" in applied
        assert "002" not in applied

    def test_a_later_migration_is_applied_on_top(self, conn, tmp_path) -> None:
        _forget_migrations(conn)
        (tmp_path / "001_first.sql").write_text("CREATE TEMP TABLE first_step (id int);")
        assert apply_migrations(conn, tmp_path) == ("001",)

        (tmp_path / "002_second.sql").write_text("CREATE TEMP TABLE second_step (id int);")
        assert apply_migrations(conn, tmp_path) == ("002",)

    def test_a_lower_number_that_arrives_later_is_applied_too(self, conn, tmp_path) -> None:
        """Two branches number their migrations side by side (M5-58: 029 here, 026–028 in M5-19 PR 2): whichever is
        merged first, a database that already has the higher number takes the lower ones on the next start."""
        _forget_migrations(conn)
        (tmp_path / "001_first.sql").write_text("CREATE TEMP TABLE first_step (id int);")
        (tmp_path / "003_third.sql").write_text("CREATE TEMP TABLE third_step (id int);")
        assert apply_migrations(conn, tmp_path) == ("001", "003")

        (tmp_path / "002_second.sql").write_text("CREATE TEMP TABLE second_step (id int);")
        assert apply_migrations(conn, tmp_path) == ("002",)
        assert set(applied_migrations(conn)) >= {"001", "002", "003"}


def test_the_migrations_directory_says_what_lies_in_it_and_why() -> None:
    """A numbering that starts at 002 reads as a lost file unless it is explained."""
    readme = (MIGRATIONS_DIR / "README.md").read_text(encoding="utf-8")
    assert "002_search_cache.sql" in readme
    assert "M1-06" in readme


class TestTheGuardsOnTheFixtures:
    """The path that may break without anyone noticing, because it hides the others."""

    def test_every_required_variable_is_reported(self) -> None:
        assert missing_postgres_env({}) == ("PGHOST", "PGUSER", "PGDATABASE")

    def test_an_empty_value_counts_as_missing(self) -> None:
        env = {"PGHOST": "", "PGUSER": "earthx", "PGDATABASE": "earthx"}
        assert missing_postgres_env(env) == ("PGHOST",)

    def test_a_complete_environment_reports_nothing(self) -> None:
        env = {"PGHOST": "127.0.0.1", "PGUSER": "earthx", "PGDATABASE": "earthx"}
        assert missing_postgres_env(env) == ()

    @pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "postgres"])
    def test_local_hosts_are_allowed(self, host: str) -> None:
        assert is_local_host(host)

    @pytest.mark.parametrize("host", ["db.example.com", "10.0.0.5", "127.0.0.1.example.com"])
    def test_anything_else_is_not(self, host: str) -> None:
        """These tests drop schemas; a shared database must not be reachable by accident."""
        assert not is_local_host(host)
