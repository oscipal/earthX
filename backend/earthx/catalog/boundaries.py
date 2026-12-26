"""The boundary sets of the statistics map (A21a; docs/plans/anzeige/a21-statistik-auf-der-karte.md §3.1, §4.1, §4.2).

One file, ``backend/catalog/boundaries.yaml``: per source of boundaries its country, licence, attribution and levels,
and per stand the address of the file with its SHA-256. It is a decision in Git like the licence catalogue (plan §4.2
G-a, F2 = 1); the files themselves are fetched through ``gateway`` by the worker and never lie in the repository.

A **set** is one country and level (``de-district``), or a variant of a level (``at-district_wien_split``); its
**stands** are the boundaries at a reference date. Each stand of a source is one file, from which every set of the source
is cut. A set is only allowed with a licence of class K1 or K2 in ``terms.yaml`` (plan §7: the boundaries must allow the
display, Otto grades every source).

**Keys** (plan §3.1): a German area is keyed by its ARS with 12 digits, a Swiss one by ``CH-<number>``, an Austrian one by
``AT-<GKZ>`` (1, 3 or 5 digits; A21f plan §3.1); a table is brought to this form, never the other way round.
:func:`normal_key` is the one place of that rule.

**Selections and derived sets** (A21f plan §3.1, F6, F15): a set of the layer may leave out ranges of keys (``select``,
``omit``) and name ranges that must be there (``expect``); every range names the number of areas it hits, and a build
that hits another number fails. A set ``from`` another set of the same source takes its layer, fields and selection and
either merges one range into one area (``merge``) or unites the areas by the first digits of their key
(``dissolve_prefix``, only GKZ). Only geometry is derived; values are never converted (A21 F3).

Read as strictly as the other files of the registry: an unknown key, a field name that is no plain identifier, a
licence that is not K1/K2 or an address that is no ``https`` is an :class:`EntryFileError` naming the place.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from earthx.catalog.datasets import CATALOG_DIR
from earthx.catalog.entry_files import EntryFileError, read_yaml
from earthx.gateway import UrlRejected, host_of

if TYPE_CHECKING:
    from earthx.catalog.licences import LicenceTerm

__all__ = [
    "BOUNDARIES_FILE",
    "DISPLAY_CLASSES",
    "AREA_NAME",
    "IDENTIFIER",
    "KEY_FORMS",
    "LEVELS",
    "MEMBER",
    "BoundaryLevel",
    "BoundarySource",
    "BoundaryStand",
    "boundary_hosts",
    "is_normal_key",
    "load_boundaries",
    "normal_key",
    "read_boundaries",
]

BOUNDARIES_FILE = CATALOG_DIR / "boundaries.yaml"
#: The levels of each country (plan §3.1); Regierungsbezirke and Gemeindeverbände rest. A level has no underscore: in
#: the name of a set, what follows the first one is the variant (``district_wien_split``).
LEVELS: Mapping[str, frozenset[str]] = MappingProxyType({
    "DE": frozenset({"state", "district", "municipality"}),
    "CH": frozenset({"canton", "district", "municipality"}),
    "AT": frozenset({"state", "district", "municipality"}),
})
#: The key form of each country: ``ars`` (DE, 12 digits), ``bfs`` (CH, ``CH-<number>``), ``gkz`` (AT, ``AT-<GKZ>``).
KEY_FORMS: Mapping[str, str] = MappingProxyType({"DE": "ars", "CH": "bfs", "AT": "gkz"})
#: The licence classes whose boundaries a map may show (plan §7).
DISPLAY_CLASSES = frozenset({"K1", "K2"})
#: A layer or field name of the source: it becomes part of the SQL of a tool, so nothing but a plain identifier.
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_SOURCE_ID = re.compile(r"^[a-z]{2}-[a-z0-9]{2,30}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
#: As the check of migration 055: https, a host, no user part.
_URL = re.compile(r"^https://[^/?#\s@]+([/?#]|$)")
#: The file name of the GeoPackage in a ZIP, as the check of migration 055.
MEMBER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.gpkg$")
_ARS_RAW = re.compile(r"^([0-9]{2}|[0-9]{3}|[0-9]{5}|[0-9]{9}|[0-9]{12})$")
_BFS_RAW = re.compile(r"^0*([0-9]{1,4})(\.0+)?$")
#: A Gemeindekennziffer or a part of it: state (1 digit), district (3), municipality (5); never a leading zero.
_GKZ_RAW = re.compile(r"^([1-9](?:[0-9]{2}|[0-9]{4})?)(\.0+)?$")
#: The name of an area a derived set gives (``Wien``, ``Niederösterreich``): letters, with blanks, '.' or '-' between.
AREA_NAME = re.compile(r"^[^\W\d_]+(?:[ .-][^\W\d_]+)*$")
_VARIANT = re.compile(r"^[a-z][a-z_]{1,15}$")
#: The most areas a range of keys may name.
_RANGE_MAX = 100_000
_STAND = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_SOURCE_KEYS = frozenset({"country", "name", "licence", "attribution", "levels", "stands"})
_SOURCE_OPTIONAL = frozenset({"attribution_links"})
_LEVEL_KEYS = frozenset({"layer", "key_field", "name_field", "where", "area_km2", "select"})
_LEVEL_REQUIRED = _LEVEL_KEYS - {"where", "select"}
_DERIVED_RULES = frozenset({"merge", "dissolve_prefix"})
_STAND_KEYS = frozenset({"url", "sha256", "member"})


def normal_key(form: str, raw: str) -> str | None:
    """The key of plan §3.1 from a raw value of a source, or ``None`` where the value has another form.

    ``ars``: a part of the ARS with 2, 3, 5, 9 or 12 digits, filled with zeros to 12 (a state ``01`` is
    ``010000000000``). ``bfs``: a number of 1 to 4 digits, without leading zeros, as ``CH-<number>``. ``gkz``: a GKZ
    of 1, 3 or 5 digits, the first 1-9, as ``AT-<GKZ>``; 4 and 6 digits are no areas (A21f plan §4.1).
    """
    text = raw.strip()
    if form == "ars":
        return text.ljust(12, "0") if _ARS_RAW.match(text) else None
    if form == "bfs":
        found = _BFS_RAW.match(text)
        return f"CH-{int(found.group(1))}" if found and int(found.group(1)) > 0 else None
    if form == "gkz":
        found = _GKZ_RAW.match(text)
        return f"AT-{found.group(1)}" if found else None
    raise ValueError(f"unknown key form {form!r}")


def is_normal_key(form: str, key: object) -> bool:
    """Whether ``key`` is a key of :func:`normal_key` in ``form`` (``AT-901``, ``CH-261``, 12 digits)."""
    if not isinstance(key, str):
        return False
    raw = key.split("-", 1)[1] if form in ("bfs", "gkz") and "-" in key else key
    return normal_key(form, raw) == key


@dataclass(frozen=True, slots=True)
class BoundaryLevel:
    """One set of a source: its level, the layer of the file, the fields of key and name, an equality filter and the
    area the sum of its areas must reach within 1 % (plan §4.3); a variant of the level and the selection of its areas
    (normal keys: ``omit`` and ``expect`` ranges, ``merge``, ``dissolve``) where it has them."""

    level: str
    layer: str
    key_field: str
    name_field: str
    where: Mapping[str, int | str]
    area_km2: float
    variant: str | None = None
    selection: Mapping[str, Any] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class BoundaryStand:
    """One stand: the reference date, the file and its SHA-256 (``None`` until the first run reports it, question F13)."""

    stand: str
    url: str
    sha256: str | None
    member: str | None

    @property
    def host(self) -> str:
        """The host the file comes from, as ``gateway`` names it."""
        return host_of(self.url)


@dataclass(frozen=True, slots=True)
class BoundarySource:
    """One source of ``boundaries.yaml``: one product of one country under one licence, its levels (one set each) and
    its stands (one file each, from which every level is cut)."""

    source_id: str
    country: str
    name: str
    licence: str
    attribution: str
    levels: tuple[BoundaryLevel, ...]
    stands: tuple[BoundaryStand, ...]
    #: Words of the attribution and the address a web page links them to (VG250: ``BKG``, ``dl-de/by-2-0``, F16).
    attribution_links: Mapping[str, str] = MappingProxyType({})

    @property
    def key_form(self) -> str:
        return KEY_FORMS[self.country]

    def set_id(self, level: BoundaryLevel) -> str:
        """``de-district``, ``at-district_wien_split``: country, level and variant, the name of the set in the store and
        in the route."""
        variant = f"_{level.variant}" if level.variant else ""
        return f"{self.country.lower()}-{level.level}{variant}"

    def attribution_for(self, stand: str) -> str:
        """The attribution of a stand: ``{year}`` is the year of its reference date."""
        return self.attribution.replace("{year}", stand[:4])


def _fail(where: str, what: str) -> EntryFileError:
    return EntryFileError(f"boundaries.yaml: {where}: {what}")


def _identifier(where: str, value: object) -> str:
    if not isinstance(value, str) or not IDENTIFIER.match(value):
        raise _fail(where, "a plain identifier (letters, digits, underscore)")
    return value


def _set_name(where: str, name: object, country: str) -> tuple[str, str | None]:
    """Level and variant of the name of a set: ``district`` or ``district_wien_split``."""
    level, _, variant = str(name).partition("_")
    if not isinstance(name, str) or level not in LEVELS[country] or (variant and not _VARIANT.match(variant)):
        raise _fail(where, f"a level of {country} ({', '.join(sorted(LEVELS[country]))}), optionally _<variant>")
    return level, variant or None


def _area(where: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < 1e7:
        raise _fail(where, "a positive number")
    return float(value)


def _key(where: str, value: object, form: str, digits: int | None = None) -> str:
    """The normal key of a raw key the file names (``"901"``, also as a number)."""
    raw = str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
    key = normal_key(form, raw)
    if key is None or (digits is not None and len(raw.strip()) != digits):
        raise _fail(where, f"a key of the form {form}" + (f" with {digits} digits" if digits else ""))
    return key


def _range(where: str, value: object, form: str) -> dict[str, Any]:
    """``{first, last, count}``: the keys from ``first`` to ``last`` of the same length, and how many areas they hit."""
    if not isinstance(value, dict) or set(value) != {"first", "last", "count"}:
        raise _fail(where, "the keys first, last and count")
    first, last = _key(f"{where}.first", value["first"], form), _key(f"{where}.last", value["last"], form)
    if len(first) != len(last) or first > last:
        raise _fail(where, "first and last of the same length, first not after last")
    count = value["count"]
    if isinstance(count, bool) or not isinstance(count, int) or not 0 < count <= _RANGE_MAX:
        raise _fail(f"{where}.count", "the number of areas the range hits")
    return {"first": first, "last": last, "count": count}


def _select(where: str, value: object, form: str) -> dict[str, Any]:
    """``select``: ranges to leave out (``omit``) and ranges that must be there (``expect``)."""
    if not isinstance(value, dict) or not value or not set(value) <= {"omit", "expect"}:
        raise _fail(where, "omit and/or expect, each a list of ranges")
    out: dict[str, Any] = {}
    for name, ranges in value.items():
        if not isinstance(ranges, list) or not ranges:
            raise _fail(f"{where}.{name}", "a list of ranges")
        out[name] = [_range(f"{where}.{name}", item, form) for item in ranges]
    return out


def _merge(where: str, value: object, form: str) -> dict[str, Any]:
    """``merge``: one range of keys becomes one area with its own key and name (Wien whole, F6); only GKZ."""
    if form != "gkz":
        raise _fail(where, "only for keys of the form gkz")
    if not isinstance(value, dict) or set(value) != {"first", "last", "count", "key", "name"}:
        raise _fail(where, "the keys first, last, count, key and name")
    merged = _range(where, {name: value[name] for name in ("first", "last", "count")}, form)
    if merged["count"] < 2:
        raise _fail(f"{where}.count", "at least two areas to merge")
    name = value["name"]
    if not isinstance(name, str) or len(name) > 64 or not AREA_NAME.fullmatch(name):
        raise _fail(f"{where}.name", "the name of the area: letters, blanks, '.' and '-'")
    return {**merged, "key": _key(f"{where}.key", value["key"], form), "name": name}


def _dissolve(where: str, value: object, form: str) -> dict[str, Any]:
    """``dissolve_prefix``: the areas united by the first ``digits`` digits of their GKZ, each prefix with its name."""
    if form != "gkz":
        raise _fail(where, "only for keys of the form gkz")
    if not isinstance(value, dict) or set(value) != {"digits", "names"}:
        raise _fail(where, "the keys digits and names")
    digits, names = value["digits"], value["names"]
    if type(digits) is not int or digits not in (1, 3):
        raise _fail(f"{where}.digits", "1 (state) or 3 (district)")
    if not isinstance(names, dict) or not names:
        raise _fail(f"{where}.names", "a mapping of prefix to the name of its area")
    out: dict[str, str] = {}
    for prefix, name in names.items():
        if not isinstance(name, str) or len(name) > 64 or not AREA_NAME.fullmatch(name):
            raise _fail(f"{where}.names.{prefix}", "the name of the area: letters, blanks, '.' and '-'")
        out[_key(f"{where}.names", prefix, form, digits)] = name
    return {"digits": digits, "names": dict(sorted(out.items()))}


def _level(where: str, name: object, value: object, country: str) -> BoundaryLevel:
    """A set cut from a layer of the file, with its selection where it has one."""
    level, variant = _set_name(where, name, country)
    if not isinstance(value, dict) or not set(value) <= _LEVEL_KEYS or not _LEVEL_REQUIRED <= set(value):
        raise _fail(f"{where}.{name}", f"the keys {', '.join(sorted(_LEVEL_REQUIRED))} and optionally where, select")
    where_eq = value.get("where", {})
    if not isinstance(where_eq, dict):
        raise _fail(f"{where}.{name}.where", "a mapping of field to value")
    for field, wanted in where_eq.items():
        _identifier(f"{where}.{name}.where", field)
        if isinstance(wanted, bool) or not (isinstance(wanted, int) or (isinstance(wanted, str) and IDENTIFIER.match(wanted))):
            raise _fail(f"{where}.{name}.where.{field}", "an integer or a plain identifier")
    form = KEY_FORMS[country]
    selection = _select(f"{where}.{name}.select", value["select"], form) if "select" in value else {}
    return BoundaryLevel(
        level=level,
        layer=_identifier(f"{where}.{name}.layer", value["layer"]),
        key_field=_identifier(f"{where}.{name}.key_field", value["key_field"]),
        name_field=_identifier(f"{where}.{name}.name_field", value["name_field"]),
        where=MappingProxyType(dict(where_eq)),
        area_km2=_area(f"{where}.{name}.area_km2", value["area_km2"]),
        variant=variant,
        selection=MappingProxyType(selection),
    )


def _derived(where: str, name: object, value: dict[str, Any], country: str,
             cut: Mapping[str, BoundaryLevel]) -> BoundaryLevel:
    """A set ``from`` a set cut from the layer of the same source, by one rule: ``merge`` or ``dissolve_prefix``."""
    level, variant = _set_name(where, name, country)
    rules = set(value) & _DERIVED_RULES
    if not set(value) <= {"from", "area_km2"} | _DERIVED_RULES or len(rules) != 1 or "area_km2" not in value:
        raise _fail(f"{where}.{name}", "the keys from, area_km2 and one rule: merge or dissolve_prefix")
    base = cut.get(value["from"]) if isinstance(value["from"], str) else None
    if base is None:
        raise _fail(f"{where}.{name}.from", "a set of this source cut from its layer (not itself derived)")
    form, rule = KEY_FORMS[country], rules.pop()
    selection = dict(base.selection)
    if rule == "merge":
        selection["merge"] = _merge(f"{where}.{name}.merge", value["merge"], form)
    else:
        selection["dissolve"] = _dissolve(f"{where}.{name}.dissolve_prefix", value["dissolve_prefix"], form)
    return BoundaryLevel(
        level=level, layer=base.layer, key_field=base.key_field, name_field=base.name_field, where=base.where,
        area_km2=_area(f"{where}.{name}.area_km2", value["area_km2"]), variant=variant,
        selection=MappingProxyType(selection),
    )


def _levels(where: str, value: object, country: str) -> tuple[BoundaryLevel, ...]:
    """The sets of a source in the order of the file: first those cut from the layer, then those derived from them."""
    if not isinstance(value, dict) or not value:
        raise _fail(where, "a mapping of set to layer")
    cut = {name: _level(where, name, item, country) for name, item in value.items()
           if not (isinstance(item, dict) and "from" in item)}
    derived = {name: _derived(where, name, item, country, cut) for name, item in value.items() if name not in cut}
    return tuple(cut[name] if name in cut else derived[name] for name in value)


def _stand(where: str, stand: object, value: object) -> BoundaryStand:
    if isinstance(stand, datetime.date):
        stand = stand.isoformat()
    try:
        if not isinstance(stand, str) or not _STAND.match(stand):
            raise ValueError(stand)
        datetime.date.fromisoformat(stand)
    except ValueError:
        raise _fail(where, "stands are named by their reference date, YYYY-MM-DD") from None
    here = f"{where}.{stand}"
    if not isinstance(value, dict) or not set(value) <= _STAND_KEYS or "url" not in value:
        raise _fail(here, "the keys url, sha256 and member")
    url = value["url"]
    try:
        if not isinstance(url, str) or not _URL.match(url) or not host_of(url):
            raise UrlRejected("not https")
    except (UrlRejected, ValueError):
        raise _fail(f"{here}.url", "an https address") from None
    sha256 = value.get("sha256")
    if sha256 is not None and (not isinstance(sha256, str) or not _SHA256.match(sha256)):
        raise _fail(f"{here}.sha256", "64 lowercase hex digits, or null until the first run reports it")
    member = value.get("member")
    if member is not None and (not isinstance(member, str) or not MEMBER.match(member)):
        raise _fail(f"{here}.member", "the file name of the GeoPackage in the ZIP")
    return BoundaryStand(stand=stand, url=url, sha256=sha256, member=member)


def _source(source_id: object, value: object, terms: Mapping[str, LicenceTerm]) -> BoundarySource:
    if not isinstance(source_id, str) or not _SOURCE_ID.match(source_id):
        raise _fail(str(source_id), "a source id like 'de-vg250'")
    if not isinstance(value, dict) or not _SOURCE_KEYS <= set(value) <= _SOURCE_KEYS | _SOURCE_OPTIONAL:
        raise _fail(source_id, f"the keys {', '.join(sorted(_SOURCE_KEYS))} and optionally attribution_links")
    country = value["country"]
    if not isinstance(country, str) or country not in LEVELS or source_id[:2] != str(country).lower():
        raise _fail(f"{source_id}.country", f"one of {', '.join(sorted(LEVELS))}, the start of the source id")
    licence = value["licence"]
    term = terms.get(licence) if isinstance(licence, str) else None
    if term is None or term.licence_class not in DISPLAY_CLASSES:
        raise _fail(f"{source_id}.licence", "a licence of terms.yaml of class K1 or K2 (graded by Otto)")
    attribution, name = value["attribution"], value["name"]
    if not isinstance(attribution, str) or not attribution.strip() or re.search(r"\{(?!year\})", attribution):
        raise _fail(f"{source_id}.attribution", "a text; '{year}' is the only placeholder")
    if not isinstance(name, str) or not name.strip():
        raise _fail(f"{source_id}.name", "the name of the product")
    links = _links(f"{source_id}.attribution_links", value.get("attribution_links", {}), attribution)
    stands = value["stands"]
    if not isinstance(stands, dict):
        raise _fail(f"{source_id}.stands", "a mapping of reference date to file (empty until a file is known)")
    return BoundarySource(
        source_id=source_id,
        country=country,
        name=name,
        licence=licence,
        attribution=attribution,
        levels=_levels(f"{source_id}.levels", value["levels"], country),
        stands=tuple(sorted((_stand(f"{source_id}.stands", key, item) for key, item in stands.items()),
                            key=lambda stand: stand.stand)),
        attribution_links=MappingProxyType(links),
    )


def _links(where: str, value: object, attribution: str) -> dict[str, str]:
    """Words of the attribution with the https address a web page links them to; each word must be in the text."""
    if not isinstance(value, dict):
        raise _fail(where, "a mapping of a word of the attribution to an https address")
    for word, url in value.items():
        if not isinstance(word, str) or not word.strip() or word not in attribution:
            raise _fail(where, "words that stand in the attribution")
        try:
            if not isinstance(url, str) or not _URL.match(url) or not host_of(url):
                raise UrlRejected("not https")
        except (UrlRejected, ValueError):
            raise _fail(f"{where}.{word}", "an https address") from None
    return dict(value)


def read_boundaries(path: Path, terms: Mapping[str, LicenceTerm]) -> tuple[BoundarySource, ...]:
    """The sources of ``path``, checked against the licence catalogue ``terms``; one set per country and level."""
    data: Any = read_yaml(path)
    if not isinstance(data, dict) or set(data) != {"sources"} or not isinstance(data["sources"], dict):
        raise EntryFileError("boundaries.yaml: one key 'sources', a mapping of source id to source")
    sources = tuple(_source(key, value, terms) for key, value in data["sources"].items())
    seen: set[str] = set()
    for source in sources:
        for level in source.levels:
            set_id = source.set_id(level)
            if set_id in seen:
                raise _fail(source.source_id, f"a second source for the set {set_id}")
            seen.add(set_id)
    return sources


def load_boundaries(terms: Mapping[str, LicenceTerm]) -> tuple[BoundarySource, ...]:
    """The sources of the registry's ``boundaries.yaml``."""
    return read_boundaries(BOUNDARIES_FILE, terms)


def boundary_hosts(path: Path = BOUNDARIES_FILE) -> frozenset[str]:
    """The hosts the stands of ``path`` are fetched from, for the check of ``hosts.yaml`` (every host has its limits
    there, M5-36 G1); nothing where the file is missing. Read without the licence catalogue, which needs the registry:
    the full check is :func:`read_boundaries`, in ``catalog-load`` and the tests."""
    if not path.is_file():
        return frozenset()
    data: Any = read_yaml(path)
    sources = data.get("sources") if isinstance(data, dict) else None
    hosts: set[str] = set()
    for source in sources.values() if isinstance(sources, dict) else ():
        stands = source.get("stands") if isinstance(source, dict) else None
        for stand in stands.values() if isinstance(stands, dict) else ():
            url = stand.get("url") if isinstance(stand, dict) else None
            try:
                host = host_of(url) if isinstance(url, str) and _URL.match(url) else None
            except (UrlRejected, ValueError):
                host = None
            if host:
                hosts.add(host)
    return frozenset(hosts)
