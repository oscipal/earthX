"""The answer of a WMS ``GetFeatureInfo`` as lines of name and value (adr/0039 §4.3, A13 plan §3).

Pure: nothing here fetches. The check step (``discovery.display_info``) asks through ``gateway`` and the route (A13a PR 2)
through ``readers``; both judge the answer here, so that what passes the probe is what the click shows. It lives in
``catalog`` like :func:`~earthx.catalog.display_tiles.accept_image`, because ``discovery`` and ``access`` may import
``catalog`` and neither the other (``.importlinter``, architekturplan 3.1).

- :func:`choose_format` takes of the formats a source offers the first of the order of :data:`RANKS`: GeoJSON, GML, the
  XML forms of QGIS and Esri, ``text/plain``, and HTML only where nothing else is offered (A13 F2 = 1).
- :func:`read_info` reads an answer by the type it has, not by the one that was asked for. It gives a :class:`Info`
  (``features`` empty where the source found nothing there) or the code why it cannot: ``http_<status>``, ``too_large``,
  ``service_exception`` (the source's own error, never a result and never sent on), ``info_type`` and ``info_unparsed``.
- Every value is text. HTML is read here into the cells of its tables and goes no further; a link in a value is text. The
  limits (:data:`MAX_ROWS`, :data:`MAX_NAME`, :data:`MAX_VALUE`, :data:`MAX_DEPTH`) and the cleaning of the characters
  keep a foreign answer from changing the panel it lands in.

XML is read only with ``defusedxml`` (no entity, no DTD, nothing external), by local names.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from xml.etree.ElementTree import Element

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

__all__ = [
    "CLASSES",
    "MAX_DEPTH",
    "MAX_NAME",
    "MAX_ROWS",
    "MAX_VALUE",
    "RANKS",
    "Feature",
    "Info",
    "choose_format",
    "format_class",
    "read_info",
]

#: The classes of format in the order they are taken; ``html`` only where no other class is offered.
CLASSES = ("json", "gml", "xml", "plain", "html")
#: Per class, the media types it takes in this order (A13 §3.1), without parameters; GML as ``text/xml`` carries
#: ``subtype=gml/…`` and is told from plain ``text/xml`` by it.
RANKS: dict[str, tuple[str, ...]] = {
    "json": ("application/json", "application/geo+json", "application/geojson", "application/vnd.geo+json"),
    "gml": ("application/vnd.ogc.gml", "application/vnd.ogc.gml/3.1.1", "text/xml; subtype=gml"),
    "xml": ("text/xml", "application/vnd.ogc.wms_xml", "application/vnd.esri.wms_featureinfo_xml"),
    "plain": ("text/plain",),
    "html": ("text/html",),
}
#: Rows of one feature, characters of a name and of a value, and the levels of a JSON answer.
MAX_ROWS = 100
MAX_NAME = 100
MAX_VALUE = 1000
MAX_DEPTH = 20
_MAX_LAYER = 100
_SNIFF = 4096
#: Characters that steer the direction of a text, and the marks of it; they go with the control characters.
_STEERING = frozenset("‪‫‬‭‮⁦⁧⁨⁩‎‏؜")
_EXCEPTION = re.compile(rb"<\s*(?:[\w.-]+:)?(?:ServiceException(?:Report)?|ExceptionReport)[\s>/]", re.IGNORECASE)
_XML_DECLARATION = re.compile(r"^\s*<\?xml[^>]*\?>")
_GML_NS = "http://www.opengis.net/gml"
# Matched against a stripped line, and each pattern ends in the end of the line or in ``.*``: a value of a source cannot
# make the engine try one stretch of blanks again and again (a run of blanks in a ``name = value`` line took seconds).
_KEY_VALUE = re.compile(r"^([^=\n]{1,%d}?)\s*=\s*(.*)$" % (MAX_NAME + 20))
_PLAIN_HEAD = re.compile(r"^(?:Layer|Results for FeatureType)\s+'(.*)'\s*:?$", re.IGNORECASE)
_PLAIN_FEATURE = re.compile(r"^Feature\s+\d+\s*:$", re.IGNORECASE)
_PLAIN_QUIET = re.compile(r"^(?:[-=_*#]{3,}|GetFeatureInfo results:?)$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Feature:
    """One feature of an answer: the layer it came from where the answer names it, and its rows (name, value)."""

    rows: tuple[tuple[str, str], ...]
    layer: str | None = None


@dataclass(frozen=True, slots=True)
class Info:
    """What a source found at a place: ``features`` is empty where it found nothing (a fact, not a failure); ``kind`` is
    the class of the reader that understood the answer (:data:`CLASSES`)."""

    features: tuple[Feature, ...]
    kind: str

    def as_json(self) -> dict[str, Any]:
        """The answer of the route to the browser (A13 §3.3)."""
        return {"features": [
            {**({"layer": f.layer} if f.layer else {}), "rows": [{"name": n, "value": v} for n, v in f.rows]}
            for f in self.features
        ]}


# --- The formats a source offers ------------------------------------------------------------------------------------


def _parts(mime: str) -> tuple[str, dict[str, str]]:
    base, *params = (part.strip() for part in mime.split(";"))
    pairs = (param.partition("=") for param in params if param)
    return base.lower(), {key.strip().lower(): value.strip().strip('"').lower() for key, _, value in pairs}


def format_class(mime: str) -> str | None:
    """The class of a media type a source offers (:data:`CLASSES`), whatever its case and parameters; ``None`` for any
    other. ``text/xml`` with ``subtype=gml…`` is ``gml``, without it ``xml``."""
    base, params = _parts(mime)
    if base == "text/xml" and params.get("subtype", "").startswith("gml"):
        return "gml"
    for name, types in RANKS.items():
        if name != "gml" and base in types:
            return name
        if name == "gml" and base in types[:2]:
            return "gml"
    return None


def _rank(mime: str, kind: str) -> int:
    """The place of a media type among those of its class in :data:`RANKS` (a type that is none of them last)."""
    base, params = _parts(mime)
    types = RANKS[kind]
    if kind == "gml" and base == "text/xml":
        return 2
    return types.index(base) if base in types else len(types)


def choose_format(offered: Sequence[str]) -> tuple[str, str] | None:
    """The format to ask for: the one of the best class among ``offered`` (the order of :data:`CLASSES`; within a class the
    order of :data:`RANKS`, then the first the source lists), as the source wrote it, which is the whole value of
    ``INFO_FORMAT`` (WMS 1.3.0 7.4.3.5), and its class. HTML only where no other class is offered. ``None`` where none
    fits."""
    found: dict[str, tuple[int, str]] = {}
    for mime in offered:
        text = mime.strip()
        if text and (kind := format_class(text)) is not None:
            candidate = (_rank(text, kind), text)
            if kind not in found or candidate[0] < found[kind][0]:
                found[kind] = candidate
    return next(((found[kind][1], kind) for kind in CLASSES if kind in found), None)


# --- Text -----------------------------------------------------------------------------------------------------------


def _clean(text: str, limit: int) -> str:
    """``text`` without control and steering characters, white space collapsed, cut to ``limit`` with ``…``."""
    kept = "".join(" " if ch.isspace() else ch for ch in text
                   if ch.isspace() or (unicodedata.category(ch) not in ("Cc", "Cs", "Co", "Cn") and ch not in _STEERING))
    words = " ".join(kept.split())
    return words if len(words) <= limit else words[: limit - 1] + "…"


def _row(name: str, value: str) -> tuple[str, str] | None:
    name = _clean(name, MAX_NAME)
    return (name, _clean(value, MAX_VALUE)) if name else None


def _feature(rows: Sequence[tuple[str, str]], layer: str | None) -> Feature | None:
    kept = tuple(row for row in (_row(*pair) for pair in rows[:MAX_ROWS * 2]) if row is not None)[:MAX_ROWS]
    name = _clean(layer, _MAX_LAYER) if layer else ""
    return Feature(kept, name or None) if kept else None


def _decode(body: bytes, declared: str | None, *, latin: bool) -> str:
    """``body`` as text: the charset of the header, else UTF-8; ``latin`` falls back to Latin-1 for text that is no UTF-8
    (authorities send it often)."""
    for charset in (declared, "utf-8"):
        if not charset:
            continue
        try:
            return body.decode(charset)
        except (UnicodeDecodeError, LookupError):
            continue
    return body.decode("latin-1") if latin else body.decode("utf-8", "replace")


def _charset(content_type: str) -> str | None:
    return _parts(content_type)[1].get("charset")


# --- JSON -----------------------------------------------------------------------------------------------------------


def _depth_ok(value: Any) -> bool:
    stack = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > MAX_DEPTH:
            return False
        if isinstance(item, dict):
            stack.extend((child, depth + 1) for child in item.values() if isinstance(child, (dict, list)))
        elif isinstance(item, list):
            stack.extend((child, depth + 1) for child in item if isinstance(child, (dict, list)))
    return True


def _json_text(value: Any) -> str:
    """A value as the panel of a vector layer shows it: text as it is, nothing for ``null``, a number or flag as written,
    a list or an object as JSON text."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _read_json(body: bytes, count: int) -> list[Feature] | None:
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not _depth_ok(data):
        return None
    kind = data.get("type")
    if kind == "Feature":
        items: Sequence[Any] = [data]
    elif kind == "FeatureCollection" and isinstance(data.get("features"), list):
        items = data["features"][:count]
    else:
        return None
    found = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("properties") or {}, dict):
            return None
        # A feature id of GeoServer is ``<layer>.<id>``; the layer is the part before the last dot.
        ident = item.get("id")
        layer = ident.rsplit(".", 1)[0] if isinstance(ident, str) and "." in ident else None
        feature = _feature([(str(k), _json_text(v)) for k, v in (item.get("properties") or {}).items()], layer)
        if feature is not None:
            found.append(feature)
    return found


