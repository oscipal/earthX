"""No outgoing request outside the gateway (M1 acceptance, KLAERUNGEN B8).

B8 splits this criterion in two: (a) a static rule that HTTP and S3 clients are
imported only in `gateway`, and (b) tests that every URL handed to rasterio or
GDAL passed `gateway` first. This file carries (a), and carries it twice: once
as the `lint-imports` contract that gates every pull request, and once here as
a walk over the syntax tree, which also sees an import hidden inside a function
and covers modules the contract does not list.

Part (b) needs a caller, and `readers` does not exist yet. What M1-03 can do
for it is make the wrong call impossible to write: `vsicurl_path` accepts a
`CheckedUrl` and nothing else. The rest belongs to the first reader and to the
acceptance report in M1-10.
"""

from __future__ import annotations

import ast
import configparser
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
PACKAGE = REPO / "backend" / "earthx"
CONTRACT = "importlinter:contract:http-only-in-gateway"

# The contract may grow, but never below this: these are the packages that can
# open a connection of their own. `httpx2` and `obstore` joined in M2-04 (adr/0006
# §3.2, Otto's answer 6): `rio-tiler` fetches STAC items over `httpx2`, and
# `titiler.xarray` would bring `obstore` with M2-09. `botocore` and `urllib3` joined
# in M4-06 (adr/0015 §3.6, §4.3), `huggingface_hub` in M5-23: `tokenizers` brings it and fetches models with it.
CORE = frozenset(
    {
        "httpx", "httpx2", "requests", "urllib", "aiohttp", "pystac_client", "boto3", "obstore", "botocore", "urllib3",
        "huggingface_hub",
    }
)

# The exceptions, one import each and the same lines `.importlinter` ignores: the object store's client may import
# `botocore` (adr/0015 F2), the client of `identity` `httpx`, to the internal address of the IdP only (I14, M6-17b).
EXCEPTIONS = {
    PACKAGE / "objectstore" / "client.py": frozenset({"botocore"}),
    PACKAGE / "identity" / "idp_client.py": frozenset({"httpx"}),
}
# I15 (Otto, 08.12.2026): mail leaves only through `identity.mailer`, to the SMTP relay.
MAILER = PACKAGE / "identity" / "mailer.py"

# `rio_tiler.io.stac` is the way rio-tiler fetches by itself, and the list above
# cannot name it: import-linter refuses a subpackage of an external package as a
# forbidden module ("subpackages of external packages are not valid", adr/0006 §5).
# Both spellings, because `rio_tiler/io/__init__.py` exports the class, so
# `from rio_tiler.io import STACReader` is the more likely way in than the submodule.
STAC_READER = ("rio_tiler.io.stac", "STACReader")


def forbidden_modules() -> frozenset[str]:
    """The forbidden list of the contract that CI enforces, read from the file itself."""
    parser = configparser.ConfigParser(allow_no_value=True)
    parser.read(REPO / ".importlinter")
    return frozenset(parser[CONTRACT]["forbidden_modules"].split())


def imported_roots(source: str) -> set[str]:
    """Every top-level package the source imports, including inside a function."""
    roots: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def modules_outside_gateway() -> list[Path]:
    return sorted(path for path in PACKAGE.rglob("*.py") if "gateway" not in path.relative_to(PACKAGE).parts)


def test_the_contract_that_ci_enforces_still_names_every_client() -> None:
    assert CORE <= forbidden_modules()


@pytest.mark.parametrize("path", modules_outside_gateway(), ids=lambda path: str(path.relative_to(PACKAGE)))
def test_no_module_outside_the_gateway_imports_a_client(path: Path) -> None:
    allowed = EXCEPTIONS.get(path, frozenset())
    assert not imported_roots(path.read_text(encoding="utf-8")) & (forbidden_modules() - allowed)


def test_the_exception_is_used_and_covers_nothing_else() -> None:
    """An exception nobody needs any more should go, rather than wait for a second use."""
    for path, allowed in EXCEPTIONS.items():
        assert imported_roots(path.read_text(encoding="utf-8")) & forbidden_modules() == allowed


@pytest.mark.parametrize("path", sorted(PACKAGE.rglob("*.py")), ids=lambda path: str(path.relative_to(PACKAGE)))
def test_no_module_but_the_mailer_of_identity_sends_mail(path: Path) -> None:
    roots = imported_roots(path.read_text(encoding="utf-8"))
    assert ("smtplib" in roots) == (path == MAILER)


def test_the_gateway_itself_does_import_one() -> None:
    """Otherwise the rule above would be satisfied by a package that fetches nothing."""
    assert "httpx" in imported_roots((PACKAGE / "gateway" / "client.py").read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", modules_outside_gateway(), ids=lambda path: str(path.relative_to(PACKAGE)))
def test_no_module_imports_the_stac_reader_of_rio_tiler(path: Path) -> None:
    """Items come from `adapters`, through `gateway`, and from nowhere else.

    A plain name comparison rather than the syntax tree above: it catches both
    spellings and an import inside a function, and it is the only place this rule can
    be checked at all (import-linter rejects the contract that would express it).
    """
    source = path.read_text(encoding="utf-8")
    assert not [name for name in STAC_READER if name in source]


@pytest.mark.parametrize("path", modules_outside_gateway(), ids=lambda path: str(path.relative_to(PACKAGE)))
def test_no_module_loads_a_model_or_tokenizer_from_a_hub(path: Path) -> None:
    """The embedding model of the search comes from files of the image (M5-23 plan §4.2): `Tokenizer.from_pretrained`
    would fetch from Hugging Face itself, past `gateway`, without importing any client."""
    assert "from_pretrained" not in path.read_text(encoding="utf-8")


def test_the_stac_reader_check_would_notice_the_import_it_forbids() -> None:
    """Otherwise it would pass by looking for something nobody writes that way."""
    for spelling in ("from rio_tiler.io.stac import STACReader", "from rio_tiler.io import STACReader"):
        assert [name for name in STAC_READER if name in spelling]


def test_the_walk_sees_an_import_hidden_inside_a_function() -> None:
    """The check is only worth having if it catches what the eye would miss."""
    source = "def fetch(url):\n    import httpx\n    return httpx.get(url)\n"
    assert imported_roots(source) & forbidden_modules() == {"httpx"}
