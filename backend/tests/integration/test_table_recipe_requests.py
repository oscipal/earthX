"""T-C: ``catalog-load`` asks again for the table imports a reading recipe may change (A28; plan §6.2, F5 with Otto's
condition of 23.12.2026): only requests, at most 500 a run, the rest counted and asked for in the next run. Nothing is
fetched: the worker fetches through ``gateway`` at the spacing of every import. Rows and prints are invented."""

from __future__ import annotations

import socket

import pytest

from earthx.catalog import table_recipes
from earthx.catalog.load import main as load_catalog
from earthx.catalog.table_imports import MAX_AGAIN, request_for_recipes
from earthx.catalog.table_scope import TableScope
from tests.integration.listed_rows import insert_row

PRINT = "v1 DE csv-semicolon\nhead kreis | name | einwohner\nbody n t n"
OTHER = "v1 DE csv-semicolon\nhead kreis | einwohner\nbody n n"
OFFICE = "Statistikamt Muster"
#: The scope of the table queue: districts built in DE, one statistics office (A21c, F30).
SCOPE = TableScope.of({("DE", "district")}, {"src-1": "DE"}, [OFFICE])


def _import(conn, dataset_id: str, *, status: str = "done", code: str = "keys_unmatched", layout: str | None = None,
            recipe: str | None = None, state: str = "published", publisher: str = OFFICE,
            title: str = "Einwohner der Kreise") -> None:
    insert_row(conn, dataset_id, state=state, publisher=publisher, title=title)
    done = status == "done"
    conn.execute(
        "INSERT INTO public.earthx_table_import (dataset_id, version, source, host, country, status, reason, outcome,"
        " check_reason, format, checked_at, layout_print, recipe, updated_at)"
        " VALUES (%s, 'aaaa0001', 'https://stat.example.org/t.csv', 'stat.example.org', 'DE', %s, %s, %s, %s, %s,"
        " CASE WHEN %s THEN now() END, %s, %s, now() - interval '1 day')",
        (dataset_id, status, None if done else code, "failed" if done else None,
         code if done else None, "csv" if done else None, done, layout, recipe),
    )


def _state(conn, dataset_id: str) -> tuple:
    return conn.execute("SELECT status, check_reason, reason, layout_print, recipe FROM public.earthx_table_import"
                        " WHERE dataset_id = %s", (dataset_id,)).fetchone()


def test_a_refusal_for_its_layout_without_a_print_is_asked_for_again_once(conn) -> None:
    _import(conn, "t-old")
    _import(conn, "t-reader", status="failed", code="key_breakdown")
    _import(conn, "t-printed", layout=PRINT)
    assert request_for_recipes(conn, [], SCOPE) == (2, 0)
    assert _state(conn, "t-old") == ("queued", None, None, None, None)
    assert _state(conn, "t-reader")[0] == "queued" and _state(conn, "t-printed")[0] == "done"
    assert request_for_recipes(conn, [], SCOPE) == (0, 0)


def test_a_print_a_recipe_names_is_asked_for_again_until_it_was_read_with_its_revision(conn) -> None:
    _import(conn, "t-match", layout=PRINT)
    _import(conn, "t-tried", layout=PRINT, recipe="de-wide@2")
    _import(conn, "t-older", status="failed", code="layout_unknown", layout=PRINT, recipe="de-wide@1")
    _import(conn, "t-other", layout=OTHER)
    _import(conn, "t-ch", layout=PRINT)
    conn.execute("UPDATE public.earthx_table_import SET country = 'CH' WHERE dataset_id = 't-ch'")
    assert request_for_recipes(conn, [("DE", PRINT, "de-wide@2")], SCOPE) == (2, 0)
    assert [_state(conn, d)[0] for d in ("t-match", "t-tried", "t-older", "t-other", "t-ch")] == [
        "queued", "done", "queued", "done", "done"]


def test_the_entries_are_those_the_table_queue_takes_not_geodata_of_a_statistics_office_too(conn) -> None:
    # D2 (Otto 23.12.2026): the tables of the offices lie mostly in not_geodata.
    _import(conn, "t-office", state="not_geodata")
    _import(conn, "t-office-case", state="not_geodata", publisher="  statistikamt   MUSTER ")
    _import(conn, "t-other", state="not_geodata", publisher="Example Harvest Office")
    _import(conn, "t-published-other", publisher="Example Harvest Office")
    _import(conn, "t-no-level", title="Einwohner insgesamt")
    _import(conn, "t-one-area", title="Kreis Muster: Einwohner in Musterstadt")
    _import(conn, "t-unbuilt", title="Einwohner der Gemeinden")
    assert request_for_recipes(conn, [], SCOPE) == (3, 0)
    assert [d for d in ("t-office", "t-office-case", "t-other", "t-published-other", "t-no-level", "t-one-area",
                        "t-unbuilt") if _state(conn, d)[0] == "queued"] == ["t-office", "t-office-case",
                                                                           "t-published-other"]


