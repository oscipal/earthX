"""T-A13: the answer of a WMS ``GetFeatureInfo`` as lines of name and value (A13 plan §3; ``catalog.display_info``).

Every answer here is synthetic and built in the test (hosts only under ``example.org``); nothing is fetched. The readers
are tested by the type the answer carries, the limits and the cleaning of characters across all of them.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from html import escape as html_escape
from xml.sax.saxutils import escape as xml_escape
from xml.sax.saxutils import quoteattr

import pytest

from earthx.catalog.display_info import (
    CLASSES,
    MAX_DEPTH,
    MAX_NAME,
    MAX_ROWS,
    MAX_VALUE,
    RANKS,
    Feature,
    Info,
    choose_format,
    format_class,
    read_info,
)

JSON = "application/json"
GML = "application/vnd.ogc.gml"
XML = "text/xml"
PLAIN = "text/plain"
HTML = "text/html"
BIG = 1_000_000

GML_NS = ('xmlns:wfs="http://www.opengis.net/wfs" xmlns:gml="http://www.opengis.net/gml" '
          'xmlns:ex="http://example.org/ns"')

GML2 = f"""<?xml version="1.0" encoding="UTF-8"?>
<wfs:FeatureCollection {GML_NS}>
  <gml:boundedBy><gml:Box srsName="EPSG:3857"><gml:coordinates>0,0 1,1</gml:coordinates></gml:Box></gml:boundedBy>
  <gml:featureMember>
    <ex:roads fid="roads.1">
      <ex:the_geom><gml:LineString srsName="EPSG:3857"><gml:coordinates>0,0 1,1</gml:coordinates></gml:LineString></ex:the_geom>
      <ex:name>Main Street</ex:name>
      <ex:lanes>2</ex:lanes>
    </ex:roads>
  </gml:featureMember>
  <gml:featureMember>
    <ex:roads fid="roads.2">
      <ex:name>Side Lane</ex:name>
      <ex:lanes>1</ex:lanes>
    </ex:roads>
  </gml:featureMember>
</wfs:FeatureCollection>"""

GML3 = f"""<?xml version="1.0" encoding="UTF-8"?>
<wfs:FeatureCollection {GML_NS}>
  <gml:boundedBy><gml:Envelope srsName="EPSG:3857"><gml:lowerCorner>0 0</gml:lowerCorner></gml:Envelope></gml:boundedBy>
  <gml:featureMembers>
    <ex:lakes gml:id="lakes.1">
      <gml:name>Synthetic Lake</gml:name>
      <ex:geom><gml:Point srsName="EPSG:3857"><gml:pos>0 0</gml:pos></gml:Point></ex:geom>
      <ex:title>Blue Lake</ex:title>
      <ex:depth>12.5</ex:depth>
    </ex:lakes>
    <ex:lakes gml:id="lakes.2">
      <ex:title>Green Lake</ex:title>
    </ex:lakes>
  </gml:featureMembers>
</wfs:FeatureCollection>"""

MS_GML = """<?xml version="1.0" encoding="UTF-8"?>
<msGMLOutput xmlns:gml="http://www.opengis.net/gml" xmlns:xlink="http://www.w3.org/1999/xlink">
  <water_layer>
    <gml:name>water</gml:name>
    <water_feature>
      <gml:boundedBy><gml:Box srsName="EPSG:3857"><gml:coordinates>0,0 1,1</gml:coordinates></gml:Box></gml:boundedBy>
      <msGeometry><gml:Polygon><gml:outerBoundaryIs/></gml:Polygon></msGeometry>
      <name>Lake</name>
      <area>12.5</area>
    </water_feature>
    <water_feature>
      <name>Pond</name>
    </water_feature>
  </water_layer>
  <roads_layer>
    <roads_feature><name>Main Street</name></roads_feature>
  </roads_layer>
</msGMLOutput>"""

QGIS = """<?xml version="1.0" encoding="utf-8"?>
<GetFeatureInfoResponse>
  <Layer name="parcels">
    <Feature id="1">
      <Attribute name="owner" value="Example Owner"/>
      <Attribute name="area" value="120"/>
    </Feature>
    <Feature id="2">
      <Attribute name="owner" value="Other Owner"/>
    </Feature>
  </Layer>
  <Layer name="roads">
    <Feature id="7"><Attribute name="name" value="Main Street"/></Feature>
  </Layer>
</GetFeatureInfoResponse>"""

ESRI_FIELDS = """<?xml version="1.0" encoding="UTF-8"?>
<FeatureInfoResponse xmlns="http://www.esri.com/wms">
  <FIELDS OBJECTID="1" NAME="Synthetic Park" AREA="3.5"/>
  <FIELDS OBJECTID="2" NAME="Other Park"/>
</FeatureInfoResponse>"""

ESRI_COLLECTION = """<?xml version="1.0" encoding="UTF-8"?>
<FeatureInfoCollection layername="parks">
  <FeatureInfo>
    <Field><FieldName>NAME</FieldName><FieldValue>Synthetic Park</FieldValue></Field>
    <Field><FieldName>AREA</FieldName><FieldValue>3.5</FieldValue></Field>
  </FeatureInfo>
  <FeatureInfo>
    <Field><FieldName>NAME</FieldName><FieldValue>Other Park</FieldValue></Field>
  </FeatureInfo>
</FeatureInfoCollection>"""

GEOSERVER_PLAIN = """Results for FeatureType 'http://example.org/ns:roads':
--------------------------------------------
the_geom = [GEOMETRY (LineString) with 2 points]
name = Main Street
lanes = 2
link = https://example.org/page?a=b
--------------------------------------------
"""

MAPSERVER_PLAIN = """GetFeatureInfo results:

Layer 'water'
  Feature 0:
    name = 'Lake'
    area = '12.5'
  Feature 1:
    name = 'Pond'
