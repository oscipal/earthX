"""Area keys, Gebietsstand and the match to the boundary sets (A21b, plan §3.1–§3.4, F3, F4, F15)."""

from __future__ import annotations

import datetime

import pytest

from earthx.processing.table_csv import read_csv
from earthx.processing.table_keys import (
    BoundaryKeys,
    key_cell,
    match_regions,
    normal_name,
    stated_stands,
    valued_areas,
    values_by_key,
)
from earthx.processing.vector_import import ImportFailed
from tests.earthx.processing.tables import NAMES, districts, fixture, municipalities, states, swiss, text

D = datetime.date


def _stands(text_: str) -> list[tuple[str, datetime.date | None]]:
    return [(s.kind, s.date) for s in stated_stands(text_)]


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # 01.01.JJJJ and "GS ab 01.01.JJ" are the VG250 of the 31.12. before (F15)
        ("Kreise (Gebietsstand 01.01.2023) – Jahr", [("date", D(2022, 12, 31))]),
        ("Gemeinden (GS ab 01.01.23) – Jahr", [("date", D(2022, 12, 31))]),
        ("Gebietsstand: 31.12.2022", [("date", D(2022, 12, 31))]),
        ("Gebietsstand 31.12. 2008", [("date", D(2008, 12, 31))]),
        ("Gebietsstand am 1.1.2024", [("date", D(2023, 12, 31))]),
        # a stand in the middle of a year is the 31.12. of that year (Kreisreform Sachsen 01.08.2008)
        ("Kreise (Gebietsstand 01.08.2008)", [("date", D(2008, 12, 31))]),
        ("Kreise (Gebietsstand 01.01.97) – Jahr (1996)", [("date", D(1996, 12, 31))]),
        # the correction of plan §2.6: a day without a year is not the year 2031
        ("Gebietsstand 31.12.", [("annual", None)]),
        ("jeweiliger Gebietsstand", [("annual", None)]),
        # "Gebietsstand JJJJ" is the 31.12. of the year before (F15, Otto 18.12.2026); a bare year is no stand
        ("Gebietsstand 2023", [("date", D(2022, 12, 31))]),
        ("Gebietsstand: 2025", [("date", D(2024, 12, 31))]),
        ("Gemeinden (GS 2023)", [("date", D(2022, 12, 31))]),
        ("Gemeinden (GS)", [("undated", None)]),
        # "Stand: 2023" without "Gebietsstand" or "GS" names no Gebietsstand, like a year in the title (Otto, 18.12.2026)
        ("Kreise, Stand: 2023", []),
        ("Stand 2023", []),
        ("Kreise 2023", []),
        ("Bevölkerungsstand 2023", []),
        ("Stand: 31.12.2023", []),
        ("Stand 2023,5", []),
        # review of A21b: the full stop that ends a sentence, a date in words and in ISO form are read, not dropped
        ("Gebietsstand: 01.01.2023.", [("date", D(2022, 12, 31))]),
        ("Gebietsstand 31.12.2022.", [("date", D(2022, 12, 31))]),
        ("Gebietsstand 2023.", [("date", D(2022, 12, 31))]),
        ("Gebietsstand 1. Januar 2023", [("date", D(2022, 12, 31))]),
        ("Gebietsstand 31. Dezember 2025", [("date", D(2025, 12, 31))]),
        ("Gebietsstand 31. März 2024", [("date", D(2024, 12, 31))]),
        ("Gebietsstand 2022-12-31", [("date", D(2022, 12, 31))]),
        ("Gebietsstand 2026-06-30", [("date", D(2026, 12, 31))]),
        ("Gebietsstand 2023,5", [("undated", None)]),
        ("Gebietsstand unbekannt", [("undated", None)]),
        ("Bevölkerung 2031", []),
        ("Gebietsstand 31.02.2023", [("undated", None)]),
    ],
)
def test_the_stand_a_text_names(title: str, expected: list[tuple[str, datetime.date | None]]) -> None:
    assert _stands(title) == expected


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("09162", ("09162", None)),
        ("09162000", ("09162000", None)),
        ("09162 München, Landeshauptstadt", ("09162", "München, Landeshauptstadt")),
        ("099001000000", ("099001000000", None)),
        ("01", ("01", None)),
        ("12345,5", None),
        ("12.345", None),
        ("12345 )", None),
        ("1234", None),
        ("123456", None),
        ("Deutschland", None),
        ("", None),
    ],
)
def test_german_key_cells(cell: str, expected: tuple[str, str | None] | None) -> None:
    assert key_cell(cell, "DE") == expected


