"""The proxy of the server (M6-04, docs/plans/m6/m6-04-proxy-tls.md): deploy/proxy/Caddyfile and its service in
compose.prod.yaml, read as text and YAML. Docker never runs in the CI's test jobs (adr/0002 §1); deploy/proxy/check.sh
runs the same Caddyfile with Caddy (plan §5).

The paths test keeps the proxy in step with the dev server: a route the A series adds to frontend/vite.config.ts (A3
map image, A4 vector tiles) fails it until the Caddyfile passes the path on as well.
"""

from __future__ import annotations

import base64
import hashlib
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml

from tests.compose.test_compose_prod import BASE, PROD, PROD_FILE, REMOVED, _effective

REPO = Path(__file__).resolve().parents[3]
CADDYFILE_PATH = REPO / "deploy" / "proxy" / "Caddyfile"
CADDYFILE = CADDYFILE_PATH.read_text(encoding="utf-8")
VITE = (REPO / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
CHECK = yaml.safe_load((REPO / "deploy" / "proxy" / "compose.check.yaml").read_text(encoding="utf-8"))

UPSTREAMS = {"apiTarget": "api", "tilerTarget": "tiler"}
# Served by the proxy beside the paths of the dev server: the health check of M6-09, open during the lock.
OWN_PATHS = {"/health": "api"}
# Static pages of the proxy (M6-11): each path serves one file of the repo, rendered by Caddy's templates, and is open
# during the lock. A closed list: a page the Caddyfile adds without an entry here fails the tests below.
STATIC_PAGES = {"/about/crawler": "deploy/proxy/about/crawler.html"}
# Where compose.prod.yaml mounts the files the static pages read: the page files and the catalogue of the release.
WWW_MOUNTS = {"./deploy/proxy/about:/var/www/about:ro", "./backend/catalog:/var/www/catalog:ro"}
BASIC_AUTH_FILE = "/run/secrets/proxy-basic-auth"
PINNED = re.compile(r"caddy:2\.\d+\.\d+-alpine@sha256:[0-9a-f]{64}")
# Caddy's placeholder of an environment variable, as the Caddyfile reads EARTHX_DOMAIN and the others, with or without
# a default (EARTHX_ACCESS).
ENV = re.compile(r"\{\$([A-Z0-9_]+)(?::[^}]*)?\}")
# The stages of the lock (M6-17b A3 = 1): one snippet each, the site imports the one EARTHX_ACCESS names.
STAGES = ("locked", "accounts")
# Open under `accounts` beside the paths open in both stages (plan §4.4): api asks for the session there.
OPEN_WITH_ACCOUNTS = ["/processing", "/processing/*", "/aoi/upload", "/auth/*"]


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


def _security_headers() -> str:
    """The snippet both header blocks of the site import."""
    return _block(CADDYFILE, "\n(security_headers) {")


def _headers() -> dict[str, str]:
    lines = [line.strip() for line in _security_headers().splitlines() if line.strip()]
    pairs = [re.fullmatch(r'(\S+) "(.*)"', line) for line in lines]
    assert all(pairs), lines
    return {pair[1]: pair[2] for pair in pairs if pair}


def _csp_snippet(name: str = "csp") -> str:
    """The snippet of a CSP: csp for the pages of the app, csp_auth for those of Keycloak under /auth/ (M6-34)."""
    return _block(CADDYFILE, f"\n({name}) {{")


def _csp_text(name: str = "csp") -> str:
    lines = [line.strip() for line in _csp_snippet(name).splitlines() if line.strip()]
    assert len(lines) == 1, lines
    match = re.fullmatch(r'Content-Security-Policy "(.*)"', lines[0])
    assert match, lines
    return match[1]


def _csp(name: str = "csp") -> dict[str, list[str]]:
    return {name: values for name, *values in (part.split() for part in _csp_text(name).split(";"))}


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


def handles(text: str) -> list[str]:
    """The matchers of the site's `handle` blocks, in order; the last one, without a matcher, is the frontend."""
    return [h.strip() for h in re.findall(r"^\thandle( [^{]*)?\{", text, re.MULTILINE)]


EXPECTED_HANDLES = ["/health", *STATIC_PAGES, "/auth/*", "@api", "@tiler", ""]


def test_besides_them_only_the_health_check_the_static_pages_and_the_frontend() -> None:
    assert handles(CADDYFILE) == EXPECTED_HANDLES
    for path, upstream in OWN_PATHS.items():
        assert re.search(rf"handle {re.escape(path)} \{{\s*reverse_proxy {upstream}:8000\s*\}}", CADDYFILE)
    assert re.search(r"handle \{\s*root \* /srv\b", CADDYFILE)
    assert "try_files" not in CADDYFILE, "no fallback to index.html: the app has no paths of its own"


INDEX = (REPO / "frontend" / "index.html").read_text(encoding="utf-8")
NAME_ACTION = "{{ env `EARTHX_PUBLIC_NAME` | html }}"


def test_the_pages_of_the_frontend_go_through_the_templates_but_its_assets_do_not() -> None:
    """The display name stands in title and meta tags of index.html, rendered per request (M6, public name)."""
    block = _block(CADDYFILE, "\n\thandle {")
    assert re.search(r"@page not path /assets/\*\n\s*templates @page\n", block)
    assert block.count("templates") == 1
    assert "header @page Cache-Control \"no-cache\"" in block, "a deploy reaches the browser at once"


def test_index_html_reads_the_display_name_and_nothing_else_of_the_environment() -> None:
    actions = re.findall(r"\{\{.*?\}\}", INDEX)
    assert actions and set(actions) == {NAME_ACTION}, "one escaped action, as the page for operators escapes"
    # The dev server renders the same action (frontend/vite.config.ts), so the two cannot drift apart.
    assert NAME_ACTION in VITE.replace("\\", "")


def test_the_check_serves_the_real_index_html() -> None:
    assert "../../frontend/index.html:/check/index.html:ro" in CHECK["services"]["check"]["volumes"]


def static_page(text: str, path: str) -> str:
    """The file a static page serves, after checking that its block serves that one file and passes nothing on."""
    block = [line.strip() for line in _block(text, f"\thandle {path} {{").strip().splitlines()]
    assert block[0] == "root * /var/www", path
    rewrite = re.fullmatch(r"rewrite \* (/about/[a-z0-9-]+\.html)", block[1])
    assert rewrite, f"{path}: one file, not a pattern"
    assert block[2:] == [
        "templates",
        'header Content-Type "text/html; charset=utf-8"',
        'header Cache-Control "no-cache"',
        "file_server",
    ], path
    return rewrite[1]


def test_each_static_page_serves_its_file_of_the_repo_and_nothing_else() -> None:
    for path, source in STATIC_PAGES.items():
        assert static_page(CADDYFILE, path) == "/" + source.removeprefix("deploy/proxy/"), path
        assert (REPO / source).is_file(), source
        assert "*" not in path and not path.endswith("/"), "exactly one path, no subpaths"


def inside_a_route(path: str) -> bool:
    """Whether ``path`` is a route of the dev server, of @api/@tiler or of the proxy itself, or lies under one."""
    prefixes = set(vite_routes(VITE)) | set(caddy_routes(CADDYFILE)) | set(OWN_PATHS)
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in prefixes)