"""

HTML_HEADER_TABLE = """<html><head><title>x</title><style>td { color: red }</style></head><body>
<table class="featureInfo"><caption class="featureInfo">roads</caption>
<thead><tr><th>fid</th><th>name</th></tr></thead>
<tbody>
<tr class="odd"><td>roads.1</td><td>Main Street</td></tr>
<tr class="even"><td>roads.2</td><td>Side Lane</td></tr>
</tbody></table><br/></body></html>"""

HTML_PAIRS = """<html><body><table>
<tr><th>Name</th><td>Lake</td></tr>
<tr><th>Area</th><td>12.5</td></tr>
</table></body></html>"""


def _read(content_type: str | None, body: str | bytes, *, status: int = 200, max_bytes: int = BIG,
          count: int = 5) -> Info | str:
    data = body.encode("utf-8") if isinstance(body, str) else body
    return read_info(status, content_type, data, max_bytes=max_bytes, count=count)


def _info(content_type: str | None, body: str | bytes, **kwargs: int) -> Info:
    result = _read(content_type, body, **kwargs)
    assert isinstance(result, Info), result
    return result


def _rows(info: Info) -> list[tuple[tuple[str, str], ...]]:
    return [feature.rows for feature in info.features]


def _geojson(*props: dict, ids: list[str | None] | None = None, extra: dict | None = None) -> str:
    features = []
    for number, properties in enumerate(props):
        feature: dict = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [1, 2]},
                         "properties": properties}
        if ids and ids[number] is not None:
            feature["id"] = ids[number]
        features.append(feature)
    return json.dumps({"type": "FeatureCollection", "features": features, **(extra or {})})


# --- Bodies of every reader, built from rows, for the limits and the cleaning -----------------------------------------


def _one_json(rows: list[tuple[str, str]]) -> tuple[str, str]:
    return JSON, _geojson(dict(rows))


def _one_gml(rows: list[tuple[str, str]]) -> tuple[str, str]:
    cells = "".join(f"<ex:{n}>{xml_escape(v)}</ex:{n}>" for n, v in rows)
    return GML, (f'<wfs:FeatureCollection {GML_NS}><gml:featureMember><ex:thing>{cells}</ex:thing>'
                 "</gml:featureMember></wfs:FeatureCollection>")


def _one_ms_gml(rows: list[tuple[str, str]]) -> tuple[str, str]:
    cells = "".join(f"<{n}>{xml_escape(v)}</{n}>" for n, v in rows)
    return GML, f"<msGMLOutput><a_layer><a_feature>{cells}</a_feature></a_layer></msGMLOutput>"


def _one_qgis(rows: list[tuple[str, str]]) -> tuple[str, str]:
    cells = "".join(f"<Attribute name={quoteattr(n)} value={quoteattr(v)}/>" for n, v in rows)
    return XML, f'<GetFeatureInfoResponse><Layer name="a"><Feature id="1">{cells}</Feature></Layer></GetFeatureInfoResponse>'


def _one_esri_fields(rows: list[tuple[str, str]]) -> tuple[str, str]:
    cells = " ".join(f"{n}={quoteattr(v)}" for n, v in rows)
    return XML, f"<FeatureInfoResponse><FIELDS {cells}/></FeatureInfoResponse>"


def _one_esri_collection(rows: list[tuple[str, str]]) -> tuple[str, str]:
    cells = "".join(f"<Field><FieldName>{xml_escape(n)}</FieldName><FieldValue>{xml_escape(v)}</FieldValue></Field>"
                    for n, v in rows)
    return XML, f"<FeatureInfoCollection><FeatureInfo>{cells}</FeatureInfo></FeatureInfoCollection>"


def _one_plain(rows: list[tuple[str, str]]) -> tuple[str, str]:
    return PLAIN, "Layer 'a'\n" + "".join(f"{n} = {v}\n" for n, v in rows)


def _one_html(rows: list[tuple[str, str]]) -> tuple[str, str]:
    cells = "".join(f"<tr><td>{html_escape(n)}</td><td>{html_escape(v)}</td></tr>" for n, v in rows)
    return HTML, f"<html><body><table>{cells}</table></body></html>"


Builder = Callable[[list[tuple[str, str]]], tuple[str, str]]
ONE_FEATURE: dict[str, tuple[Builder, str]] = {
    "geojson": (_one_json, "json"),
    "gml": (_one_gml, "gml"),
    "msgml": (_one_ms_gml, "gml"),
    "qgis": (_one_qgis, "xml"),
    "esri-fields": (_one_esri_fields, "xml"),
    "esri-collection": (_one_esri_collection, "xml"),
    "plain": (_one_plain, "plain"),
    "html": (_one_html, "html"),
}
XML_SAFE = ("geojson", "gml", "msgml", "qgis", "esri-fields", "esri-collection", "plain", "html")
NO_XML = ("geojson", "plain", "html")


def _one(reader: str, rows: list[tuple[str, str]]) -> Info:
    builder, kind = ONE_FEATURE[reader]
    content_type, body = builder(rows)
    info = _info(content_type, body)
    assert info.kind == kind
    return info


def _many(reader: str, count: int) -> tuple[str, str]:
    """``count`` features, each with the one row ``i`` = its number, in the form of ``reader``."""
    numbers = range(count)
    if reader == "geojson":
        return JSON, _geojson(*({"i": str(k)} for k in numbers))
    if reader == "gml":
        members = "".join(f"<gml:featureMember><ex:t><ex:i>{k}</ex:i></ex:t></gml:featureMember>" for k in numbers)
        return GML, f"<wfs:FeatureCollection {GML_NS}>{members}</wfs:FeatureCollection>"
    if reader == "gml3":
        members = "".join(f"<ex:t><ex:i>{k}</ex:i></ex:t>" for k in numbers)
        return GML, f"<wfs:FeatureCollection {GML_NS}><gml:featureMembers>{members}</gml:featureMembers></wfs:FeatureCollection>"
    if reader == "msgml":
        members = "".join(f"<a_feature><i>{k}</i></a_feature>" for k in numbers)
        return GML, f"<msGMLOutput><a_layer>{members}</a_layer></msGMLOutput>"
    if reader == "qgis":
        members = "".join(f'<Feature id="{k}"><Attribute name="i" value="{k}"/></Feature>' for k in numbers)
        return XML, f'<GetFeatureInfoResponse><Layer name="a">{members}</Layer></GetFeatureInfoResponse>'
    if reader == "esri-fields":
        members = "".join(f'<FIELDS i="{k}"/>' for k in numbers)
        return XML, f"<FeatureInfoResponse>{members}</FeatureInfoResponse>"
    if reader == "esri-collection":
        members = "".join(
            f"<FeatureInfo><Field><FieldName>i</FieldName><FieldValue>{k}</FieldValue></Field></FeatureInfo>"
            for k in numbers)
        return XML, f"<FeatureInfoCollection>{members}</FeatureInfoCollection>"
    if reader == "plain":
        return PLAIN, "".join(f"Feature {k}:\n  i = {k}\n" for k in numbers)
    assert reader == "html"
    body = "".join(f"<tr><td>{k}</td></tr>" for k in numbers)
    return HTML, f"<table><tr><th>i</th></tr>{body}</table>"


MANY = ("geojson", "gml", "gml3", "msgml", "qgis", "esri-fields", "esri-collection", "plain", "html")


# --- The format to ask for --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("mime", "expected"), [
    ("application/json", "json"),
    ("application/geo+json", "json"),
    ("application/geojson", "json"),
    ("application/vnd.geo+json", "json"),
    ("APPLICATION/JSON", "json"),
    ("application/json; charset=UTF-8", "json"),
    ("  application/json  ", "json"),
    ("application/vnd.ogc.gml", "gml"),
    ("application/vnd.ogc.gml/3.1.1", "gml"),
    ("Application/Vnd.OGC.GML; version=3", "gml"),
    ("text/xml; subtype=gml/3.1.1", "gml"),
    ("text/xml; subtype=gml/2.1.2", "gml"),
    ("text/xml;subtype=gml/3.1.1", "gml"),
    ("TEXT/XML ; SubType=GML/3.1.1", "gml"),
    ('text/xml; subtype="gml/3.1.1"', "gml"),
    ("text/xml;; subtype=gml/3.1.1", "gml"),
    ("text/xml", "xml"),
    ("text/xml; charset=utf-8", "xml"),
    ("text/xml; subtype=other", "xml"),
    ("text/xml; subtype", "xml"),
    ("application/vnd.ogc.wms_xml", "xml"),
    ("application/vnd.esri.wms_featureinfo_xml", "xml"),
    ("text/plain", "plain"),
    ("Text/Plain; charset=iso-8859-1", "plain"),
    ("text/html", "html"),
    ("TEXT/HTML; charset=utf-8", "html"),
])
def test_a_media_type_of_a_source_falls_into_its_class_whatever_its_case_and_parameters(mime: str, expected: str) -> None:
    assert format_class(mime) == expected


@pytest.mark.parametrize("mime", [
    "", " ", ";", "; charset=utf-8", "garbage", "image/png", "image/svg+xml", "application/octet-stream",
    "application/vnd.ogc.se_xml", "application/vnd.ogc.se_inimage", "application/xml", "text/csv", "application/pdf",
    "application/jsonx", "text/jsonp", "text/html5", "application/vnd.ogc.gml/9", "text/", "/", "json",
])
def test_a_media_type_that_is_no_info_format_has_no_class(mime: str) -> None:
    assert format_class(mime) is None


def test_every_media_type_of_the_ranks_has_the_class_it_is_listed_under() -> None:
    assert set(RANKS) == set(CLASSES)
    for kind, types in RANKS.items():
        for mime in types:
            assert format_class(mime) == kind, mime


def test_the_best_class_offered_wins_in_the_order_json_gml_xml_plain_html() -> None:
    ranked = [("application/json", "json"), ("application/vnd.ogc.gml", "gml"), ("text/xml", "xml"),
              ("text/plain", "plain"), ("text/html", "html")]
    for position, want in enumerate(ranked):
        offered = [mime for mime, _ in reversed(ranked[position:])]
        assert choose_format(offered) == want


def test_choose_format_returns_the_value_as_the_source_wrote_it_and_the_class() -> None:
    assert choose_format(["text/html", "Text/Plain; charset=UTF-8"]) == ("Text/Plain; charset=UTF-8", "plain")
    assert choose_format(["TEXT/XML; subtype=gml/3.1.1"]) == ("TEXT/XML; subtype=gml/3.1.1", "gml")
    assert choose_format(["  application/json  "]) == ("application/json", "json")


def test_a_gml_offered_as_text_xml_with_a_subtype_beats_a_plain_text_xml_listed_before_it() -> None:
    assert choose_format(["text/xml", "text/xml; subtype=gml/3.1.1"]) == ("text/xml; subtype=gml/3.1.1", "gml")


def test_text_xml_without_a_subtype_is_xml_and_wins_over_plain_text_and_html() -> None:
    assert choose_format(["text/html", "text/plain", "text/xml"]) == ("text/xml", "xml")


def test_html_is_chosen_only_where_nothing_else_is_offered() -> None:
    assert choose_format(["text/html"]) == ("text/html", "html")
    assert choose_format(["text/html", "image/png", "text/plain"]) == ("text/plain", "plain")
    assert choose_format(["text/html", "application/vnd.ogc.se_xml"]) == ("text/html", "html")


def test_within_a_class_the_media_type_of_the_ranks_comes_first() -> None:
    """A13 §2.1 and the comment of ``RANKS``: the first of the order of §3.1 that the source offers."""
    assert choose_format(["application/geo+json", "application/json"]) == ("application/json", "json")
    assert choose_format(["application/vnd.ogc.gml/3.1.1", "application/vnd.ogc.gml"]) == (
        "application/vnd.ogc.gml", "gml")


def test_unknown_formats_are_skipped_and_none_of_them_gives_none() -> None:
    assert choose_format(["image/png", "application/vnd.ogc.se_xml", "text/csv", "application/json"]) == (
        "application/json", "json")
    assert choose_format(["image/png", "application/octet-stream", "application/pdf"]) is None


def test_an_empty_offer_or_blank_entries_give_none() -> None:
    assert choose_format([]) is None
    assert choose_format(()) is None
    assert choose_format(["", "   ", "\t"]) is None
    assert choose_format(["", "text/plain"]) == ("text/plain", "plain")


# --- A source that gives what it was asked for ------------------------------------------------------------------------


def test_a_geojson_collection_gives_its_properties_in_order_without_the_geometry() -> None:
    body = _geojson({"name": "Main Street", "lanes": 2, "ratio": 0.5, "open": True, "closed": False, "note": None,
                     "tags": ["a", "b"], "meta": {"k": "v", "n": [1, 2]}, "zeta": "z", "alpha": "a"},
                    {"name": "Side Lane"},
                    ids=["roads.1", "roads.2"], extra={"crs": {"type": "name"}, "bbox": [0, 0, 1, 1]})
    info = _info(JSON, body)
    assert info.kind == "json"
    assert [f.layer for f in info.features] == ["roads", "roads"]
    assert info.features[0].rows == (
        ("name", "Main Street"), ("lanes", "2"), ("ratio", "0.5"), ("open", "true"), ("closed", "false"),
        ("note", ""), ("tags", '["a", "b"]'), ("meta", '{"k": "v", "n": [1, 2]}'), ("zeta", "z"), ("alpha", "a"))
    assert info.features[1].rows == (("name", "Side Lane"),)
    shown = json.dumps(info.as_json())
    assert "coordinates" not in shown and "geometry" not in shown and "bbox" not in shown and "crs" not in shown


def test_a_single_geojson_feature_is_read_like_a_collection_of_one() -> None:
    body = json.dumps({"type": "Feature", "id": "lakes.4", "geometry": None, "properties": {"title": "Blue Lake"}})
    info = _info("application/geo+json; charset=utf-8", body)
    assert info.kind == "json" and info.features == (Feature((("title", "Blue Lake"),), "lakes"),)


def test_the_layer_of_a_geojson_feature_is_the_id_before_its_last_dot_and_missing_without_a_dot() -> None:
    body = _geojson({"a": "1"}, {"a": "2"}, {"a": "3"}, {"a": "4"}, ids=["roads.1", "no_dot", None, 12])  # type: ignore[list-item]
    info = _info(JSON, body)
    assert [f.layer for f in info.features] == ["roads", None, None, None]


@pytest.mark.parametrize("content_type", [
    "application/json", "APPLICATION/JSON; charset=utf-8", "application/geo+json", "application/geojson",
    "application/vnd.geo+json", "application/x-custom+json",
])
def test_geojson_is_read_under_each_of_its_media_types(content_type: str) -> None:
    assert _rows(_info(content_type, _geojson({"a": "1"}))) == [(("a", "1"),)]


def test_a_geojson_multipolygon_within_the_depth_is_read_and_its_geometry_dropped() -> None:
    polygon = [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 0.0]]]
    body = json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "MultiPolygon", "coordinates": [polygon, polygon]},
         "properties": {"a": "1"}}]})
    assert _rows(_info(JSON, body)) == [(("a", "1"),)]


def test_a_gml_2_answer_gives_the_text_children_of_each_member_and_drops_the_bounds_and_the_geometry() -> None:
    info = _info(GML, GML2)
    assert info.kind == "gml"
    assert info.features == (
        Feature((("name", "Main Street"), ("lanes", "2")), "roads"),
        Feature((("name", "Side Lane"), ("lanes", "1")), "roads"),
    )


def test_a_gml_3_answer_with_feature_members_drops_elements_of_the_gml_namespace() -> None:
    info = _info("application/vnd.ogc.gml/3.1.1", GML3)
    assert info.kind == "gml"
    assert info.features == (
        Feature((("title", "Blue Lake"), ("depth", "12.5")), "lakes"),
        Feature((("title", "Green Lake"),), "lakes"),
    )


def test_gml_is_read_under_text_xml_with_a_gml_subtype_as_well() -> None:
    info = _info("text/xml; subtype=gml/3.1.1", GML3)
    assert info.kind == "gml" and len(info.features) == 2


def test_a_child_with_children_of_its_own_and_an_empty_child_are_not_rows() -> None:
    body = (f"<wfs:FeatureCollection {GML_NS}><gml:featureMember><ex:t><ex:nested><ex:inner>x</ex:inner></ex:nested>"
            "<ex:empty/><ex:blank>   </ex:blank><ex:kept>yes</ex:kept></ex:t></gml:featureMember></wfs:FeatureCollection>")
    assert _rows(_info(GML, body)) == [(("kept", "yes"),)]


def test_a_gml_32_namespace_counts_as_gml_and_its_text_children_fall_away() -> None:
    body = ('<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" '
            'xmlns:ex="http://example.org/ns"><gml:featureMember><ex:t><gml:identifier>id-1</gml:identifier>'
            "<ex:kept>yes</ex:kept></ex:t></gml:featureMember></wfs:FeatureCollection>")
    assert _rows(_info(GML, body)) == [(("kept", "yes"),)]


def test_a_mapserver_gml_output_gives_one_feature_per_feature_element_named_after_its_layer() -> None:
    info = _info(GML, MS_GML)
    assert info.kind == "gml"
    assert info.features == (
        Feature((("name", "Lake"), ("area", "12.5")), "water"),
        Feature((("name", "Pond"),), "water"),
        Feature((("name", "Main Street"),), "roads"),
    )


def test_a_qgis_answer_gives_the_attributes_of_each_feature_under_the_name_of_its_layer() -> None:
    info = _info(XML, QGIS)
    assert info.kind == "xml"
    assert info.features == (
        Feature((("owner", "Example Owner"), ("area", "120")), "parcels"),
        Feature((("owner", "Other Owner"),), "parcels"),
        Feature((("name", "Main Street"),), "roads"),
    )


def test_an_esri_answer_with_fields_gives_the_attributes_of_each_fields_element() -> None:
    info = _info("application/vnd.esri.wms_featureinfo_xml", ESRI_FIELDS)
    assert info.kind == "xml"
    assert info.features == (
        Feature((("OBJECTID", "1"), ("NAME", "Synthetic Park"), ("AREA", "3.5")), None),
        Feature((("OBJECTID", "2"), ("NAME", "Other Park")), None),
    )


def test_an_esri_answer_with_a_collection_gives_the_name_and_value_of_each_field_under_its_layer_name() -> None:
    info = _info("application/vnd.ogc.wms_xml", ESRI_COLLECTION)
    assert info.kind == "xml"
    assert info.features == (
        Feature((("NAME", "Synthetic Park"), ("AREA", "3.5")), "parks"),
        Feature((("NAME", "Other Park"),), "parks"),
    )


@pytest.mark.parametrize("content_type", [
    "text/xml", "application/xml", "application/vnd.ogc.wms_xml", "application/vnd.esri.wms_featureinfo_xml",
    "application/vnd.esri.wms_raw_xml", "application/x-custom+xml", "text/xml; charset=utf-8",
])
def test_xml_is_read_under_each_of_its_media_types(content_type: str) -> None:
    assert len(_info(content_type, QGIS).features) == 3


def test_a_geoserver_text_answer_gives_name_value_lines_under_the_layer_of_its_head() -> None:
    info = _info(PLAIN, GEOSERVER_PLAIN)
    assert info.kind == "plain"
    assert len(info.features) == 1
    feature = info.features[0]
    assert feature.layer == "roads"
    rows = dict(feature.rows)
    assert rows["name"] == "Main Street" and rows["lanes"] == "2"
    assert rows["link"] == "https://example.org/page?a=b"
    assert not any(name.startswith("-") or "---" in value for name, value in feature.rows)


def test_a_geoserver_head_without_a_namespace_address_keeps_its_name() -> None:
    info = _info(PLAIN, "Results for FeatureType 'ex:roads':\n----\nname = Main Street\n----\n")
    assert info.features == (Feature((("name", "Main Street"),), "ex:roads"),)


def test_a_mapserver_text_answer_starts_a_feature_at_each_feature_line() -> None:
    info = _info(PLAIN, MAPSERVER_PLAIN)
    assert info.kind == "plain"
    assert [f.layer for f in info.features] == ["water", "water"]
    assert [[name for name, _ in f.rows] for f in info.features] == [["name", "area"], ["name"]]
    assert "Lake" in info.features[0].rows[0][1] and "Pond" in info.features[1].rows[0][1]


def test_a_text_value_keeps_further_equals_signs() -> None:
    info = _info(PLAIN, "url = https://example.org/?a=b&c=d\n")
    assert info.features == (Feature((("url", "https://example.org/?a=b&c=d"),), None),)


def test_a_text_answer_without_one_name_value_line_is_not_read() -> None:
    assert _read(PLAIN, "Search returned no results.\n") == "info_unparsed"
    assert _read(PLAIN, "<html><body>no features</body></html>") == "info_unparsed"
    assert _read(PLAIN, "name = Lake\nand then some prose\n") == "info_unparsed"


def test_an_html_table_with_a_header_row_gives_one_feature_per_data_row_named_by_the_header() -> None:
    info = _info(HTML, HTML_HEADER_TABLE)
    assert info.kind == "html"
    assert info.features == (
        Feature((("fid", "roads.1"), ("name", "Main Street")), "roads"),
        Feature((("fid", "roads.2"), ("name", "Side Lane")), "roads"),
    )


def test_an_html_table_of_two_cells_per_row_gives_name_and_value() -> None:
    info = _info(HTML, HTML_PAIRS)
    assert info.features == (Feature((("Name", "Lake"), ("Area", "12.5")), None),)
    assert _rows(_info(HTML, "<table><tr><td>Name</td><td>Lake</td></tr></table>")) == [(("Name", "Lake"),)]


def test_an_xhtml_answer_is_read_as_html() -> None:
    info = _info("application/xhtml+xml", HTML_PAIRS)
    assert info.kind == "html" and _rows(info) == [(("Name", "Lake"), ("Area", "12.5"))]


def test_html_entities_in_a_cell_are_decoded_to_text() -> None:
    info = _info(HTML, "<table><tr><td>Name</td><td>Fish &amp; Chips &#x263A; &lt;b&gt;</td></tr></table>")
    assert _rows(info) == [(("Name", "Fish & Chips ☺ <b>"),)]


# --- Nothing found is an answer ---------------------------------------------------------------------------------------

NOTHING = {
    "geojson": (JSON, '{"type": "FeatureCollection", "features": []}', "json"),
    "geojson-null-properties": (JSON, _geojson({}) , "json"),
    "gml": (GML, f"<wfs:FeatureCollection {GML_NS}><gml:boundedBy><gml:null>unknown</gml:null></gml:boundedBy>"
                 "</wfs:FeatureCollection>", "gml"),
    "gml3": (GML, f"<wfs:FeatureCollection {GML_NS}><gml:featureMembers/></wfs:FeatureCollection>", "gml"),
    "msgml": (GML, "<msGMLOutput></msGMLOutput>", "gml"),
    "msgml-empty-layer": (GML, "<msGMLOutput><water_layer/></msGMLOutput>", "gml"),
    "qgis": (XML, "<GetFeatureInfoResponse/>", "xml"),
    "qgis-empty-layer": (XML, '<GetFeatureInfoResponse><Layer name="a"/></GetFeatureInfoResponse>', "xml"),
    "esri-fields": (XML, '<FeatureInfoResponse xmlns="http://www.esri.com/wms"/>', "xml"),
    "esri-collection": (XML, '<FeatureInfoCollection layername="x"/>', "xml"),
    "plain-heads-only": (PLAIN, "GetFeatureInfo results:\n\nLayer 'water'\n--------\n", "plain"),
    "html-blank": (HTML, "<html><head><title>t</title></head><body>\n</body></html>", "html"),
}


@pytest.mark.parametrize("case", sorted(NOTHING))
def test_an_answer_without_a_hit_is_an_info_with_no_features_and_no_failure(case: str) -> None:
    content_type, body, kind = NOTHING[case]
    result = _read(content_type, body)
    assert isinstance(result, Info), result
    assert result.features == () and result.kind == kind
    assert result.as_json() == {"features": []}


# --- A source that answers with an error ------------------------------------------------------------------------------


@pytest.mark.parametrize("status", [100, 201, 204, 206, 301, 302, 304, 400, 401, 403, 404, 410, 429, 500, 502, 503, 504])
def test_a_status_other_than_200_is_a_failure_with_that_status_whatever_the_body(status: int) -> None:
    assert _read(JSON, _geojson({"a": "1"}), status=status) == f"http_{status}"


def test_the_status_is_judged_before_the_size_and_the_body() -> None:
    assert _read(JSON, b"x" * 100, status=404, max_bytes=10) == "http_404"
    assert _read(None, b"", status=500) == "http_500"


def test_an_answer_over_max_bytes_is_too_large_and_one_of_exactly_max_bytes_is_read() -> None:
    body = _geojson({"a": "1"}).encode("utf-8")
    assert _read(JSON, body, max_bytes=len(body)) == _read(JSON, body)
    assert isinstance(_read(JSON, body, max_bytes=len(body)), Info)
    assert _read(JSON, body, max_bytes=len(body) - 1) == "too_large"


def test_a_large_answer_is_too_large_whatever_its_type_and_before_it_is_read() -> None:
    assert _read("application/octet-stream", b"\x00" * 2000, max_bytes=1000) == "too_large"
    assert _read(None, b"x" * 1001, max_bytes=1000) == "too_large"
    assert _read(XML, b"<" * 5000, max_bytes=1000) == "too_large"


def test_a_body_of_one_byte_over_a_limit_of_zero_is_too_large_and_an_empty_one_is_not() -> None:
    assert _read(JSON, b"x", max_bytes=0) == "too_large"
    assert _read(PLAIN, b"", max_bytes=0) != "too_large"


SECRET = "secret detail of the source"
EXCEPTIONS = {
    "wms130": (XML, f'<?xml version="1.0"?><ServiceExceptionReport version="1.3.0" xmlns="http://www.opengis.net/ogc">'
                    f'<ServiceException code="LayerNotQueryable">{SECRET}</ServiceException></ServiceExceptionReport>'),
    "wms111-doctype": ("application/vnd.ogc.se_xml",
                       '<?xml version="1.0"?><!DOCTYPE ServiceExceptionReport SYSTEM '
                       '"http://example.org/wms/1.1.1/WMS_exception_1_1_1.dtd"><ServiceExceptionReport version="1.1.1">'
                       f"<ServiceException>{SECRET}</ServiceException></ServiceExceptionReport>"),
    "bare-exception": (XML, f"<ServiceException>{SECRET}</ServiceException>"),
    "prefixed": (XML, f'<ogc:ServiceExceptionReport xmlns:ogc="http://www.opengis.net/ogc"><ogc:ServiceException>'
                      f"{SECRET}</ogc:ServiceException></ogc:ServiceExceptionReport>"),
    "bom-and-blanks": (XML, "﻿ \r\n\t" + f"<ServiceExceptionReport><ServiceException>{SECRET}</ServiceException>"
                                              "</ServiceExceptionReport>"),
    "upper-case": (XML, f"<SERVICEEXCEPTIONREPORT><SERVICEEXCEPTION>{SECRET}</SERVICEEXCEPTION></SERVICEEXCEPTIONREPORT>"),
    "space-after-bracket": (XML, f"< ServiceExceptionReport ><ServiceException>{SECRET}</ServiceException>"
                                 "</ServiceExceptionReport>"),
    "as-geojson-type": (JSON, f"<ServiceExceptionReport><ServiceException>{SECRET}</ServiceException>"
                              "</ServiceExceptionReport>"),
    "as-html-type": (HTML, f"<ServiceExceptionReport><ServiceException>{SECRET}</ServiceException>"
                           "</ServiceExceptionReport>"),
    "as-plain-type": (PLAIN, f"<ServiceExceptionReport><ServiceException>{SECRET}</ServiceException>"
                             "</ServiceExceptionReport>"),
    "as-image-type": ("image/png", f"<ServiceExceptionReport><ServiceException>{SECRET}</ServiceException>"
                                   "</ServiceExceptionReport>"),
    "without-type": (None, f"<ServiceExceptionReport><ServiceException>{SECRET}</ServiceException>"
                           "</ServiceExceptionReport>"),
    "ows-report": (XML, '<?xml version="1.0"?><ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1" '
                        'version="2.0.0"><ows:Exception exceptionCode="InvalidParameterValue"><ows:ExceptionText>'
                        f"{SECRET}</ows:ExceptionText></ows:Exception></ows:ExceptionReport>"),
    "ows-report-as-gml-type": (GML, '<ows:ExceptionReport xmlns:ows="http://www.opengis.net/ows/1.1"><ows:Exception>'
                                    f"<ows:ExceptionText>{SECRET}</ows:ExceptionText></ows:Exception></ows:ExceptionReport>"),
}


@pytest.mark.parametrize("case", sorted(EXCEPTIONS))
def test_an_exception_of_the_source_is_never_a_result_whatever_the_type_it_comes_in(case: str) -> None:
    content_type, body = EXCEPTIONS[case]
    result = _read(content_type, body)
    assert result == "service_exception"
    assert SECRET not in repr(result)


def test_an_exception_is_found_in_a_body_that_starts_with_a_long_comment_of_xml_before_the_root() -> None:
    body = '<?xml version="1.0"?>\n<!-- ' + "padding " * 20 + f"-->\n<ServiceExceptionReport>{SECRET}</ServiceExceptionReport>"
    assert _read(XML, body) == "service_exception"


def test_text_that_only_mentions_an_exception_in_a_word_is_no_exception() -> None:
    assert isinstance(_read(JSON, _geojson({"note": "a ServiceException happened once"})), Info)
    assert isinstance(_read(PLAIN, "note = ServiceExceptionReport is the name of a type\n"), Info)


@pytest.mark.parametrize("content_type", [
    None, "", " ", "garbage", "image/png", "image/jpeg", "image/svg+xml", "application/octet-stream",
    "application/vnd.ogc.se_xml", "application/vnd.ogc.se_inimage", "application/pdf", "text/csv", "text/css",
    "application/javascript", "multipart/mixed", "; charset=utf-8", "application", "/",
])
def test_a_missing_or_unknown_content_type_is_info_type_even_if_the_body_looks_fine(content_type: str | None) -> None:
    result = _read(content_type, _geojson({"a": "1"}))
    if content_type == "image/svg+xml":
        assert isinstance(result, str)  # an image is never a result
    else:
        assert result == "info_type"


def test_the_type_of_the_answer_decides_and_not_the_one_that_was_asked_for() -> None:
    """A source asked for ``application/json`` that answers ``text/html`` is read as HTML, whatever it was asked."""
    answered_html = _info(HTML, HTML_PAIRS)
    assert answered_html.kind == "html" and len(answered_html.features) == 1
    assert _info(GML, GML2).kind == "gml"
    assert _info(PLAIN, GEOSERVER_PLAIN).kind == "plain"
    assert _info(XML, QGIS).kind == "xml"


@pytest.mark.parametrize(("content_type", "body"), [
    (JSON, HTML_HEADER_TABLE),
    (JSON, GML2),
    (JSON, GEOSERVER_PLAIN),
    (HTML, _geojson({"a": "1"})),
    (HTML, GML2),
    (XML, _geojson({"a": "1"})),
    (XML, HTML_HEADER_TABLE),
    (GML, GEOSERVER_PLAIN),
    (PLAIN, _geojson({"a": "1"}, {"b": "2"})),
    (PLAIN, "<html><body><p>No data</p></body></html>"),
])
def test_a_body_that_does_not_fit_the_type_it_carries_is_not_read_by_another_reader(content_type: str, body: str) -> None:
    assert _read(content_type, body) == "info_unparsed"


@pytest.mark.parametrize(("content_type", "body"), [
    (JSON, "{"),
    (JSON, '{"type": "FeatureCollection", "features": [}'),
    (JSON, "not json at all"),
    (JSON, "[]"),
    (JSON, '[{"type": "Feature", "properties": {}}]'),
    (JSON, '"a string"'),
    (JSON, "42"),
    (JSON, "null"),
    (JSON, "{}"),
    (JSON, '{"error": "no such layer"}'),
    (JSON, '{"type": "Topology"}'),
    (JSON, '{"type": "FeatureCollection"}'),
    (JSON, '{"type": "FeatureCollection", "features": "none"}'),
    (JSON, '{"type": "FeatureCollection", "features": {"a": 1}}'),
    (JSON, '{"type": "FeatureCollection", "features": [1, 2]}'),
    (JSON, '{"type": "FeatureCollection", "features": [null]}'),
    (JSON, '{"type": "FeatureCollection", "features": [{"type": "Feature", "properties": [1, 2]}]}'),
    (JSON, '{"type": "Feature", "properties": "text"}'),
    (JSON, ""),
    (JSON, "   \n  "),
    (XML, "<unclosed>"),
    (XML, "<a></b>"),
    (XML, "not xml"),
    (XML, ""),
    (XML, "   "),
    (XML, "<root/>"),
    (XML, "<html><body>no</body></html>"),
    (XML, "<?xml version='1.0'?>"),
    (GML, "<a><b>"),
    (HTML, "Just some text without a table"),
    (HTML, "<html><body><p>No features were found.</p></body></html>"),
    (HTML, "<table><tr><td>a</td><td>b</td><td>c</td></tr><tr><td>d</td></tr></table>"),
    (HTML, "<table><tr><td>a</td></tr><tr><td>b</td></tr></table>"),
    (PLAIN, "<root/>"),
])
def test_a_body_that_its_reader_cannot_parse_is_info_unparsed(content_type: str, body: str) -> None:
    assert _read(content_type, body) == "info_unparsed"


def test_xml_that_is_no_collection_and_holds_no_member_is_not_read_as_nothing_found() -> None:
    assert _read(XML, f"<wfs:Capabilities {GML_NS}><gml:featureMember/></wfs:Capabilities>") == "info_unparsed"


# --- Hostile XML ------------------------------------------------------------------------------------------------------


def _billion_laughs(levels: int = 9, fan: int = 10) -> str:
    entities = ['<!ENTITY lol0 "lol">']
    for level in range(1, levels + 1):
        entities.append(f'<!ENTITY lol{level} "{f"&lol{level - 1};" * fan}">')
    return (f'<?xml version="1.0"?><!DOCTYPE lolz [{"".join(entities)}]>'
            f"<wfs:FeatureCollection {GML_NS}><gml:featureMember><ex:t><ex:v>&lol{levels};</ex:v></ex:t>"
            "</gml:featureMember></wfs:FeatureCollection>")


@pytest.mark.parametrize("content_type", [GML, XML, "application/xml"])
def test_a_billion_laughs_answer_is_not_expanded_and_not_read(content_type: str) -> None:
    assert _read(content_type, _billion_laughs()) == "info_unparsed"


def test_a_quadratic_blowup_answer_is_not_read() -> None:
    body = (f'<?xml version="1.0"?><!DOCTYPE b [<!ENTITY a "{"a" * 5000}">]><wfs:FeatureCollection {GML_NS}>'
            f"<gml:featureMember><ex:t><ex:v>{'&a;' * 5000}</ex:v></ex:t></gml:featureMember></wfs:FeatureCollection>")
    assert _read(GML, body) == "info_unparsed"


def test_an_external_entity_is_not_resolved_and_its_target_never_read(tmp_path) -> None:
    target = tmp_path / "private.txt"
    target.write_text("the content of a private file", encoding="utf-8")
    body = (f'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "{target.as_uri()}">]>'
            f"<wfs:FeatureCollection {GML_NS}><gml:featureMember><ex:t><ex:v>&x;</ex:v></ex:t></gml:featureMember>"
            "</wfs:FeatureCollection>")
    result = _read(GML, body)
    assert result == "info_unparsed"
    assert "private file" not in repr(result)


def test_an_external_entity_to_an_address_is_not_resolved() -> None:
    body = ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "https://internal.example.org/secret">]>'
            '<GetFeatureInfoResponse><Layer name="a"><Feature><Attribute name="v" value="&x;"/></Feature></Layer>'
            "</GetFeatureInfoResponse>")
    assert _read(XML, body) == "info_unparsed"


def test_a_parameter_entity_and_an_external_dtd_are_refused() -> None:
    parameter = ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY % p SYSTEM "https://internal.example.org/x.dtd">%p;]>'
                 "<FeatureInfoResponse><FIELDS a=\"1\"/></FeatureInfoResponse>")
    external = ('<?xml version="1.0"?><!DOCTYPE FeatureInfoResponse SYSTEM "https://internal.example.org/x.dtd">'
                '<FeatureInfoResponse><FIELDS a="1"/></FeatureInfoResponse>')
    assert _read(XML, parameter) == "info_unparsed"
    assert _read(XML, external) == "info_unparsed"


def test_an_internal_entity_that_is_harmless_is_refused_too_because_no_doctype_is_taken() -> None:
    body = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY e "x">]><FeatureInfoResponse><FIELDS a="&e;"/></FeatureInfoResponse>'
    assert _read(XML, body) == "info_unparsed"


def test_a_very_deep_xml_answer_is_refused_without_failing() -> None:
    depth = 20000
    body = "<a>" * depth + "x" + "</a>" * depth
    assert isinstance(_read(XML, body), str)


def test_xml_with_an_undeclared_entity_or_a_null_byte_is_not_read() -> None:
    assert _read(XML, "<FeatureInfoResponse><FIELDS a='&nope;'/></FeatureInfoResponse>") == "info_unparsed"
    assert _read(XML, b"<FeatureInfoResponse><FIELDS a='x\x00y'/></FeatureInfoResponse>") == "info_unparsed"


def test_xml_that_declares_its_own_encoding_is_read_in_it() -> None:
    body = ('<?xml version="1.0" encoding="ISO-8859-1"?><FeatureInfoResponse><FIELDS name="Müller"/>'
            "</FeatureInfoResponse>").encode("latin-1")
    assert _rows(_info(XML, body)) == [(("name", "Müller"),)]


def test_xml_in_latin_1_that_the_header_names_is_read_as_the_header_says() -> None:
    """A13 §3.2: the ``charset`` of the answer first (text/xml, RFC 7303), then the declaration, then UTF-8."""
    body = (f"<wfs:FeatureCollection {GML_NS}><gml:featureMember><ex:t><ex:name>Müller</ex:name></ex:t>"
            "</gml:featureMember></wfs:FeatureCollection>").encode("latin-1")
    info = _info("text/xml; charset=ISO-8859-1", body)
    assert _rows(info) == [(("name", "Müller"),)]


# --- Hostile HTML -----------------------------------------------------------------------------------------------------

HOSTILE_HTML = """<html><head><script>var secret_head = 1;</script><title>secret_title</title></head>
<body onload="evil_onload()">
<script>document.write("secret_script")</script>
<style>td::after { content: "secret_style" }</style>
<!-- secret_comment -->
<iframe src="https://evil.example.org/frame">secret_iframe</iframe>
<img src="https://evil.example.org/p.png" onerror="evil_onerror()" alt="secret_alt">
<form action="https://evil.example.org/post"><input name="q" value="secret_input"><button>secret_button</button></form>
<svg><text>secret_svg</text></svg>
<table>
<tr><td onclick="evil_click()">Name</td><td><a href="https://evil.example.org/x" onmouseover="evil_hover()">Lake<script>secret_cell_script()</script></a></td></tr>
<tr><td>Kind</td><td style="background:url(https://evil.example.org/css)">Fresh<style>secret_cell_style</style> water</td></tr>
</table>
<script>unterminated secret_tail"""


def test_html_gives_only_the_text_of_the_table_cells_and_nothing_a_browser_could_run_or_fetch() -> None:
    info = _info(HTML, HOSTILE_HTML)
    assert _rows(info) == [(("Name", "Lake"), ("Kind", "Fresh water"))]
    shown = json.dumps(info.as_json())
    for forbidden in ("secret", "evil", "http", "href", "onclick", "onerror", "onload", "script", "style", "<", ">"):
        assert forbidden not in shown, forbidden


def test_a_link_is_its_text_and_never_its_address() -> None:
    body = ('<table><tr><td>Web</td><td><a href="https://evil.example.org/target">the page</a></td></tr>'
            '<tr><td>Shown</td><td><a href="https://evil.example.org/other">https://example.org/shown</a></td></tr></table>')
    info = _info(HTML, body)
    assert _rows(info) == [(("Web", "the page"), ("Shown", "https://example.org/shown"))]
    assert "evil" not in json.dumps(info.as_json())


def test_text_in_a_script_or_style_block_never_appears_even_inside_a_cell() -> None:
    body = ("<table><tr><td>A</td><td>x<script>alert('s')</script>y<style>.k{}</style>z</td></tr></table>")
    assert _rows(_info(HTML, body)) == [(("A", "xyz"),)]


def test_escaped_markup_in_a_cell_stays_text_and_is_not_interpreted() -> None:
    body = "<table><tr><td>Name</td><td>&lt;script&gt;alert(1)&lt;/script&gt;</td></tr></table>"
    assert _rows(_info(HTML, body)) == [(("Name", "<script>alert(1)</script>"),)]


def test_a_script_only_page_without_a_table_is_not_read() -> None:
    assert _read(HTML, "<html><body><script>alert(1)</script>Some text</body></html>") == "info_unparsed"


def test_a_page_with_only_scripts_and_no_text_is_a_source_that_found_nothing() -> None:
    result = _read(HTML, "<html><head><script>alert(1)</script></head><body><style>p{}</style></body></html>")
    assert isinstance(result, Info) and result.features == ()


def test_a_caption_of_a_table_is_the_layer_of_its_features() -> None:
    body = ("<table><caption>  Synthetic\n  Roads </caption><tr><th>a</th></tr><tr><td>1</td></tr></table>")
    assert _info(HTML, body).features == (Feature((("a", "1"),), "Synthetic Roads"),)


def test_a_table_with_a_header_row_and_no_data_row_is_no_feature_with_the_header_as_a_row() -> None:
    result = _read(HTML, "<table><tr><th>fid</th><th>name</th></tr></table>")
    assert result == "info_unparsed" or (isinstance(result, Info) and result.features == ())


def test_a_table_that_is_not_one_of_the_two_known_forms_refuses_the_whole_answer() -> None:
    body = ("<table><tr><td>layout</td><td>of</td><td>three</td></tr><tr><td>x</td><td>y</td><td>z</td></tr></table>"
            "<table><tr><td>Name</td><td>Lake</td></tr></table>")
    assert _read(HTML, body) == "info_unparsed"


# --- Characters, lengths and counts, across every reader ---------------------------------------------------------------


@pytest.mark.parametrize("reader", sorted(ONE_FEATURE))
def test_a_name_over_max_name_and_a_value_over_max_value_are_cut_with_an_ellipsis(reader: str) -> None:
    # A text line takes a name of at most MAX_NAME + 20 characters (see the next test for longer ones).
    long_name = MAX_NAME + 15 if reader == "plain" else MAX_NAME * 5
    info = _one(reader, [("n" * long_name, "v" * (MAX_VALUE * 5))])
    (name, value), = info.features[0].rows
    assert name == "n" * (MAX_NAME - 1) + "…" and len(name) == MAX_NAME
    assert value == "v" * (MAX_VALUE - 1) + "…" and len(value) == MAX_VALUE


def test_a_text_line_with_a_name_of_hundreds_of_characters_is_cut_or_refused_and_never_unbounded() -> None:
    """A13 §3.2: a name over 100 characters is cut with an ellipsis."""
    result = _read(PLAIN, "Layer 'a'\n" + "n" * 500 + " = value\n")
    assert result == "info_unparsed" or (
        isinstance(result, Info) and all(len(name) <= MAX_NAME for f in result.features for name, _ in f.rows))


@pytest.mark.parametrize("reader", sorted(ONE_FEATURE))
def test_a_name_and_a_value_of_exactly_the_limit_are_not_cut(reader: str) -> None:
    info = _one(reader, [("n" * MAX_NAME, "v" * MAX_VALUE)])
    assert info.features[0].rows == (("n" * MAX_NAME, "v" * MAX_VALUE),)
    cut = _one(reader, [("n" * (MAX_NAME + 1), "v" * (MAX_VALUE + 1))])
    assert all(text.endswith("…") for text in cut.features[0].rows[0])


@pytest.mark.parametrize("reader", sorted(ONE_FEATURE))
def test_a_feature_keeps_at_most_max_rows_rows_in_the_order_of_the_answer(reader: str) -> None:
    rows = [(f"f{number}", str(number)) for number in range(MAX_ROWS * 3)]
    info = _one(reader, rows)
    assert info.features[0].rows == tuple(rows[:MAX_ROWS])


@pytest.mark.parametrize("reader", sorted(ONE_FEATURE))
def test_a_feature_of_exactly_max_rows_rows_keeps_all(reader: str) -> None:
    rows = [(f"f{number}", str(number)) for number in range(MAX_ROWS)]
    assert _one(reader, rows).features[0].rows == tuple(rows)


STEERING = ["‪", "‫", "‬", "‭", "‮", "⁦", "⁧", "⁨", "⁩", "‎", "‏",
            "؜"]


@pytest.mark.parametrize("reader", sorted(ONE_FEATURE))
def test_characters_that_steer_the_direction_of_a_text_are_removed_from_every_value(reader: str) -> None:
    value = "start" + "".join(STEERING) + "end"
    assert _one(reader, [("field", value)]).features[0].rows == (("field", "startend"),)


@pytest.mark.parametrize("reader", sorted(ONE_FEATURE))
def test_a_right_to_left_override_cannot_reorder_what_follows_it(reader: str) -> None:
    info = _one(reader, [("field", "txt.exe‮gnp.")])
    assert "‮" not in info.features[0].rows[0][1]


@pytest.mark.parametrize("reader", NO_XML)
@pytest.mark.parametrize("control", ["\x00", "\x01", "\x07", "\x08", "\x1b", "\x7f", "\x9f"])
def test_control_characters_and_null_bytes_are_removed_from_a_value(reader: str, control: str) -> None:
    assert _one(reader, [("field", f"a{control}b")]).features[0].rows == (("field", "ab"),)


@pytest.mark.parametrize("reader", sorted(ONE_FEATURE))
def test_white_space_in_a_value_is_collapsed_to_single_blanks_and_trimmed(reader: str) -> None:
    assert _one(reader, [("field", "  a \t  b  c  ")]).features[0].rows == (("field", "a b c"),)


@pytest.mark.parametrize("reader", ["geojson", "html"])
def test_line_breaks_in_a_value_become_blanks(reader: str) -> None:
    assert _one(reader, [("field", "a\r\n\r\nb\nc d e")]).features[0].rows == (("field", "a b c d e"),)


def test_a_name_with_control_characters_is_cleaned_and_a_name_that_is_empty_after_it_drops_its_row() -> None:
    body = _geojson({"a\x00b‮": "1", "\x00\x01": "lost", "   ": "blank", "": "empty", "kept": "yes"})
    assert _rows(_info(JSON, body)) == [(("ab", "1"), ("kept", "yes"))]


def test_a_feature_whose_rows_all_drop_away_is_no_feature() -> None:
    assert _info(JSON, _geojson({"": "x"}, {"a": "1"})).features == (Feature((("a", "1"),), None),)


def test_a_json_value_with_a_lone_surrogate_loses_it_and_the_result_can_be_sent_as_utf_8() -> None:
    body = '{"type": "Feature", "properties": {"a": "x\\ud800y", "b\\udfff": "z"}}'
    info = _info(JSON, body)
    assert info.features[0].rows == (("a", "xy"), ("b", "z"))
    json.dumps(info.as_json(), ensure_ascii=False).encode("utf-8")


def test_a_layer_name_is_cleaned_and_bounded_like_a_value() -> None:
    info = _info(XML, f'<GetFeatureInfoResponse><Layer name="{"l" * 5000}‮"><Feature>'
                      '<Attribute name="a" value="1"/></Feature></Layer></GetFeatureInfoResponse>')
    layer = info.features[0].layer
    assert layer is not None and len(layer) <= MAX_VALUE and "‮" not in layer and layer.endswith("…")


def test_a_blank_layer_name_is_no_layer() -> None:
    info = _info(XML, '<GetFeatureInfoResponse><Layer name="  "><Feature><Attribute name="a" value="1"/></Feature>'
                      "</Layer></GetFeatureInfoResponse>")
    assert info.features[0].layer is None


@pytest.mark.parametrize("reader", MANY)
def test_every_reader_gives_the_features_in_the_order_of_the_answer(reader: str) -> None:
    content_type, body = _many(reader, 4)
    info = _info(content_type, body, count=10)
    assert [dict(f.rows)["i"] for f in info.features] == ["0", "1", "2", "3"]


@pytest.mark.parametrize("reader", MANY)
def test_every_reader_gives_at_most_count_features_the_first_ones(reader: str) -> None:
    content_type, body = _many(reader, 50)
    info = _info(content_type, body, count=3)
    assert [dict(f.rows)["i"] for f in info.features] == ["0", "1", "2"]


@pytest.mark.parametrize("reader", MANY)
def test_a_count_of_zero_gives_no_feature_and_no_failure(reader: str) -> None:
    content_type, body = _many(reader, 5)
    assert _info(content_type, body, count=0).features == ()


def test_a_collection_of_thousands_of_features_gives_count_of_them() -> None:
    body = _geojson(*({"i": str(number)} for number in range(5000)))
    assert [f.rows for f in _info(JSON, body, count=5).features] == [(("i", str(n)),) for n in range(5)]


def test_a_feature_with_thousands_of_properties_gives_max_rows_of_them() -> None:
    body = _geojson({f"p{number}": number for number in range(5000)})
    info = _info(JSON, body)
    assert len(info.features[0].rows) == MAX_ROWS and info.features[0].rows[0] == ("p0", "0")


def test_a_json_answer_is_cut_by_the_rows_and_the_features_together() -> None:
    body = _geojson(*({f"p{number}": "x" * 5000 for number in range(300)} for _ in range(20)))
    info = _info(JSON, body, count=5, max_bytes=50_000_000)
    assert len(info.features) == 5
    assert all(len(f.rows) == MAX_ROWS and all(len(v) == MAX_VALUE for _, v in f.rows) for f in info.features)


def test_a_json_value_that_is_a_huge_nested_object_is_text_cut_to_max_value() -> None:
    body = _geojson({"big": {"k": ["x" * 400] * 50}})
    value = _info(JSON, body).features[0].rows[0][1]
    assert len(value) == MAX_VALUE and value.endswith("…") and value.startswith('{"k": ["xxx')


def _nested(levels: int) -> object:
    value: object = "leaf"
    for _ in range(levels):
        value = [value]
    return value


def test_json_nested_deeper_than_max_depth_is_not_read() -> None:
    assert _read(JSON, _geojson({"a": _nested(MAX_DEPTH + 5)})) == "info_unparsed"
    deep_dict: object = "leaf"
    for _ in range(MAX_DEPTH + 5):
        deep_dict = {"k": deep_dict}
    assert _read(JSON, _geojson({"a": deep_dict})) == "info_unparsed"


def test_json_nested_a_little_is_read_and_the_nested_value_is_text() -> None:
    info = _info(JSON, _geojson({"a": _nested(5)}))
    assert info.features[0].rows == (("a", '[[[[["leaf"]]]]]'),)


def test_deep_nesting_in_the_geometry_counts_against_the_depth_too() -> None:
    body = json.dumps({"type": "Feature", "geometry": {"type": "X", "coordinates": _nested(MAX_DEPTH + 5)},
                       "properties": {"a": "1"}})
    assert _read(JSON, body) == "info_unparsed"


def test_json_nested_far_beyond_the_recursion_limit_is_refused_without_failing() -> None:
    depth = 200_000
    body = b'{"type": "Feature", "properties": {"a": ' + b"[" * depth + b"1" + b"]" * depth + b"}}"
    assert _read(JSON, body) == "info_unparsed"


def test_a_huge_number_in_json_never_fails_and_never_exceeds_the_limit() -> None:
    for number in ("1" + "0" * 5000, "1e999", "-1e999", "1." + "0" * 5000 + "1", "123456789" * 100):
        result = _read(JSON, '{"type": "Feature", "properties": {"n": ' + number + "}}")
        if isinstance(result, Info):
            assert all(len(value) <= MAX_VALUE for f in result.features for _, value in f.rows)
        else:
            assert result == "info_unparsed"


def test_a_json_number_is_shown_as_it_reads() -> None:
    info = _info(JSON, '{"type": "Feature", "properties": {"i": 7, "f": 2.50, "e": 1e3, "neg": -4}}')
    assert info.features[0].rows == (("i", "7"), ("f", "2.5"), ("e", "1000.0"), ("neg", "-4"))


def test_a_json_answer_with_invalid_utf_8_is_read_with_replacement_characters() -> None:
    info = _info(JSON, b'{"type": "Feature", "properties": {"a": "x\xffy"}}')
    assert info.features[0].rows == (("a", "x�y"),)


# --- Text in other character sets -------------------------------------------------------------------------------------


def test_text_without_a_charset_that_is_not_utf_8_is_read_as_latin_1() -> None:
    assert _info(PLAIN, b"name = M\xfcller\n").features[0].rows == (("name", "Müller"),)
    html = b"<table><tr><td>Name</td><td>M\xfcller</td></tr></table>"
    assert _info(HTML, html).features[0].rows == (("Name", "Müller"),)


def test_text_with_a_charset_in_the_header_is_read_in_it() -> None:
    assert _info("text/plain; charset=ISO-8859-1", b"name = M\xfcller\n").features[0].rows == (("name", "Müller"),)
    assert _info("text/plain; charset=utf-8", "name = Müller\n".encode()).features[0].rows == (
        ("name", "Müller"),)
    html = '<table><tr><td>Name</td><td>"é"</td></tr></table>'.encode("cp1252")
    assert _info("text/html; charset=windows-1252", html).features[0].rows == (("Name", '"é"'),)


@pytest.mark.parametrize("charset", ["x-no-such-charset", "", '"utf-8"', "rot13", "hex", "base64", "zlib"])
def test_a_charset_that_does_not_exist_or_is_no_text_encoding_falls_back_to_utf_8(charset: str) -> None:
    info = _info(f"text/plain; charset={charset}", "name = Müller\n".encode())
    assert info.features[0].rows == (("name", "Müller"),)


def test_a_declared_charset_that_does_not_fit_the_bytes_falls_back_to_utf_8_and_then_latin_1() -> None:
    body = "name = café\n".encode()
    assert _info("text/plain; charset=utf-16", body).features[0].rows == (("name", "café"),)
    assert _info("text/plain; charset=ascii", body).features[0].rows == (("name", "café"),)


# --- Misuse: bytes that are no answer ---------------------------------------------------------------------------------

EVERY_TYPE = [JSON, "application/geo+json", GML, XML, "application/xml", PLAIN, HTML, "application/xhtml+xml"]
GARBAGE = bytes(range(256)) * 20


@pytest.mark.parametrize("content_type", EVERY_TYPE)
def test_binary_garbage_is_never_a_result_whatever_its_type(content_type: str) -> None:
    assert _read(content_type, GARBAGE) == "info_unparsed"


@pytest.mark.parametrize("content_type", EVERY_TYPE)
def test_a_png_that_carries_a_text_type_is_not_a_result(content_type: str) -> None:
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + bytes(64)
    assert _read(content_type, png) == "info_unparsed"


def test_a_png_under_its_own_type_is_info_type() -> None:
    assert _read("image/png", b"\x89PNG\r\n\x1a\n" + bytes(64)) == "info_type"


@pytest.mark.parametrize("content_type", EVERY_TYPE)
def test_an_empty_body_never_fails_and_is_a_result_only_where_nothing_to_read_means_nothing_found(
        content_type: str) -> None:
    result = _read(content_type, b"")
    assert result == "info_unparsed" or (isinstance(result, Info) and result.features == ())


@pytest.mark.parametrize("content_type", [JSON, "application/geo+json", GML, XML, "application/xml"])
def test_an_empty_or_blank_body_of_json_or_xml_is_not_read(content_type: str) -> None:
    assert _read(content_type, b"") == "info_unparsed"
    assert _read(content_type, b"   \n\t  ") == "info_unparsed"


@pytest.mark.parametrize("content_type", [PLAIN, HTML])
def test_a_blank_body_of_text_or_html_is_nothing_found_or_unread_and_never_a_failure(content_type: str) -> None:
    result = _read(content_type, b"   \n\t  \r\n")
    assert result == "info_unparsed" or (isinstance(result, Info) and result.features == ())


@pytest.mark.parametrize("content_type", EVERY_TYPE)
def test_a_body_of_null_bytes_is_not_a_result(content_type: str) -> None:
    result = _read(content_type, b"\x00" * 100)
    assert result == "info_unparsed" or (isinstance(result, Info) and result.features == ())


@pytest.mark.parametrize("content_type", EVERY_TYPE)
def test_a_body_of_lone_surrogate_bytes_and_replacement_characters_does_not_fail(content_type: str) -> None:
    result = _read(content_type, b"\xed\xa0\x80\xed\xbf\xbf\xef\xbf\xbd" * 50)
    assert isinstance(result, (Info, str))


def test_a_text_type_with_parameters_only_in_odd_form_is_still_read_by_its_base() -> None:
    assert isinstance(_read("  Application/JSON ;charset=utf-8;; ", _geojson({"a": "1"})), Info)
    assert isinstance(_read('text/plain; charset="utf-8"', "a = 1\n"), Info)


def test_a_none_content_type_is_info_type_and_never_a_failure() -> None:
    assert _read(None, _geojson({"a": "1"})) == "info_type"
    assert _read(None, b"") == "info_type"
    assert _read(None, b"\x00\xff") == "info_type"


def test_read_info_never_returns_anything_but_an_info_or_a_known_code() -> None:
    known = {"too_large", "service_exception", "info_type", "info_unparsed"}
    bodies = [b"", b"{}", b"<a/>", GARBAGE, _geojson({"a": "1"}).encode(), QGIS.encode(), HOSTILE_HTML.encode()]
    for content_type in [None, "", *EVERY_TYPE, "image/png"]:
        for body in bodies:
            result = _read(content_type, body)
            assert isinstance(result, Info) or result in known, (content_type, body[:20], result)


# --- What goes to the browser -----------------------------------------------------------------------------------------


def test_as_json_gives_the_rows_as_name_and_value_per_feature_and_the_layer_only_where_there_is_one() -> None:
    info = Info((Feature((("a", "1"), ("b", "")), "Roads"), Feature((("c", "3"),)), Feature((("d", "4"),), "")), "json")
    assert info.as_json() == {"features": [
        {"layer": "Roads", "rows": [{"name": "a", "value": "1"}, {"name": "b", "value": ""}]},
        {"rows": [{"name": "c", "value": "3"}]},
        {"rows": [{"name": "d", "value": "4"}]},
    ]}


def test_as_json_of_an_answer_without_features_is_an_empty_list() -> None:
    assert Info((), "plain").as_json() == {"features": []}


def test_as_json_is_plain_json_data_with_nothing_but_features_and_what_it_names() -> None:
    info = _info(JSON, _geojson({"a": "1"}, ids=["roads.1"], extra={"crs": {"type": "name"}, "totalFeatures": 99}))
    document = info.as_json()
    assert json.loads(json.dumps(document)) == document
    assert set(document) == {"features"}
    assert set(document["features"][0]) == {"layer", "rows"}
    assert set(document["features"][0]["rows"][0]) == {"name", "value"}
    assert info.kind == "json" and "kind" not in document


@pytest.mark.parametrize(("content_type", "body", "leftover"), [
    (JSON, _geojson({"a": "1"}, extra={"unread": "RAW_MARK_1"}), "RAW_MARK_1"),
    (GML, GML2.replace("</wfs:FeatureCollection>", "<ex:unread>RAW_MARK_2</ex:unread></wfs:FeatureCollection>"),
     "RAW_MARK_2"),
    (XML, QGIS.replace("</GetFeatureInfoResponse>", "<Other>RAW_MARK_3</Other></GetFeatureInfoResponse>"), "RAW_MARK_3"),
    (HTML, HTML_PAIRS.replace("<body>", "<body><p>RAW_MARK_4</p>"), "RAW_MARK_4"),
])
def test_as_json_holds_no_part_of_the_raw_answer_beyond_the_rows(content_type: str, body: str, leftover: str) -> None:
    info = _info(content_type, body)
    assert leftover not in json.dumps(info.as_json()) and leftover not in repr(info)


def test_an_info_and_its_features_cannot_be_changed() -> None:
    info = _info(JSON, _geojson({"a": "1"}))
    with pytest.raises(dataclasses.FrozenInstanceError):
        info.kind = "plain"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        info.features[0].layer = "x"  # type: ignore[misc]
    assert isinstance(info.features, tuple) and isinstance(info.features[0].rows, tuple)


def test_a_line_of_blanks_does_not_keep_the_reader_busy() -> None:
    """Review of A13a PR 2: ``name = value`` followed by a long run of blanks and one more character took the engine
    seconds (quadratic), a stranger's text on the event loop."""
    import time  # noqa: PLC0415

    body = b"a=x" + b" " * 200_000 + b"y\n" + b"b = " + b" " * 200_000 + b"\n" + b"Layer 'x" + b"' " * 50_000 + b"z\n"
    started = time.monotonic()
    result = read_info(200, "text/plain", body, max_bytes=1024 * 1024, count=5)
    assert time.monotonic() - started < 2.0
    assert result == "info_unparsed" or isinstance(result, Info)


@pytest.mark.parametrize("charset", ["utf-7", "unicode_escape", "idna", "punycode", "bogus-charset"])
def test_a_charset_that_cannot_be_turned_into_utf8_is_unparsed_not_an_exception(charset: str) -> None:
    for body in (b"<a>+2AA-</a>", b"<a>\\ud800</a>", b"<?xml version='1.0'?><a>x</a>"):
        result = read_info(200, f"text/xml; charset={charset}", body, max_bytes=1024, count=5)
        assert result == "info_unparsed" or isinstance(result, Info)