# --- XML ------------------------------------------------------------------------------------------------------------


def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _namespace(tag: Any) -> str:
    return tag[1:].split("}", 1)[0] if isinstance(tag, str) and tag.startswith("{") else ""


def _text_pairs(element: Element) -> list[tuple[str, str]]:
    """A feature element of GML: each child that holds only text, by its local name. A child in the GML namespace
    (``boundedBy``, a geometry) and a child with children of its own are left out."""
    return [(_local(kid.tag), kid.text or "") for kid in element
            if len(kid) == 0 and (kid.text or "").strip() and not _namespace(kid.tag).startswith(_GML_NS)]


def _members(root: Element) -> Iterator[Element]:
    for element in root.iter():
        if _local(element.tag) in ("featureMember", "featureMembers"):
            yield from (kid for kid in element if isinstance(kid.tag, str))


def _read_gml(root: Element, count: int) -> list[Feature] | None:
    if _local(root.tag) == "msGMLOutput":
        # MapServer: ``<x_layer>`` holds ``<x_feature>`` elements; the layer is the name without the suffix.
        found = []
        for layer in (kid for kid in root if _local(kid.tag).endswith("_layer")):
            for feature in (kid for kid in layer if _local(kid.tag).endswith("_feature")):
                made = _feature(_text_pairs(feature), _local(layer.tag)[: -len("_layer")])
                if made is not None:
                    found.append(made)
        return found[:count]
    members = list(_members(root))
    if members:
        return [made for member in members[:count] if (made := _feature(_text_pairs(member), _local(member.tag)))]
    # A collection without a member is a source that found nothing; anything else is not GML we know.
    return [] if _local(root.tag).endswith("FeatureCollection") else None


