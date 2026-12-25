"""The boundary sets of the statistics map, ``backend/catalog/boundaries.yaml`` (A21a; plan §3.1, §4.1, §4.2, §7).

The file of the registry loads against the licence catalogue; every rule of the loader has a case that breaks it, on a
copy under ``tmp_path``. What becomes SQL in the worker (layer, fields, filter) is a plain identifier or a number.
"""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pytest
import yaml

from earthx.catalog.boundaries import (
    BOUNDARIES_FILE,
    boundary_hosts,
    is_normal_key,
    load_boundaries,
    normal_key,
    read_boundaries,
)
from earthx.catalog.datasets import CATALOG_DIR, read_registry, registry
from earthx.catalog.entry_files import EntryFileError
from earthx.catalog.licences import load_licences
from earthx.catalog.registry import ConfigError
from earthx.catalog.sources import read_sources

TERMS = load_licences(read_sources()).terms
VALID = {
    "sources": {
        "de-vg250": {
            "country": "DE",
            "name": "BKG VG250",
            "licence": "dl-de-by-2.0",
            "attribution": "© GeoBasis-DE / BKG ({year}) dl-de/by-2-0",
            "levels": {
                "district": {"layer": "vg250_krs", "key_field": "ARS", "name_field": "GEN", "where": {"GF": 4},
                             "area_km2": 357588},
            },
            "stands": {
                "2025-12-31": {"url": "https://data.example.org/vg250.zip", "sha256": None, "member": None},
                "2022-12-31": {"url": "https://data.example.org/vg250-2022.zip", "sha256": "a" * 64},
            },
        },
    },
}


