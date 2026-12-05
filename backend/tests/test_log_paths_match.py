"""M6-16 E1: one rule for a path in a log line, in two places that must not drift apart.

`earthx.logging.PATH_RULES` masks the paths of every HTTP process (`RequestIdMiddleware`); the snippet `redacted` of
`deploy/proxy/Caddyfile` masks the proxy's access log with the same pairs, applied by Go's `regexp`. Both run on the
list `deploy/proxy/log-paths.txt`, which `deploy/proxy/check.sh` also asks the real proxy for (plan
`docs/plans/m6/m6-16-logs-ohne-kennungen.md` §3.1). The Caddy side is read here as text and run with Python's `re`;
that is why every pattern stays in what both engines read alike.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest

from earthx.logging import PATH_RULES, loggable_path

REPO = Path(__file__).resolve().parents[2]
CADDYFILE = REPO / "deploy" / "proxy" / "Caddyfile"
LIST = REPO / "deploy" / "proxy" / "log-paths.txt"

_CADDY_RULE = re.compile(r"^\s*request>uri regexp `([^`]*)` `([^`]*)`\s*$")
_GO_GROUP = re.compile(r"\$\{(\d+)\}")


def _pairs() -> list[tuple[str, str]]:
    rows = []
    for line in LIST.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        path, logged = line.split("\t")
        rows.append((path, logged))
    return rows


def _caddy_rules() -> list[tuple[str, str]]:
    snippet = CADDYFILE.read_text(encoding="utf-8").split("(redacted) {", 1)[1].split("\n}\n", 1)[0]
    return [(m.group(1), m.group(2)) for m in map(_CADDY_RULE.match, snippet.splitlines()) if m]


def _as_caddy(path: str) -> str:
    for pattern, replacement in _caddy_rules():
        path = re.sub(pattern, _GO_GROUP.sub(r"\\g<\1>", replacement), path)
    return path


PAIRS = _pairs()


def test_the_caddyfile_applies_the_rules_of_the_backend_word_for_word_and_in_order() -> None:
    assert _caddy_rules() == list(PATH_RULES)


def test_the_query_is_cut_before_the_rules_run() -> None:
    snippet = CADDYFILE.read_text(encoding="utf-8").split("(redacted) {", 1)[1]
    uri_lines = [line.strip() for line in snippet.splitlines() if line.strip().startswith("request>uri")]
    assert uri_lines[0] == r"request>uri regexp \?.*$ ?"


@pytest.mark.parametrize(("pattern", "replacement"), PATH_RULES, ids=[p for p, _ in PATH_RULES])
def test_every_rule_is_read_alike_by_go_and_python(pattern: str, replacement: str) -> None:
    """No look-around and no back-reference (RE2 has neither); groups in the replacement as Go writes them."""
    assert not re.search(r"\(\?[=!<]|\(\?P|\\[1-9]", pattern)
    assert "`" not in pattern + replacement
    assert re.fullmatch(r"(?:[^$]|\$\{\d+\})*", replacement)
    re.compile(pattern)


@pytest.mark.parametrize(("path", "logged"), PAIRS, ids=[p for p, _ in PAIRS])
def test_both_write_the_line_of_the_list(path: str, logged: str) -> None:
    assert loggable_path(path) == logged
    assert _as_caddy(path) == logged


def test_no_line_of_the_list_keeps_a_canary() -> None:
    assert sum("FANGWERT" in path.upper() for path, _ in PAIRS) >= 30
    assert not [logged for _, logged in PAIRS if "FANGWERT" in logged.upper()]


@pytest.mark.parametrize(
    ("path", "logged"),
    [
        ("/collections/ds-1/items//FANGWERT/tiles/WebMercatorQuad/3/1/2", "/collections/ds-1/items/{itemID}/tiles/WebMercatorQuad/3/{x}/{y}"),
        ("/tiler/collections/ds-1/items/FANGWERT/info", "/tiler/collections/ds-1/items/{itemID}/info"),
        ("/collections/ds-1/items/FANGWERT/tiles/WebMercatorQuad/3/1", "/collections/ds-1/items/{itemID}/tiles/WebMercatorQuad/3/{x}/{y}"),
        ("/collections/ds-1/items/FANGWERT/point/", "/collections/ds-1/items/{itemID}/point/"),
        ("/collections/ds-1/items/FANGWERT/point/not,a,point", "/collections/ds-1/items/{itemID}/point/{lon},{lat}"),
        ("/collections/ds-1/mosaic//FANGWERT/tiles/WebMercatorQuad/3/1/2", "/collections/ds-1/mosaic/{selectionID}/tiles/WebMercatorQuad/3/{x}/{y}"),
        ("/collections/ds-1/mosaic/FANGWERT", "/collections/ds-1/mosaic/{selectionID}"),
        ("/collections/ds-1/overview/FANGWERT/WebMercatorQuad/tilejson.json", "/collections/ds-1/overview/{selectionID}/WebMercatorQuad/tilejson.json"),
        ("/collections/ds-1/items", "/collections/ds-1/items"),
        ("/collections/ds-1/items/", "/collections/ds-1/items/"),
        ("/", "/"),
    ],
)  # fmt: skip
def test_odd_paths_lose_their_identifiers_too(path: str, logged: str) -> None:
    assert loggable_path(path) == logged
    assert _as_caddy(path) == logged


def test_a_very_long_path_takes_no_time() -> None:
    """A path of 64 kB, as a client may send, must not make a pattern read it again from every position."""
    paths = ["/" + "a" * 65536, "/items/" + "a/" * 32768, "/tiles/" + "1/" * 32768, "/listed/x/info" + "/1" * 32768]
    started = time.monotonic()
    for path in paths:
        loggable_path(path)
    assert time.monotonic() - started < 2


def _routes_with_parameters() -> set[str]:
    from earthx.api.main import app as api
    from earthx.api.tiler import app as tiler
    from earthx.discovery.main import app as harvester
    from earthx.jobs.main import app as worker

    return {path for app in (api, tiler, worker, harvester) for path in app.openapi()["paths"] if "{" in path}


def test_every_route_with_a_parameter_has_a_path_in_the_list() -> None:
    """A new route with an identifier fails here until the list, and so the rule, covers it."""
    paths = [path for path, _ in PAIRS]
    missing = []
    for route in sorted(_routes_with_parameters()):
        pattern = re.compile("^" + re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(route)) + "$")
        if not any(pattern.match(path) for path in paths):
            missing.append(route)
    assert not missing
