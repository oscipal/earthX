"""Stage 1 of the check ``a21f-probe`` (A21f plan §10): the counts of synthetic answers, and an output without address,
dataset code, key or area name."""

from __future__ import annotations

import asyncio
import json
import stat
from contextlib import asynccontextmanager

import pytest
from defusedxml.common import DefusedXmlException

from earthx.discovery import statistics_probe as probe
from earthx.gateway import GatewayResponse, HostResting, RobotsDisallowed

CODE_LIST = "code;name\nGRGEMAKT-61213;Gröbming <61213>\nGRGEMAKT-61214;Haus <61214>\nGRGEMAKT-6;Steiermark\n"
HEAD = "code;name\nC-A10-0;Jahr\nC-GRGEMAKT-0;Gemeinde\nF-ISIS-1;Einwohner\nC-bad column;x\n"
CAPABILITIES = b"""<?xml version="1.0"?>
<wfs:WFS_Capabilities xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:ows="http://www.opengis.net/ows/1.1">
 <ows:OperationsMetadata><ows:Operation name="GetFeature"><ows:Parameter name="outputFormat"><ows:AllowedValues>
  <ows:Value>SHAPE-ZIP</ows:Value><ows:Value>application/json</ows:Value></ows:AllowedValues></ows:Parameter>
 </ows:Operation></ows:OperationsMetadata>
 <wfs:FeatureTypeList>
  <wfs:FeatureType><wfs:Name>GEODATA:STATISTIK_AUSTRIA_GEM_20250101</wfs:Name></wfs:FeatureType>
  <wfs:FeatureType><wfs:Name>GEODATA:STATISTIK_AUSTRIA_GEM_20260101</wfs:Name></wfs:FeatureType>
  <wfs:FeatureType><wfs:Name>GEODATA:STATISTIK_AUSTRIA_POLBEZ_20260101</wfs:Name></wfs:FeatureType>
  <wfs:FeatureType><wfs:Name>GEODATA:STATISTIK_AUSTRIA_BL_20260101</wfs:Name></wfs:FeatureType>
  <wfs:FeatureType><wfs:Name>GEODATA:RIVERS</wfs:Name></wfs:FeatureType>
  <wfs:FeatureType><wfs:Name>bad name with spaces</wfs:Name></wfs:FeatureType>
 </wfs:FeatureTypeList>
</wfs:WFS_Capabilities>"""
SQUARE = [[[0, 0], [1, 0], [1, 1], [0, 0]]]


def _collection(features: list[dict]) -> bytes:
    return json.dumps({"type": "FeatureCollection", "features": features}).encode()


def _nuts(codes: list[str], level: int) -> bytes:
    return _collection([{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": SQUARE},
                         "properties": {"NUTS_ID": code, "LEVL_CODE": level, "CNTR_CODE": code[:2],
                                        "NAME_LATN": f"Region {code}"}} for code in codes])


def _cube(geo: list[str]) -> bytes:
    return json.dumps({"version": "2.0", "class": "dataset", "id": ["freq", "unit", "geo", "time"],
                       "size": [1, 2, len(geo), 1], "value": {"0": 1.5, "1": 2.0}, "status": {"1": "p", "2": "c"},
                       "dimension": {"geo": {"category": {"index": {code: n for n, code in enumerate(geo)}}}},
                       "extension": {"status": {}, "annotation": []}}).encode()


def test_code_forms_count_prefix_and_digits_of_the_gemeindekennziffer() -> None:
    found = probe.code_forms(CODE_LIST)
    assert found == {"codes": 4, "prefixed": 3, "digits": {"1": 1, "5": 2, "none": 1}, "kind": "mixed"}
    assert probe.code_forms("A-90001\nA-90101\nA-90201\nA-90301\nA-9\n")["kind"] == "digits_5"
    assert probe.code_forms("")["kind"] == "empty"


def test_header_columns_keep_only_well_formed_classifications() -> None:
    counts, classifications = probe.header_columns(HEAD)
    assert counts == {"classifications": 3, "values": 1, "other": 1}
    assert classifications == ["C-A10-0", "C-GRGEMAKT-0"]