def test_a_static_page_lies_outside_every_route_of_the_dev_server_and_the_proxy() -> None:
    """Under a prefix of Vite or of @api/@tiler the dev server and the server would answer the path differently."""
    for path in STATIC_PAGES:
        assert not inside_a_route(path), path


@pytest.mark.parametrize(
    "change",
    [
        ("\t\tfile_server\n\t}\n\n\t# Keycloak", "\t\treverse_proxy api:8000\n\t}\n\n\t# Keycloak"),
        ("rewrite * /about/crawler.html", "rewrite * /about/{path}"),
        ("root * /var/www", "root * /"),
    ],
)
def test_a_static_page_that_passes_on_or_serves_more_is_refused(change: tuple[str, str]) -> None:
    changed = CADDYFILE.replace(*change)
    assert changed != CADDYFILE
    with pytest.raises(AssertionError):
        static_page(changed, "/about/crawler")


def test_a_handle_without_an_entry_fails_the_list() -> None:
    added = CADDYFILE.replace("\thandle @api {", "\thandle /about/other {\n\t\tfile_server\n\t}\n\n\thandle @api {", 1)
    assert added != CADDYFILE
    assert handles(added) != EXPECTED_HANDLES


@pytest.mark.parametrize("path", ["/stac/about", "/datasets", "/health/about", "/results/x"])
def test_a_static_page_under_a_route_is_refused(path: str) -> None:
    assert inside_a_route(path)