def _write(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "boundaries.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def _changed(path: tuple, value: object) -> dict:
    data = copy.deepcopy(VALID)
    place = data
    for key in path[:-1]:
        place = place[key]
    if value is _DELETE:
        del place[path[-1]]
    else:
        place[path[-1]] = value
    return data


_DELETE = object()
_SOURCE = ("sources", "de-vg250")
_LEVEL = (*_SOURCE, "levels", "district")
_STAND = (*_SOURCE, "stands", "2025-12-31")


def test_the_file_of_the_registry_loads() -> None:
    sources = load_boundaries(TERMS)
    by_id = {source.source_id: source for source in sources}
    vg250 = by_id["de-vg250"]
    assert [vg250.set_id(level) for level in vg250.levels] == ["de-state", "de-district", "de-municipality"]
    assert vg250.licence == "dl-de-by-2.0" and vg250.key_form == "ars"
    assert all(level.where == {"GF": 4} for level in vg250.levels)
    assert {stand.stand for stand in vg250.stands} == {"2025-12-31"}
    assert vg250.stands[0].sha256 is not None
    # F16 = 1 with the hint of F22: the tiles are filtered and simplified.
    assert vg250.attribution_for("2025-12-31").startswith("© BKG (2025) dl-de/by-2-0 (Daten verändert), Datenquellen: ")
    assert dict(vg250.attribution_links) == {"BKG": "https://www.bkg.bund.de",
                                             "dl-de/by-2-0": "https://www.govdata.de/dl-de/by-2-0"}
    assert by_id["ch-swissboundaries3d"].key_form == "bfs"
    assert dict(by_id["ch-swissboundaries3d"].attribution_links) == {}
    assert BOUNDARIES_FILE.name == "boundaries.yaml"


def test_a_source_reads_with_its_stands_in_order(tmp_path: Path) -> None:
    (source,) = read_boundaries(_write(tmp_path, VALID), TERMS)
    assert [stand.stand for stand in source.stands] == ["2022-12-31", "2025-12-31"]
    assert source.stands[0].sha256 == "a" * 64 and source.stands[1].sha256 is None
    assert source.attribution_for("2022-12-31") == "© GeoBasis-DE / BKG (2022) dl-de/by-2-0"
    assert dict(source.attribution_links) == {}


def test_the_words_of_the_attribution_carry_their_links(tmp_path: Path) -> None:
    links = {"BKG": "https://www.bkg.bund.de", "dl-de/by-2-0": "https://www.govdata.de/dl-de/by-2-0"}
    (source,) = read_boundaries(_write(tmp_path, _changed((*_SOURCE, "attribution_links"), links)), TERMS)
    assert dict(source.attribution_links) == links
    with pytest.raises(TypeError):
        source.attribution_links["BKG"] = "https://example.org"  # type: ignore[index]


def test_an_unquoted_date_is_a_stand_too(tmp_path: Path) -> None:
    path = _write(tmp_path, VALID)
    path.write_text(path.read_text(encoding="utf-8").replace("'2025-12-31'", "2025-12-31"), encoding="utf-8")
    (source,) = read_boundaries(path, TERMS)
    assert "2025-12-31" in {stand.stand for stand in source.stands}


@pytest.mark.parametrize(
    ("path", "value", "where"),
    [
        (("sources",), [], "one key 'sources'"),
        (("other",), {}, "one key 'sources'"),
        (("sources", "DE_vg250"), VALID["sources"]["de-vg250"], "source id"),
        ((*_SOURCE, "country"), "AT", "country"),
        ((*_SOURCE, "country"), "CH", "country"),
        ((*_SOURCE, "country"), {"DE": 1}, "country"),
        ((*_SOURCE, "extra"), 1, "the keys"),
        ((*_SOURCE, "licence"), "cc-by-nc-4.0", "class K1 or K2"),
        ((*_SOURCE, "licence"), "no-such-licence", "class K1 or K2"),
        ((*_SOURCE, "attribution"), "", "attribution"),
        ((*_SOURCE, "attribution"), "© BKG ({publisher})", "attribution"),
        ((*_SOURCE, "name"), " ", "name"),
        ((*_SOURCE, "attribution_links"), ["BKG"], "attribution_links"),
        ((*_SOURCE, "attribution_links"), None, "attribution_links"),
        ((*_SOURCE, "attribution_links"), {"GovData": "https://www.govdata.de"}, "attribution_links"),
        ((*_SOURCE, "attribution_links"), {"": "https://www.bkg.bund.de"}, "attribution_links"),
        ((*_SOURCE, "attribution_links"), {"BKG": "http://www.bkg.bund.de"}, "attribution_links.BKG"),
        ((*_SOURCE, "attribution_links"), {"BKG": "javascript:alert(1)"}, "attribution_links.BKG"),
        ((*_SOURCE, "attribution_links"), {"BKG": "https://user@www.bkg.bund.de"}, "attribution_links.BKG"),
        ((*_SOURCE, "attribution_links"), {"BKG": 7}, "attribution_links.BKG"),
        ((*_SOURCE, "levels"), {}, "levels"),
        ((*_SOURCE, "levels", "canton"), VALID["sources"]["de-vg250"]["levels"]["district"], "a level of DE"),
        ((*_SOURCE, "stands"), [], "stands"),
        ((*_LEVEL, "layer"), 'vg250_krs"; DROP TABLE x; --', "layer"),
        ((*_LEVEL, "key_field"), "ARS || GEN", "key_field"),
        ((*_LEVEL, "name_field"), 7, "name_field"),
        ((*_LEVEL, "where"), {"GF": "4' OR '1'='1"}, "where.GF"),
        ((*_LEVEL, "where"), {"GF": True}, "where.GF"),
        ((*_LEVEL, "where"), {"G F": 4}, "where"),
        ((*_LEVEL, "where"), [4], "where"),
        ((*_LEVEL, "where"), None, "where"),
        ((*_LEVEL, "area_km2"), 0, "area_km2"),
        ((*_LEVEL, "area_km2"), "357588", "area_km2"),
        ((*_LEVEL, "area_km2"), _DELETE, "the keys"),
        ((*_LEVEL, "colour"), "red", "the keys"),
        ((*_SOURCE, "stands", "31.12.2025"), {"url": "https://data.example.org/x.zip"}, "YYYY-MM-DD"),
        ((*_SOURCE, "stands", "2025-13-31"), {"url": "https://data.example.org/x.zip"}, "YYYY-MM-DD"),
        ((*_SOURCE, "stands", "20251231"), {"url": "https://data.example.org/x.zip"}, "YYYY-MM-DD"),
        ((*_SOURCE, "stands", "2025-12-\u0663\u0661"), {"url": "https://data.example.org/x.zip"}, "YYYY-MM-DD"),
        ((*_STAND, "url"), "http://data.example.org/vg250.zip", "https address"),
        ((*_STAND, "url"), "https://user@data.example.org/x.zip", "https address"),
        ((*_STAND, "url"), "file:///etc/passwd", "https address"),
        ((*_STAND, "url"), _DELETE, "the keys url"),
        ((*_STAND, "sha256"), "A" * 64, "sha256"),
        ((*_STAND, "sha256"), "a" * 63, "sha256"),
        ((*_STAND, "member"), "../outside.gpkg", "member"),
        ((*_STAND, "member"), "data.shp", "member"),
        ((*_STAND, "etag"), "x", "the keys url"),
    ],
)
def test_a_file_that_breaks_a_rule_is_refused_naming_the_place(tmp_path: Path, path: tuple, value: object,
                                                               where: str) -> None:
    with pytest.raises(EntryFileError, match="boundaries.yaml") as refused:
        read_boundaries(_write(tmp_path, _changed(path, value)), TERMS)
    assert where in str(refused.value)


def test_a_date_written_twice_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, VALID)
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("    '2025-12-31':", "    2022-12-31:\n      url: https://data.example.org/x.zip\n    '2025-12-31':"),
                    encoding="utf-8")
    with pytest.raises(EntryFileError, match="duplicate key"):
        read_boundaries(path, TERMS)