def test_ogd_tables_count_formats_hosts_and_the_tables_of_the_portal() -> None:
    entries = [
        {"resources": [{"format": "CSV", "url": "https://data.statistik.gv.at/data/OGD_f0743_VZ_HIS_GEM_3.csv"},
                       {"format": "csv", "url": "https://data.statistik.gv.at/data/OGD_f0743_VZ_HIS_GEM_3_HEADER.csv"},
                       {"format": "PDF", "url": "https://elsewhere.example.org/a.pdf"}, "not a resource"]},
        {"resources": [{"format": None, "url": "ftp://data.statistik.gv.at/data/OGD_x.csv"}],
         "organization": {"title": "Statistik Austria <script>"}},
        {"resources": None},
    ]
    counts, tables = probe.ogd_tables(entries)
    assert tables == ["OGD_f0743_VZ_HIS_GEM_3", "OGD_f0743_VZ_HIS_GEM_3_HEADER"]
    assert counts["entries"] == 3 and counts["resources"] == 4 and counts["ogd_tables"] == 2
    assert counts["formats"] == {"CSV": 2, "PDF": 1, "none": 1}
    assert counts["hosts"] == {"data.statistik.gv.at": 3, "other": 1}
    assert counts["publishers"] == {"none": 2, "Statistik Austria script": 1}


def test_wfs_layers_group_feature_types_by_family_and_stand() -> None:
    counts, newest = probe.wfs_layers(CAPABILITIES)
    assert counts["feature_types"] == 5
    assert counts["formats"] == ["json", "shape-zip"]
    assert counts["families"]["municipality"] == {"types": 2, "stands": 2, "first": "2025-01-01", "last": "2026-01-01"}
    assert counts["families"]["other"]["stands"] == 1
    assert newest == {"municipality": "GEODATA:STATISTIK_AUSTRIA_GEM_20260101",
                      "district": "GEODATA:STATISTIK_AUSTRIA_POLBEZ_20260101",
                      "state": "GEODATA:STATISTIK_AUSTRIA_BL_20260101"}


def test_wfs_layers_refuse_entities() -> None:
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
    with pytest.raises(DefusedXmlException):
        probe.wfs_layers(bomb)


def test_geojson_counts_fields_digits_and_vertices_without_values() -> None:
    body = _collection([
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": SQUARE},
         "properties": {"g_id": "61213", "g_name": "Gröbming"}},
        {"type": "Feature", "geometry": {"type": "MultiPolygon", "coordinates": [SQUARE, SQUARE]},
         "properties": {"g_id": 90001, "g_name": "Wien"}},
        {"type": "Feature", "geometry": None, "properties": {"g_id": "x1", "g_name": "?"}},
        "no feature",
    ])
    counts, codes = probe.geojson_counts(body)
    assert counts["features"] == 3 and counts["vertices"] == 12 and counts["vertices_max"] == 8
    assert counts["fields"] == ["g_id", "g_name"]
    assert counts["numbers"] == {}  # one key is not a number: the field is no key of numbers
    assert codes == set()
    counts, codes = probe.geojson_counts(_nuts(["AT", "AT1", "AT13", "DE300", "bad"], 3))
    assert counts["levels"] == {"3": 5} and counts["countries"] == 3
    assert codes == {"AT", "AT1", "AT13", "DE300"}
    assert "Region" not in json.dumps(counts)


def test_gisco_file_counts_count_each_file_once() -> None:
    document = {"geojson": {"NUTS_RG_01M_2024_4326_LEVL_3.geojson": "NUTS_RG_01M_2024_4326_LEVL_3.geojson"},
                "gpkg": ["NUTS_RG_20M_2024_3035.gpkg", "NUTS_LB_2024_4326.geojson", "readme.txt"]}
    assert probe.gisco_file_counts(document) == {
        "kind": {"LB": 1, "RG": 2}, "scale": {"01M": 1, "20M": 1, "none": 1}, "crs": {"3035": 1, "4326": 2},
        "level": {"3": 1, "all": 2}, "format": {"geojson": 2, "gpkg": 1}}