def test_the_static_pages_read_the_release_through_directory_mounts() -> None:
    """release.sh checks the release out in the checkout compose runs from (--project-directory); a mounted directory
    shows the new files at once, read-only (docs/plans/m6/m6-11-ausgehende-ip.md §3.3)."""
    volumes = {v for v in PROD["proxy"]["volumes"] if isinstance(v, str)}
    assert WWW_MOUNTS <= volumes
    for mount in WWW_MOUNTS:
        source = mount.split(":")[0]
        assert (REPO / source).is_dir(), source
    release = (REPO / "deploy" / "release.sh").read_text(encoding="utf-8")
    assert 'docker compose --project-directory "$CHECKOUT"' in release
    activate = _block(release, "activate() {")
    assert activate.index('git_co checkout --quiet --detach "$commit"') < activate.index("dc up -d")


def test_the_tiles_pass_through_untouched() -> None:
    """Cache-Control and ETag of the tiler reach the browser as it set them (M6 plan §4.7, F16)."""
    tiler = _block(CADDYFILE, "handle @tiler {")
    assert tiler.split() == ["reverse_proxy", "tiler:8000"]
    assert not re.search(r"^\t(header|request_header)\s+@tiler", CADDYFILE, re.MULTILINE)
    assert "Cache-Control" not in _security_headers()


# --- TLS and headers --------------------------------------------------------------------------------------------


def test_tls_comes_from_the_ca_the_server_names() -> None:
    """Automatic TLS for the one site; only the CA of EARTHX_ACME_CA (staging first, plan §6), never a local one."""
    assert re.search(r"^\tacme_ca \{\$EARTHX_ACME_CA\}$", CADDYFILE, re.MULTILINE)
    assert re.search(r"^\{\$EARTHX_DOMAIN\} \{$", CADDYFILE, re.MULTILINE)
    for setting in ("tls internal", "local_certs", "auto_https", "http://", "acme_dns"):
        assert setting not in CADDYFILE, setting


def test_it_names_no_domain_address_or_hash() -> None:
    code = "\n".join(line for line in CADDYFILE.splitlines() if not line.lstrip().startswith("#"))
    assert set(ENV.findall(code)) == {"EARTHX_DOMAIN", "EARTHX_ACME_CA", "S3_PUBLIC_ENDPOINT", "EARTHX_ACCESS"}
    assert not re.search(r"\$2[aby]\$", code), "a bcrypt hash belongs in the secrets directory"
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", code)


def test_the_security_headers() -> None:
    headers = _headers()
    assert headers["Strict-Transport-Security"] == "max-age=31536000"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert not any(name.startswith("Content-Security-Policy") for name in headers), "the CSP has a snippet of its own"


def test_the_security_headers_are_set_before_any_route_and_again_when_the_response_is_written() -> None:
    """Early for a response Caddy writes itself for an error of a route (401, 404 of a missing file, 502), which keeps
    only what was set before; deferred so a header of api, tiler or Keycloak with the same name is replaced, not doubled.
    The early block holds set operations only: Caddy defers a header block with a delete in it. So the Server header
    goes in the deferred block alone. No handle_errors: a handled 502 would reach the error log only at debug level."""
    site = _block(CADDYFILE, "\n{$EARTHX_DOMAIN} {")
    blocks = [
        (matcher, block.split())
        for matcher, block in re.findall(r"^\theader( \S+)? \{\n(.*?)^\t\}$", site, re.MULTILINE | re.DOTALL)
    ]
    assert blocks == [
        ("", ["import", "security_headers"]),
        (" @app", ["import", "csp"]),
        (" /auth/*", ["import", "csp_auth"]),
        ("", ["defer", "import", "security_headers", "-Server"]),
        (" @app", ["defer", "import", "csp"]),
        (" /auth/*", ["defer", "import", "csp_auth"]),
    ]
    assert re.search(r"^\t@app not path /auth/\*$", site, re.MULTILINE)
    assert "Content-Security-Policy-Report-Only" not in CADDYFILE, "M6-34: enforced under /auth/ as well"
    for snippet in (_security_headers(), _csp_snippet(), _csp_snippet("csp_auth")):
        assert not re.search(r"^\s*-", snippet, re.MULTILINE), "a delete would defer the early block"
    assert not re.search(r"^\s*handle_errors\b", CADDYFILE, re.MULTILINE)


