"""The enforced import-linter contracts still match architekturplan.md 3.1.

`.importlinter` gates every pull request since M1-02 (docs/adr/0002-testaufteilung.md).
This test keeps the file honest: it parses `.importlinter` and compares the
allowed imports it implies against the table in the architecture plan, which
is restated here.
"""

from __future__ import annotations

import configparser
from pathlib import Path

import pytest

CONFIG = Path(__file__).resolve().parents[2] / ".importlinter"

# architekturplan.md 3.1, column "Darf importieren". `api` may import everything,
# `datasets` is isolated; both are checked separately below.
ALLOWED_IMPORTS = {
    "gateway": set(),
    "catalog": {"gateway"},
    "adapters": {"gateway", "catalog"},
    "readers": {"gateway"},
    "access": {"readers", "catalog"},
    "processing": {"access", "readers", "catalog"},
    "jobs": {"processing", "objectstore"},
    "discovery": {"adapters", "catalog", "gateway"},
    "identity": set(),
    "objectstore": set(),
    "runner": {"processing", "catalog"},
}
ALL_MODULES = set(ALLOWED_IMPORTS) | {"api", "datasets"}

#: adr/0016 F2: of `catalog`, the runner reaches only these two.
RUNNER_CATALOG_MODULES = {"datasets", "registry"}


@pytest.fixture(scope="module")
def config() -> configparser.ConfigParser:
    parser = configparser.ConfigParser()
    assert parser.read(CONFIG, encoding="utf-8"), f"{CONFIG} is missing or unreadable"
    return parser


def _root_modules() -> set[str]:
    """Modules living directly in `backend/earthx/`, outside the eleven of 3.1.

    They carry no contract of their own — there is no column for them in the
    table — but they are code that must not open a connection, so the client
    contract has to cover them. Read from disk rather than listed, so a new one
    fails this suite until `.importlinter` names it.
    """
    root = CONFIG.parent / "backend" / "earthx"
    return {path.stem for path in root.glob("*.py") if path.stem != "__init__"}


def _catalog_submodules() -> set[str]:
    """Every module and package of `catalog`, read from disk like :func:`_root_modules`."""
    root = CONFIG.parent / "backend" / "earthx" / "catalog"
    files = {path.stem for path in root.glob("*.py") if path.stem != "__init__"}
    packages = {path.parent.name for path in root.glob("*/__init__.py")}
    return files | packages


def _modules(parser: configparser.ConfigParser, section: str, option: str) -> set[str]:
    raw = parser.get(section, option, fallback="")
    return {line.strip().removeprefix("earthx.") for line in raw.splitlines() if line.strip()}