def test_two_sources_for_one_set_are_refused(tmp_path: Path) -> None:
    data = copy.deepcopy(VALID)
    data["sources"]["de-other"] = copy.deepcopy(data["sources"]["de-vg250"])
    with pytest.raises(EntryFileError, match="a second source for the set de-district"):
        read_boundaries(_write(tmp_path, data), TERMS)


def test_a_missing_file_is_an_error_of_the_registry(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="not found"):
        read_boundaries(tmp_path / "boundaries.yaml", TERMS)


@pytest.mark.parametrize(
    ("form", "raw", "key"),
    [
        ("ars", "01", "010000000000"),
        ("ars", "091", "091000000000"),
        ("ars", "09162", "091620000000"),
        ("ars", "091620000", "091620000000"),
        ("ars", "091620000000", "091620000000"),
        ("ars", " 09162 ", "091620000000"),
        ("ars", "9162", None),
        ("ars", "0916200000000", None),
        ("ars", "09162a", None),
        ("ars", "", None),
        ("ars", "\u0660\u0661", None),
        ("bfs", "\u0662\u0666\u0661", None),
        ("bfs", "261", "CH-261"),
        ("bfs", "0261", "CH-261"),
        ("bfs", "261.0", "CH-261"),
        ("bfs", "1", "CH-1"),
        ("bfs", "0", None),
        ("bfs", "12345", None),
        ("bfs", "ZH", None),
        ("bfs", "-1", None),
        ("gkz", "9", "AT-9"),
        ("gkz", "612", "AT-612"),
        ("gkz", "61213", "AT-61213"),
        ("gkz", "61213.0", "AT-61213"),
        ("gkz", " 90001 ", "AT-90001"),
        ("gkz", "0", None),
        ("gkz", "06121", None),
        ("gkz", "61", None),
        ("gkz", "6121", None),
        ("gkz", "612130", None),
        ("gkz", "GRGEMAKT-61213", None),
        ("gkz", "\u0666\u0661\u0662", None),
    ],
)
def test_a_raw_key_becomes_the_key_of_the_plan_or_nothing(form: str, raw: str, key: str | None) -> None:
    assert normal_key(form, raw) == key


@pytest.mark.parametrize(
    ("form", "key", "normal"),
    [("gkz", "AT-901", True), ("gkz", "AT-0901", False), ("gkz", "901", False), ("bfs", "CH-261", True),
     ("bfs", "CH-0261", False), ("ars", "091620000000", True), ("ars", "09162", False), ("gkz", 901, False)],
)
def test_a_normal_key_is_one_normal_key_gives(form: str, key: object, normal: bool) -> None:
    assert is_normal_key(form, key) is normal


def test_an_unknown_key_form_is_a_programming_error() -> None:
    with pytest.raises(ValueError, match="key form"):
        normal_key("plz", "80331")