def test_a_key_that_lost_its_zero_is_a_key_only_where_asked() -> None:
    assert key_cell("1001", "DE") is None
    assert key_cell("1001", "DE", repair=True) == ("1001", None)
    assert key_cell("1", "DE", repair=True) is None  # a one-digit number is a count, not a state
    assert key_cell("9901", "CH") == ("9901", None) and key_cell("09901", "CH") is None


def test_an_unknown_country_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown country"):
        key_cell("1", "FR")


# --- match to the sets -------------------------------------------------------------------------------------------------


def test_districts_of_a_mixed_table_are_matched_and_the_state_row_is_counted_apart() -> None:
    table = read_csv(fixture("genesis_destatis_kreise.csv"), country="DE")
    match = match_regions(table, [districts("2023-12-31"), states("2023-12-31")])
    assert match.ok and (match.set_id, match.level, match.stand) == ("de-district", "district", "2023-12-31")
    assert (match.rows_level, match.rows_other_level, match.matched, match.repaired) == (12, 1, 12, False)
    assert match.keys[0] is None and match.keys[1] == "99001" + "0" * 7
    assert values_by_key(table, match, 0, 0)["990010000000"].value == 109137.0


def test_a_stand_that_the_table_names_and_the_platform_lacks_is_stand_missing_not_a_wrong_match() -> None:
    table = read_csv(fixture("genesis_destatis_kreise.csv"), country="DE")  # "Gebietsstand: 31.12.2023"
    only_newer = [districts("2025-12-31")]  # the same twelve keys: they would all hit
    match = match_regions(table, only_newer)
    assert (match.note, match.wanted, match.keys) == ("stand_missing", D(2023, 12, 31), ())
    assert match_regions(table, [districts("2023-12-31"), districts("2025-12-31")]).stand == "2023-12-31"


def test_the_title_names_the_stand_too() -> None:
    flat = fixture("genesis_sachsen_kreise_flat.csv")
    older = read_csv(flat, country="DE", title="Kreise (Gebietsstand 01.01.97) – Jahr (1996)")
    assert match_regions(older, [districts("2025-12-31")]).note == "stand_missing"
    assert match_regions(older, [districts("1996-12-31"), districts("2025-12-31")]).stand == "1996-12-31"


def test_a_stand_from_title_and_file_that_disagree_or_without_a_readable_stand_is_unclear() -> None:
    flat = fixture("genesis_sachsen_kreise_flat.csv")
    assert match_regions(read_csv(flat, country="DE", title="Gebietsstand 31.12.2022"), [districts()]).note == "stand_missing"
    destatis = read_csv(fixture("genesis_destatis_kreise.csv"), country="DE", title="Kreise (GS ab 01.01.2022)")
    assert match_regions(destatis, [districts("2023-12-31")]).note == "stand_unclear"  # 2021-12-31 against 2023-12-31
    # F26: the word without a readable stand is no map; "Stand: 2023" and a year in the title name no Gebietsstand
    for title in ("Gebietsstand unbekannt", "Kreise (GS)", "Gebietsstand 31.02.2023"):
        assert match_regions(read_csv(flat, country="DE", title=title), [districts()]).note == "stand_unclear", title
    for title in ("Kreise, Stand: 2023", "Kreise 2023", "Kreise (jeweiliger Gebietsstand)"):
        assert match_regions(read_csv(flat, country="DE", title=title), [districts()]).ok, title
    gs = match_regions(read_csv(flat, country="DE", title="Gemeinden (GS 2023)"), [districts()])
    assert (gs.note, gs.wanted) == ("stand_missing", D(2022, 12, 31))


