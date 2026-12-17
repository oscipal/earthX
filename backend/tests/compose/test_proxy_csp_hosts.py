"""The hosts the frontend loads from in the browser, against the CSP of the proxy (M6-12 Z13).

The CSP of deploy/proxy/Caddyfile is enforced on the app pages (M6-18); a host missing from it breaks the map without
an error anyone sees on the server. The hosts come from the string literals of frontend/src (the basemaps, the relief,
the styles with their glyphs and sprites) and from the catalog: the page fetches the originals of a dataset with
`access.cors: true` from its asset hosts itself (originalsRun.ts, originalsZip.ts), so those are in connect-src too. A
new external host fails here until the CSP names it. Images may come from any https host (img-src https:, M6-12
§6.1a), which covers the tile hosts as well. A host the source only links to stands in
deploy/proxy/csp-no-load-hosts.txt, which deploy/proxy/check.sh reads too.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from tests.compose.test_proxy import REPO, _csp

SRC = REPO / "frontend" / "src"
DATASETS = REPO / "backend" / "catalog" / "datasets"
NO_LOAD = REPO / "deploy" / "proxy" / "csp-no-load-hosts.txt"
HOST = re.compile(r"https?://([A-Za-z0-9.-]+)")
# A tile URL template: MapLibre draws it as an image, so the host also needs `img-src`.
TILE_TEMPLATE = re.compile(r"https?://([A-Za-z0-9.-]+)[^\s'\"`]*\{z\}")
# The CSP names the endpoint of the signed links by placeholder (M6-03 §2.5), not by host.
PLACEHOLDER = re.compile(r"\{\$[A-Z0-9_]+\}")


def source_files() -> list[Path]:
    return sorted(
        path
        for path in SRC.rglob("*")
        if path.suffix in {".ts", ".tsx"}
        and ".test." not in path.name
        and "fixtures" not in path.relative_to(SRC).parts
    )


def no_load_hosts(text: str) -> set[str]:
    return {line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")}


def hosts_of(texts: list[str], no_load: set[str]) -> tuple[set[str], set[str]]:
    """The hosts the source loads from, and those among them that serve tile templates."""
    joined = "\n".join(texts)
    loaded = set(HOST.findall(joined)) - no_load
    return loaded, set(TILE_TEMPLATE.findall(joined)) & loaded


def cors_asset_hosts(entries: list[dict]) -> set[str]:
    """The asset hosts of the datasets whose originals the page fetches itself (`access.cors: true`)."""
    return {
        host
        for entry in entries
        if (entry.get("access") or {}).get("cors") is True
        for host in (entry.get("source") or {}).get("asset_hosts") or []
    }


def csp_hosts(directive: list[str]) -> set[str]:
    return {m.group(1) for value in directive if (m := HOST.fullmatch(value))}


def problems(
    loaded: set[str], tiles: set[str], csp: dict[str, list[str]], cors: set[str] | frozenset[str] = frozenset()
) -> list[str]:
    connect, image = csp_hosts(csp["connect-src"]), csp_hosts(csp["img-src"])
    found = [f"{host}: not in connect-src" for host in sorted(loaded - connect)]
    found += [f"{host}: originals with cors, not in connect-src" for host in sorted(cors - connect - loaded)]
    if "https:" not in csp["img-src"]:
        found += [f"{host}: tile template, not in img-src" for host in sorted(tiles - image)]
    found += [
        f"{host}: in the CSP, but the frontend loads nothing from it"
        for host in sorted((connect | image) - loaded - cors)
    ]
    return found


def _current() -> tuple[set[str], set[str]]:
    texts = [path.read_text(encoding="utf-8") for path in source_files()]
    return hosts_of(texts, no_load_hosts(NO_LOAD.read_text(encoding="utf-8")))


def _cors() -> set[str]:
    return cors_asset_hosts([yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(DATASETS.glob("*.yaml"))])


def test_the_source_and_the_list_are_found() -> None:
    assert len(source_files()) > 100, "the source of the frontend is not where the test looks"
    loaded, tiles = _current()
    assert {"server.arcgisonline.com", "tiles.openfreemap.org", "s3.amazonaws.com"} <= loaded
    assert {"server.arcgisonline.com", "s3.amazonaws.com"} <= tiles


def test_the_catalog_has_datasets_with_cors() -> None:
    assert len(list(DATASETS.glob("*.yaml"))) > 5, "the catalog is not where the test looks"
    assert "e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com" in _cors()


def test_every_host_the_frontend_loads_from_is_in_the_csp() -> None:
    loaded, tiles = _current()
    assert problems(loaded, tiles, _csp(), _cors()) == []


def test_the_relief_host_is_in_the_csp() -> None:
    csp = _csp()
    assert "https://s3.amazonaws.com" in csp["connect-src"]
    assert "https:" in csp["img-src"]


def test_images_come_from_any_https_host_and_only_images() -> None:
    """M6-12 §6.1a: quicklooks, thumbnails and legends lie on the hosts of the sources (D14) and run no code."""
    csp = _csp()
    assert csp["img-src"] == ["'self'", "data:", "blob:", "https:"]
    assert [name for name, values in csp.items() if "https:" in values] == ["img-src"]


def test_the_map_may_fetch_the_quicklook_it_holds_as_a_data_url() -> None:
    """mapLayers.ts hands a quicklook to MapLibre as a data URL, which MapLibre fetches (frontend/e2e/csp-foreign-hosts.cjs)."""
    csp = _csp()
    assert "data:" in csp["connect-src"]
    assert "blob:" not in csp["connect-src"]


def test_the_endpoint_of_the_signed_links_stays_a_placeholder() -> None:
    csp = _csp()
    assert any(PLACEHOLDER.fullmatch(value) for value in csp["connect-src"])
    assert not csp_hosts([v for v in csp["img-src"] if PLACEHOLDER.fullmatch(v)])


def test_no_directive_opens_to_an_address_or_a_wildcard_host() -> None:
    for name, values in _csp().items():
        for value in values:
            assert "*" not in value and not re.search(r"//\d+\.\d+\.\d+\.\d+", value), (name, value)
            assert not value.startswith("http://"), (name, value)


def test_the_list_of_hosts_without_a_load_holds_only_hosts() -> None:
    entries = no_load_hosts(NO_LOAD.read_text(encoding="utf-8"))
    assert entries
    for entry in entries:
        assert re.fullmatch(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?", entry), entry
    assert not entries & csp_hosts(_csp()["connect-src"]), "a host in the CSP is loaded from, not only linked"


# --- the comparison itself fails where it should ---------------------------------------------------------------


def test_a_new_external_host_without_a_csp_entry_fails() -> None:
    loaded, tiles = hosts_of(["const T = 'https://tiles.new-provider.test/{z}/{x}/{y}.png';"], set())
    assert problems(loaded, tiles, {"connect-src": ["'self'"], "img-src": ["'self'"]}) == [
        "tiles.new-provider.test: not in connect-src",
        "tiles.new-provider.test: tile template, not in img-src",
    ]


def test_a_host_in_only_one_directive_fails_in_the_other() -> None:
    loaded, tiles = hosts_of(["'https://a.test/{z}/{x}/{y}.png'"], set())
    csp = {"connect-src": ["'self'", "https://a.test"], "img-src": ["'self'"]}
    assert problems(loaded, tiles, csp) == ["a.test: tile template, not in img-src"]


def test_an_image_wildcard_stands_for_the_tile_hosts() -> None:
    loaded, tiles = hosts_of(["'https://a.test/{z}/{x}/{y}.png'"], set())
    csp = {"connect-src": ["'self'", "https://a.test"], "img-src": ["'self'", "https:"]}
    assert problems(loaded, tiles, csp) == []
    assert problems(loaded, tiles, {**csp, "connect-src": ["'self'"]}) == ["a.test: not in connect-src"]


def test_a_new_dataset_with_cors_without_a_csp_entry_fails() -> None:
    entries = [
        {"access": {"cors": True}, "source": {"asset_hosts": ["new.test"]}},
        {"access": {"cors": False}, "source": {"asset_hosts": ["closed.test"]}},
        {"access": {"cors": "true"}, "source": {"asset_hosts": ["string.test"]}},
        {"source": {"asset_hosts": ["no-access.test"]}},
        {"access": {"cors": True}},
    ]
    cors = cors_asset_hosts(entries)
    assert cors == {"new.test"}
    assert problems(set(), set(), {"connect-src": ["'self'"], "img-src": ["'self'"]}, cors) == [
        "new.test: originals with cors, not in connect-src"
    ]
    assert problems(set(), set(), {"connect-src": ["'self'", "https://new.test"], "img-src": ["'self'"]}, cors) == []


def test_a_host_the_frontend_no_longer_uses_fails() -> None:
    csp = {"connect-src": ["'self'", "https://old.test"], "img-src": ["'self'"]}
    assert problems(set(), set(), csp) == ["old.test: in the CSP, but the frontend loads nothing from it"]


def test_a_listed_link_host_needs_no_csp_entry() -> None:
    loaded, tiles = hosts_of(["link('https://doi.org/${doi}')"], {"doi.org"})
    assert (loaded, tiles) == (set(), set())


def test_a_host_in_a_template_literal_is_found() -> None:
    loaded, _ = hosts_of(["fetch(`https://api.new.test/v1/${id}`)"], set())
    assert loaded == {"api.new.test"}


def test_test_files_and_fixtures_do_not_count() -> None:
    assert all(".test." not in p.name and "fixtures" not in p.relative_to(SRC).parts for p in source_files())
