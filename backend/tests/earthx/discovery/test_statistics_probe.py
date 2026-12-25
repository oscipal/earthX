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
from earthx.gateway import AddressBusy, GatewayResponse, HostResting, RobotsDisallowed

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
    assert tables == ["OGD_f0743_VZ_HIS_GEM_3"]  # the head file is no table of its own
    assert counts["entries"] == 3 and counts["resources"] == 4 and counts["ogd_tables"] == 1
    assert counts["formats"] == {"CSV": 2, "PDF": 1, "none": 1}
    assert counts["hosts"] == {"data.statistik.gv.at": 3, "other": 1}
    assert counts["publishers"] == {"none": 2, "Statistik Austria script": 1}


def test_ogd_tables_read_the_distributions_of_piveau() -> None:
    entries = [{"publisher": {"type": "Organization", "name": "Statistik Austria"},
                "distributions": [{"format": {"id": "CSV", "label": "CSV"},
                                   "access_url": ["https://data.statistik.gv.at/data/OGD_a_GEM_1.csv"],
                                   "download_url": ["https://data.statistik.gv.at/data/OGD_a_GEM_1.csv"]},
                                  {"format": {"label": "PDF"}, "access_url": "https://www.statistik.at/x.pdf"}]}]
    counts, tables = probe.ogd_tables(entries)
    assert tables == ["OGD_a_GEM_1"]
    assert counts["formats"] == {"CSV": 1, "PDF": 1} and counts["publishers"] == {"Statistik Austria": 1}
    assert counts["hosts"] == {"data.statistik.gv.at": 1, "www.statistik.at": 1}


def test_formats_and_names_that_look_like_hashes_become_unknown() -> None:
    entries = [{"publisher": {"name": "3f2a9c1e7b4d4e0f9a1b"}, "distributions": [
        {"format": {"id": "B0CC79E1F2A34D5C8E9F"}, "access_url": "https://data.statistik.gv.at/data/OGD_a_GEM_1.csv"},
        {"format": "b0cc79e1-f2a3-4d5c-8e9f-0123456789ab"},
        {"format": {"id": "http://publications.europa.eu/resource/authority/file-type/CSV"}},
        {"format": "JSON-stat"}, {"format": None}]}]
    counts, _ = probe.ogd_tables(entries)
    assert counts["formats"] == {"unknown": 2, "CSV": 1, "JSONSTAT": 1, "none": 1}
    assert counts["publishers"] == {"unknown": 1}
    assert probe._name("a1b2c3d4e5f6a7b8") == "unknown" and probe._name("NUTS_ID") == "NUTS_ID"
    assert probe._name("LEVL_CODE") == "LEVL_CODE" and probe._name("g_id") == "g_id"


def test_hub_facets_find_statistik_austria_by_title_or_id_in_the_order_of_the_facets() -> None:
    document = {"result": {"count": 9000, "facets": [
        {"id": "catalog", "items": [{"id": "statistik-austria", "title": {"de": "Katalog"}}]},
        {"id": "publisher", "items": [{"id": "p1", "title": "Statistik Austria"}, {"id": "p2", "title": "Stadt Wien"}]},
        {"id": "format", "items": [{"id": "statistik austria", "title": "CSV"}]}, "not a facet"]}}
    counts, matches = probe.hub_facets(document)
    assert counts == {"count": 9000, "facets": ["catalog", "format", "publisher"], "matches": 2}
    assert matches == [("publisher", "p1"), ("catalog", "statistik-austria")]
    with pytest.raises(KeyError):
        probe.hub_facets({"success": False})


def test_portal_tables_and_answer_shape() -> None:
    page = ('<a href="meta.jsp?dataset=OGD_b_GEM_2">x</a><a href="meta.jsp?dataset=OGD_b_GEM_2">x</a>'
            '<a href="meta.jsp?dataset=OGDEXT_GEM_1">y</a><a href="meta.jsp?dataset=OGD_b_GEM_2_HEADER">z</a>')
    assert probe.portal_tables(page) == ({"tables": 1, "geodata": 1}, ["OGD_b_GEM_2"])
    assert probe.portal_tables("<html></html>") == ({"tables": 0, "geodata": 0}, [])
    assert [probe.answer_shape(b) for b in (b' {"a": 1}', b"<!DOCTYPE html><html>", b"<?xml?><x/>", b"a;b", b"  ")] \
        == ["json", "html", "xml", "text", "empty"]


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


