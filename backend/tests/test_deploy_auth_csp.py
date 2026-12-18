"""The enforced CSP of Keycloak's pages under /auth/ (M6-34, docs/plans/m6/m6-34-csp-auth.md §2, §3).

Keycloak runs only in the probe; here the list of its inline parts (`deploy/auth/csp/inline.tsv`, written by
`deploy/auth/csp/inventory.py` from the theme JAR of the release), the copies of its templates in the theme earthx and
the CSP of the Caddyfile are read as files. A pull request of Dependabot with a new release of Keycloak turns this red
until the list, the copies and the hashes follow it (`docs/betrieb.md` §4.2).
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import re
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AUTH = ROOT / "deploy" / "auth"
LIST = AUTH / "csp" / "inline.tsv"
INVENTORY = AUTH / "csp" / "inventory.py"
LOGIN = AUTH / "theme" / "earthx" / "login"
SCRIPT = LOGIN / "resources" / "js" / "earthx-csp.js"
CADDYFILE = ROOT / "deploy" / "proxy" / "Caddyfile"
COMPOSE = [ROOT / "compose.prod.yaml", AUTH / "compose.probe.yaml"]

# The copies O1-O6 of plan §2.2 and the template of Keycloak each one replaces.
COPIES = {
    "template.ftl": ("keycloak.v2/login/template.ftl", "O1"),
    "passkeys.ftl": ("base/login/passkeys.ftl", "O2"),
    "password-validation.ftl": ("keycloak.v2/login/password-validation.ftl", "O3"),
    "webauthn-register.ftl": ("keycloak.v2/login/webauthn-register.ftl", "O4"),
    "webauthn-authenticate.ftl": ("keycloak.v2/login/webauthn-authenticate.ftl", "O5"),
    "webauthn-error.ftl": ("keycloak.v2/login/webauthn-error.ftl", "O6"),
}
HANDLER = re.compile(r"\son[a-z]+\s*=", re.I)
INLINE_SCRIPT = re.compile(r"<script\b(?![^>]*\bsrc=)([^>]*)>(.*?)</script>", re.S)
DECISION = re.compile(r"^(H\d+(,H\d+)*|O\d+|shadowed|rule:[a-z-]+|unreachable:[a-z0-9-]+)$")


def _sha(text: str) -> str:
    return "sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def _rows(kind: str, text: str | None = None) -> list[list[str]]:
    text = LIST.read_text(encoding="utf-8") if text is None else text
    return [row.split("\t") for row in text.splitlines() if row.split("\t")[0] == kind]


def _version(text: str | None = None) -> str:
    rows = _rows("keycloak", text)
    assert len(rows) == 1
    return rows[0][1]


def _hashes() -> dict[str, list[str]]:
    return {row[1]: row for row in _rows("hash")}


def _csp_auth() -> str:
    match = re.search(r"^\(csp_auth\) \{\n\tContent-Security-Policy \"([^\"]+)\"\n\}$", CADDYFILE.read_text(), re.M)
    assert match, "snippet csp_auth with one Content-Security-Policy"
    return match[1]


def _directives(policy: str) -> dict[str, list[str]]:
    return {part.split()[0]: part.split()[1:] for part in (p.strip() for p in policy.split(";")) if part}


def _copy(name: str) -> str:
    return (LOGIN / name).read_text(encoding="utf-8")


def _o1_scripts() -> dict[str, str]:
    """The inline scripts of the copy of template.ftl. None holds an interpolation, so the page carries them as they
    stand here (M6-34 §1.1 T1, Fassung 2)."""
    scripts = {}
    for match in INLINE_SCRIPT.finditer(_copy("template.ftl")):
        attributes, body = match.groups()
        if "importmap" in attributes:
            scripts["importmap"] = body
        elif "data-once-link" in body:
            scripts["once-link"] = body
        elif "isFirefox" in body:
            scripts["isFirefox"] = body
    return scripts


# --- the list follows the release of Keycloak ---------------------------------------------------------------------

def test_the_list_is_for_the_release_the_compose_files_run() -> None:
    """A pull request of Dependabot with a new tag turns red here: see docs/betrieb.md §4.2 for what to do."""
    for compose in COMPOSE:
        tags = re.findall(r"image: quay\.io/keycloak/keycloak:([^@\s]+)@", compose.read_text())
        assert tags == [_version()], (
            f"{compose.name} runs Keycloak {tags}, deploy/auth/csp/inline.tsv is for {_version()}: run "
            "deploy/auth/csp/inventory.py against the new release (docs/betrieb.md §4.2)")


def test_every_inline_part_of_keycloak_is_decided() -> None:
    parts = _rows("part")
    assert len(parts) > 30
    undecided = [f"{row[1]} {row[2]} {row[6]}" for row in parts if row[5] == "?"]
    assert not undecided, f"decide these parts (M6-34 §2.2): {undecided}"
    for row in parts:
        assert len(row) == 7 and DECISION.match(row[5]), row
        assert re.fullmatch(r"[0-9a-f]{64}", row[3]) and int(row[4]) >= 1, row
    files = {row[1] for row in _rows("file")}
    assert len(files) > 60 and {row[1] for row in parts} <= files


def test_every_hash_of_the_list_is_used_and_in_the_csp_and_nothing_else_is() -> None:
    hashes = _hashes()
    used = {h for row in _rows("part") if row[5].startswith("H") for h in row[5].split(",")}
    used |= {"H1", "H2", "H3"}
    assert set(hashes) == used == {f"H{n}" for n in range(1, 9)}
    in_csp = re.findall(r"'(sha256-[A-Za-z0-9+/]+=*)'", _csp_auth())
    assert in_csp == [hashes[f"H{n}"][2] for n in range(1, 9)], "the hashes of the CSP are H1-H8 in this order"


def test_the_hashes_of_the_copy_of_template_ftl_are_its_scripts() -> None:
    hashes = _hashes()
    scripts = _o1_scripts()
    assert hashes["H1"][2:4] == [_sha(scripts["importmap"]), "o1"]
    assert hashes["H2"][2:4] == [_sha(scripts["once-link"]), "o1"]
    assert hashes["H3"][2:4] == [_sha(scripts["isFirefox"]), "o1"]
    assert all("${" not in script for script in scripts.values())


def test_the_import_map_names_a_fixed_resource_tag_under_the_fixed_path() -> None:
    """Keycloak's own tag is an id of its database (MIGRATION_MODEL), different in the probe and on the server; for any
    other tag of five characters [0-9a-z] its ThemeResource redirects to the own one. The path /auth is fixed by
    KC_HTTP_RELATIVE_PATH in both compose files."""
    assert '"rfc4648": "/auth/resources/00000/common/keycloak/vendor/rfc4648/rfc4648.js"' in _o1_scripts()["importmap"]
    for compose in COMPOSE:
        assert re.findall(r"KC_HTTP_RELATIVE_PATH: (\S+)", compose.read_text()) == ["/auth"], compose.name


def test_the_hashes_of_the_fixed_handlers_are_their_text() -> None:
    hashes = _hashes()
    texts = {"H5": "login.disabled = true; return true;", "H6": "confirmLogout.disabled = true; return true;",
             "H7": "document.forms[0].requestSubmit()", "H8": "document.forms[1].requestSubmit()"}
    for key, text in texts.items():
        assert hashes[key][2:] == [_sha(text), "text", text], key
    assert hashes["H4"][3] == "measured" and re.fullmatch(r"sha256-[A-Za-z0-9+/]{43}=", hashes["H4"][2])


# --- the copies in the theme --------------------------------------------------------------------------------------

def test_the_theme_holds_exactly_the_copies_and_each_names_its_original() -> None:
    assert sorted(p.name for p in LOGIN.glob("*.ftl")) == sorted(COPIES)
    files = {row[1]: row[2] for row in _rows("file")}
    for name, (original, tag) in COPIES.items():
        head = " ".join(_copy(name)[:800].split())
        match = re.match(r"<#-- Copy of (\S+), Keycloak (\S+), sha256 ([0-9a-f]{64}) \(M6-34, \S+ (O\d)\)", head)
        assert match, name
        assert match.groups() == (original, _version(), files[original], tag), (
            f"{name}: its original changed in this release; compare it with the new one and port the change")


def test_the_parts_of_the_copied_templates_are_decided_as_copies() -> None:
    for row in _rows("part"):
        copied = {original: tag for original, tag in COPIES.values()}
        if row[1] in copied:
            assert row[5] == copied[row[1]], row


def test_the_copies_have_no_inline_code_but_the_three_hashed_scripts() -> None:
    for name in COPIES:
        text = _copy(name)
        assert not HANDLER.search(text), f"{name}: an inline handler"
        assert "javascript:" not in text, f"{name}: a javascript: address"
        assert not re.search(r"\sstyle=|<style\b", text), f"{name}: an inline style"
        assert not re.search(r"\s(src|href)=\"https?:", text), f"{name}: something from elsewhere"
        scripts = [m.group(1) + m.group(2)[:40] for m in INLINE_SCRIPT.finditer(text)]
        if name != "template.ftl":
            assert scripts == [], name
    attributes = [m.group(1).strip() for m in INLINE_SCRIPT.finditer(_copy("template.ftl"))]
    assert attributes == ['type="importmap"', 'type="module" async blocking="render"', 'type="module"', ""]
    dark = re.search(r"<#if darkMode>\s*<script type=\"module\" async blocking=\"render\">", _copy("template.ftl"))
    assert dark, "the script of the dark mode stays behind its condition"
    assert "\ndarkMode=false\n" in (LOGIN / "theme.properties").read_text(), "so it is never rendered"


def test_keycloaks_script_for_the_history_lands_in_a_comment_and_the_script_of_the_theme_does_its_work() -> None:
    """After a form Keycloak puts `<SCRIPT> if (typeof history.replaceState …` with the address of the step before the
    first `</head>` (BrowserHistoryHelper, M6-34 §1.5): no hash fits that address, so the copy holds an earlier
    `</head>` in a comment, and js/earthx-csp.js takes the address from there."""
    text = _copy("template.ftl")
    output = re.sub(r"<#--.*?-->", "", text, flags=re.S)
    first = re.search(r"</head>", output, re.I)
    assert first and output[: first.start()].rstrip().endswith("<!--"), "the first </head> of the page is in a comment"
    assert output[: first.start()].count("<head>") == 1 and output.count("</head>") == 2
    script = SCRIPT.read_text(encoding="utf-8")
    assert 'history\\.replaceState\\(\\{\\}, "some title", "([^"]+)"\\);' in script
    assert "address.origin === location.origin" in script and "history.replaceState({}, '', address)" in script


def test_the_values_of_the_session_and_the_domain_are_data_attributes() -> None:
    template = _copy("template.ftl")
    assert 'data-earthx-sso-url="${url.ssoLoginInOtherTabsUrl}"' in template
    assert 'data-earthx-auth-session="${authenticationSession.authSessionIdHash}"' in template
    assert 'data-earthx-href="${url.loginRestartFlowUrl}"' in template
    assert template.count("data-earthx-submit=") == 2 and "data-earthx-navigate" in template
    assert '<script type="module" src="${url.resourcesPath}/js/earthx-csp.js"></script>' in template
    assert 'data-challenge="${challenge}"' in _copy("passkeys.ftl")
    assert 'data-challenge="${challenge}"' in _copy("webauthn-authenticate.ftl")
    assert 'data-challenge="${challenge}"' in _copy("webauthn-register.ftl")
    assert 'data-earthx-execution="${execution}"' in _copy("webauthn-error.ftl")
    assert 'id="earthx-password-policy"' in _copy("password-validation.ftl")


def test_every_data_attribute_the_script_reads_is_written_by_a_copy() -> None:
    script = SCRIPT.read_text(encoding="utf-8")
    copies = "".join(_copy(name) for name in COPIES)
    written = set(re.findall(r"\sdata-([a-z][a-z0-9-]*)", copies))
    camel = {re.sub(r"-([a-z])", lambda m: m[1].upper(), name) for name in written}
    read = set(re.findall(r"(?<!node\.)\b(?:dataset|data)\.([A-Za-z]+)", script))  # node.data: a comment
    assert read <= camel, sorted(read - camel)
    for selector in re.findall(r"\[data-([a-z-]+)\]", script):
        assert selector in written, selector
    policy = re.search(r"\['length', 'maxLength', 'lowerCase', 'upperCase', 'digits', 'specialChars'\]", script)
    assert policy, "the rules of password-validation.ftl"
    for name in ("length", "maxLength", "lowerCase", "upperCase", "digits", "specialChars"):
        assert name in camel and f"{name}Error" in camel, name


def test_the_script_runs_only_keycloaks_own_modules_and_no_code_from_strings() -> None:
    script = SCRIPT.read_text(encoding="utf-8")
    assert re.findall(r"^import .* from '([^']+)';$", script, re.M) == ["./authChecker.js", "./password-policy.js"]
    dynamic = re.findall(r"\bimport\(([^)]*)\)", script)
    assert dynamic == ["'./passkeysConditionalAuth.js'", "'./webauthnAuthenticate.js'", "'./webauthnAuthenticate.js'",
                       "'./webauthnRegister.js'"], "the modules that need rfc4648 load only where they are used"
    assert not re.search(r"\beval\b|new Function|innerHTML|setAttribute\('on|\.on[a-z]+\s*=", script)


# --- the CSP of /auth/ --------------------------------------------------------------------------------------------

def test_the_csp_of_auth_has_no_open_door() -> None:
    directives = _directives(_csp_auth())
    assert directives["script-src"][:2] == ["'self'", "'unsafe-hashes'"]
    assert len(directives["script-src"]) == 10
    for name, values in directives.items():
        for value in values:
            assert value not in ("'unsafe-inline'", "'unsafe-eval'", "'strict-dynamic'", "*", "https:", "http:"), name
            assert not value.startswith(("http", "{$")), f"{name}: no host"
    assert directives["style-src"] == ["'self'"]
    assert directives["img-src"] == ["'self'", "data:"]
    assert directives["connect-src"] == directives["font-src"] == directives["default-src"] == ["'self'"]
    assert directives["base-uri"] == directives["form-action"] == ["'self'"]


def test_the_csp_of_auth_is_as_strict_as_keycloaks_own_or_stricter() -> None:
    """The deferred header of the proxy replaces Keycloak's (frame-src 'self'; frame-ancestors 'self';
    object-src 'none'; BrowserSecurityHeaders of 26.8.3): none of its directives may get wider (M6-34 §4, F5 = 1)."""
    directives = _directives(_csp_auth())
    assert directives["frame-src"] == ["'self'"]
    assert directives["frame-ancestors"] == ["'none'"]
    assert directives["object-src"] == ["'none'"]


# --- the generator ------------------------------------------------------------------------------------------------

def _inventory():
    # No __pycache__ under deploy/: test_deploy_setup.py reads every file there (M6-34).
    spec = importlib.util.spec_from_file_location("inventory", INVENTORY)
    module = importlib.util.module_from_spec(spec)
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


def _jar(tmp_path: Path, version: str, files: dict[str, str]) -> Path:
    jar = tmp_path / f"org.keycloak.keycloak-themes-{version}.jar"
    with zipfile.ZipFile(jar, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return jar


def test_the_generator_keeps_decisions_and_marks_what_changed(tmp_path: Path) -> None:
    inventory = _inventory()
    login = '<form onsubmit="login.disabled = true; return true;"></form>'
    jar = _jar(tmp_path, "26.8.3", {
        "theme/keycloak.v2/login/login.ftl": login,
        "theme/keycloak.v2/login/template.ftl": '<script type="module">x()</script>',
        "theme/base/login/login.ftl": '<script>old()</script>',
        "theme/base/login/logout-confirm.ftl": '<form onsubmit="confirmLogout.disabled = true; return true;">',
        "theme/keycloak.v2/login/messages/messages_en.properties": "x=y",
    })
    text = inventory.inventory(jar)
    assert _version(text) == "26.8.3"
    parts = {(row[1], row[2]): row[5] for row in _rows("part", text)}
    assert parts == {
        ("keycloak.v2/login/login.ftl", "handler"): "H5",
        ("keycloak.v2/login/template.ftl", "script"): "O1",
        ("base/login/login.ftl", "script"): "shadowed",
        ("base/login/logout-confirm.ftl", "handler"): "H6",
    }
    assert [row[1] for row in _rows("hash", text)] == [f"H{n}" for n in range(1, 9)]

    jar = _jar(tmp_path, "26.9.0", {"theme/keycloak.v2/login/login.ftl": login.replace("true;\"", "true; \"")})
    parts = {(row[1], row[2]): row[5] for row in _rows("part", inventory.inventory(jar))}
    assert parts == {("keycloak.v2/login/login.ftl", "handler"): "?"}, "a changed part is undecided"


def test_the_generator_finds_every_kind_of_inline_part() -> None:
    inventory = _inventory()
    text = ('<script src="a.js"></script><script type="module">\n  run();\n</script>'
            '<a href="javascript:go()" onclick="x()" style="display:none">'
            "<b onmouseover='y()'></b><style>p{}</style>")
    found = sorted((kind, n) for kind, _, n, _ in inventory.parts(text))
    assert found == [("handler", 1), ("handler", 1), ("javascript-url", 1), ("script", 1), ("style-attribute", 1),
                     ("style-element", 1)]


@pytest.mark.parametrize("argv", [[], ["a", "b", "c"], ["a", "--force"]])
def test_the_generator_refuses_wrong_arguments(argv: list[str]) -> None:
    assert _inventory().main(argv) == 2


def test_the_generator_refuses_a_source_without_templates(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no template"):
        _inventory().templates(_jar(tmp_path, "26.8.3", {"theme/keycloak.v2/login/messages/x.properties": ""}))
    with pytest.raises(SystemExit, match="version comes from the name"):
        _inventory().version_of(tmp_path / "themes.jar")