def test_the_csp_is_a_tight_policy() -> None:
    csp = _csp()
    assert csp["default-src"] == ["'self'"]
    assert csp["script-src"] == ["'self'"]
    assert "'unsafe-inline'" not in csp["style-src"] and "'unsafe-hashes'" not in csp["style-src"]
    assert csp["object-src"] == ["'none'"]
    assert csp["frame-ancestors"] == ["'none'"]
    assert "{$S3_PUBLIC_ENDPOINT}" in csp["connect-src"], "M6-03 §2.5: the endpoint of the signed links"
    for name, values in csp.items():
        assert not {"*", "'unsafe-eval'"} & set(values), values
        assert "https:" not in values or name == "img-src", (name, values)
    assert "'unsafe-inline'" not in csp["script-src"]


def test_keycloak_has_a_csp_of_its_own_and_the_app_keeps_its_own() -> None:
    """M6-34 (F10 = 1): /auth/ gets its own enforced policy, with the hashes of Keycloak's fixed inline parts; their
    content is checked in backend/tests/test_deploy_auth_csp.py. The app's policy has none of them."""
    auth, app = _csp("csp_auth"), _csp()
    assert auth["script-src"][:2] == ["'self'", "'unsafe-hashes'"] and len(auth["script-src"]) == 10
    assert all(re.fullmatch(r"'sha256-[A-Za-z0-9+/]{43}='", value) for value in auth["script-src"][2:])
    assert "'unsafe-hashes'" not in app["script-src"] and app["script-src"] == ["'self'"]
    for csp in (auth, app):
        assert "'unsafe-inline'" not in csp["script-src"] + csp["style-src"]
        assert csp["object-src"] == ["'none'"] and csp["frame-ancestors"] == ["'none'"]
        assert csp["form-action"] == ["'self'"] and csp["base-uri"] == ["'self'"]


def test_the_one_inline_style_is_the_page_of_a_dataset() -> None:
    """The page of a dataset (M5-25) carries a fixed <style>; the enforced CSP allows it by its hash and nothing else
    inline. A change of the style fails here until the hash follows (M6-18 PR 2)."""
    from earthx.api.discoverability_route import _STYLE

    digest = base64.b64encode(hashlib.sha256(_STYLE.encode("utf-8")).digest()).decode("ascii")
    assert _csp()["style-src"] == ["'self'", f"'sha256-{digest}'"]


def test_text_is_compressed() -> None:
    assert re.search(r"^\tencode zstd gzip$", CADDYFILE, re.MULTILINE)


# --- Keycloak under /auth/ (M6-17a, K4 = 1) ---------------------------------------------------------------------

# The paths of Keycloak open to visitors: the realm earthx (login, OIDC endpoints, its discovery) and the static files of
# the themes. Everything else under /auth/ answers 404: the admin console, the realm master, /auth/.well-known/.
AUTH_PUBLIC = ["/auth/realms/earthx/*", "/auth/resources/*"]
# The account console of the realm, inside AUTH_PUBLIC and closed before it (M6-17b A7 = 1).
AUTH_CONSOLE = ["/auth/realms/earthx/account", "/auth/realms/earthx/account/*"]
CHECK_SH = (REPO / "deploy" / "proxy" / "check.sh").read_text(encoding="utf-8")


def _auth_block() -> str:
    return _block(CADDYFILE, "\thandle /auth/* {")


def test_only_the_realm_and_the_theme_files_reach_keycloak() -> None:
    assert re.search(r"^\t@auth_public path (.+)$", CADDYFILE, re.MULTILINE)[1].split() == AUTH_PUBLIC
    assert re.search(r"^\t@auth_console path (.+)$", CADDYFILE, re.MULTILINE)[1].split() == AUTH_CONSOLE
    inner = [h.strip() for h in re.findall(r"^\t\thandle( [^{]*)?\{", _auth_block(), re.MULTILINE)]
    assert inner == ["@auth_console", "@auth_public", ""], "the console first, then the open paths, then 404"
    assert re.search(r"handle @auth_console \{\s*respond 404\s*\}", _auth_block())
    assert re.search(r"handle \{\s*respond 404\s*\}", _auth_block())
    assert CADDYFILE.count("reverse_proxy auth:8080") == 1


