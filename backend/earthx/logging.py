"""Structured JSON logging for the target architecture (architekturplan.md 12.4).

Every process logs one JSON object per line, tagged with the request ID of
whatever request is currently being handled. Geometries never reach a log
line with their exact coordinates (projektplan.md 7 Punkt 6): callers pass
them through :func:`summarize_geometry` first, which reduces even a
malformed geometry to a coarse bounding box, never the raw points.

Every HTTP process wires :func:`configure_logging` and :class:`RequestIdMiddleware`
in at startup (M3-16, `plans/m3/m3-02-konformitaetsbericht.md` K-01/K-02) and starts
uvicorn with ``--no-access-log``: uvicorn's own access log writes the raw query
string, the one place an AOI (``bbox``/``intersects``) would otherwise reach a log
line untouched. :class:`RequestIdMiddleware` is this process's access log instead —
one line per request, method/path/status/duration, never the query string.
"""

from __future__ import annotations

import json
import logging
import math
import re
import sys
import time
import uuid
from contextvars import ContextVar, Token
from datetime import datetime, timezone
from typing import Any

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "x-request-id"

# An incoming request ID is only trusted if it has the shape of our own (`uuid4().hex`, M6-16 L5 = 1): nothing a
# caller writes there, a name or any other text of its own, reaches a log line. Anything else is replaced, not rejected.
_VALID_REQUEST_ID = re.compile(r"^[0-9a-f]{32}$")

#: M6-16: how a path reaches a log line, as ``(pattern, replacement)`` in the order they apply. The proxy's access log
#: (``deploy/proxy/Caddyfile``, snippet ``redacted``) applies the same pairs, word for word, with Go's ``regexp``;
#: ``backend/tests/test_log_paths_match.py`` keeps both the same and runs them on ``deploy/proxy/log-paths.txt``. So
#: each pattern stays in what Go and Python read alike (no look-around, no back-reference) and each replacement names
#: its groups as Go does, ``${1}``. Whatever stands in a replaced segment, a valid identifier or not, is replaced, and
#: through any number of slashes in front of it; anywhere in the path, so a prefix such as a ``root_path`` does not hide
#: it.
PATH_RULES: tuple[tuple[str, str], ...] = (
    # A3, A13, A4: the tile, click, legend, vector tile and style of a listed entry name the entry and the place.
    (r"(/listed/)/*[^/]+(/info)(?:/.*)?$", "${1}{listedID}${2}/{z}/{x}/{y}/{i}/{j}"),
    (r"(/listed/)/*[^/]+(/legend)", "${1}{listedID}${2}"),
    (r"(/listed/)/*[^/]+(/map)(?:/[^/]*){0,3}", "${1}{listedID}${2}/{z}/{x}/{y}"),
    (r"(/listed/)/*[^/]+(/style)", "${1}{listedID}${2}"),
    (r"(/listed/)/*[^/]+(/vector)(?:/[^/]*){0,3}", "${1}{listedID}${2}/{z}/{x}/{y}.mvt"),
    # A14b: the tile and TileJSON of a listed entry's raster file, in the tiler. A tile first; the second rule takes
    # what is left (the TileJSON) and passes over a path the first already replaced.
    (r"(/rasters/)/*[^/]+/[0-9]+(?:/[^/]*){0,2}", "${1}{listedID}/{z}/{x}/{y}.png"),
    (r"(/rasters/)/*[^/{][^/]*", "${1}{listedID}"),
    # A21a: the tile of a boundary set; set and stand are no identifier, column and row are a place.
    (r"(/boundaries/+[^/]+/+[^/]+)(?:/[^/]*){0,3}", "${1}/{z}/{x}/{y}.mvt"),
    # M4-19e, UI-01e, M4-08b F6: a permalink, a bundle and a job are each the way to an order or a result (rights,
    # adr/0043 §10). Creating one has no segment after the collection, so nothing is replaced there.
    (r"(/processing/permalinks/)/*[^/]+", "${1}{permalinkID}"),
    (r"(/processing/bundles/)/*[^/]+", "${1}{bundleID}"),
    (r"(/processing/jobs/)/*[^/]+", "${1}{jobID}"),
    # M4-13c-5: the `result_id` of the tiler is the way to a result's tiles. The `results` after a job
    # (`/processing/jobs/{jobID}/results/result.tif`) is followed by the name of a file, not an identifier.
    (r"(^|[^}])(/results/)/*[^/]+", "${1}${2}{resultID}"),
    # M6-16 E1: a scene, in the tiler and in the STAC API, tells which place someone looks at.
    (r"(/items/)/*[^/]+", "${1}{itemID}"),
    # M6-16 E1: a selection's id is a hash over its scenes, which can be listed and so recomputed. `overview` has the
    # literal routes `tiles` and `footprints`, which only a selection is followed by `/tiles/` or a `tilejson.json`.
    (r"(/mosaic/)/*[^/]+", "${1}{selectionID}"),
    (r"(/overview/)/*[^/]+(/tiles/|/[^/]+/tilejson\.json)", "${1}{selectionID}${2}"),
    # M6-16 E1: the point of a click is a place; so are the column and row of a tile. Matrix set and zoom stay.
    (r"(/point/)/*[^/]+", "${1}{lon},{lat}"),
    (r"(/tiles/[^/]+/[^/]+/)[^/]+(/[^/.@]+)?", "${1}{x}/{y}"),
)

