"""The inline parts of Keycloak's login templates, for the CSP of /auth/ (M6-34, docs/plans/m6/m6-34-csp-auth.md §3).

    python deploy/auth/csp/inventory.py <themes.jar or directory with theme/> [--write]

Reads every template of `theme/keycloak.v2/login/` and `theme/base/login/` (the parents of the theme earthx) from the
theme JAR of a Keycloak release (`lib/lib/main/org.keycloak.keycloak-themes-<version>.jar` of the distribution) or from
`themes/src/main/resources` of a checkout of its tag, and lists per template its digest and per inline part (script
without `src`, handler `on...=`, `javascript:` address, `style=` attribute, `<style>`) its kind, the digest of its raw
text and the decision for the CSP. Without `--write` it prints the new list; with it, it replaces `inline.tsv` beside
this file. Decisions and the rows `hash` of the old list stay; a part that is new or changed gets `?`, which the test
(backend/tests/test_deploy_auth_csp.py) refuses until someone decides it. Fetches nothing.
"""

from __future__ import annotations

import hashlib
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIST = HERE / "inline.tsv"
THEME = HERE.parent / "theme" / "earthx" / "login"
PARENTS = ("keycloak.v2", "base")

HEADER = """\
# The inline parts of Keycloak's login templates and what the CSP of /auth/ does with each (M6-34,
# docs/plans/m6/m6-34-csp-auth.md §2, §3). Written by deploy/auth/csp/inventory.py; only the column `decision` and the
# rows `hash` are edited by hand. Columns, tab-separated:
#   keycloak <version>                    the release the list was made from (= the tag of `auth` in the compose files)
#   file <template> <sha256>              every template of the parents of the theme earthx
#   part <template> <kind> <sha256> <n> <decision> <excerpt>
#                                         kind: script, handler, javascript-url, style-attribute, style-element;
#                                         sha256 of the raw text in the template; n occurrences; decision: H<n> (hash in
#                                         the CSP), O<n> (copy in the theme), shadowed (a template of keycloak.v2 or of
#                                         the theme earthx of the same name is used instead), rule:<name> or
#                                         unreachable:<reason>; ? = not decided
#   hash <id> <sha256-base64> <source> [<text>]
#                                         source: o1 (the test computes it from the copy of template.ftl), text (from
#                                         <text>), measured (rendered page, session and probe)
"""

KINDS = (
    ("script", re.compile(r"<script\b(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S)),
    ("handler", re.compile(r"\son[a-z]+=(?:\"([^\"]*)\"|'([^']*)')")),
    ("javascript-url", re.compile(r"\shref=\"(javascript:[^\"]*)\"")),
    ("style-attribute", re.compile(r"\sstyle=\"([^\"]*)\"")),
    ("style-element", re.compile(r"(<style\b[^>]*>)")),
)
# An address in an excerpt (a comment of Keycloak) is no host of ours; the list keeps only `<url>` (M6-34).
URL = re.compile(r"https?://\S+")
COPY = re.compile(r"Copy of (\S+), Keycloak (\S+), sha256\s+([0-9a-f]{64}) \(M6-34, [^)]* (O\d+)\)")


def sha256(text: bytes) -> str:
    return hashlib.sha256(text).hexdigest()


def templates(source: Path) -> dict[str, bytes]:
    """`<parent>/login/<name>.ftl` -> bytes, for both parents."""
    wanted = re.compile(r"^theme/(" + "|".join(re.escape(p) for p in PARENTS) + r")/login/[^/]+\.ftl$")
    found: dict[str, bytes] = {}
    if source.is_file():
        with zipfile.ZipFile(source) as jar:
            for name in jar.namelist():
                if wanted.match(name):
                    found[name.removeprefix("theme/")] = jar.read(name)
    else:
        root = source / "theme" if (source / "theme").is_dir() else source
        for path in sorted(root.glob("*/login/*.ftl")):
            name = "theme/" + path.relative_to(root).as_posix()
            if wanted.match(name):
                found[name.removeprefix("theme/")] = path.read_bytes()
    if not found:
        raise SystemExit(f"inventory: no template of {', '.join(PARENTS)} under {source}")
    return dict(sorted(found.items()))


def version_of(source: Path) -> str:
    match = re.search(r"keycloak-themes-(\d[\w.-]*)\.jar$", source.name)
    if not match:
        raise SystemExit("inventory: the version comes from the name of the JAR (org.keycloak.keycloak-themes-<v>.jar)")
    return match[1]


def copies() -> dict[str, str]:
    """Template of a parent -> O<n>, from the head of each copy in the theme earthx."""
    found = {}
    for path in sorted(THEME.glob("*.ftl")):
        match = COPY.search(" ".join(path.read_text(encoding="utf-8")[:1000].split()))
        if match:
            found[match[1]] = match[4]
    return found


def parts(text: str) -> list[tuple[str, str, int, str]]:
    """(kind, sha256 of the raw part, occurrences, excerpt) per distinct part of a template."""
    counted: dict[tuple[str, str], list] = {}
    for kind, pattern in KINDS:
        for match in pattern.finditer(text):
            raw = next(group for group in match.groups() if group is not None)
            key = (kind, sha256(raw.encode()))
            entry = counted.setdefault(key, [0, URL.sub("<url>", " ".join(raw.split()))[:70]])
            entry[0] += 1
    return [(kind, digest, n, excerpt) for (kind, digest), (n, excerpt) in counted.items()]


def old_list() -> tuple[dict[tuple[str, str, str], str], list[str]]:
    decisions: dict[tuple[str, str, str], str] = {}
    hashes: list[str] = []
    if LIST.exists():
        for row in LIST.read_text(encoding="utf-8").splitlines():
            cells = row.split("\t")
            if cells[0] == "part":
                decisions[(cells[1], cells[2], cells[3])] = cells[5]
            elif cells[0] == "hash":
                hashes.append(row)
    return decisions, hashes


def inventory(source: Path) -> str:
    found = templates(source)
    version = version_of(source) if source.is_file() else None
    decisions, hashes = old_list()
    if version is None:
        old = LIST.read_text(encoding="utf-8") if LIST.exists() else ""
        match = re.search(r"^keycloak\t(\S+)$", old, re.M)
        version = match[1] if match else "?"
    copied = copies()
    names = {name.split("/", 2)[2] for name in found if name.startswith("keycloak.v2/")}
    own = {path.name for path in THEME.glob("*.ftl")}
    rows = [f"keycloak\t{version}"]
    rows += [f"file\t{name}\t{sha256(data)}" for name, data in found.items()]
    for name, data in found.items():
        parent, _, file = name.split("/", 2)
        for kind, digest, n, excerpt in parts(data.decode("utf-8")):
            if name in copied:
                decision = copied[name]
            elif (parent == "base" and file in names) or file in own:
                decision = "shadowed"
            else:
                decision = decisions.get((name, kind, digest), "?")
            excerpt = excerpt.replace("\t", " ")
            rows.append(f"part\t{name}\t{kind}\t{digest}\t{n}\t{decision}\t{excerpt}")
    return HEADER + "\n".join(rows + hashes) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) not in (1, 2) or (len(argv) == 2 and argv[1] != "--write"):
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    text = inventory(Path(argv[0]))
    if len(argv) == 2:
        LIST.write_text(text, encoding="utf-8")
        undecided = text.count("\t?\t")
        print(f"inventory: {LIST.name} written, {undecided} part(s) undecided")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