def test_toc_counts_by_type_and_without_a_type_column() -> None:
    text = '"title"\t"code"\t"type"\n"A"\t"a"\t"dataset"\n"B"\t"b"\t"table"\n"C"\t"c"\t"dataset"\n"D"\n'
    assert probe.toc_counts(text) == {"dataset": 2, "table": 1, "short": 1}
    assert probe.toc_counts("a\tb\n1\t2\n") == {"no_type_column": 2}
    assert probe.toc_counts("") == {}


def test_jsonstat_counts_geo_by_level_and_nuts_year() -> None:
    nuts = {"2021": {"AT", "AT13", "FRY10"}, "2024": {"AT", "AT13", "DE40"}}
    found = probe.jsonstat_counts(_cube(["EU27_2020", "EA20", "AT", "AT13", "FRY10", "DE40", "XK00", "TOTAL1"]), nuts)
    assert found["geo_codes"] == {"aggregate": 2, "nuts0": 1, "nuts2": 3, "nuts3": 1, "other": 1}
    assert found["nuts_years"] == {"2021": 1, "2021+2024": 2, "2024": 1, "neither": 1}
    assert found["cells"] == 16 and found["values"] == 2 and found["dimensions"] == 4
    assert found["status"] == {"p": 1, "c": 1} and found["extension"] == ["annotation", "status"]
    assert probe.jsonstat_counts(b'{"id": [], "size": []}', {})["geo"] is False
    with pytest.raises(ValueError):
        probe.jsonstat_counts(b"<html>maintenance</html>", nuts)


def test_query_encodes_everything_but_plain_characters() -> None:
    assert probe._query({"fq": "organization:statistik-austria", "rows": 10}) == \
        "fq=organization%3Astatistik-austria&rows=10"
    assert probe._query({"x": "a b&c=ä"}) == "x=a%20b%26c%3D%C3%A4"


def _answers() -> dict[str, GatewayResponse | Exception]:
    ckan = {"result": {"count": 1, "results": [{"resources": [
        {"format": "CSV", "url": "https://data.statistik.gv.at/data/OGD_secret_GEM_1.csv"}]}]}}
    json_type = {"content-type": "application/json"}
    answers: dict[str, GatewayResponse | Exception] = {
        "package_search": GatewayResponse(200, json_type, json.dumps(ckan).encode()),
        "ogd/json": GatewayResponse(200, json_type, b'{"title": "Secret title", "resources": []}'),
        "OGD_secret_GEM_1_HEADER.csv": GatewayResponse(200, {}, HEAD.encode()),
        "OGD_secret_GEM_1_C-A10-0.csv": GatewayResponse(200, {}, b"A10-2024;2024\n"),
        "OGD_secret_GEM_1_C-GRGEMAKT-0.csv": GatewayResponse(200, {}, CODE_LIST.encode()),
        "GetCapabilities": GatewayResponse(200, {}, CAPABILITIES),
        "GEM_20260101": GatewayResponse(200, json_type, _collection([
            {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": SQUARE},
             "properties": {"g_id": "61213", "g_name": "Gröbming"}}])),
        "POLBEZ_20260101": HostResting("robots.txt answered 503", host="www.statistik.at"),
        "BL_20260101": GatewayResponse(500, {}, b""),
        "nuts-2021-files.json": GatewayResponse(200, json_type, b'["NUTS_RG_01M_2021_4326_LEVL_3.geojson"]'),
        "nuts-2024-files.json": GatewayResponse(200, json_type, b"not json"),
        "toc/txt": RobotsDisallowed(host="ec.europa.eu", rule=("rule:prefix", "depth:2")),
    }
    for year, extra in (("2021", "FRY10"), ("2024", "DE40")):
        for level in probe.NUTS_LEVELS:
            answers[f"NUTS_RG_01M_{year}_4326_LEVL_{level}.geojson"] = GatewayResponse(
                200, json_type, _nuts(["AT", "AT13", extra][: level + 1] if level < 3 else ["AT130"], level))
    answers[probe.EU_DATASETS[0]] = GatewayResponse(200, json_type, _cube(["EU27_2020", "AT13", "FRY10"]))
    return answers


