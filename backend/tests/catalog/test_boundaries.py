"""The boundary sets of the statistics map, ``backend/catalog/boundaries.yaml`` (A21a; plan §3.1, §4.1, §4.2, §7).

The file of the registry loads against the licence catalogue; every rule of the loader has a case that breaks it, on a
copy under ``tmp_path``. What becomes SQL in the worker (layer, fields, filter) is a plain identifier or a number.
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest
import yaml

from earthx.catalog.boundaries import BOUNDARIES_FILE, boundary_hosts, load_boundaries, normal_key, read_boundaries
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
    ],
)
def test_a_raw_key_becomes_the_key_of_the_plan_or_nothing(form: str, raw: str, key: str | None) -> None:
    assert normal_key(form, raw) == key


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