def test_other_endings_and_entries_no_longer_published_are_left_alone(conn) -> None:
    _import(conn, "t-passed", code="values_constant")
    _import(conn, "t-boundaries", code="no_boundaries")
    _import(conn, "t-fetch", status="failed", code="fetch_failed")
    _import(conn, "t-hidden", state="in_review")
    conn.execute("UPDATE public.earthx_table_import SET outcome = 'passed', check_reason = 'ok',"
                 " boundary_set = 'de-district', boundary_stand = '2023-12-31', regions = 1, west = 9, south = 50,"
                 " east = 10, north = 51 WHERE dataset_id = 't-passed'")
    assert request_for_recipes(conn, [], SCOPE) == (0, 0)


def test_a_run_asks_for_at_most_500_and_counts_the_rest_for_the_next(conn) -> None:
    assert MAX_AGAIN == 500
    for i in range(MAX_AGAIN + 7):
        _import(conn, f"t-{i:04d}")
    conn.execute("UPDATE public.earthx_table_import SET updated_at = updated_at - make_interval(secs => 1000 - "
                 "substr(dataset_id, 3)::int)")
    assert request_for_recipes(conn, [], SCOPE) == (MAX_AGAIN, 7)
    waiting = conn.execute("SELECT dataset_id FROM public.earthx_table_import WHERE status = 'done'"
                           " ORDER BY dataset_id").fetchall()
    # The oldest first: the seven newest wait for the next run.
    assert [row[0] for row in waiting] == [f"t-{i:04d}" for i in range(MAX_AGAIN, MAX_AGAIN + 7)]
    assert request_for_recipes(conn, [], SCOPE) == (7, 0)
    assert request_for_recipes(conn, [], SCOPE, limit=3) == (0, 0)


def test_the_cap_counts_only_the_entries_of_the_scope(conn) -> None:
    for i in range(4):
        _import(conn, f"t-in-{i}", state="not_geodata")
        _import(conn, f"t-out-{i}", state="not_geodata", publisher="Example Harvest Office")
    assert request_for_recipes(conn, [], SCOPE, limit=3) == (3, 1)
    assert request_for_recipes(conn, [], SCOPE, limit=3) == (1, 0)


@pytest.mark.parametrize("limit", [0, -1, MAX_AGAIN + 1])
def test_a_limit_beyond_500_is_refused(conn, limit: int) -> None:
    with pytest.raises(ValueError, match="1 to 500"):
        request_for_recipes(conn, [], SCOPE, limit=limit)


def test_catalog_load_reads_the_recipes_asks_and_says_so_without_a_request_of_its_own(capsys, monkeypatch) -> None:
    def refused(*args, **kwargs):
        raise AssertionError("catalog-load opened a connection of its own")

    # Postgres is reached through libpq, not through Python's sockets: any other connection fails the test.
    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket, "create_connection", refused)
    assert load_catalog() == 0
    out = capsys.readouterr().out
    assert "table recipes: 0\n" in out
    assert "table imports requested again for recipes: 0, left for the next run: 0\n" in out


def test_catalog_load_refuses_a_recipe_before_pr_2_with_a_clear_text(tmp_path, monkeypatch, capsys) -> None:
    # D1 (Otto 23.12.2026): until the core writes the recipe it tried, a recipe would ask for its imports every run.
    path = tmp_path / "table_recipes.yaml"
    path.write_text("recipes:\n  - name: de-wide\n    revision: 1\n    country: DE\n    print: |-\n"
                    "      v1 DE csv-comma\n      body n t n\n    steps:\n      areas: {column: 0, form: key}\n",
                    encoding="utf-8")
    monkeypatch.setattr(table_recipes, "RECIPES_FILE", path)
    assert load_catalog() == 1
    assert ("load failed: table_recipes.yaml: holds 1 recipe(s), but recipes apply from A28 PR 2 on; until then the"
            " file is 'recipes: []'") in capsys.readouterr().err