_GO_GROUP = re.compile(r"\$\{(\d+)\}")
_PATH_RULES = tuple(
    (re.compile(pattern), _GO_GROUP.sub(r"\\g<\1>", replacement)) for pattern, replacement in PATH_RULES
)


def loggable_path(path: str | None) -> str | None:
    """``path`` as the access log writes it: every identifier that is a right (job, result, permalink, bundle) or tells
    a place (scene, selection, listed entry, tile column and row, point) replaced by a placeholder such as ``{jobID}``,
    ``{itemID}`` or ``{x}/{y}`` (:data:`PATH_RULES`); dataset, matrix set and zoom stay."""
    if not path:
        return path
    for pattern, replacement in _PATH_RULES:
        path = pattern.sub(replacement, path)
    return path


# Coarse on purpose: a populated grid cell this size hides where inside it a
# point, polygon vertex, or bbox edge actually was.
_COORDINATE_PRECISION = 0

_REQUEST_ID: ContextVar[str | None] = ContextVar("earthx_request_id", default=None)
_RESERVED_LOG_RECORD_ATTRS = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {"message"}


def get_request_id() -> str | None:
    """The request ID of the request currently being handled, if any."""
    return _REQUEST_ID.get()


def bind_request_id(request_id: str) -> Token[str | None]:
    """Bind a request ID to the current context; returns a token for reset."""
    return _REQUEST_ID.set(request_id)


def reset_request_id(token: Token[str | None]) -> None:
    _REQUEST_ID.reset(token)


def new_request_id() -> str:
    return uuid.uuid4().hex


# NM4-57: GDAL writes the address of the file it could not read into its own message ("HTTP response code
# on <url>", "'/vsicurl/<url>' not recognized"), and rasterio passes that on to the logging module, as it
# puts the same text into the exception that carries it to a traceback. For a source with signed URLs
# (Planetary Computer) the address holds the token; for a job result (M4-13c-5) the `result_id`, the id of
# the tiler's key and a signature good for 15 minutes. So every address leaves a log line, wherever it
# stands: a URL with any scheme, and a GDAL path such as `/vsicurl/…` or `/vsis3/…` (but not `/vsimem/`, a
# name in memory). The formatter does this for the whole process, not a filter for one logger or thread.
ADDRESS_PLACEHOLDER = "<address>"
# The last character of an address is none of the marks that end a sentence or close a quotation. The scheme is
# anchored (no letter before it) and short: without that, a long run of letters, such as a request path of 64 kB,
# is read to its end from every position and takes seconds.
_ADDRESS = re.compile(
    r"(?:/vsi(?!mem/)[A-Za-z0-9_]*/|(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]{0,31}://)"
    r"[^\s'\"<>]*[^\s'\"<>.,;:)\]]|/vsi(?!mem/)[A-Za-z0-9_]*/"
)
# What stays after the addresses: a query that stands without its URL, and the `result_id` in a path.
_SIGNED_QUERY = re.compile(r"((?:X-Amz|X-Goog)-[A-Za-z0-9-]+|sig|access_token)=[A-Za-z0-9%._~+/=-]*")
_RESULT_ID_IN_TEXT = re.compile(r"(/results/)[A-Za-z0-9_-]{22}(?![A-Za-z0-9_-])")


