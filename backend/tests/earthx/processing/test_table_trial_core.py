"""The core of the table trials (A21b, A21c ``a21-probe``): counts of one table, the keys a set lacks per period, and the
file the child reads. Synthetic tables only; keys start with ``99``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from earthx.processing.table_trial import JOB_NAME, SOURCE_NAME, describe, read_sets, run_trial_file
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import FIXTURES, districts

#: Twelve districts in three years; ``99012`` has values only in the first year, the set of 2025 lacks it.
SERIES = "Kreis;Jahr;Merkmal;Einheit;Wert\r\n" + "".join(
    f"99{i:03d};{year};Einwohner;Anzahl;{1000 + i}\r\n"
    for year in (2019, 2021, 2023) for i in range(1, 13) if not (i == 12 and year > 2019)
)


def test_the_keys_a_set_lacks_are_counted_per_period_oldest_first() -> None:
    match = describe(SERIES.encode(), "DE", [districts("2025-12-31", drop=1)])["match"]
    assert match["note"] is None and match["matched"] == 11
    assert match["missing"] == [round(1 / 12, 4), 0.0, 0.0]


def test_a_set_that_holds_every_key_lacks_none() -> None:
    match = describe(SERIES.encode(), "DE", [districts("2025-12-31")])["match"]
    assert match["missing"] == [0.0, 0.0, 0.0]


def test_a_table_of_one_period_or_without_a_match_counts_nothing() -> None:
    one = describe((FIXTURES / "xlsx_kreise.xlsx").read_bytes(), "DE", [districts()])
    assert (one["periods"] > 1) == ("missing" in one["match"]) and one["format"] == "xlsx"
    single = "Kreis;Wert\r\n" + "".join(f"99{i:03d};{i}\r\n" for i in range(1, 13))
    assert "missing" not in describe(single.encode(), "DE", [districts()])["match"]
    assert "match" not in describe(SERIES.encode(), "DE", None)


def test_a_file_that_is_no_table_names_its_format_and_code() -> None:
    found = describe(b"<html><body>portal</body></html>", "DE", [districts()])
    assert (found["outcome"], found["code"], found["format"]) == ("failed", "not_a_table", "csv")


def _job(workdir: Path, sets: Path | None, country: str = "DE") -> None:
    (workdir / JOB_NAME).write_text(json.dumps({"source": "https://stat.example.org/t.csv", "country": country,
                                                "max_bytes": 1000, "sets": str(sets) if sets else None}))


def test_the_child_core_fetches_describes_and_deletes_the_table(tmp_path: Path) -> None:
    sets = tmp_path / "sets.json"
    keys = districts("2025-12-31")
    sets.write_text(json.dumps([{"set_id": keys.set_id, "stand": keys.stand, "keys": dict(keys.keys)}]))
    workdir = tmp_path / "w"
    workdir.mkdir()
    _job(workdir, sets)
    asked = []

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        asked.append((url, max_bytes))
        target.write_bytes(SERIES.encode())
        return target.stat().st_size, "text/csv; charset=utf-8"

    result = run_trial_file(workdir, fetch=fetch)
    assert asked == [("https://stat.example.org/t.csv", 1000)]
    assert (result["media"], result["match"]["set"], result["regions"]) == ("text/csv", "de-district", 12)
    assert result["read_seconds"] >= 0 and not (workdir / SOURCE_NAME).exists()
    text = json.dumps(result)
    assert "99001" not in text and "example.org" not in text and "kreis" not in text.lower()


def test_a_failed_fetch_leaves_no_file(tmp_path: Path) -> None:
    _job(tmp_path, None)

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        target.write_bytes(b"part")
        raise ImportFailed("too_large")

    with pytest.raises(ImportFailed):
        run_trial_file(tmp_path, fetch=fetch)
    assert not (tmp_path / SOURCE_NAME).exists()


@pytest.mark.parametrize(
    "document",
    [{}, [{"set_id": "DE-district", "stand": "2025-12-31", "keys": {}}], [{"set_id": "de-district", "keys": {}}],
     [{"set_id": "de-district", "stand": "2025-12-31", "keys": []}]],
)
def test_a_broken_sets_file_is_refused(tmp_path: Path, document: object) -> None:
    path = tmp_path / "sets.json"
    path.write_text(json.dumps(document))
    with pytest.raises((ValueError, AttributeError)):
        read_sets(path)