def _read_qgis(root: Element, count: int) -> list[Feature]:
    found = []
    for layer in (kid for kid in root if _local(kid.tag) == "Layer"):
        for feature in (kid for kid in layer if _local(kid.tag) == "Feature"):
            pairs = [(a.get("name") or "", a.get("value") or "") for a in feature if _local(a.tag) == "Attribute"]
            if made := _feature(pairs, layer.get("name")):
                found.append(made)
    return found[:count]


def _read_esri_fields(root: Element, count: int) -> list[Feature]:
    return [made for fields in root.iter() if _local(fields.tag) == "FIELDS"
            if (made := _feature(list(fields.attrib.items()), None))][:count]


def _read_esri_collection(root: Element, count: int) -> list[Feature]:
    found = []
    for info in (e for e in root.iter() if _local(e.tag) == "FeatureInfo"):
        pairs = [(_text_of(f, "FieldName"), _text_of(f, "FieldValue")) for f in info if _local(f.tag) == "Field"]
        if made := _feature(pairs, root.get("layername")):
            found.append(made)
    return found[:count]


def _text_of(element: Element, name: str) -> str:
    kid = next((k for k in element if _local(k.tag) == name), None)
    return (kid.text or "") if kid is not None else ""


def _in_utf8(body: bytes, declared: str | None) -> bytes:
    """``body`` re-encoded as UTF-8 where the header names another charset that fits it (A13 §3.2: the header first, then the
    document); its XML declaration goes, because it no longer says what the bytes are."""
    if not declared or declared.lower().replace("_", "-") in ("utf-8", "utf8"):
        return body
    try:
        return _XML_DECLARATION.sub("", body.decode(declared)).encode("utf-8")
    except (UnicodeError, LookupError):  # not a text charset (``utf-7`` and ``unicode_escape`` can give lone surrogates)
        return body


