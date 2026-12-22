"""The core of a table import (A21c PR 2; plan §8.3, §8.4): fetch, read, match, check, file of values. Synthetic tables
and keys only (adr/0002)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from earthx.processing import table_import
from earthx.processing.table_import import (
    JOB_NAME,
    RESULT_NAME,
    SOURCE_NAME,
    VALUES_NAME,
    read_area_sets,
    run_table_import,
)
from earthx.processing.table_keys import BoundaryKeys
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import districts, fixture


def _sets(path: Path, *sets: BoundaryKeys) -> Path:
    rows = [{"set_id": s.set_id, "stand": s.stand,
             "keys": {key: [name, 10.0 + i, 9.0 + i, 50.0, 9.5 + i, 50.5] for i, (key, name) in enumerate(s.keys.items())}}
            for s in sets]
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


def _run(tmp_path: Path, data: bytes, *sets: BoundaryKeys, seed: str = "v1") -> dict:
    sets_path = _sets(tmp_path / "sets.json", *sets) if sets else None
    (tmp_path / JOB_NAME).write_text(json.dumps({"source": "https://stat.example.org/t.csv", "country": "DE",
                                                 "max_bytes": 10**6, "sets": str(sets_path) if sets_path else None}))

    def fetch(url: str, target: Path, max_bytes: int) -> tuple[int, str | None]:
        assert url == "https://stat.example.org/t.csv" and max_bytes == 10**6
        target.write_bytes(data)
        return len(data), "text/csv"

    return run_table_import(tmp_path, fetch=fetch, seed=seed)


def _values(tmp_path: Path) -> dict:
    return json.loads(gzip.decompress((tmp_path / VALUES_NAME).read_bytes()))


def _table(values: list[str]) -> bytes:
    rows = ["Kreis;Name;Einwohner;Fläche"] + [f"99{i:03d};Kreis {i};{v};{100 + i}" for i, v in enumerate(values, 1)]
    return "\n".join(rows).encode()


def test_a_table_that_matches_passes_with_a_file_of_values(tmp_path: Path) -> None:
    result = _run(tmp_path, fixture("genesis_destatis_kreise.csv"), districts("2023-12-31"))
    assert (result["outcome"], result["check_reason"], result["format"]) == ("passed", "ok", "csv")
    assert (result["boundary_set"], result["boundary_stand"], result["matched"]) == ("de-district", "2023-12-31", 12)
    assert tuple(result["bounds"]) == (9.0, 50.0, 20.5, 50.5)
    assert json.loads((tmp_path / RESULT_NAME).read_text())["outcome"] == "passed"
    assert not (tmp_path / SOURCE_NAME).exists()
    values = _values(tmp_path)
    assert values["set"] == "de-district" and values["default"] == {"measure": 0, "period": len(values["periods"]) - 1}
    assert {m["kind"] for m in values["measures"]} <= {"count", "rate", "unknown"}
    assert set(values["measures"][0]["classes"]) == {"quantile", "natural", "equal"}
    first = values["values"][0][-1]
    # Signs stay apart from numbers (plan §5.4): a confidential cell has no value.
    assert first["990030000000"] == [None, "confidential", None]
    assert first["990010000000"][0] == 109137
    assert len(values["areas"]) == 12


def test_a_count_gets_classes_per_km2(tmp_path: Path) -> None:
    data = _table([str(1000 * i) for i in range(1, 13)])
    assert _run(tmp_path, data, districts("2023-12-31"))["outcome"] == "passed"
    measure = _values(tmp_path)["measures"][0]
    assert measure["name"] == "Einwohner" and measure["kind"] == "count" and "density_classes" in measure


@pytest.mark.parametrize(
    ("values", "reason"),
    [
        (["5"] * 12, "values_constant"),
        (["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", ".", "."], "ok"),
        (["1", "2", "3", "4", "5", ".", ".", ".", ".", ".", ".", "."], "values_sparse"),
    ],
)
def test_the_default_measure_needs_varied_values_for_most_areas(tmp_path: Path, values: list[str], reason: str) -> None:
    data = "\n".join(["Kreis;Name;Quote (%)"] + [f"99{i:03d};K {i};{v}" for i, v in enumerate(values, 1)]).encode()
    result = _run(tmp_path, data, districts("2023-12-31"))
    assert result["check_reason"] == reason and (tmp_path / VALUES_NAME).exists() == (reason == "ok")


def test_a_constant_measure_is_dropped_by_itself_and_the_others_make_the_map(tmp_path: Path) -> None:
    rows = ["Kreis;Name;Anteil (%);Einwohner;Kennzahl (%)"] + [f"99{i:03d};K {i};7;{1000 * i};3" for i in range(1, 13)]
    result = _run(tmp_path, "\n".join(rows).encode(), districts("2023-12-31"))
    assert (result["check_reason"], result["measures"], result["measures_constant"]) == ("ok", 1, 2)
    assert [m["name"] for m in _values(tmp_path)["measures"]] == ["Einwohner"]


def test_a_measure_constant_only_in_the_newest_period_stays_but_is_not_the_default(tmp_path: Path) -> None:
    head = "Kreis;Name;Quote 2022 (%);Quote 2023 (%);Einwohner 2022;Einwohner 2023"
    rows = [head] + [f"99{i:03d};K {i};{i};5;{900 * i};{1000 * i}" for i in range(1, 13)]
    result = _run(tmp_path, "\n".join(rows).encode(), districts("2023-12-31"))
    assert (result["check_reason"], result["measures"], result["measures_constant"]) == ("ok", 2, 0)
    assert [m["name"] for m in _values(tmp_path)["measures"]] == ["Einwohner", "Quote"]


def test_a_table_of_constant_measures_only_is_values_constant(tmp_path: Path) -> None:
    rows = ["Kreis;Name;Anteil (%);Kennzahl (%)"] + [f"99{i:03d};K {i};7;3" for i in range(1, 13)]
    result = _run(tmp_path, "\n".join(rows).encode(), districts("2023-12-31"))
    assert (result["check_reason"], result["measures_constant"]) == ("values_constant", 2)
    assert not (tmp_path / VALUES_NAME).exists()


def test_a_table_that_does_not_match_fails_with_the_note_of_the_match(tmp_path: Path) -> None:
    result = _run(tmp_path, _table([str(i) for i in range(1, 13)]), districts("2023-12-31", drop=4))
    assert (result["outcome"], result["check_reason"]) == ("failed", "keys_unmatched")
    # A2: what the keys are, without a key: form, lengths, the best share per level of the built sets
    assert (result["key_form"], result["key_lengths"], result["key_shares"]) == ("strict", [[5, 12]], {"district": 66})
    assert not (tmp_path / VALUES_NAME).exists()
    assert _run(tmp_path, _table([str(i) for i in range(1, 13)]))["check_reason"] == "no_boundaries"


def test_a_sample_that_differs_from_the_table_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = table_import._write_packed

    def tampered(path: Path, document: dict) -> int:
        period = document["default"]["period"]
        document["values"][0][period] = {key: [-1.0, "value", None] for key in document["values"][0][period]}
        return real(path, document)

    monkeypatch.setattr(table_import, "_write_packed", tampered)
    result = _run(tmp_path, _table([str(1000 * i) for i in range(1, 13)]), districts("2023-12-31"))
    assert result["check_reason"] == "sample_differs" and not (tmp_path / VALUES_NAME).exists()


def test_a_file_of_values_too_large_loses_its_last_measures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rows = ["Kreis;Name;A;B;C"] + [f"99{i:03d};K {i};{i};{2 * i};{3 * i}" for i in range(1, 13)]
    monkeypatch.setattr(table_import, "MAX_VALUES_BYTES", 1)
    result = _run(tmp_path, "\n".join(rows).encode(), districts("2023-12-31"))
    # One measure stays even above the limit; a file still too large has no map.
    assert result["check_reason"] == "too_large" and result["measures"] == 1


def test_an_empty_answer_or_a_page_ends_with_the_code_of_the_reader(tmp_path: Path) -> None:
    with pytest.raises(ImportFailed) as empty:
        _run(tmp_path, b"", districts())
    assert empty.value.code == "empty_file"
    with pytest.raises(ImportFailed) as page:
        _run(tmp_path, b"<html><body>Fehler</body></html>", districts())
    assert page.value.code == "not_a_table"


def test_a_breakdown_without_a_total_ends_as_key_breakdown(tmp_path: Path) -> None:
    rows = ["Kreis;Name;Geschlecht;Einwohner"]
    for i in range(1, 13):
        rows += [f"99{i:03d};K {i};{sex};{i + n}" for n, sex in enumerate(("männlich", "weiblich"))]
    with pytest.raises(ImportFailed) as failed:
        _run(tmp_path, "\n".join(rows).encode(), districts("2023-12-31"))
    assert failed.value.code == "key_breakdown"


def test_the_result_names_no_key_name_or_address(tmp_path: Path) -> None:
    result = _run(tmp_path, fixture("genesis_destatis_kreise.csv"), districts("2023-12-31"))
    told = json.dumps(result)
    assert "99001" not in told and "Alphakreis" not in told and "example.org" not in told


@pytest.mark.parametrize("document", ["{}", "[{\"set_id\": \"de-district\", \"stand\": \"x\", \"keys\": {\"1\": [\"a\"]}}]"])
def test_a_sets_file_of_another_shape_is_refused(tmp_path: Path, document: str) -> None:
    path = tmp_path / "sets.json"
    path.write_text(document)
    with pytest.raises(ValueError):
        read_area_sets(path)