def test_keycloak_gets_no_address_of_a_visitor() -> None:
    """M6-14 K10, T18: no IP in the sessions or logs of the IdP; Proto and Host stay for its URLs."""
    proxy = _block(_auth_block(), "reverse_proxy auth:8080 {")
    assert proxy.split() == ["header_up", "-X-Forwarded-For"]
    assert "trusted_proxies" not in CADDYFILE, "a forwarded address of a visitor would be passed on"


@pytest.mark.parametrize("path", ["/auth/realms/master/*", "/auth/admin/*", "/auth/.well-known/*", "/auth/*",
                                  "/auth/realms/*"])
def test_no_wider_path_is_open(path: str) -> None:
    assert path not in AUTH_PUBLIC


def test_auth_stays_behind_the_lock() -> None:
    """K2 = 1: /auth/ is closed to visitors until the stage `accounts` (M6-17b A3 = 1)."""
    assert not [path for path in _open_paths("locked") if path.startswith("/auth")]
    assert [path for path in _open_paths("accounts") if path.startswith("/auth")] == ["/auth/*"]


def test_the_check_asks_every_open_and_closed_path_of_keycloak() -> None:
    assert "$(paths auth_public)" in CHECK_SH
    for path in ("/auth/admin/", "/auth/realms/master/", "/auth/.well-known/openid-configuration", "/auth/", "/authx"):
        assert path in CHECK_SH, path
    assert "xff=[] proto=[https] host=[localhost]" in CHECK_SH
    assert "admin off" in CHECK_SH


def test_the_stand_in_of_keycloak_answers_whatever_host_the_proxy_passes_on() -> None:
    """The proxy passes the Host of the request on (localhost); a stand-in site named after its address matched no
    request and answered an empty 200 (probe 2, 05.12.2026). Any host on the port of the Caddyfile, bound to the
    address compose.check.yaml gives the name auth."""
    address = re.search(r"^AUTH_STAND_IN=(\S+)$", CHECK_SH, re.MULTILINE)
    assert address and re.fullmatch(r"\d+(\.\d+){3}", address[1])
    assert f"auth:{address[1]}" in CHECK["services"]["check"]["extra_hosts"]
    port = re.search(r"reverse_proxy auth:(\d+)", CADDYFILE)
    assert port and f"\n:{port[1]} {{\n\tbind $AUTH_STAND_IN\n" in CHECK_SH
    assert not re.search(r"^https?://\S+ \{$", CHECK_SH, re.MULTILINE), "no site of a stand-in named after a host"



def test_the_relay_of_the_check_says_whether_the_proxy_sent_a_server_header() -> None:
    """Probe 4: Caddy leaves the placeholder of a header the response lacks as it is, so the relay answered
    `{http.reverse_proxy.header.Server}` for a response without Server. One handler for a response without the header,
    one for a response with it; both say which in X-Check-Server-Present."""
    relay = CHECK_SH[CHECK_SH.index("reverse_proxy https://localhost {"):]
    relay = relay[: relay.index("\nCADDY\n")]
    assert re.search(r"^\t\t@no_server header !Server$", relay, re.MULTILINE)
    handlers = re.findall(r"^\t\thandle_response( @no_server)? \{\n(.*?)^\t\t\}$", relay, re.MULTILINE | re.DOTALL)
    assert [matcher for matcher, _ in handlers] == [" @no_server", ""], "the one without a header first"
    without, with_ = (body for _, body in handlers)
    assert "header X-Check-Server-Present no" in without and "X-Check-Server " not in without
    assert "header X-Check-Server-Present yes" in with_ and "header X-Check-Server {rp.header.Server}" in with_
    for body in (without, with_):
        assert "header -Server" in body and "header X-Check-Status {rp.status_code}" in body


APP_CSP = "Content-Security-Policy: default-src 'self'; connect-src 'self' https://s3.example; x"