def _read_xml(body: bytes, count: int, declared: str | None = None) -> tuple[list[Feature], str] | None:
    body = _in_utf8(body, declared)
    try:
        root = DefusedET.fromstring(body, forbid_dtd=True)
    except (DefusedET.ParseError, DefusedXmlException, ValueError):
        return None
    name = _local(root.tag)
    if name == "GetFeatureInfoResponse":
        return _read_qgis(root, count), "xml"
    if name == "FeatureInfoResponse":
        return _read_esri_fields(root, count), "xml"
    if name == "FeatureInfoCollection":
        return _read_esri_collection(root, count), "xml"
    found = _read_gml(root, count)
    return None if found is None else (found, "gml")


# --- Text and HTML --------------------------------------------------------------------------------------------------


def _read_plain(text: str, count: int) -> list[Feature] | None:
    features: list[Feature] = []
    layer: str | None = None
    rows: list[tuple[str, str]] = []

    def close() -> None:
        if made := _feature(rows, layer):
            features.append(made)
        rows.clear()

    for raw in text.splitlines():
        line = raw.strip()
        head = _PLAIN_HEAD.match(line)
        if head:
            close()
            name = head.group(1)
            layer = name.rsplit(":", 1)[-1] if "://" in name else name
        elif _PLAIN_FEATURE.match(line):
            close()
        elif pair := _KEY_VALUE.match(line):
            rows.append((pair.group(1), pair.group(2)))
        elif line and not _PLAIN_QUIET.match(line):
            return None
    close()
    return features[:count]