def test_gebietsstand_with_a_year_is_the_31_12_of_the_year_before_and_mostly_missing() -> None:
    flat = fixture("genesis_sachsen_kreise_flat.csv")
    table = read_csv(flat, country="DE", title="Kreise (Gebietsstand 2023)")
    match = match_regions(table, [districts("2025-12-31")])
    assert (match.note, match.wanted, match.keys) == ("stand_missing", D(2022, 12, 31), ())
    assert match_regions(table, [districts("2022-12-31"), districts("2025-12-31")]).stand == "2022-12-31"
    # the stand of a later year is built: "Gebietsstand 2026" is the 31.12.2025
    assert match_regions(read_csv(flat, country="DE", title="Gebietsstand 2026"), [districts("2025-12-31")]).stand == "2025-12-31"


def test_a_table_without_a_stated_stand_takes_the_stand_with_the_most_hits() -> None:
    table = read_csv(fixture("genesis_sachsen_kreise_flat.csv"), country="DE")  # periods 2022 and 2023, no stand named
    fewer = districts("2022-12-31", drop=3)  # nine of the twelve keys: 75 % hit
    match = match_regions(table, [fewer, districts("2025-12-31")])
    assert (match.ok, match.stand) == (True, "2025-12-31")
    assert match.shares == {"de-district@2022-12-31": 0.75, "de-district@2025-12-31": 1.0}


def test_on_a_tie_the_youngest_stand_not_after_the_data_wins_else_the_oldest_after_it() -> None:
    table = read_csv(fixture("genesis_sachsen_kreise_flat.csv"), country="DE")  # youngest period 2023
    sets = [districts("2021-12-31"), districts("2022-12-31"), districts("2025-12-31")]
    assert match_regions(table, sets).stand == "2022-12-31"
    assert match_regions(table, [districts("2025-12-31"), districts("2026-12-31")]).stand == "2025-12-31"


def test_a_stand_without_a_year_or_a_day_does_not_name_one() -> None:
    table = read_csv(fixture("genesis_sachsen_kreise_flat.csv"), country="DE", title="Kreise (jeweiliger Gebietsstand)")
    assert match_regions(table, [districts("2025-12-31")]).stand == "2025-12-31"


def test_municipalities_are_found_by_their_ags_and_by_their_ars() -> None:
    table = read_csv(fixture("genesis_bayern_gemeinden.csv"), country="DE")  # AGS with 8 digits, stand 31.12.2024
    match = match_regions(table, [municipalities("2024-12-31")])
    assert (match.ok, match.level, match.matched) == (True, "municipality", 12)
    assert match.keys[0] == "990010000001"
    ars = text("genesis_nrw_gemeinden.csv").replace("99001001;", "990010000001;")
    nrw = read_csv(ars.encode(), country="DE")
    assert match_regions(nrw, [municipalities("2024-12-31")]).keys[0] == "990010000001"


def test_an_ags_that_two_municipalities_share_is_not_matched() -> None:
    twins = municipalities("2024-12-31")
    keys = dict(twins.keys) | {"990011111001": "Zwilling"}  # same AGS 99001001, another association
    table = read_csv(fixture("genesis_bayern_gemeinden.csv"), country="DE")
    match = match_regions(table, [BoundaryKeys("de-municipality", "DE", "municipality", "2024-12-31", keys)])
    assert match.keys[0] is None and match.matched == 11 and match.ok  # 11 of 12 are 91.7 %


def test_a_key_that_lost_its_zero_is_put_back_only_where_the_sets_then_hit() -> None:
    table = read_csv(fixture("excel_lost_zero.csv"), country="DE")
    keys = {f"07{900 + i:03d}" + "0" * 7: name for i, name in enumerate(NAMES, start=1)}
    match = match_regions(table, [BoundaryKeys("de-district", "DE", "district", "2025-12-31", keys)])
    assert (match.ok, match.repaired, match.matched) == (True, True, 12)
    assert match_regions(table, [districts()]).note == "keys_unmatched"  # 07901 is not among 99001 ..


def test_keys_of_another_country_do_not_match() -> None:
    swiss_table = read_csv(fixture("bfs_gemeinden.csv"), country="DE")  # read as German: 9901 .. lost a zero
    assert match_regions(swiss_table, [districts(), municipalities()]).note == "keys_unmatched"
    assert match_regions(swiss_table, [swiss()]).note == "no_boundaries"  # a set of another country does not count


