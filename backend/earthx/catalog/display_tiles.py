"""Which tiles the display check asks for, how a tile is asked for, and when an answer counts as an image (adr/0039
§4.2, §8.4; A2 plan §2, §6.3).

Shared by the check step (``discovery.display_check``) and, with A3, by the tile route (``access``), so that both take
the same address from a block and accept the same answers. Nothing here fetches: the step fetches through ``gateway``,
the route through ``readers``.

- :func:`check_tiles` picks the zoom at which the extent is 2–4 tiles wide, the tiles at its centre and two corners, a
  place far outside it, and for the sample 3 × 3 tiles at two more zoom levels. :func:`overview` is one image of the
  whole extent at that zoom, about :data:`OVERVIEW_PX` wide, from which the check takes its tiles inside where the
  source shows something (A3b, Otto 01.12.2026); only a WMS can draw one.
- :data:`TILE_REQUESTS` holds per kind of block how to ask for a tile and a legend: a WMS ``GetMap`` in EPSG:3857 and a
  WMTS tile of a Web Mercator matrix set (A3); A9 adds OGC API. A block of a kind without an entry is never checked (and
  never shown).
- :func:`accept_image` says why an answer is no image of the source: status, type, size, signature. An error message
  of a WMS (``ServiceException``) never passes, whatever type its header names.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from earthx.catalog.display import DisplayKind

__all__ = [
    "IMAGE_TYPES",
    "OVERVIEW_PX",
    "TILE_REQUESTS",
    "BlockAddress",
    "Bounds",
    "CheckTiles",
    "Overview",
    "Tile",
    "TileRequest",
    "WmsRequest",
    "WmtsRequest",
    "accept_image",
    "check_bounds",
    "check_tiles",
    "extent_mismatch",
    "overview",
    "quote_value",
    "split_query",
    "tile_bounds_3857",
    "tile_meets",
    "unquote_value",
    "with_query",
]

#: The highest latitude of Web Mercator.
MAX_LAT = 85.05112878
#: The zoom levels a block without its own may be checked at.
ZOOMS = (0, 18)
#: The least zoom of the tile outside: its tiles are under 6° wide, so the tile stays clear of the widened extent.
OUTSIDE_ZOOM = 6
_HALF_WORLD = 20037508.342789244
#: The image types a map image may have (adr/0039 §4.2), each with the first bytes of its file.
IMAGE_TYPES = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/webp": (b"RIFF",),
}

Bounds = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True, order=True)
class Tile:
    z: int
    x: int
    y: int


@dataclass(frozen=True, slots=True)
class BlockAddress:
    """What the server knows of a display block to ask for its tiles; never handed to a browser (B8)."""

    kind: DisplayKind
    endpoint: str
    version: str
    layer: str | None = None
    style: str | None = None
    format: str | None = None
    tile_matrix_set: str | None = None
    legend: str | None = None
    bounds: Bounds | None = None
    min_zoom: int | None = None
    max_zoom: int | None = None
    #: GetFeatureInfo of a ``map_wms`` block (A13): the address of the query, the ``QUERY_LAYERS`` and the ``INFO_FORMAT``;
    #: all three or none. Not part of ``version``; never handed to a browser (B8).
    info_endpoint: str | None = None
    info_layers: str | None = None
    info_format: str | None = None
    #: Whether the licences of the entry allow a copy of the data from EarthX (``DisplayGrant.export``, K1 and K2): the
    #: download of a raster block (A27). Worked out for each request from the licence, like the tier.
    export: bool = False


class TileRequest(Protocol):
    """How to ask a source for one tile of a block, ``size`` pixels square, in EPSG:3857, for one image of a box in
    EPSG:3857 (``None`` where the source draws only tiles), and for its legend."""

    def tile(self, block: BlockAddress, tile: Tile, size: int) -> str: ...

    def image(self, block: BlockAddress, box: Bounds, width: int, height: int) -> str | None: ...

    def legend(self, block: BlockAddress) -> str | None: ...

    def info(self, block: BlockAddress, tile: Tile, i: int, j: int, size: int, count: int) -> str | None: ...


# The query of an address, read and written here: ``urllib`` is ``gateway``'s alone (KLAERUNGEN B8).
_SAFE = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~,:/")
_HEX = frozenset(b"0123456789abcdefABCDEF")


def quote_value(text: str) -> str:
    """A value of a query, percent-encoded as UTF-8; ``,``, ``:`` and ``/`` stay (lists of layers, codes of a CRS, media types)."""
    return "".join(chr(b) if b in _SAFE else f"%{b:02X}" for b in text.encode("utf-8"))


def unquote_value(text: str) -> str:
    """A value of a query as it was meant: ``+`` a space, ``%XX`` a byte of UTF-8."""
    raw, out, i = text.replace("+", " ").encode("utf-8"), bytearray(), 0
    while i < len(raw):
        if raw[i] == 0x25 and i + 2 < len(raw) and raw[i + 1] in _HEX and raw[i + 2] in _HEX:
            out.append(int(raw[i + 1:i + 3], 16))
            i += 3
        else:
            out.append(raw[i])
            i += 1
    return out.decode("utf-8", "replace")


def split_query(url: str) -> tuple[str, list[tuple[str, str]]]:
    """An address without fragment as its part before ``?`` and its pairs, each as written (not decoded)."""
    base, _, query = url.split("#", 1)[0].partition("?")
    pairs = [(key, value) for key, _, value in (part.partition("=") for part in query.split("&")) if key]
    return base, pairs


def with_query(base: str, pairs: Sequence[tuple[str, str]], values: Mapping[str, str] | None = None) -> str:
    """``base`` with the pairs as written, then ``values`` encoded (:func:`quote_value`)."""
    parts = [f"{key}={value}" for key, value in pairs]
    parts += [f"{key}={quote_value(value)}" for key, value in (values or {}).items()]
    return f"{base}?{'&'.join(parts)}" if parts else base


class WmsRequest:
    """A ``GetMap`` of a block ``map_wms``: its ``endpoint`` names the address with ``SERVICE``, ``VERSION``,
    ``REQUEST`` and ``CRS`` (1.3.0) or ``SRS`` (1.1.1); the tile adds layer, style, format, size and the box in metres
    of EPSG:3857, whose axes are east and north in either version."""

    def tile(self, block: BlockAddress, tile: Tile, size: int) -> str:
        return self.image(block, tile_bounds_3857(tile), size, size)

    @staticmethod
    def _map(block: BlockAddress, box: Bounds, width: int, height: int) -> dict[str, str]:
        west, south, east, north = box
        return {
            "LAYERS": block.layer or "",
            "STYLES": block.style or "",
            "FORMAT": block.format or "image/png",
            "TRANSPARENT": "FALSE" if block.format == "image/jpeg" else "TRUE",
            "WIDTH": str(width),
            "HEIGHT": str(height),
            "BBOX": f"{west:.4f},{south:.4f},{east:.4f},{north:.4f}",
        }

    def image(self, block: BlockAddress, box: Bounds, width: int, height: int) -> str:
        base, pairs = split_query(block.endpoint)
        return with_query(base, pairs, self._map(block, box, width, height))

    def info(self, block: BlockAddress, tile: Tile, i: int, j: int, size: int, count: int) -> str | None:
        """``GetFeatureInfo`` for the pixel (``i``, ``j``) of ``tile``: the map request that drew it (WMS 1.3.0 7.4.3.3:
        all of ``GetMap`` but ``VERSION`` and ``REQUEST``), ``QUERY_LAYERS``, ``INFO_FORMAT``, ``FEATURE_COUNT``, the
        pixel as ``I``/``J`` (1.3.0) or ``X``/``Y`` (1.1.1, by the ``VERSION`` of the address) and the one value of
        ``EXCEPTIONS`` both versions define for the query: ``XML`` (1.3.0 7.4.3.8) or ``application/vnd.ogc.se_xml``
        (1.1.1 7.3.3.9). ``None`` for a block without a query or a pixel outside the tile."""
        if block.info_endpoint is None or block.info_layers is None or block.info_format is None:
            return None
        if not (0 <= i < size and 0 <= j < size):
            return None
        base, pairs = split_query(block.info_endpoint)
        version = next((unquote_value(value) for key, value in pairs if key.lower() == "version"), "")
        new = version.startswith("1.3")
        values = self._map(block, tile_bounds_3857(tile), size, size)
        values.update({
            "QUERY_LAYERS": block.info_layers,
            "INFO_FORMAT": block.info_format,
            "FEATURE_COUNT": str(count),
            "I" if new else "X": str(i),
            "J" if new else "Y": str(j),
            "EXCEPTIONS": "XML" if new else "application/vnd.ogc.se_xml",
        })
        return with_query(base, pairs, values)

    def legend(self, block: BlockAddress) -> str | None:
        return block.legend if block.legend and block.legend != "style" else None


class WmtsRequest:
    """A tile of a block ``map_wmts``: its ``endpoint`` is the template of the source with ``{z}`` (``{zz}`` where the
    matrices are named with two digits), ``{x}`` (column) and ``{y}`` (row) of a Web Mercator matrix set of 256 px
    tiles; the probe filled in everything else. ``size`` is that of the set."""

    def tile(self, block: BlockAddress, tile: Tile, size: int) -> str:
        return (block.endpoint.replace("{zz}", f"{tile.z:02d}").replace("{z}", str(tile.z))
                .replace("{x}", str(tile.x)).replace("{y}", str(tile.y)))

    def image(self, block: BlockAddress, box: Bounds, width: int, height: int) -> None:
        return None

    def legend(self, block: BlockAddress) -> str | None:
        return block.legend if block.legend and block.legend != "style" else None

    def info(self, block: BlockAddress, tile: Tile, i: int, j: int, size: int, count: int) -> None:
        return None


#: Per kind of block, how its tiles are asked for (A3); A9 adds ``map_ogcapi``.
TILE_REQUESTS: dict[DisplayKind, TileRequest] = {
    DisplayKind.MAP_WMS: WmsRequest(),
    DisplayKind.MAP_WMTS: WmtsRequest(),
}


@dataclass(frozen=True, slots=True)
class CheckTiles:
    """The tiles of one check: ``inside`` at the centre and two corners, ``outside`` far away, and ``deep`` the 3 × 3
    tiles of the sample per further zoom level with the place outside at the highest of them."""

    zoom: int
    inside: tuple[Tile, ...]
    outside: Tile
    deep: tuple[tuple[Tile, ...], ...] = ()
    deep_outside: Tile | None = None


def _x(lon: float, n: int) -> int:
    return min(n - 1, max(0, int((lon + 180.0) / 360.0 * n)))


def _y(lat: float, n: int) -> int:
    lat = max(-MAX_LAT, min(MAX_LAT, lat))
    value = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0
    return min(n - 1, max(0, int(value * n)))


def _tile(lon: float, lat: float, z: int) -> Tile:
    n = 2**z
    return Tile(z, _x(lon, n), _y(lat, n))


def tile_bounds_3857(tile: Tile) -> Bounds:
    """West, south, east and north of a tile in EPSG:3857 metres (the ``BBOX`` of a WMS 1.3.0 GetMap in 3857)."""
    size = 2 * _HALF_WORLD / 2**tile.z
    west = -_HALF_WORLD + tile.x * size
    north = _HALF_WORLD - tile.y * size
    return west, north - size, west + size, north


def _wrap(lon: float) -> float:
    return (lon + 180.0) % 360.0 - 180.0


def _width(bounds: Bounds) -> float:
    """Degrees of longitude from west to east; an extent across the antimeridian has west > east (OGC, STAC)."""
    return (bounds[2] - bounds[0]) % 360.0 or (360.0 if bounds[2] != bounds[0] else 0.0)


def _centre(bounds: Bounds) -> tuple[float, float]:
    return _wrap(bounds[0] + _width(bounds) / 2), (bounds[1] + bounds[3]) / 2


def _overlap(west: float, width: float, other_west: float, other_width: float) -> bool:
    """Whether two ranges of longitude meet, on the circle."""
    return (other_west - west) % 360.0 <= width or (west - other_west) % 360.0 <= other_width


def _meets(lon_range: tuple[float, float], lat_range: tuple[float, float], bounds: Bounds, margin: float) -> bool:
    """Whether a box of ``lon_range`` (west, width) and ``lat_range`` meets the extent widened by ``margin``."""
    if lat_range[1] < bounds[1] - margin or lat_range[0] > bounds[3] + margin:
        return False
    width = _width(bounds) + 2 * margin
    return width >= 360.0 or _overlap(bounds[0] - margin, width, *lon_range)


def _zoom(bounds: Bounds, low: int, high: int) -> int:
    """The least zoom at which the extent is at least 2 tiles wide (so below 4), within ``low``–``high``."""
    share = _width(bounds) / 360.0
    if share <= 0:
        return high
    return max(low, min(high, math.ceil(math.log2(2.0 / share))))


def _outside_place(bounds: Bounds, degrees: float) -> tuple[float, float] | None:
    """The antipode of the centre, else a place ``2 × degrees`` beyond an edge, outside the extent widened by
    ``degrees``; ``None`` where the extent leaves no such place (nearly the whole world)."""
    lon, lat = _centre(bounds)
    east = bounds[0] + _width(bounds)
    places = [
        (_wrap(lon + 180.0), -lat),
        (_wrap(east + 2 * degrees), lat),
        (_wrap(bounds[0] - 2 * degrees), lat),
        (lon, bounds[3] + 2 * degrees),
        (lon, bounds[1] - 2 * degrees),
    ]
    for place in places:
        if -MAX_LAT <= place[1] <= MAX_LAT and not _meets((place[0], 0.0), (place[1], place[1]), bounds, degrees):
            return place
    return None


def _tile_box(tile: Tile) -> tuple[tuple[float, float], tuple[float, float]]:
    """A tile as (west, width) of longitude and (south, north) of latitude."""
    n = 2**tile.z

    def lat(y: int) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))

    return (tile.x / n * 360.0 - 180.0, 360.0 / n), (lat(tile.y + 1), lat(tile.y))


def tile_meets(tile: Tile, bounds: Bounds) -> bool:
    """Whether a tile meets an extent in degrees (west > east across the antimeridian): a route asks the source only
    for tiles where the block shows something."""
    return _meets(*_tile_box(tile), bounds, 0.0)


def _outside_tile(place: tuple[float, float], z: int, bounds: Bounds, degrees: float) -> Tile | None:
    """The tile at ``place``, or ``None`` where it would still meet the widened extent (a block that stops below
    :data:`OUTSIDE_ZOOM`, whose tiles are too wide to leave the extent)."""
    tile = _tile(*place, z)
    return None if _meets(*_tile_box(tile), bounds, degrees) else tile


def _grid(lon: float, lat: float, z: int) -> tuple[Tile, ...]:
    centre, n = _tile(lon, lat, z), 2**z
    return tuple(dict.fromkeys(
        Tile(z, (centre.x + dx) % n, centre.y + dy)
        for dy in (-1, 0, 1)
        for dx in (-1, 0, 1)
        if 0 <= centre.y + dy < n
    ))


def check_tiles(
    bounds: Bounds, *, outside_degrees: float, min_zoom: int | None = None, max_zoom: int | None = None,
    deep: bool = False,
) -> CheckTiles | None:
    """The tiles to check a block with extent ``bounds`` (west, south, east, north in degrees; west > east across the
    antimeridian); ``None`` where there is no tile far enough outside (abort rule 14)."""
    low = ZOOMS[0] if min_zoom is None else min_zoom
    high = ZOOMS[1] if max_zoom is None else max_zoom
    place = _outside_place(bounds, outside_degrees)
    if place is None or low > high:
        return None
    z = _zoom(bounds, low, high)
    lon, lat = _centre(bounds)
    inside = tuple(dict.fromkeys((_tile(lon, lat, z), _tile(bounds[0], bounds[1], z), _tile(bounds[2], bounds[3], z))))
    outside = _outside_tile(place, min(high, max(z, OUTSIDE_ZOOM)), bounds, outside_degrees)
    if outside is None:
        return None
    if not deep:
        return CheckTiles(z, inside, outside)
    levels = [level for level in (z + 1, z + 2) if level <= high] or [z]
    deep_outside = _outside_tile(place, min(high, max(levels[-1], OUTSIDE_ZOOM)), bounds, outside_degrees)
    if deep_outside is None:
        return None
    return CheckTiles(z, inside, outside, tuple(_grid(lon, lat, level) for level in levels), deep_outside)


#: The longer side of the overview in pixels (A3b, Otto 01.12.2026), and the most it may grow to so that it is not
#: coarser than the least zoom of the block: a service may draw nothing at a smaller scale.
OVERVIEW_PX = 512
OVERVIEW_MAX_PX = 1024
#: The fewest pixels a tile may have in the overview: below, a long strip of an extent tells nothing per tile.
OVERVIEW_MIN_CELL = 32


@dataclass(frozen=True, slots=True)
class Overview:
    """One image of the tiles ``x0``–``x0 + columns - 1`` and ``y0``–``y0 + rows - 1`` at ``zoom``, each drawn
    ``cell`` pixels square."""

    zoom: int
    x0: int
    y0: int
    columns: int
    rows: int
    cell: int

    @property
    def box(self) -> Bounds:
        """West, south, east and north in EPSG:3857 metres."""
        west, _, _, north = tile_bounds_3857(Tile(self.zoom, self.x0, self.y0))
        _, south, east, _ = tile_bounds_3857(Tile(self.zoom, self.x0 + self.columns - 1, self.y0 + self.rows - 1))
        return west, south, east, north

    def tiles(self) -> list[Tile]:
        return [Tile(self.zoom, self.x0 + c, self.y0 + r) for r in range(self.rows) for c in range(self.columns)]


def overview(bounds: Bounds, zoom: int, min_zoom: int | None = None) -> Overview | None:
    """The overview of an extent at the zoom of its check, about :data:`OVERVIEW_PX` on its longer side; ``None``
    across the antimeridian, where it would have to be larger than :data:`OVERVIEW_MAX_PX`, or where a tile would get
    fewer than :data:`OVERVIEW_MIN_CELL` pixels."""
    if bounds[0] > bounds[2]:
        return None
    n = 2**zoom
    x0, y0 = _x(bounds[0], n), _y(bounds[3], n)
    columns, rows = _x(bounds[2], n) - x0 + 1, _y(bounds[1], n) - y0 + 1
    longest = max(columns, rows)
    cell = OVERVIEW_PX // longest
    if min_zoom is not None and zoom > min_zoom:
        cell = max(cell, math.ceil(256 / 2 ** (zoom - min_zoom)))
    elif min_zoom is not None:
        cell = 256
    if cell < OVERVIEW_MIN_CELL or cell * longest > OVERVIEW_MAX_PX:
        return None
    return Overview(zoom, x0, y0, columns, rows, cell)


def _intersects(a: Bounds, b: Bounds) -> bool:
    return _meets((b[0], _width(b)), (b[1], b[3]), a, 0.0)


def check_bounds(
    footprint: Bounds | None, extent_basis: str | None, block: Bounds | None, regions: Sequence[Bounds]
) -> Bounds | None:
    """The extent a block is checked against (adr/0039 §8.4, F11 = 1): the entry's own footprint where it has one
    (``extent_basis`` ``source`` or ``place``; ``None`` stands for ``source``, migration 032); else the extent of the
    source (the block's, from its capabilities or file header) where the entry's regions meet it. ``None``: neither,
    or they do not meet; the block waits."""
    if footprint is not None and extent_basis in (None, "source", "place"):
        return footprint
    if block is None or not regions or not any(_intersects(block, region) for region in regions):
        return None
    return block


#: Abort rule 14, part 2 (adr/0039 §8.5): the extent of a source more than this many times that of the entry.
MISMATCH_FACTOR = 10.0
#: The least area an entry's footprint counts with, in square degrees at the equator (about 11 km × 11 km): a point or
#: a line of a footprint would make every service ten times larger.
MISMATCH_FLOOR = 0.01


def _area(bounds: Bounds) -> float:
    """Square degrees, shrunk by the cosine of the middle latitude, so that boxes far north compare fairly."""
    return _width(bounds) * (bounds[3] - bounds[1]) * math.cos(math.radians((bounds[1] + bounds[3]) / 2))


def extent_mismatch(source: Bounds | None, footprint: Bounds | None, extent_basis: str | None) -> bool:
    """Whether the extent a source names for a block is more than :data:`MISMATCH_FACTOR` times the entry's own
    footprint (``extent_basis`` ``source``, ``place`` or empty), abort rule 14 part 2 (Otto, F1 = 1, 30.11.2026). Without
    either, or with a footprint of the publisher or the catalogue, it is no mismatch: the check then goes by the regions
    (:func:`check_bounds`)."""
    if source is None or footprint is None or extent_basis not in (None, "source", "place"):
        return False
    return _area(source) > MISMATCH_FACTOR * max(_area(footprint), MISMATCH_FLOOR)


def accept_image(status: int, content_type: str | None, body: bytes, *, max_bytes: int) -> str | None:
    """Why an answer is no tile of the source, as a code; ``None`` where it is one: status ``200``, an image type of
    :data:`IMAGE_TYPES` in the header, at most ``max_bytes``, and first bytes that fit the type."""
    if status != 200:
        return f"http_{status}"
    if len(body) > max_bytes:
        return "too_large"
    kind = (content_type or "").split(";", 1)[0].strip().lower()
    if kind not in IMAGE_TYPES:
        return "not_image"
    if not body.startswith(IMAGE_TYPES[kind]) or (kind == "image/webp" and body[8:12] != b"WEBP"):
        return "bad_signature"
    return None