class _Tables(HTMLParser):
    """The cells of the tables of an HTML answer: nothing else of it is kept. Text of ``script``, ``style``, ``head`` and
    of forms, images and the like falls away; a link is its text."""

    _SKIP = frozenset({"script", "style", "head", "form", "select", "textarea", "button", "iframe", "object", "svg",
                       "template", "noscript", "title"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        #: Per table: its caption and its rows of (is a header cell, text).
        self.tables: list[tuple[list[str], list[list[tuple[bool, str]]]]] = []
        self._open: list[tuple[list[str], list[list[tuple[bool, str]]]]] = []
        self._skip = 0
        self._cell: list[str] | None = None
        self._head = False
        self._caption: list[str] | None = None
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self._SKIP:
            self._skip += 1
        elif self._skip:
            return
        elif tag == "table":
            self._open.append(([], []))
        elif tag == "caption" and self._open:
            self._caption = self._open[-1][0]
        elif tag == "tr" and self._open:
            self._open[-1][1].append([])
        elif tag in ("td", "th") and self._open:
            if not self._open[-1][1]:
                self._open[-1][1].append([])
            self._cell, self._head = [], tag == "th"

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP:
            self._skip = max(0, self._skip - 1)
        elif self._skip:
            return
        elif tag in ("td", "th") and self._cell is not None and self._open:
            self._open[-1][1][-1].append((self._head, "".join(self._cell)))
            self._cell = None
        elif tag == "caption":
            self._caption = None
        elif tag == "table" and self._open:
            self.tables.append(self._open.pop())

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        self.text.append(data)
        if self._cell is not None:
            self._cell.append(data)
        elif self._caption is not None:
            self._caption.append(data)

    def close(self) -> None:
        super().close()
        while self._open:
            self.tables.append(self._open.pop())


def _read_html(text: str, count: int) -> list[Feature] | None:
    parser = _Tables()
    try:
        parser.feed(text)
        parser.close()
    except (AssertionError, ValueError):  # html.parser on broken markup
        return None
    found: list[Feature] = []
    for caption, rows in parser.tables:
        rows = [row for row in rows if row]
        if not rows:
            continue
        layer = " ".join("".join(caption).split()) or None
        if all(head for head, _ in rows[0]) and len(rows) > 1 and not any(head for row in rows[1:] for head, _ in row):
            names = [cell for _, cell in rows[0]]
            for row in rows[1:]:
                if len(row) == len(names) and (made := _feature([(n, c) for n, (_, c) in zip(names, row, strict=True)], layer)):
                    found.append(made)
        elif all(len(row) == 2 for row in rows) and not all(head for row in rows for head, _ in row):
            if made := _feature([(row[0][1], row[1][1]) for row in rows], layer):
                found.append(made)
        elif not all(head for head, _ in rows[0]) or len(rows) > 1:
            return None
    if found:
        return found[:count]
    # No table: a page that shows no text at all is a source that found nothing, any other is not an answer we read.
    return [] if not "".join(parser.text).strip() and not parser.tables else None


# --- The answer -----------------------------------------------------------------------------------------------------

_JSON_TYPES = frozenset({"application/json", "application/geo+json", "application/geojson", "application/vnd.geo+json"})
_XML_TYPES = frozenset({
    "text/xml", "application/xml", "application/vnd.ogc.gml", "application/vnd.ogc.gml/3.1.1", "application/gml+xml",
    "application/vnd.ogc.wms_xml", "application/vnd.esri.wms_featureinfo_xml", "application/vnd.esri.wms_raw_xml",
})
_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})


def read_info(status: int, content_type: str | None, body: bytes, *, max_bytes: int, count: int) -> Info | str:
    """The answer of a source as :class:`Info`, or the code why it is none (module doc). ``count`` features at most."""
    if status != 200:
        return f"http_{status}"
    if len(body) > max_bytes:
        return "too_large"
    # The error of a source, in whatever type its header names, is never a result.
    if _EXCEPTION.search(body[:_SNIFF].lstrip(b"\xef\xbb\xbf \t\r\n")):
        return "service_exception"
    header = content_type or ""
    kind = _parts(header)[0]
    declared = _charset(header)
    found: list[Feature] | None
    read = ""
    if kind in _JSON_TYPES or kind.endswith("+json"):
        found, read = _read_json(body, count), "json"
    elif kind in _XML_TYPES or kind.endswith("+xml") and kind not in _HTML_TYPES:
        parsed = _read_xml(body, count, declared)
        found, read = (None, "") if parsed is None else parsed
    elif kind == "text/plain":
        found, read = _read_plain(_decode(body, declared, latin=True), count), "plain"
    elif kind in _HTML_TYPES:
        found, read = _read_html(_decode(body, declared, latin=True), count), "html"
    else:
        return "info_type"
    return "info_unparsed" if found is None else Info(tuple(found), read)