def test_the_hosts_of_the_stands_are_those_hosts_yaml_must_name(tmp_path: Path) -> None:
    data = copy.deepcopy(VALID)
    data["sources"]["de-vg250"]["stands"]["2018-12-31"] = {"url": "https://Other.Example.org:443/x.zip"}
    assert boundary_hosts(_write(tmp_path, data)) == {"data.example.org", "other.example.org"}
    assert boundary_hosts(BOUNDARIES_FILE) <= set(registry().host_limits)
    assert boundary_hosts(tmp_path / "none.yaml") == frozenset()


@pytest.mark.parametrize(
    "stands",
    [{"x": {"url": "http://plain.example.org/x.zip"}}, {"x": {"url": "https://user@data.example.org/x"}},
     {"x": {"url": 7}}, {"x": "https://data.example.org/x"}, ["https://data.example.org/x"]],
)
def test_an_address_that_is_no_https_names_no_host(tmp_path: Path, stands: object) -> None:
    data = copy.deepcopy(VALID)
    data["sources"]["de-vg250"]["stands"] = stands
    assert boundary_hosts(_write(tmp_path, data)) == frozenset()


def test_a_host_without_limits_stops_the_registry(tmp_path: Path) -> None:
    """Read with the registry: a stand on a host hosts.yaml does not name fails in CI and in catalog-load."""
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG_DIR, catalog)
    text = (catalog / "boundaries.yaml").read_text(encoding="utf-8")
    (catalog / "boundaries.yaml").write_text(text.replace("daten.gdz.bkg.bund.de", "data.example.org"),
                                             encoding="utf-8")
    with pytest.raises(ConfigError, match="no limits for data.example.org"):
        read_registry(catalog)


# --- Austria: variants and derived sets (A21f-AT PR 1) ----------------------------------------------------------------

_RANGE = {"first": "901", "last": "923", "count": 23}
AUSTRIA = {
    "sources": {
        "at-bezirke": {
            "country": "AT",
            "name": "Statistik Austria, politische Bezirke",
            "licence": "cc-by-4.0-statistik-austria",
            "attribution": "Data source: Statistik Austria — data.statistik.gv.at (data modified)",
            "levels": {
                "district": {"layer": "bezirke", "key_field": "g_id", "name_field": "g_name", "area_km2": 83879,
                             "select": {"omit": [_RANGE]}},
                "district_wien_split": {"layer": "bezirke", "key_field": "g_id", "name_field": "g_name",
                                        "area_km2": 83879, "select": {"omit": [{"first": 900, "last": 900, "count": 1}],
                                                                      "expect": [_RANGE]}},
                "state": {"from": "district", "area_km2": 83879,
                          "dissolve_prefix": {"digits": 1, "names": {"1": "Burgenland", "9": "Wien"}}},
                "municipality_wien_whole": {"from": "district", "area_km2": 83879,
                                            "merge": {**_RANGE, "key": "900", "name": "Wien"}},
            },
            "stands": {"2026-01-01": {"url": "https://data.example.org/wfs?typeNames=x", "sha256": None}},
        },
    },
}
_AT = ("sources", "at-bezirke", "levels")


def _austria(path: tuple, value: object) -> dict:
    # Through JSON, so that no two places share a mapping and the YAML has no anchor the loader refuses.
    data = json.loads(json.dumps(AUSTRIA))
    place = data
    for key in path[:-1]:
        place = place[key]
    if value is _DELETE:
        del place[path[-1]]
    else:
        place[path[-1]] = value
    return data