def test_below_ninety_percent_there_is_no_map_and_just_above_there_is() -> None:
    table = read_csv(fixture("genesis_sachsen_kreise_flat.csv"), country="DE")
    assert match_regions(table, [districts("2025-12-31", drop=2)]).note == "keys_unmatched"  # 10 of 12 are 83 %
    one_short = match_regions(table, [districts("2025-12-31", drop=1)])  # 11 of 12 are 91.7 %
    assert one_short.ok and one_short.matched == 11 and one_short.keys[-1] is None


def test_too_few_areas_of_a_level_are_no_map() -> None:
    table = read_csv(fixture("genesis_destatis_kreise.csv"), country="DE")
    assert match_regions(table, [states("2023-12-31")]).note == "too_few_areas"  # one state row only


def test_a_key_that_comes_twice_has_no_one_value() -> None:
    rows = text("genesis_destatis_kreise.csv").splitlines()
    index = next(i for i, row in enumerate(rows) if row.startswith('"99002"'))
    other = '"99002";"Betakreis";"1";"2";"3,00"'
    table = read_csv("\n".join([*rows[: index + 1], other, *rows[index + 1 :]]).encode(), country="DE")
    assert match_regions(table, [districts()]).note == "key_duplicate"


def test_swiss_numbers_are_matched_to_the_set_that_the_table_covers() -> None:
    table = read_csv(fixture("bfs_gemeinden.csv"), country="CH")
    cantons = BoundaryKeys("ch-canton", "CH", "canton", "2025-01-01", {f"CH-{i}": f"K{i}" for i in range(1, 27)})
    match = match_regions(table, [cantons, swiss()])
    assert (match.ok, match.set_id, match.matched, match.keys[0]) == (True, "ch-municipality", 12, "CH-9901")


# --- names (F4) --------------------------------------------------------------------------------------------------------


def _named(rows: list[str]) -> list[str]:
    return ["Land;Einwohner;Anteil (%)", *rows]


def _state_set(names: list[str]) -> BoundaryKeys:
    return BoundaryKeys("de-state", "DE", "state", "2025-12-31", {f"{80 + i:02d}" + "0" * 10: n for i, n in enumerate(names)})


def test_names_match_exactly_after_the_normal_form() -> None:
    names = [f"{n}land" for n in NAMES]
    table_names = [f"{n}land" for n in NAMES[:-1]] + ["MYLAND, Stadt"]  # "Stadt" at the end is dropped, case is not
    table = read_csv("\n".join(_named([f"{n};{1000 + i};{i},5" for i, n in enumerate(table_names)])).encode(), country="DE")
    match = match_regions(table, [_state_set(names)])
    assert (match.ok, match.by_name, match.matched, match.keys[0]) == (True, True, 12, "800000000000")


def test_a_name_that_is_not_exact_does_not_hit() -> None:
    names = [f"{n}land" for n in NAMES]
    table_names = [f"{n}lnad" for n in NAMES]  # no fuzzy matching, never
    table = read_csv("\n".join(_named([f"{n};{1000 + i};{i},5" for i, n in enumerate(table_names)])).encode(), country="DE")
    assert match_regions(table, [_state_set(names)]).note == "keys_unmatched"


def test_a_name_that_the_set_has_twice_is_ambiguous() -> None:
    names = [f"{n}land" for n in NAMES]
    table = read_csv("\n".join(_named([f"{n};{1000 + i};{i},5" for i, n in enumerate(names)])).encode(), country="DE")
    assert match_regions(table, [_state_set([*names[:-1], names[0]])]).note == "names_ambiguous"


def test_a_table_that_names_an_area_twice_is_a_duplicate() -> None:
    names = [f"{n}land" for n in [*NAMES, *(f"Extra{i}" for i in range(8))]]  # twenty names, one of them twice
    rows = [f"{n};{1000 + i};{i},5" for i, n in enumerate([*names[:-1], names[0]])]
    table = read_csv("\n".join(_named(rows)).encode(), country="DE")
    assert match_regions(table, [_state_set(names)]).note == "key_duplicate"