def test_contracts_are_enforced_in_pull_requests(config: configparser.ConfigParser) -> None:
    """CI must gate on the contracts now that backend/earthx/ exists (M1-02)."""
    assert config.get("importlinter", "root_package") == "earthx"
    workflow = (CONFIG.parent / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "lint-imports" in workflow
    # workflow_dispatch is still the trigger that lets it be run manually too,
    # but it must no longer be the *only* way the job runs.
    assert workflow.count("workflow_dispatch") == 1


@pytest.mark.parametrize("module", sorted(ALLOWED_IMPORTS))
def test_every_module_has_a_contract(config: configparser.ConfigParser, module: str) -> None:
    assert config.has_section(f"importlinter:contract:{module}")


@pytest.mark.parametrize("module", sorted(ALLOWED_IMPORTS))
def test_forbidden_modules_are_the_complement_of_the_allowed_ones(
    config: configparser.ConfigParser, module: str
) -> None:
    forbidden = _modules(config, f"importlinter:contract:{module}", "forbidden_modules")
    expected = ALL_MODULES - ALLOWED_IMPORTS[module] - {module}
    if module == "runner":
        expected |= {f"catalog.{name}" for name in _catalog_submodules() - RUNNER_CATALOG_MODULES}
    assert forbidden == expected


def test_the_two_catalog_modules_the_runner_may_import_exist() -> None:
    """adr/0016 F2: the complement above forbids every other module of `catalog`, a new one included."""
    assert RUNNER_CATALOG_MODULES <= _catalog_submodules()


def test_datasets_stay_isolated(config: configparser.ConfigParser) -> None:
    section = "importlinter:contract:datasets-isolated"
    assert _modules(config, section, "forbidden_modules") == {"datasets"}
    assert _modules(config, section, "source_modules") == ALL_MODULES - {"datasets", "api"}


@pytest.mark.parametrize("module", sorted(ALLOWED_IMPORTS))
def test_module_boundary_contracts_only_count_direct_imports(
    config: configparser.ConfigParser, module: str
) -> None:
    """M2-01 (ENTSCHEIDUNGSLOG 2026-09-20, "Importverträge zählen direkte Importe").

    Column 3 of architekturplan.md 3.1 allows chains such as
    `access -> readers -> gateway` and `processing -> catalog -> gateway`. With
    import-linter's default chain-counting behaviour those chains were
    indistinguishable from a direct `access -> gateway` import, so each of the
    nine module-boundary contracts sets `allow_indirect_imports = True`.
    """
    assert config.getboolean(f"importlinter:contract:{module}", "allow_indirect_imports") is True


@pytest.mark.parametrize(
    "contract",
    [
        "datasets-isolated",
        "no-database-in-worker-core",
        "no-object-store-in-worker-core",
        "no-platform-services-in-runner",
    ],
)
def test_the_chain_sensitive_contracts_keep_counting_chains(
    config: configparser.ConfigParser, contract: str
) -> None:
    """KLAERUNGEN B9: for the worker-core and dataset-isolation rules the chain

    itself is the violation (e.g. `processing -> catalog -> psycopg`), so
    these contracts must NOT set `allow_indirect_imports`.
    """
    assert not config.has_option(f"importlinter:contract:{contract}", "allow_indirect_imports")


def test_http_clients_are_confined_to_gateway(config: configparser.ConfigParser) -> None:
    section = "importlinter:contract:http-only-in-gateway"
    assert _modules(config, section, "source_modules") == (ALL_MODULES - {"gateway"}) | _root_modules()
    forbidden = _modules(config, section, "forbidden_modules")
    for client in {"httpx", "requests", "urllib", "pystac_client", "aiohttp", "botocore", "urllib3"}:
        assert client in forbidden


def test_h5py_is_confined_to_discovery(config: configparser.ConfigParser) -> None:
    """adr/0029 F1, §8a.4: only `discovery` opens an HDF5 file; the readers fetch chunks through `gateway`."""
    section = "importlinter:contract:h5py-only-in-discovery"
    assert _modules(config, section, "source_modules") == (ALL_MODULES - {"discovery"}) | _root_modules()
    assert _modules(config, section, "forbidden_modules") == {"h5py"}


def test_the_exceptions_to_the_client_contract_are_one_import_each(config: configparser.ConfigParser) -> None:
    """adr/0015 F2: the object store's client may import `botocore`; I14 (M6-17b): `identity.idp_client` may import
    `httpx`, to the internal address of the IdP; I15: `identity.mailer` may import `smtplib`, to the SMTP relay.

    An exception for a module rather than an import would let a second file in
    `objectstore` or `identity` open connections unseen (measured, adr/0015 §3.5).
    """
    expected = {
        "http-only-in-gateway": ["earthx.objectstore.client -> botocore", "earthx.identity.idp_client -> httpx"],
        "identity-http-only-to-idp": ["earthx.identity.idp_client -> httpx"],
        "smtp-only-in-identity-mailer": ["earthx.identity.mailer -> smtplib"],
    }
    for contract in config.sections():
        name = contract.removeprefix("importlinter:contract:")
        lines = [line.strip() for line in config.get(contract, "ignore_imports", fallback="").splitlines() if line]
        assert lines == expected.get(name, []), contract


def test_identity_reaches_no_client_but_its_own(config: configparser.ConfigParser) -> None:
    """I14: no other file of `identity` imports an HTTP or S3 client; the list is the one of `gateway`'s contract."""
    section = "importlinter:contract:identity-http-only-to-idp"
    assert _modules(config, section, "source_modules") == {"identity"}
    assert _modules(config, section, "forbidden_modules") == _modules(
        config, "importlinter:contract:http-only-in-gateway", "forbidden_modules"
    )


def test_mail_leaves_only_through_the_mailer_of_identity(config: configparser.ConfigParser) -> None:
    """I15 (Otto, 08.12.2026): `smtplib` in no module of the package but `identity.mailer`, root modules included."""
    section = "importlinter:contract:smtp-only-in-identity-mailer"
    assert _modules(config, section, "source_modules") == ALL_MODULES | _root_modules()
    assert _modules(config, section, "forbidden_modules") == {"smtplib"}


def test_the_worker_core_reaches_no_database(config: configparser.ConfigParser) -> None:
    """KLAERUNGEN B9: no database, queue, object store or internal API in the core.

    Guarded rather than only stated since M1-04b, which is when psycopg became a real
    dependency. Reading the data sources through `gateway` stays allowed. Since M4-08a
    only `processing` is the core: `jobs` is the shell with the queue and may use
    psycopg (M4 Q4, adr/0013 §6.1), and the contract names the pool and the async
    driver as well.
    """
    section = "importlinter:contract:no-database-in-worker-core"
    assert _modules(config, section, "source_modules") == {"processing"}
    assert _modules(config, section, "forbidden_modules") == {"psycopg", "psycopg_pool", "asyncpg"}


def test_the_worker_core_reaches_no_object_store(config: configparser.ConfigParser) -> None:
    """KLAERUNGEN B9, adr/0015 §4.2 point 4, M4 R2: a contract of its own for `processing`.

    `jobs` may import `objectstore`, so it cannot be a source here, and the rule is
    not folded into `no-database-in-worker-core`, where `jobs` is one.
    """
    section = "importlinter:contract:no-object-store-in-worker-core"
    assert _modules(config, section, "source_modules") == {"processing"}
    assert _modules(config, section, "forbidden_modules") == {"objectstore", "botocore"}


def test_the_local_runner_reaches_no_database_and_no_object_store(config: configparser.ConfigParser) -> None:
    """adr/0016 F2 with its condition: the chain rule of the core, in a contract of its own (M4 R2)."""
    section = "importlinter:contract:no-platform-services-in-runner"
    assert _modules(config, section, "source_modules") == {"runner"}
    assert _modules(config, section, "forbidden_modules") == {
        "psycopg",
        "psycopg_pool",
        "asyncpg",
        "objectstore",
        "botocore",
    }


def test_every_module_exists_as_a_package() -> None:
    """architekturplan.md 3.1: all eleven modules exist, today as empty packages."""
    earthx_root = CONFIG.parent / "backend" / "earthx"
    for module in ALL_MODULES:
        assert (earthx_root / module / "__init__.py").is_file(), module