def test_the_sets_of_austria_in_the_registry_are_those_of_the_plan() -> None:
    """§3.1: five sets of two files, Vienna in two variants per level, the states derived; no set overlaps."""
    by_id = {source.source_id: source for source in load_boundaries(TERMS)}
    sets = {source.set_id(level): level for source_id in ("at-gemeinden", "at-bezirke")
            for source in (by_id[source_id],) for level in source.levels}
    assert set(sets) == {"at-municipality", "at-municipality_wien_whole", "at-district", "at-district_wien_split",
                         "at-state"}
    split = {"first": "AT-90101", "last": "AT-92301", "count": 23}
    # Each set names the Vienna it must hold: 415 km² are 0.5 % of the land, its absence passes the check of the area.
    assert sets["at-municipality"].selection == {"expect": [split]}
    assert sets["at-municipality_wien_whole"].selection == {
        "expect": [split], "merge": {**split, "key": "AT-90001", "name": "Wien"}}
    assert sets["at-district"].selection == {"omit": [{"first": "AT-901", "last": "AT-923", "count": 23}],
                                             "expect": [{"first": "AT-900", "last": "AT-900", "count": 1}]}
    assert sets["at-district_wien_split"].selection == {
        "omit": [{"first": "AT-900", "last": "AT-900", "count": 1}],
        "expect": [{"first": "AT-901", "last": "AT-923", "count": 23}]}
    dissolve = sets["at-state"].selection["dissolve"]
    assert dissolve["digits"] == 1 and list(dissolve["names"]) == [f"AT-{digit}" for digit in range(1, 10)]
    for source_id in ("at-gemeinden", "at-bezirke"):
        source = by_id[source_id]
        assert source.key_form == "gkz" and source.licence == "cc-by-4.0-statistik-austria"
        assert source.attribution == "Data source: Statistik Austria — data.statistik.gv.at (data modified)"
        assert [stand.stand for stand in source.stands] == ["2026-01-01"]
        assert all(level.area_km2 == 83879 for level in source.levels)


def test_a_derived_set_takes_layer_fields_and_selection_of_its_set(tmp_path: Path) -> None:
    (source,) = read_boundaries(_write(tmp_path, json.loads(json.dumps(AUSTRIA))), TERMS)
    sets = {source.set_id(level): level for level in source.levels}
    assert set(sets) == {"at-district", "at-district_wien_split", "at-state", "at-municipality_wien_whole"}
    whole = sets["at-municipality_wien_whole"]
    assert (whole.level, whole.variant, whole.layer, whole.key_field) == ("municipality", "wien_whole", "bezirke", "g_id")
    assert whole.selection == {"omit": [{"first": "AT-901", "last": "AT-923", "count": 23}],
                               "merge": {"first": "AT-901", "last": "AT-923", "count": 23, "key": "AT-900",
                                         "name": "Wien"}}
    assert sets["at-state"].variant is None
    assert sets["at-state"].selection["dissolve"] == {"digits": 1, "names": {"AT-1": "Burgenland", "AT-9": "Wien"}}