def _secure(headers: str, server: str, path: str = "/", csp: str = APP_CSP) -> str:
    """Runs `secure` of check.sh on the headers of one response to ``path`` as busybox wget -S prints them, with the
    CSP of /auth/ as check.sh reads it from the Caddyfile."""
    helpers = [re.search(rf"^{name}\(\) \{{.*?(?:\}}$)", CHECK_SH, re.MULTILINE | re.DOTALL)[0]
               for name in ("ok", "bad", "expect", "header")]
    secure = re.search(r"^secure\(\) \{\n.*?^\}$", CHECK_SH, re.MULTILINE | re.DOTALL)[0]
    read_csp_auth = re.search(r"^CSP_AUTH=.*$", CHECK_SH, re.MULTILINE)[0]
    lines = [
        "HTTP/1.1 200 OK",
        "Strict-Transport-Security: max-age=31536000",
        "X-Content-Type-Options: nosniff",
        "Referrer-Policy: strict-origin-when-cross-origin",
        csp,
    ] + [line for line in headers.splitlines() if line]
    script = "\n".join(["set -u", "fails=0", 'H="$1"', 'path="$3"', f"CADDYFILE={shlex.quote(str(CADDYFILE_PATH))}",
                        read_csp_auth, "S3_PUBLIC_ENDPOINT=https://s3.example", *helpers, secure, 'secure probe "$2"'])
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "headers"
        file.write_text("".join(f"  {line}\r\n" for line in lines if line), encoding="utf-8")
        result = subprocess.run(["sh", "-c", script, "sh", str(file), server, path], capture_output=True, text=True,
                                check=True)
    return result.stdout


@pytest.mark.parametrize(
    ("headers", "server", "good"),
    [
        ("X-Check-Server-Present: no", "", True),
        ("X-Check-Server-Present: yes\nX-Check-Server: Caddy", "Caddy", True),
        ("X-Check-Server-Present: no", "Caddy", False),
        ("X-Check-Server-Present: yes\nX-Check-Server: Caddy", "", False),
        ("X-Check-Server-Present: yes\nX-Check-Server: Caddy/2.11.9", "Caddy", False),
        ("X-Check-Server: {http.reverse_proxy.header.Server}", "", False),
        ("X-Check-Server: {http.reverse_proxy.header.Server}", "Caddy", False),
        ("", "", False),
    ],
    ids=["missing", "present", "missing-but-wanted", "present-but-unwanted", "with-version", "placeholder",
         "placeholder-wanted", "no-answer-of-the-relay"],
)
def test_the_check_of_the_server_header_tells_missing_from_present(headers: str, server: str, good: bool) -> None:
    out = _secure(headers, server)
    assert out.count("ok      ") >= 5
    assert ("FEHLER" not in out) is good, out


AUTH_CSP = f"Content-Security-Policy: {_csp_text('csp_auth')}"
KEYCLOAKS_OWN = "Content-Security-Policy: frame-src 'self'; frame-ancestors 'self'; object-src 'none'"


@pytest.mark.parametrize(
    ("path", "csp", "extra", "good"),
    [
        ("/", APP_CSP, "", True),
        ("/auth/realms/earthx/x", AUTH_CSP, "", True),
        ("/", APP_CSP.replace("Policy:", "Policy-Report-Only:"), "", False),
        ("/auth/realms/earthx/x", AUTH_CSP.replace("Policy:", "Policy-Report-Only:"), "", False),
        ("/auth/realms/earthx/x", APP_CSP, "", False),
        ("/", AUTH_CSP, "", False),
        ("/auth/realms/earthx/x", AUTH_CSP, KEYCLOAKS_OWN, False),
        ("/auth/realms/earthx/x", KEYCLOAKS_OWN, "", False),
        ("/auth/realms/earthx/x", "", "", False),
        ("/", APP_CSP, "Content-Security-Policy-Report-Only: default-src 'self'", False),
        ("/", APP_CSP, APP_CSP, False),
    ],
    ids=["app-enforced", "auth-enforced", "app-only-reports", "auth-only-reports", "auth-with-the-app-csp",
         "app-with-the-auth-csp", "auth-doubled-by-keycloak", "auth-only-keycloaks", "auth-none", "app-both", "app-twice"],
)
def test_the_check_wants_one_enforced_csp_and_that_of_keycloak_under_auth(path: str, csp: str, extra: str,
                                                                           good: bool) -> None:
    """M6-34: the app's policy on its pages (M6-18 F7 = 1), the snippet csp_auth on Keycloak's, each enforced and
    alone; Keycloak's own header is replaced."""
    out = _secure("X-Check-Server-Present: no\n" + extra, "", path, csp)
    assert ("FEHLER" not in out) is good, out


def test_the_check_reads_the_csp_of_auth_from_the_caddyfile() -> None:
    out = _secure("X-Check-Server-Present: no", "", "/auth/realms/earthx/x", AUTH_CSP.replace("'none'", "'self'", 1))
    assert "FEHLER  probe CSP von /auth/ erzwungen" in out


# --- lock and log -----------------------------------------------------------------------------------------------