def _answers() -> dict[str, object]:
    hub = {"result": {"count": 2, "results": [{"publisher": {"name": "Statistik Austria"}, "distributions": [
        {"format": {"id": "CSV"}, "access_url": ["https://data.statistik.gv.at/data/OGD_hub_GEM_2.csv"]}]}],
        "facets": [{"id": "publisher", "items": [{"id": "pub-secret-id", "title": "Statistik Austria"}]}]}}
    portal = b'<html><a href="meta.jsp?dataset=OGD_secret_GEM_1">Secret</a><a href="meta.jsp?dataset=OGDEXT_GEM_1">G</a>'
    json_type = {"content-type": "application/json"}
    answers: dict[str, object] = {
        # B1: the CKAN of data.gv.at answers with a page.
        "package_search": GatewayResponse(200, {"content-type": "text/html"}, b"<!DOCTYPE html><html></html>"),
        "api/hub/search": GatewayResponse(200, json_type, json.dumps(hub).encode()),
        "catalog.jsp": GatewayResponse(200, {"content-type": "text/html"}, portal),
        "ogd/json": GatewayResponse(200, json_type, b'{"title": "Secret title", "resources": []}'),
        "OGD_secret_GEM_1_HEADER.csv": GatewayResponse(200, {}, HEAD.encode()),
        "OGD_secret_GEM_1_C-A10-0.csv": GatewayResponse(200, {}, b"A10-2024;2024\n"),
        "OGD_secret_GEM_1_C-GRGEMAKT-0.csv": GatewayResponse(200, {}, CODE_LIST.encode()),
        "GetCapabilities": GatewayResponse(200, {}, CAPABILITIES),
        "GEM_20260101": GatewayResponse(200, json_type, _collection([
            {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": SQUARE},
             "properties": {"g_id": key, "g_name": "Gröbming"}} for key in ("61213", "90101", "90201")])),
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
    # B2: the address is busy once, then the table comes.
    answers[probe.EU_DATASETS[0]] = [AddressBusy(host="ec.europa.eu"),
                                     GatewayResponse(200, json_type, _cube(["EU27_2020", "AT13", "FRY10"]))]
    return answers


def _open(answers: dict[str, object], seen: list) -> object:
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
                        if isinstance(answer, list):
                            answer = answer.pop(0) if len(answer) > 1 else answer[0]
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
    monkeypatch.setattr(probe, "ADDRESS_WAITS", (0.0,))
    seen: list = []
    drafts, counts = tmp_path / "drafts.json", tmp_path / "counts.json"
    assert probe.main(["--drafts", str(drafts), "--json", str(counts)], open_gateway=_open(_answers(), seen)) == 0
    policy = seen[0]
    assert policy.allowed_hosts == probe.HOSTS and policy.obey_robots and policy.max_connections_per_host == 1
    assert policy.max_response_bytes == probe.MAX_BYTES and not policy.log_paths
    output = capsys.readouterr().out + counts.read_text(encoding="utf-8")
    for leak in ("http", "statistik.gv.at/data", "OGD_", "secret", "Secret", "Gröbming", "61213", "AT13", "FRY10",
                 "GEODATA", "demo_r", "Region", "90101", "pub-secret", "OGDEXT"):
        assert leak not in output, leak
    document = json.loads(counts.read_text(encoding="utf-8"))
    tables = document["at"]["tables"]
    assert tables["ckan"]["entries"] == 0 and document["requests"]["at_ckan"] == {"ok": 1, "unreadable": 1}
    assert document["shapes"]["at_ckan"] == {"html": 1} and document["shapes"]["at_portal"] == {"html": 1}
    assert tables["hub"]["way"] == "facet_publisher" and tables["hub"]["ogd_tables"] == 1
    assert tables["portal"] == {"tables": 1, "geodata": 1}
    assert tables["overlap"] == {"both": 0, "catalogue_only": 1, "portal_only": 1}
    assert sorted([c["kind"] for c in item.get("code_lists", ())] for item in tables["sample"]) == \
        [[], ["digits_4", "mixed"]]
    municipality = document["at"]["boundaries"]["sets"]["municipality"]
    assert municipality["numbers"] == {"g_id": {"5": 3}} and municipality["first_digits"] == {"g_id": {"6": 1, "9": 2}}
    assert municipality["vienna"] == {"g_id": {"areas": 2, "whole": False}}
    assert document["requests"]["eu_jsonstat"]["address_busy_wait"] == 1
    assert document["requests"]["at_features"] == {"host_resting": 1, "ok": 1, "status_500": 1}
    assert document["requests"]["eu_gisco_list"] == {"ok": 2, "unreadable": 1}
    assert document["eu"]["tables"][0]["nuts_years"] == {"2021": 1, "2021+2024": 1}
    assert document["eu"]["tables"][1] == {"number": 2}
    assert document["rest"] == {"ec.europa.eu address_busy": 1, "ec.europa.eu disallow rule:prefix depth:2": 1,
                                "www.statistik.at robots-503": 1}
    saved = json.loads(drafts.read_text(encoding="utf-8"))
    assert stat.S_IMODE(drafts.stat().st_mode) == 0o600
    assert [(d["stratum"], d["country"], d["spacing"]) for d in saved["drafts"]] == [
        ("at_ogd", "AT", 5.0), ("at_ogd", "AT", 5.0), ("eu_jsonstat", "EU", 1.0)]
    assert {d["href"] for d in saved["drafts"][:2]} == {"https://data.statistik.gv.at/data/OGD_secret_GEM_1.csv",
                                                        "https://data.statistik.gv.at/data/OGD_hub_GEM_2.csv"}


def test_address_busy_waits_while_the_deadline_allows_and_then_gives_up() -> None:
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    answers = _answers()
    answers[probe.EU_DATASETS[0]] = [AddressBusy(host="ec.europa.eu")]  # busy for good
    document, _ = asyncio.run(probe.probe(_open(answers, []), {}, deadline=100.0, clock=lambda: sum(slept),
                                               sleep=sleep))
    assert slept == [15.0, 30.0]  # the third wait (60 s) would pass the deadline
    assert document["requests"]["eu_jsonstat"]["address_busy"] == 1
    assert document["requests"]["eu_jsonstat"]["address_busy_wait"] == 2
    assert document["waited_s"] == {"eu_jsonstat": 45}


def test_probe_stops_asking_at_the_deadline() -> None:
    seen: list = []
    document, drafts = asyncio.run(probe.probe(_open(_answers(), seen), {}, deadline=0.0, clock=lambda: 1.0))
    assert len(seen) == 1 and drafts == []
    assert all(set(codes) == {"deadline"} for codes in document["requests"].values())


@pytest.mark.parametrize("argv", [["--sample", "13"], ["--sample", "-1"], ["--minutes", "0"], ["--minutes", "16"]])
def test_arguments_out_of_bounds_are_refused(tmp_path, argv) -> None:  # noqa: ANN001
    with pytest.raises(SystemExit):
        probe.main(["--drafts", str(tmp_path / "d.json"), *argv])
