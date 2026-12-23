"""The export ``a28-export`` (A28; plan §7): groups by print, the largest first, excerpts fetched on the hosts' turns,
an output of at most 200 KB that names no address or entry. Rows, hosts and prints are invented (adr/0002)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import psycopg
import pytest

from earthx.jobs import table_excerpt_child
from earthx.jobs import table_recipe_export as export
from earthx.jobs.display_import import Failed
from earthx.jobs.display_trial import LocalTurns
from earthx.jobs.table_recipe_export import Row
from earthx.processing.table_excerpt import JOB_NAME
from earthx.processing.vector_import import ImportFailed
from tests.integration.listed_rows import insert_row

A = "v1 DE csv-semicolon\nhead kreis | name | einwohner\nbody n t n"
B = "v1 DE xlsx\nsheet daten\nhead gemeinde | flache\nbody kn n"
SECRET = "https://stat.example.org/secret-path/t.csv"


def _row(layout: str | None = A, *, code: str = "keys_unmatched", host: str = "stat.example.org", n: int = 0,
         recipe: str | None = None, detail: tuple[str, ...] = ()) -> Row:
    return Row("DE", layout, code, detail, export._fmt(layout, "csv"), host, recipe, f"{SECRET}?n={n}")


def test_groups_are_by_country_and_print_the_largest_first() -> None:
    rows = [_row(B, n=1), _row(A, n=2), _row(A, n=3), _row(None, n=4), _row(B, n=5, code="layout_unknown"),
            _row(A, n=6), Row("CH", A, "keys_unmatched", (), "csv-semicolon", "h.example.org", None, SECRET)]
    groups = export.group_rows(rows)
    assert [(g.country, g.layout_print, len(g.rows)) for g in groups] == [("DE", A, 3), ("DE", B, 2), ("CH", A, 1)]
    assert groups[1].code == "keys_unmatched" and groups[1].rows[0].fmt == "xlsx"


def test_the_output_names_no_address_entry_or_query_and_masks_a_mail_in_a_print() -> None:
    mailed = "v1 DE csv-semicolon\nhead kreis | auskunft info@amt.example.org\nbody n t"
    rows = [_row(A, n=i, detail=("cols:3", "Bearer abc", "sheet:2")) for i in range(4)]
    rows += [_row(mailed, n=9), _row(None, n=10, code="layout_unknown")]
    groups = export.group_rows(rows)
    groups[0].excerpt = ["Vorspann: 0 Zeilen; Rumpf: 1 Zeilen; Fuss: 0 Zeilen; 3 Spalten", "Z2 | 99001 | K 1 | 5"]
    text = export.export_text(rows, groups, minutes=0.5)
    assert "secret-path" not in text and "?n=" not in text and "Bearer" not in text and "info@" not in text
    assert "### Gruppe 1: 4 Dateien, DE" in text and "Codes: keys_unmatched cols:3 sheet:2 ×4" in text
    assert "Hosts: stat.example.org ×4" in text and "    Z2 | 99001 | K 1 | 5" in text
    assert "(maskiert: kein Rezept moeglich, Otto fragen)" in text and "auskunft [Mail]" in text
    assert "- keys_unmatched: 5, mit Abdruck 5, ohne 0, mit Rezept versucht 0" in text
    assert "- layout_unknown: 1, mit Abdruck 0, ohne 1" in text and "catalog-load fordert sie neu an" in text
    assert "Auszug: keiner (nicht versucht)" in text
    assert text.endswith(f"\n{export.RESTART}\n")


def test_groups_read_with_a_recipe_are_listed_by_it() -> None:
    rows = [_row(A, recipe="de-wide@2", code="layout_unknown"), _row(A, n=1)]
    text = export.export_text(rows, export.group_rows(rows), minutes=0)
    assert "- Gruppe 1: de-wide@2 ×1; Codes layout_unknown ×1" in text
    assert "## 2. Gruppen mit Rezept, die trotzdem scheitern\nkeine" in export.export_text([_row()],
                                                                                         export.group_rows([_row()]),
                                                                                         minutes=0)


def test_the_groups_with_a_recipe_are_listed_up_to_their_limit() -> None:
    rows = [_row(f"v1 DE csv-comma\nhead r {i}\nbody n", n=i, recipe=f"de-r{i:03d}@1")
            for i in range(export.RECIPE_GROUPS + 3)]
    text = export.export_text(rows, export.group_rows(rows), minutes=0)
    assert text.count("@1 ×1; Codes") == export.RECIPE_GROUPS and "3 weitere Gruppen mit Rezept" in text


def test_the_job_of_an_example_names_the_sheet_of_its_print(tmp_path: Path) -> None:
    export._job(tmp_path, _row(B))
    job = json.loads((tmp_path / JOB_NAME).read_text())
    assert (job["sheet"], job["sheet_label"]) == (0, "daten")


def test_the_next_groups_are_one_line_each_and_the_rest_a_count() -> None:
    rows = [_row(f"v1 DE csv-comma\nhead spalte {i}\nbody n", n=i) for i in range(export.EXCERPT_GROUPS
                                                                                     + export.LINE_GROUPS + 4)]
    text = export.export_text(rows, export.group_rows(rows), minutes=0)
    assert text.count("### Gruppe") == export.EXCERPT_GROUPS
    assert "\n26. 1 Dateien, DE, keys_unmatched ×1, csv-comma: v1 DE csv-comma / head spalte" in text
    assert "## 5. Rest: 4 Gruppen, 4 Dateien" in text


def test_the_output_ends_at_a_group_within_its_limit_and_says_how_many_are_left() -> None:
    rows = [_row(f"v1 DE csv-comma\nhead {'merkmal ' * 40}{i}\nbody n", n=i) for i in range(60)]
    groups = export.group_rows(rows)
    for group in groups:
        group.excerpt = [f"Z{z} | " + " | ".join(["x" * 32] * 14) for z in range(9)]
    text = export.export_text(rows, groups, minutes=0, limit=20 * 1024)
    assert len(text.encode()) <= 20 * 1024 and text.endswith(f"{export.RESTART}\n")
    shown = text.count("### Gruppe")
    assert 0 < shown < export.EXCERPT_GROUPS
    assert f"Ausgabe bei 20 KB abgeschnitten: {60 - shown} Gruppen nicht gezeigt." in text
    assert len(export.export_text(rows, groups, minutes=0).encode()) <= export.MAX_BYTES


def test_an_excerpt_is_fetched_per_group_trying_at_most_three_files_on_the_turns_of_each_host() -> None:
    rows = [_row(A, n=i, host="a.example.org") for i in range(5)] + [_row(B, n=9, host="b.example.org")]
    groups = export.group_rows(rows)
    asked: list[tuple[str, float]] = []
    keepers: dict[str, LocalTurns] = {}

    def fetch_one(row: Row, turns: LocalTurns, until: float) -> list[str]:
        keepers.setdefault(row.host, turns)
        assert keepers[row.host] is turns
        asked.append((row.source, until))
        if row.host == "a.example.org":
            raise Failed("robots")
        return ["Z1 | x"]

    until = time.monotonic() + 60
    export.fetch_excerpts(groups, fetch_one, lambda host: 2.0, until)
    assert len(asked) == export.TRIES + 1
    assert (groups[0].excerpt, groups[0].note) == (None, "Abruf gescheitert: robots, robots, robots")
    assert groups[1].excerpt == ["Z1 | x"]


def test_when_the_time_is_up_no_file_is_fetched() -> None:
    groups = export.group_rows([_row()])

    def fetch_one(row: Row, turns: LocalTurns, until: float) -> list[str]:
        raise AssertionError("fetched after the time")

    export.fetch_excerpts(groups, fetch_one, lambda host: 1.0, time.monotonic() - 1)
    assert (groups[0].excerpt, groups[0].note) == (None, "Zeit um")


def test_the_spacing_of_a_host_is_that_of_hosts_yaml_and_at_least_one_second() -> None:
    from earthx.jobs.source_hosts import HostTurns

    spacing = export._spacing({"stat.example.org": HostTurns(2, 5.0)})
    assert (spacing("stat.example.org"), spacing("www.stat.example.org"), spacing("other.example.org")) == (5.0, 5.0,
                                                                                                           1.0)


class _Pipe:
    def __init__(self) -> None:
        self.sent: list[Any] = []

    def send(self, message: Any) -> None:
        self.sent.append(message)

    def close(self) -> None:
        pass


@pytest.mark.parametrize("failure", [None, ImportFailed("robots", ("rule:root",))])
def test_the_child_fetches_through_the_gateway_with_a_crawl_delay_of_up_to_30_s(tmp_path: Path, monkeypatch,
                                                                              failure) -> None:  # noqa: ANN001
    bounds: list[float] = []

    def fake_fetch(_pacer, *, max_crawl_delay: float):  # noqa: ANN001, ANN202
        bounds.append(max_crawl_delay)

        def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
            if failure is not None:
                raise failure
            target.write_bytes("Kreis;Name;Wert\n99001;K 1;5\n".encode())
            return target.stat().st_size, "text/csv"
        return fetch

    monkeypatch.setattr(table_excerpt_child, "gateway_fetch", fake_fetch)
    (tmp_path / JOB_NAME).write_text(json.dumps({"source": SECRET, "max_bytes": 1000, "sheet": 0}))
    pipe = _Pipe()
    table_excerpt_child._run(tmp_path, pipe)
    ((kind, *rest),) = pipe.sent
    assert bounds == [30.0]
    if failure is None:
        assert kind == "done" and rest[0]["lines"][-1] == "Z2 | 99001 | K 1 | 5"
        assert "secret-path" not in json.dumps(rest)
    else:
        assert (kind, *rest) == ("failed", "robots", ["rule:root"])


@pytest.fixture
def imports(db: psycopg.Connection) -> psycopg.Connection:
    for name in ("x28-a", "x28-b", "x28-c", "x28-d"):
        insert_row(db, name)
    values = [("x28-a", "done", None, "keys_unmatched", "csv", A), ("x28-b", "failed", "key_breakdown", None, None, A),
              ("x28-c", "failed", "fetch_failed", None, None, None), ("x28-d", "done", None, "values_constant", "csv",
                                                                     None)]
    for dataset_id, status, reason, check, fmt, layout in values:
        db.execute(
            "INSERT INTO public.earthx_table_import (dataset_id, version, source, host, country, status, reason,"
            " outcome, check_reason, format, checked_at, layout_print, detail) VALUES (%s, 'aaaa0001', %s,"
            " 'stat.example.org', 'DE', %s, %s, %s, %s, %s, CASE WHEN %s = 'done' THEN now() END, %s, %s)",
            (dataset_id, f"{SECRET}?{dataset_id}", status, reason, "failed" if check else None, check, fmt, status,
             layout, ["cols:3"] if reason else None))
    yield db
    db.execute("DELETE FROM public.earthx_listed_entry WHERE dataset_id LIKE 'x28-%'")


def test_main_reads_only_the_refusals_for_their_layout_and_writes_the_file(imports, tmp_path: Path, capsys) -> None:  # noqa: ANN001
    rows = export.read_rows(imports)
    assert sorted((r.code, r.fmt) for r in rows) == [("key_breakdown", "csv-semicolon"),
                                                     ("keys_unmatched", "csv-semicolon")]
    assert export.main(["--out", str(tmp_path / "out"), "--no-fetch"]) == 0
    text = (tmp_path / "out" / export.OUT_NAME).read_text(encoding="utf-8")
    assert "### Gruppe 1: 2 Dateien, DE" in text and "x28-" not in text and "secret-path" not in text
    out = capsys.readouterr().out
    assert "a28-export: 2 Layout-Fehler in 1 Gruppen" in out and out.endswith(f"{export.RESTART}\n")


def test_a_turn_given_and_never_accounted_still_waits_out_the_spacing() -> None:
    turns = LocalTurns("stat.example.org", 30.0)
    turns.ask("stat.example.org")
    assert turns.step()
    turns.close()
    turns.ask("stat.example.org")
    assert not turns.step() and turns.due_in() > 29