def _stage(name: str) -> str:
    return _block(CADDYFILE, f"\n(access-{name}) {{")


def _open_paths(stage: str) -> list[str]:
    return re.search(r"^\t@locked not path (.+)$", _stage(stage), re.MULTILINE)[1].split()


@pytest.mark.parametrize("stage", STAGES)
def test_everything_but_the_health_check_is_locked(stage: str) -> None:
    """F6 = 1 until M6-12: Basic Auth with the hash from the secrets directory in each stage; open in both are the
    health check and the static pages (M6-11 Q5 = 1), under `accounts` also what api guards with the session."""
    extra = OPEN_WITH_ACCOUNTS if stage == "accounts" else []
    assert _open_paths(stage) == ["/health", *STATIC_PAGES, *extra]
    assert re.search(r"basic_auth @locked \{\s*import " + re.escape(BASIC_AUTH_FILE) + r"\s*\}", _stage(stage))
    assert _stage(stage).count("@locked") == 2 and _stage(stage).count("basic_auth") == 1


def test_the_site_takes_the_stage_from_the_environment_and_knows_only_two() -> None:
    """A3 = 1: `locked` or `accounts`; without a value (check, probe) `locked`. Another value finds no snippet and no
    file, and Caddy does not start (deploy/proxy/check.sh asks it)."""
    site = _block(CADDYFILE, "\n{$EARTHX_DOMAIN} {")
    assert re.findall(r"^\timport access-.*$", site, re.MULTILINE) == ["\timport access-{$EARTHX_ACCESS:locked}"]
    assert "basic_auth" not in site and "@locked" not in site
    assert re.findall(r"^\(access-([a-z]+)\) \{$", CADDYFILE, re.MULTILINE) == list(STAGES)
    assert not list((REPO / "deploy" / "proxy").glob("access-*")), "no file a value could name"


def test_the_proxy_gets_the_same_stage_as_api() -> None:
    assert PROD["proxy"]["environment"]["EARTHX_ACCESS"] == "${EARTHX_ACCESS:-locked}"
    assert PROD["proxy"]["environment"]["EARTHX_ACCESS"] == PROD["api"]["environment"]["EARTHX_ACCESS"]


def test_the_check_asks_both_stages() -> None:
    assert "EARTHX_ACCESS=accounts caddy start" in CHECK_SH
    assert "EARTHX_ACCESS=public caddy adapt" in CHECK_SH
    for path in ("/processing/sub", "/aoi/upload", "/aoi/uploadx", "/processingx", "/account", "/results/sub"):
        assert f" {path} " in CHECK_SH or f" {path};" in CHECK_SH, path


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
    """Besides it only Keycloak's admin console, on the server's loopback for an SSH tunnel (M6-17a K6 = 1)."""
    published = {name: _effective(name, "ports", []) for name in (set(BASE) | set(PROD)) - REMOVED}
    assert {name for name, ports in published.items() if ports} == {"proxy", "auth"}
    assert PROD["proxy"]["ports"] == ["80:80", "443:443", "443:443/udp"]
    assert PROD["auth"]["ports"] == ["127.0.0.1:18081:8080"]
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
    pages = "\n".join((REPO / source).read_text(encoding="utf-8") for source in STATIC_PAGES.values())
    assert set(proxy) == set(ENV.findall(CADDYFILE)) | set(re.findall(r'env "([A-Z0-9_]+)"', pages))


def test_the_check_runs_the_same_caddy_shut_off_from_everything() -> None:
    """compose.check.yaml (plan §5): the pinned image, no network, no port, stand-ins on loopback."""
    check = CHECK["services"]["check"]
    assert CHECK["name"] != PROD_FILE["name"], "never the project of the stack"
    assert check["image"] == PROD["proxy"]["image"]
    assert check["network_mode"] == "none"
    assert "ports" not in check
    assert check["extra_hosts"] == ["api:127.0.0.2", "tiler:127.0.0.3", "auth:127.0.0.4"]
    assert "./Caddyfile:/etc/caddy/Caddyfile:ro" in check["volumes"]
    # The CSP check derives the hosts from the source of the frontend (M6-12 Z13), read-only.
    assert "../../frontend/src:/check/frontend-src:ro" in check["volumes"]
    assert "./csp-no-load-hosts.txt:/check/csp-no-load-hosts.txt:ro" in check["volumes"]
    assert check["environment"]["EARTHX_DOMAIN"] == "localhost"
    assert check["environment"]["EARTHX_ACME_CA"].startswith("https://acme-staging-v02.")