def hide_addresses(text: str) -> str:
    """``text`` with every address replaced by ``<address>``, and the parts of a signed query that open a file."""
    if "/" not in text and "=" not in text:
        return text
    text = _ADDRESS.sub(ADDRESS_PLACEHOLDER, text)
    return _RESULT_ID_IN_TEXT.sub(r"\1{resultID}", _SIGNED_QUERY.sub(r"\1=<hidden>", text))


class JsonFormatter(logging.Formatter):
    """Renders each log record as one JSON object, one per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": hide_addresses(record.getMessage()),
            "request_id": get_request_id(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED_LOG_RECORD_ATTRS and key not in payload:
                payload[key] = hide_addresses(value) if isinstance(value, str) else value
        if record.exc_info:
            payload["exc_info"] = hide_addresses(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


# M3-16: both HTTP client libraries `gateway` may use (`architekturplan.md` Nachtrag
# 19.09.2026 to B8) log their own "HTTP Request: <method> <url> ..." line at INFO —
# the *full* URL, query string included, which is exactly where an AOI travels
# (`bbox`/`intersects`) on a coverage or federated-search call `gateway` makes
# upstream. Turning the root logger to INFO (below) would otherwise make that line
# start reaching stdout on its own, bypassing `gateway.client`'s own careful line
# (a query-string hash, never the string itself). Raised to WARNING, not silenced
# outright, so a real connection error from either still surfaces.
# M4-06 (adr/0015 §9.2): `botocore` and `urllib3`, the object store's client, write
# the access key id, the canonical request and the signature of a signed URL at
# DEBUG (measured, §3.2) — the same treatment.
_URL_LOGGING_LIBRARIES = ("httpx", "httpx2", "botocore", "urllib3")


#: Filters every line of :func:`configure_logging` passes, kept for its later calls (:func:`drop_records`).
_RECORD_FILTERS: list[logging.Filter] = []


def drop_records(record_filter: logging.Filter) -> None:
    """Put ``record_filter`` on the handler of :func:`configure_logging`, now and after any later call; it decides
    which lines are written at all (M5-47 H21: one fixed warning of GDAL)."""
    if record_filter not in _RECORD_FILTERS:
        _RECORD_FILTERS.append(record_filter)
    for handler in logging.getLogger().handlers:
        handler.addFilter(record_filter)


def configure_logging(level: int = logging.INFO) -> None:
    """Configure the root logger to emit one JSON object per line to stdout.

    Idempotent: safe to call once per process startup even if a process
    type calls it more than once (no duplicated handlers). Every line it
    writes leaves the addresses GDAL and its libraries name out
    (:func:`hide_addresses`); the worker's child process, which starts without
    the supervisor's configuration, calls it too.
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    for record_filter in _RECORD_FILTERS:
        handler.addFilter(record_filter)
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers = [handler]
    for name in _URL_LOGGING_LIBRARIES:
        logging.getLogger(name).setLevel(max(level, logging.WARNING))
    _disable_uvicorn_access_log()
    _hide_addresses_in_uvicorn()


def _disable_uvicorn_access_log() -> None:
    """The same two lines uvicorn's own ``--no-access-log`` (``access_log=False``)
    runs (``uvicorn.config.Config.configure_logging``) — done here too, in code,
    so the guarantee holds whether or not a process is actually started with that
    flag (review of M3-16, PR #85: a local run following the README must be just
    as safe). ``uvicorn.access`` writes the full request line, query string
    included; it never reaches the root logger's own handler either way, because
    uvicorn gives it its own handler and turns ``propagate`` off — before this
    module is even imported (``Config.__init__`` runs uvicorn's own
    ``configure_logging()`` first; ``Config.load()`` only imports the ASGI app,
    and this call, afterwards), so this has to touch the same logger object
    uvicorn's own flag would, not the root logger.
    """
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers = []
    access_logger.propagate = False