def _open(answers: dict[str, GatewayResponse | Exception], seen: list) -> object:
    @asynccontextmanager
    async def open_gateway(policy):  # noqa: ANN001, ANN202
        seen.append(policy)

        class _Gateway:
            async def head(self, url: str, **_: object) -> GatewayResponse:
                raise AssertionError("the probe asks no HEAD")

            async def get(self, url: str, **_: object) -> GatewayResponse:
                seen.append(url)
                for part, answer in answers.items():
                    if part in url:
                        if isinstance(answer, Exception):
                            raise answer
                        return answer
                return GatewayResponse(404, {}, b"")

            def crawl_delay(self, host: str) -> float | None:
                return 5.0 if host == "data.statistik.gv.at" else None

        yield _Gateway()

    return open_gateway


def test_main_prints_and_writes_counts_only_and_keeps_addresses_in_the_drafts(
    tmp_path, monkeypatch, capsys,  # noqa: ANN001
) -> None:
    monkeypatch.delenv("EARTHX_USER_AGENT", raising=False)
    seen: list = []
    drafts, counts = tmp_path / "drafts.json", tmp_path / "counts.json"
    assert probe.main(["--drafts", str(drafts), "--json", str(counts)], open_gateway=_open(_answers(), seen)) == 0
    policy = seen[0]
    assert policy.allowed_hosts == probe.HOSTS and policy.obey_robots and policy.max_connections_per_host == 1
    assert policy.max_response_bytes == probe.MAX_BYTES and not policy.log_paths
    output = capsys.readouterr().out + counts.read_text(encoding="utf-8")
    for leak in ("http", "statistik.gv.at/data", "OGD_", "secret", "Secret", "Gröbming", "61213", "AT13", "FRY10",
                 "GEODATA", "demo_r", "Region"):
        assert leak not in output, leak
    document = json.loads(counts.read_text(encoding="utf-8"))
    sample = document["at"]["tables"]["sample"]
    assert [c["kind"] for c in sample[0]["code_lists"]] == ["digits_4", "mixed"]
    assert document["at"]["boundaries"]["sets"]["municipality"]["numbers"] == {"g_id": {"5": 1}}
    assert document["requests"]["at_features"] == {"host_resting": 1, "ok": 1, "status_500": 1}
    assert document["requests"]["eu_gisco_list"] == {"ok": 2, "unreadable": 1}
    assert document["eu"]["tables"][0]["nuts_years"] == {"2021": 1, "2021+2024": 1}
    assert document["eu"]["tables"][1] == {"number": 2}
    assert document["rest"] == {"ec.europa.eu disallow rule:prefix depth:2": 1,
                                "www.statistik.at robots-503": 1}
    saved = json.loads(drafts.read_text(encoding="utf-8"))
    assert stat.S_IMODE(drafts.stat().st_mode) == 0o600
    assert [(d["stratum"], d["country"], d["spacing"]) for d in saved["drafts"]] == [("at_ogd", "AT", 5.0),
                                                                                   ("eu_jsonstat", "EU", 1.0)]
    assert saved["drafts"][0]["href"] == "https://data.statistik.gv.at/data/OGD_secret_GEM_1.csv"


def test_probe_stops_asking_at_the_deadline() -> None:
    seen: list = []
    document, drafts = asyncio.run(probe.probe(_open(_answers(), seen), {}, deadline=0.0, clock=lambda: 1.0))
    assert len(seen) == 1 and drafts == []
    assert all(set(codes) == {"deadline"} for codes in document["requests"].values())


@pytest.mark.parametrize("argv", [["--sample", "13"], ["--sample", "-1"], ["--minutes", "0"], ["--minutes", "16"]])
def test_arguments_out_of_bounds_are_refused(tmp_path, argv) -> None:  # noqa: ANN001
    with pytest.raises(SystemExit):
        probe.main(["--drafts", str(tmp_path / "d.json"), *argv])
