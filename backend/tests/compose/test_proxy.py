"""The proxy of the server (M6-04, docs/plans/m6/m6-04-proxy-tls.md): deploy/proxy/Caddyfile and its service in
compose.prod.yaml, read as text and YAML. Docker never runs in the CI's test jobs (adr/0002 §1); deploy/proxy/check.sh
runs the same Caddyfile with Caddy (plan §5).

The paths test keeps the proxy in step with the dev server: a route the A series adds to frontend/vite.config.ts (A3
map image, A4 vector tiles) fails it until the Caddyfile passes the path on as well.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from tests.compose.test_compose_prod import BASE, PROD, PROD_FILE, REMOVED, _effective

REPO = Path(__file__).resolve().parents[3]
CADDYFILE = (REPO / "deploy" / "proxy" / "Caddyfile").read_text(encoding="utf-8")
VITE = (REPO / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
CHECK = yaml.safe_load((REPO / "deploy" / "proxy" / "compose.check.yaml").read_text(encoding="utf-8"))

UPSTREAMS = {"apiTarget": "api", "tilerTarget": "tiler"}
# Served by the proxy beside the paths of the dev server: the health check of M6-09, open during the lock.
OWN_PATHS = {"/health": "api"}
BASIC_AUTH_FILE = "/run/secrets/proxy-basic-auth"
PINNED = re.compile(r"caddy:2\.\d+\.\d+-alpine@sha256:[0-9a-f]{64}")
# Caddy's placeholder of an environment variable, as the Caddyfile reads EARTHX_DOMAIN and the others.
ENV = re.compile(r"\{\$([A-Z0-9_]+)\}")


def _block(text: str, opening: str) -> str:
    """The text between ``opening`` (ending in ``{``) and its matching ``}``."""
    start = text.index(opening) + len(opening)
    depth = 1
    for i, char in enumerate(text[start:], start):
        depth += {"{": 1, "}": -1}.get(char, 0)
        if depth == 0:
            return text[start:i]
    raise AssertionError(f"no end of {opening!r}")


def vite_routes(text: str) -> dict[str, str]:
    """The keys of `server.proxy` in vite.config.ts and the process each goes to."""
    block = _block(text, "proxy: {")
    keys = re.findall(r"^\s*'([^']+)'\s*:", block, re.MULTILINE)
    routes = dict(re.findall(r"^\s*'([^']+)'\s*:\s*\{\s*target:\s*(\w+)\s*,", block, re.MULTILINE))
    assert sorted(routes) == sorted(keys), f"a key of the proxy without a plain target: {set(keys) - set(routes)}"
    unknown = set(routes.values()) - set(UPSTREAMS)
    assert not unknown, f"a target the proxy of the server does not know: {unknown}"
    return {key: UPSTREAMS[target] for key, target in routes.items()}


def caddy_routes(text: str) -> dict[str, str]:
    """The paths of the matchers @api and @tiler, `/x` and `/x/*` read as the prefix `/x` the way Vite reads a key."""
    routes: dict[str, str] = {}
    for name, line in re.findall(r"^\s*@(\w+) path (.+)$", text, re.MULTILINE):
        if name not in UPSTREAMS.values():
            continue
        paths = line.split()
        for path in paths:
            base = path.removesuffix("/*")
            if path.endswith("/*"):
                assert base in paths, f"{path} without {base}"
            elif "." not in base.rsplit("/", 1)[-1]:
                assert f"{base}/*" in paths, f"{base} without its subpaths, unlike the prefix of Vite"
            assert routes.setdefault(base, name) == name, f"{base} goes to two processes"
    assert re.search(r"handle @api \{\s*reverse_proxy api:8000\s*\}", text)
    assert re.search(r"handle @tiler \{\s*reverse_proxy tiler:8000\s*\}", text)
    return routes


def _directive_block(name: str) -> str:
    """The block of a directive of the site (not of the global options or a snippet)."""
    site = _block(CADDYFILE, "\n{$EARTHX_DOMAIN} {")
    match = re.search(rf"^\t{name}( [^\n{{]*)? ?\{{$", site, re.MULTILINE)
    assert match, name
    return _block(site, match.group(0))


def _headers() -> dict[str, str]:
    lines = [line.strip() for line in _directive_block("header").splitlines() if line.strip()]
    pairs = [re.fullmatch(r'(\S+) "(.*)"', line) for line in lines if line not in ("defer", "-Server")]
    assert all(pairs), lines
    return {pair[1]: pair[2] for pair in pairs if pair}


def _csp() -> dict[str, list[str]]:
    policy = _headers()["Content-Security-Policy-Report-Only"]
    return {name: values for name, *values in (part.split() for part in policy.split(";"))}


# --- paths ------------------------------------------------------------------------------------------------------


def test_the_proxy_passes_on_the_same_paths_as_the_dev_server() -> None:
    assert caddy_routes(CADDYFILE) == vite_routes(VITE)


def test_the_pages_for_search_engines_reach_api() -> None:
    """M5-25 §4.1: the page of each dataset, the sitemap and robots.txt live in api."""
    routes = caddy_routes(CADDYFILE)
    for path in ("/datasets", "/sitemap.xml", "/sitemaps", "/robots.txt"):
        assert routes.get(path) == "api", path


def test_a_new_route_of_the_dev_server_fails_the_comparison() -> None:
    added = VITE.replace("proxy: {", "proxy: {\n      '/mapimage': { target: apiTarget, changeOrigin: true },", 1)
    assert caddy_routes(CADDYFILE) != vite_routes(added)


def test_a_route_moved_to_the_other_process_fails_the_comparison() -> None:
    moved = re.sub(r"'/results': \{ target: tilerTarget", "'/results': { target: apiTarget", VITE)
    assert moved != VITE
    assert caddy_routes(CADDYFILE) != vite_routes(moved)


@pytest.mark.parametrize(
    "entry",
    [
        "'/x': { target: 'http://localhost:9000', changeOrigin: true },",
        "'/x': { target: otherTarget, changeOrigin: true },",
        "'/x': someOptions,",
    ],
)
def test_a_key_the_comparison_cannot_read_is_an_error_not_a_skip(entry: str) -> None:
    with pytest.raises(AssertionError):
        vite_routes(VITE.replace("proxy: {", "proxy: {\n      " + entry, 1))


@pytest.mark.parametrize("line", ["@api path /stac/* /coverage /coverage/*", "@api path /stac /stac/* /coverage"])
def test_a_prefix_without_its_counterpart_is_refused(line: str) -> None:
    with pytest.raises(AssertionError):
        caddy_routes(re.sub(r"^\t@api path .+$", "\t" + line, CADDYFILE, count=1, flags=re.MULTILINE))


def test_besides_them_only_the_health_check_and_the_frontend() -> None:
    handles = re.findall(r"^\thandle( [^{]*)?\{", CADDYFILE, re.MULTILINE)
    assert [h.strip() for h in handles] == ["/health", "@api", "@tiler", ""]
    for path, upstream in OWN_PATHS.items():
        assert re.search(rf"handle {re.escape(path)} \{{\s*reverse_proxy {upstream}:8000\s*\}}", CADDYFILE)
    assert re.search(r"handle \{\s*root \* /srv\b", CADDYFILE)
    assert "try_files" not in CADDYFILE, "no fallback to index.html: the app has no paths of its own"


def test_the_tiles_pass_through_untouched() -> None:
    """Cache-Control and ETag of the tiler reach the browser as it set them (M6 plan §4.7, F16)."""
    tiler = _block(CADDYFILE, "handle @tiler {")
    assert tiler.split() == ["reverse_proxy", "tiler:8000"]
    assert not re.search(r"^\t(header|request_header)\s+@tiler", CADDYFILE, re.MULTILINE)
    assert "Cache-Control" not in _directive_block("header")


# --- TLS and headers --------------------------------------------------------------------------------------------


def test_tls_comes_from_the_ca_the_server_names() -> None:
    """Automatic TLS for the one site; only the CA of EARTHX_ACME_CA (staging first, plan §6), never a local one."""
    assert re.search(r"^\tacme_ca \{\$EARTHX_ACME_CA\}$", CADDYFILE, re.MULTILINE)
    assert re.search(r"^\{\$EARTHX_DOMAIN\} \{$", CADDYFILE, re.MULTILINE)
    for setting in ("tls internal", "local_certs", "auto_https", "http://", "acme_dns"):
        assert setting not in CADDYFILE, setting


def test_it_names_no_domain_address_or_hash() -> None:
    code = "\n".join(line for line in CADDYFILE.splitlines() if not line.lstrip().startswith("#"))
    assert set(ENV.findall(code)) == {"EARTHX_DOMAIN", "EARTHX_ACME_CA", "S3_PUBLIC_ENDPOINT"}
    assert not re.search(r"\$2[aby]\$", code), "a bcrypt hash belongs in the secrets directory"
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", code)


def test_the_security_headers() -> None:
    headers = _headers()
    assert headers["Strict-Transport-Security"] == "max-age=31536000"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "Content-Security-Policy" not in headers, "enforced only with adr/0034 §9 T3 (M5-45)"
    body = _directive_block("header").split()
    assert "defer" in body, "replace a header of api or tiler instead of sending it twice"


def test_the_csp_reports_on_a_tight_policy() -> None:
    csp = _csp()
    assert csp["default-src"] == ["'self'"]
    assert csp["script-src"] == ["'self'"]
    assert csp["object-src"] == ["'none'"]
    assert csp["frame-ancestors"] == ["'none'"]
    assert "{$S3_PUBLIC_ENDPOINT}" in csp["connect-src"], "M6-03 §2.5: the endpoint of the signed links"
    for values in csp.values():
        assert not {"*", "'unsafe-eval'", "https:"} & set(values), values
    assert "'unsafe-inline'" not in csp["script-src"]


def test_text_is_compressed() -> None:
    assert re.search(r"^\tencode zstd gzip$", CADDYFILE, re.MULTILINE)


# --- lock and log -----------------------------------------------------------------------------------------------


def test_everything_but_the_health_check_is_locked() -> None:
    """F6 = 1 until M6-12: Basic Auth with the hash from the secrets directory."""
    assert re.search(r"^\t@locked not path /health$", CADDYFILE, re.MULTILINE)
    assert _directive_block("basic_auth @locked").split() == ["import", BASIC_AUTH_FILE]
    assert len(re.findall(r"^\tbasic_auth", CADDYFILE, re.MULTILINE)) == 1


def test_the_access_log_keeps_no_full_address_for_more_than_7_days() -> None:
    """F10 = 1: shortened addresses, 7 days; no query (AOIs) and no headers."""
    log = _directive_block("log")
    assert log.split()[:3] == ["output", "file", "/var/log/caddy/access.log"]
    assert re.search(r"^\t\timport redacted$", log, re.MULTILINE)
    interval = re.search(r"roll_interval (\d+)h", log)
    keep = re.search(r"roll_keep_for (\d+)h", log)
    assert interval and keep
    assert int(interval[1]) + int(keep[1]) <= 7 * 24, "a line lives at most one interval plus the time a file is kept"
    assert re.search(r"^\tlog_skip /health$", CADDYFILE, re.MULTILINE)


def test_every_log_drops_the_full_address_the_query_and_the_headers() -> None:
    """Caddy logs a failed request with the request in its default log, not in the access log (plan §2.9)."""
    redacted = _block(CADDYFILE, "(redacted) {")
    for field in ("request>remote_ip", "request>client_ip"):
        mask = re.search(rf"{field} ip_mask (\d+) (\d+)", redacted)
        assert mask, field
        assert int(mask[1]) <= 24 and int(mask[2]) <= 48, field
    assert r"request>uri regexp \?.*$ ?" in redacted
    for field in ("request>headers", "resp_headers", "request>remote_port"):
        assert f"{field} delete" in redacted, field
    default = _block(CADDYFILE, "log default {")
    assert default.split() == ["output", "stderr", "import", "redacted"]
    assert CADDYFILE.count("log default") == 1 and CADDYFILE.count("import redacted") == 2


# --- compose ----------------------------------------------------------------------------------------------------


def test_only_the_proxy_publishes_ports() -> None:
    published = {name: _effective(name, "ports", []) for name in (set(BASE) | set(PROD)) - REMOVED}
    assert {name for name, ports in published.items() if ports} == {"proxy"}
    assert PROD["proxy"]["ports"] == ["80:80", "443:443", "443:443/udp"]
    assert "network_mode" not in PROD["proxy"]


def test_the_proxy_runs_pinned_caddy_with_the_files_of_the_frontend_image() -> None:
    proxy = PROD["proxy"]
    assert PINNED.fullmatch(proxy["image"])
    assert "build" not in proxy
    assert proxy["restart"] == "unless-stopped"
    volumes = proxy["volumes"]
    assert "./deploy/proxy/Caddyfile:/etc/caddy/Caddyfile:ro" in volumes
    image = [v for v in volumes if isinstance(v, dict) and v.get("type") == "image"]
    assert len(image) == 1
    assert re.fullmatch(r"\$\{EARTHX_IMAGE_FRONTEND:\?[^}]+\}", image[0]["source"])
    # frontend/Dockerfile puts dist/ at /srv of its last stage.
    assert (image[0]["target"], image[0]["image"]) == ("/srv", {"subpath": "srv"})


def test_certificates_and_logs_live_on_named_volumes() -> None:
    """Lost certificates would be requested again and count against Let's Encrypt's limits (M6 plan §4.7)."""
    mounts = {v.split(":")[1]: v.split(":")[0] for v in PROD["proxy"]["volumes"] if isinstance(v, str)}
    assert {mounts["/data"], mounts["/config"], mounts["/var/log/caddy"]} <= set(PROD_FILE["volumes"])


def test_the_hash_of_the_lock_comes_from_the_secrets_directory() -> None:
    assert PROD["proxy"]["secrets"] == [{"source": "proxy-basic-auth", "target": BASIC_AUTH_FILE}]
    file = PROD_FILE["secrets"]["proxy-basic-auth"]["file"]
    assert re.fullmatch(r"\$\{EARTHX_SECRETS_DIR:\?[^}]+\}/proxy/basic_auth", file)


def test_the_public_addresses_derive_from_the_domain() -> None:
    domain = re.compile(r"\$\{EARTHX_DOMAIN:\?[^}]+\}")
    env = PROD["api"]["environment"]
    assert env["EARTHX_PUBLIC_URL"] == env["EARTHX_TILER_URL"]
    assert env["EARTHX_PUBLIC_URL"].startswith("https://")
    assert domain.fullmatch(env["EARTHX_PUBLIC_URL"].removeprefix("https://"))
    proxy = PROD["proxy"]["environment"]
    assert domain.fullmatch(proxy["EARTHX_DOMAIN"])
    assert re.fullmatch(r"\$\{EARTHX_ACME_CA:\?[^}]+\}", proxy["EARTHX_ACME_CA"])
    # The CSP names the endpoint the result links are signed for.
    assert proxy["S3_PUBLIC_ENDPOINT"] == env["S3_PUBLIC_ENDPOINT"]
    assert set(proxy) == set(ENV.findall(CADDYFILE))


def test_the_check_runs_the_same_caddy_shut_off_from_everything() -> None:
    """compose.check.yaml (plan §5): the pinned image, no network, no port, stand-ins on loopback."""
    check = CHECK["services"]["check"]
    assert CHECK["name"] != PROD_FILE["name"], "never the project of the stack"
    assert check["image"] == PROD["proxy"]["image"]
    assert check["network_mode"] == "none"
    assert "ports" not in check
    assert check["extra_hosts"] == ["api:127.0.0.2", "tiler:127.0.0.3"]
    assert "./Caddyfile:/etc/caddy/Caddyfile:ro" in check["volumes"]
    assert check["environment"]["EARTHX_DOMAIN"] == "localhost"
    assert check["environment"]["EARTHX_ACME_CA"].startswith("https://acme-staging-v02.")


def test_only_the_proxy_takes_visitors_over_ipv6() -> None:
    """L2 = 1: the proxy's gateway is the dual-stack network `edge`; every other service stays on IPv4 only."""
    assert PROD_FILE["networks"] == {"edge": {"enable_ipv6": True}}
    networks = PROD["proxy"]["networks"]
    assert set(networks) == {"edge", "default"}, "default reaches api and tiler"
    assert networks["edge"]["gw_priority"] > (networks["default"] or {}).get("gw_priority", 0)
    others = [name for name in (set(BASE) | set(PROD)) - REMOVED - {"proxy"} if "networks" in (PROD.get(name) or {})]
    assert not others
    assert all("networks" not in entry for entry in BASE.values()), "a service of the base on another network"