class _HideAddresses(logging.Filter):
    """Takes the addresses out of the traceback of a record on its way to a handler whose formatter is not ours.

    Only the traceback: uvicorn's own message carries the address it listens on, which is meant to be read.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info:
            # `Formatter.format` keeps the text it finds here instead of formatting the exception again.
            record.exc_text = hide_addresses(logging.Formatter().formatException(record.exc_info))
        return True


def _hide_addresses_in_uvicorn() -> None:
    """Put :class:`_HideAddresses` on the handler uvicorn writes its own lines with.

    That handler prints plain text to stderr, past the formatter of :func:`configure_logging`; an unhandled
    error from a read ("Exception in ASGI application") would carry the address GDAL names in its message
    out of the process untouched (NM4-57). Uvicorn sets the handler up before it imports the app, so it is
    there when this runs.
    """
    for name in ("uvicorn", "uvicorn.error"):
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(entry, _HideAddresses) for entry in handler.filters):
                handler.addFilter(_HideAddresses())


class RequestIdMiddleware:
    """ASGI middleware: binds a request ID and writes the process's access log.

    Takes the ``X-Request-ID`` of an incoming request if present, otherwise
    generates one, makes it available to every log line written while
    handling the request (via :func:`get_request_id`), and echoes it back in
    the response header. Once the request is done, it writes exactly one
    access-log line — method, path, status, duration — and never the query
    string (K-01/K-02, `CLAUDE.md` "Unverrückbar"): ``scope["path"]`` never
    carries one (ASGI keeps it in the separate ``scope["query_string"]``,
    which this never reads), so an AOI travelling as ``bbox``/``intersects``
    never reaches this line whether or not it also reaches this process's own
    log lines through :func:`summarize_geometry`.

    Each HTTP process is expected to disable its own server's built-in access
    log (uvicorn's ``--no-access-log``) and rely on this line instead — that
    one already writes the full request line, query string included.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._logger = logging.getLogger("earthx.request")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER)
        request_id = incoming if incoming and _VALID_REQUEST_ID.match(incoming) else new_request_id()
        token = bind_request_id(request_id)
        status_code: int | None = None
        started_at = time.monotonic()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.encode(), request_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            self._logger.info(
                "request handled",
                extra={
                    "method": scope.get("method"),
                    "path": loggable_path(scope.get("path")),
                    "status": status_code,
                    "duration_ms": round((time.monotonic() - started_at) * 1000, 1),
                },
            )
            reset_request_id(token)


def summarize_geometry(geometry: Any) -> dict[str, Any]:
    """Reduce a GeoJSON geometry to a coarse bounding box, safe to log.

    Never returns exact coordinates, whether ``geometry`` is a valid GeoJSON
    geometry, malformed, or not a geometry at all — this never raises.
    """
    try:
        lons: list[float] = []
        lats: list[float] = []
        _collect_lon_lat(geometry, lons, lats)
    except Exception:
        return {"geometry": "invalid"}
    if not lons or not lats:
        return {"geometry": "invalid"}
    return {
        "geometry_type": geometry.get("type") if isinstance(geometry, dict) else None,
        "geometry_bbox": [
            _floor(min(lons)),
            _floor(min(lats)),
            _ceil(max(lons)),
            _ceil(max(lats)),
        ],
    }


def _floor(value: float) -> float:
    factor = 10**_COORDINATE_PRECISION
    return math.floor(value * factor) / factor


def _ceil(value: float) -> float:
    factor = 10**_COORDINATE_PRECISION
    return math.ceil(value * factor) / factor


def _collect_lon_lat(node: Any, lons: list[float], lats: list[float]) -> None:
    """Walk a GeoJSON geometry (or GeometryCollection) for coordinate pairs."""
    if isinstance(node, dict):
        if "geometries" in node:  # GeometryCollection
            for sub in node["geometries"]:
                _collect_lon_lat(sub, lons, lats)
            return
        _collect_lon_lat(node.get("coordinates"), lons, lats)
        return
    if not isinstance(node, (list, tuple)):
        return
    if len(node) >= 2 and all(_is_number(v) for v in node[:2]):
        lons.append(float(node[0]))
        lats.append(float(node[1]))
        return
    for item in node:
        _collect_lon_lat(item, lons, lats)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