def test_a_table_with_many_equal_names_has_no_column_of_names() -> None:
    rows = [f"{NAMES[i % 6]}land;{1000 + i};{i},5" for i in range(12)]
    with pytest.raises(ImportFailed) as failed:
        read_csv("\n".join(_named(rows)).encode(), country="DE")
    assert failed.value.code == "no_region_key"


def test_normal_name() -> None:
    assert normal_name("Sankt Augustin") == normal_name("St. Augustin") == "sankt augustin"
    assert normal_name("Straße-Süd (Oberpf)") == "strasse sud"
    assert normal_name("Alphastadt, Stadt") == "alphastadt"
    assert normal_name("Stadt") == "stadt"  # a name that is only the addition stays


def test_a_table_of_names_without_a_set_of_its_country_has_no_boundaries() -> None:
    table = read_csv("\n".join(_named([f"{n}land;{1000 + i};{i},5" for i, n in enumerate(NAMES)])).encode(), country="DE")
    assert match_regions(table, [swiss()]).note == "no_boundaries"


# --- values by key -----------------------------------------------------------------------------------------------------


def test_values_by_key_leaves_out_gaps_and_keeps_the_signs() -> None:
    table = read_csv(fixture("genesis_destatis_kreise.csv"), country="DE")
    match = match_regions(table, [districts("2023-12-31")])
    values = values_by_key(table, match, 0, 0)
    assert values["990040000000"].flag == "limited" and values["990030000000"].state == "confidential"
    assert "990000000000" not in values  # the state row
    weiblich = values_by_key(table, match, 1, 0)
    assert "990060000000" not in weiblich  # "…" is missing, a gap on the map
    assert weiblich["990040000000"].state == "zero"
    assert valued_areas(table, match) == {(0, 0): 10, (1, 0): 10, (2, 0): 12}


def _table(rows: list[str], title: str | None = None):
    return read_csv(("Kreis;Name;Wert\n" + "\n".join(rows)).encode(), country="DE", title=title)


def test_one_boundary_key_in_two_spellings_is_a_duplicate_not_a_silent_overwrite() -> None:
    # review of A21b: 99001 and 990010000000 are the same district; the later value used to win quietly
    rows = [f"99{i:03d};Name {i};{i}" for i in range(1, 13)] + ["990010000000;Name 1;999"]
    match = match_regions(_table(rows), [districts()])
    assert match.note == "key_duplicate"


def test_a_stand_at_a_sentence_end_is_read_and_not_matched_to_the_wrong_set() -> None:
    rows = [f"99{i:03d};Name {i};{i}" for i in range(1, 13)]
    for title in ("Kreise (Gebietsstand: 01.01.2023.)", "Gebietsstand 31. Dezember 2022", "Gebietsstand 2022-12-31"):
        match = match_regions(_table(rows, title), [districts("2025-12-31")])
        assert (match.note, match.wanted) == ("stand_missing", D(2022, 12, 31)), title


def test_a_tie_between_two_stands_without_a_period_or_with_a_wrong_day_does_not_crash() -> None:
    rows = [f"99{i:03d};Name {i};{i}" for i in range(1, 13)]
    two = [districts("2022-12-31"), districts("2025-12-31")]
    assert match_regions(_table(rows), two).ok  # no period at all: the youngest of the tie
    dated = read_csv(
        ("Kreis;Name;Bevölkerung am 31.02.2022\n" + "\n".join(rows)).encode(), country="DE"
    )
    assert match_regions(dated, two).ok


def test_names_with_many_opening_brackets_cost_no_quadratic_time() -> None:
    import time

    started = time.monotonic()
    normal_name("(" * 130_000)
    assert time.monotonic() - started < 1


def test_rows_of_a_level_that_rests_are_off_the_map_and_counted_apart() -> None:
    # F40: a Regierungsbezirk (3 digits) and a Gemeindeverband (9 digits) between the districts are no miss.
    rows = ["Kreis;Name;Wert", "991;Bezirk;1", "990010001;Verband;2"] + [f"99{i:03d};Kreis {i};{i}" for i in range(1, 13)]
    match = match_regions(read_csv("\n".join(rows).encode(), country="DE"), [districts()])
    assert match.ok and match.matched == 12 and (match.rows_other_level, match.rows_resting) == (2, 2)