def test_only_the_proxy_takes_visitors_over_ipv6() -> None:
    """L2 = 1: the proxy's gateway is the dual-stack network `edge`; every other service stays on IPv4 only."""
    assert PROD_FILE["networks"]["edge"] == {"enable_ipv6": True}
    assert [name for name, net in PROD_FILE["networks"].items() if (net or {}).get("enable_ipv6")] == ["edge"]
    networks = PROD["proxy"]["networks"]
    assert set(networks) == {"edge", "default", "auth"}, "default reaches api and tiler, auth Keycloak (M6-17a)"
    assert networks["edge"]["gw_priority"] > max((n or {}).get("gw_priority", 0) for k, n in networks.items() if k != "edge")
    # Besides the proxy only Postgres, Keycloak (M6-17a) and api (M6-17b, I14) have networks of their own.
    others = {name for name in (set(BASE) | set(PROD)) - REMOVED - {"proxy"} if "networks" in (PROD.get(name) or {})}
    assert others == {"postgres", "auth", "api"}
    assert all("networks" not in entry for entry in BASE.values()), "a service of the base on another network"


# --- the accounts in api (M6-17b, docs/plans/m6/m6-17b-konten-backend.md §3.1; A4 = 1) ------------------------------

ACCOUNT = "/account"


def test_the_accounts_go_to_api_with_their_subpaths() -> None:
    """M6-18 (A4 = 1): /account is a path of @api; the frontend asks it for the stage, in the dev server as well."""
    paths = re.search(r"^\t@api path (.+)$", CADDYFILE, re.MULTILINE)[1].split()
    assert ACCOUNT in paths and ACCOUNT + "/*" in paths
    assert "@account" not in CADDYFILE


def test_the_dev_server_passes_the_accounts_to_api() -> None:
    assert ACCOUNT in vite_routes(VITE)
    assert re.search(r"'/account': \{ target: apiTarget, changeOrigin: true \}", VITE)


@pytest.mark.parametrize("stage", STAGES)
def test_the_accounts_stay_behind_the_lock(stage: str) -> None:
    """/account answers 404 without `accounts` and stays behind the Basic Auth in both stages (plan §4.4)."""
    assert not [path for path in _open_paths(stage) if path.startswith(ACCOUNT)]


KEYS = "/keys"


def test_the_keys_go_to_api_with_their_subpaths_in_both_servers() -> None:
    """M5-45: /keys is a path of @api like /account, in the dev server as well."""
    paths = re.search(r"^\t@api path (.+)$", CADDYFILE, re.MULTILINE)[1].split()
    assert KEYS in paths and KEYS + "/*" in paths
    assert re.search(r"'/keys': \{ target: apiTarget, changeOrigin: true \}", VITE)


@pytest.mark.parametrize("stage", STAGES)
def test_the_keys_stay_behind_the_lock(stage: str) -> None:
    """Until M6-12 part B only the accounts of EARTHX_ACCOUNTS reach /keys, past the Basic Auth (M5-45 plan §5)."""
    assert not [path for path in _open_paths(stage) if path.startswith(KEYS)]


KEYED = "/keyed"


def test_the_tiles_read_with_a_key_go_to_api_never_to_the_tiler_in_both_servers() -> None:
    """M5-47 H6: /keyed/ is a path of @api, the tiler has no key to read with; the dev server passes it on the same way."""
    paths = re.search(r"^\t@api path (.+)$", CADDYFILE, re.MULTILINE)[1].split()
    assert KEYED in paths and KEYED + "/*" in paths
    tiler = re.search(r"^\t@tiler path (.+)$", CADDYFILE, re.MULTILINE)[1].split()
    assert not [path for path in tiler if path.startswith(KEYED)]
    assert re.search(r"'/keyed': \{ target: apiTarget, changeOrigin: true \}", VITE)


@pytest.mark.parametrize("stage", STAGES)
def test_the_tiles_read_with_a_key_stay_behind_the_lock(stage: str) -> None:
    assert not [path for path in _open_paths(stage) if path.startswith(KEYED)]


def test_the_check_asks_the_accounts_and_the_closed_console() -> None:
    assert "$(paths api)" in CHECK_SH
    for path in AUTH_CONSOLE:
        assert path.replace("/*", "/") in CHECK_SH, path