@pytest.mark.parametrize(
    ("path", "value", "where"),
    [
        ((*_AT, "district_Wien"), AUSTRIA["sources"]["at-bezirke"]["levels"]["district"], "optionally _<variant>"),
        ((*_AT, "district_w"), AUSTRIA["sources"]["at-bezirke"]["levels"]["district"], "optionally _<variant>"),
        ((*_AT, "canton_x"), AUSTRIA["sources"]["at-bezirke"]["levels"]["district"], "a level of AT"),
        ((*_AT, "district", "select"), {}, "select"),
        ((*_AT, "district", "select"), {"omit": []}, "select.omit"),
        ((*_AT, "district", "select"), {"omit": _RANGE}, "select.omit"),
        ((*_AT, "district", "select"), {"keep": [_RANGE]}, "select"),
        ((*_AT, "district", "select"), {"omit": [{**_RANGE, "last": "92301"}]}, "same length"),
        ((*_AT, "district", "select"), {"omit": [{**_RANGE, "first": "923", "last": "901"}]}, "first not after last"),
        ((*_AT, "district", "select"), {"omit": [{**_RANGE, "first": "90A"}]}, "select.omit.first"),
        ((*_AT, "district", "select"), {"omit": [{**_RANGE, "first": "9'01"}]}, "select.omit.first"),
        ((*_AT, "district", "select"), {"omit": [{**_RANGE, "first": True}]}, "select.omit.first"),
        ((*_AT, "district", "select"), {"omit": [{**_RANGE, "count": 0}]}, "count"),
        ((*_AT, "district", "select"), {"omit": [{**_RANGE, "count": "23"}]}, "count"),
        ((*_AT, "district", "select"), {"omit": [{"first": "901", "last": "923"}]}, "first, last and count"),
        ((*_AT, "state", "from"), "state", "not itself derived"),
        ((*_AT, "state", "from"), "municipality_wien_whole", "not itself derived"),
        ((*_AT, "state", "from"), "nowhere", "from"),
        ((*_AT, "state", "layer"), "bezirke", "one rule"),
        ((*_AT, "state", "merge"), {**_RANGE, "key": "900", "name": "Wien"}, "one rule"),
        ((*_AT, "state", "dissolve_prefix"), _DELETE, "one rule"),
        ((*_AT, "state", "area_km2"), _DELETE, "one rule"),
        ((*_AT, "state", "dissolve_prefix"), {"digits": 2, "names": {"12": "X"}}, "digits"),
        ((*_AT, "state", "dissolve_prefix"), {"digits": True, "names": {"1": "X"}}, "digits"),
        ((*_AT, "state", "dissolve_prefix"), {"digits": 1.0, "names": {"1": "X"}}, "digits"),
        ((*_AT, "state", "dissolve_prefix"), {"digits": 1, "names": {"1": "Wien\n"}}, "names.1"),
        ((*_AT, "state", "dissolve_prefix"), {"digits": 1, "names": {}}, "names"),
        ((*_AT, "state", "dissolve_prefix"), {"digits": 1, "names": {"12": "X"}}, "with 1 digits"),
        ((*_AT, "state", "dissolve_prefix"), {"digits": 1, "names": {"0": "X"}}, "names"),
        ((*_AT, "state", "dissolve_prefix"), {"digits": 1, "names": {"1": "X'; DROP TABLE y; --"}}, "names.1"),
        ((*_AT, "state", "dissolve_prefix"), {"digits": 1, "names": {"1": "Land 1"}}, "names.1"),
        ((*_AT, "state", "dissolve_prefix"), {"digits": 1}, "digits and names"),
        ((*_AT, "municipality_wien_whole", "merge"), {**_RANGE, "key": "900", "name": "W'ien"}, "merge.name"),
        ((*_AT, "municipality_wien_whole", "merge"), {**_RANGE, "key": "9000", "name": "Wien"}, "merge.key"),
        ((*_AT, "municipality_wien_whole", "merge"), {**_RANGE, "count": 1, "key": "900", "name": "Wien"}, "two"),
        ((*_AT, "municipality_wien_whole", "merge"), _RANGE, "key and name"),
    ],
)
def test_a_selection_that_breaks_a_rule_is_refused_naming_the_place(tmp_path: Path, path: tuple, value: object,
                                                                    where: str) -> None:
    with pytest.raises(EntryFileError, match="boundaries.yaml") as refused:
        read_boundaries(_write(tmp_path, _austria(path, value)), TERMS)
    assert where in str(refused.value)


@pytest.mark.parametrize("rule", [{"merge": {"first": "09162", "last": "09163", "count": 2, "key": "09", "name": "X"}},
                                  {"dissolve_prefix": {"digits": 1, "names": {"0": "X"}}}])
def test_merge_and_dissolve_are_only_for_the_gkz(tmp_path: Path, rule: dict) -> None:
    data = _changed((*_SOURCE, "levels", "state"), {"from": "district", "area_km2": 357588, **rule})
    with pytest.raises(EntryFileError, match="only for keys of the form gkz"):
        read_boundaries(_write(tmp_path, data), TERMS)


def test_the_licence_of_statistik_austria_is_cc_by_4_with_its_own_wording() -> None:
    """F5 for AT: class and flags as cc-by-4.0, no grading of its own; only the attribution differs, and the SPDX id
    stays with cc-by-4.0 so that a spelling of CC BY 4.0 keeps meaning one licence."""
    own, cc_by = TERMS["cc-by-4.0-statistik-austria"], TERMS["cc-by-4.0"]
    assert own.licence_class == cc_by.licence_class == "K2"
    differ = {name for name in own.license.__dataclass_fields__ if getattr(own.license, name) != getattr(cc_by.license, name)}
    assert differ == {"spdx_id", "name", "attribution_modified", "attribution_unmodified"}
    assert own.license.spdx_id is None and own.license.url == cc_by.license.url
    assert own.license.attribution_modified == "Data source: Statistik Austria — data.statistik.gv.at (data modified)"
    assert own.license.attribution_unmodified == "Data source: Statistik Austria — data.statistik.gv.at"
    # Found by its ref in boundaries.yaml, never by a statement of CC BY that other sources share.
    assert not set(own.matches) & set(cc_by.matches)
