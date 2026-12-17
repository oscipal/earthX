"""The registry of this process, read from the curated YAML entries (KLAERUNGEN B13 stage 2, adr/0025 §7).

Each dataset is one file under ``backend/catalog/datasets/``, the datasets that left the registry are
``backend/catalog/retired.yaml`` (adr/0017). ``catalog.entry_files`` turns a file into the same
:class:`~earthx.catalog.registry.DatasetConfig` the entries were in Python up to M4, with every check of the
dataclasses; callers notice nothing. :func:`registry` builds the registry once per process, the one place every
process asks (docs/plans/m5/m5-13-yaml-lader.md §3.2).

Prototype entries (adr/0024) lie in a directory of their own that is never in an image; they are read only when
``EARTHX_PROTOTYPE_SOURCES`` names it, ``EARTHX_PROFILE`` is ``local`` and ``CI`` is not set (R5). Any other setting
with the path is an error at the start, not a quiet omission (:func:`prototype_dir_from_env`).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from functools import cache
from pathlib import Path

import earthx
from earthx.catalog.categories import CATEGORIES_FILE, read_categories
from earthx.catalog.entry_files import EntryFileError, load_entry, load_retired
from earthx.catalog.hosts import HOSTS_FILE, HostLimit, load_address_separate, load_blocked, load_host_limits
from earthx.catalog.providers import PROVIDERS_FILE, load_providers
from earthx.catalog.registry import ConfigError, DatasetConfig, DatasetRegistry, LegalStatus
from earthx.catalog.sources import read_sources

__all__ = [
    "CATALOG_DIR",
    "PROFILES",
    "InstanceSettingError",
    "forget_registry",
    "prototype_dir_from_env",
    "read_registry",
    "registry",
]

LOGGER = logging.getLogger(__name__)

# Where the curated entries lie (adr/0025 §7.1): `backend/catalog` in the repo, `/app/catalog` in the image. A constant
# of the package, never a variable of the environment.
CATALOG_DIR = Path(earthx.__file__).resolve().parents[1] / "catalog"
_README = "README.md"


def _entry_files(directory: Path, beside: frozenset[str] = frozenset()) -> list[Path]:
    """The ``*.yaml`` files of ``directory``; anything else but a README and ``beside`` is an error, so a stray file is noticed."""
    try:
        listing = sorted(directory.iterdir())
    except OSError as error:
        raise EntryFileError(f"{directory.name}: the directory cannot be read ({type(error).__name__})") from None
    files = []
    for path in listing:
        if path.name == _README or path.name in beside:
            continue
        if not path.is_file() or path.suffix != ".yaml":
            raise EntryFileError(f"{directory.name}/{path.name}: only <dataset_id>.yaml files and a README belong here")
        files.append(path)
    return files


#: The variables of the start check (adr/0024 R5, adr/0025 §7.4).
PROFILE_VARIABLE = "EARTHX_PROFILE"
PROTOTYPE_VARIABLE = "EARTHX_PROTOTYPE_SOURCES"
#: The profiles an instance may name (adr/0025 §7.4); in M5 only `local` changes anything.
PROFILES = ("local", "ci", "cloud")


class InstanceSettingError(ConfigError):
    """A setting of the instance that keeps a process from starting; the text names variables, never their values."""


def prototype_dir_from_env(environ: Mapping[str, str] = os.environ) -> Path | None:
    """The directory of the prototype entries, or None where the instance reads none (adr/0024 R5, plan §3.5).

    ``EARTHX_PROFILE`` is free without the path (A5) but never an unknown value. ``CI`` counts as set with any
    value that is not empty, ``false`` included (A6).
    """
    profile = environ.get(PROFILE_VARIABLE, "").strip()
    if profile and profile not in PROFILES:
        raise InstanceSettingError(f"{PROFILE_VARIABLE} is set to a profile other than {', '.join(PROFILES)}")
    path = environ.get(PROTOTYPE_VARIABLE, "").strip()
    if not path:
        return None
    if profile != "local":
        raise InstanceSettingError(f"{PROTOTYPE_VARIABLE} is set, but {PROFILE_VARIABLE} is not local (adr/0024 R5)")
    if environ.get("CI", "").strip():
        raise InstanceSettingError(f"{PROTOTYPE_VARIABLE} is set in CI (adr/0024 R5)")
    directory = Path(path)
    if not directory.is_dir():
        raise InstanceSettingError(f"{PROTOTYPE_VARIABLE} names no directory")
    return directory


def _entries(directory: Path, status: LegalStatus, beside: frozenset[str] = frozenset()) -> tuple[DatasetConfig, ...]:
    """The entries of ``directory``, each with ``status``: released ones are cleared, prototypes unclear (R3)."""
    entries = tuple(load_entry(path) for path in _entry_files(directory, beside))
    for entry in entries:
        if entry.legal_status is not status:
            raise EntryFileError(
                f"{directory.name}/{entry.dataset_id}.yaml: an entry here has legal_status {status.value}"
            )
    return entries


def read_registry(catalog_dir: Path = CATALOG_DIR, prototype_dir: Path | None = None) -> DatasetRegistry:
    """The registry from ``catalog_dir/datasets`` and ``catalog_dir/retired.yaml``, plus the prototype entries of
    ``prototype_dir`` where one is given."""
    entries = _entries(catalog_dir / "datasets", LegalStatus.CLEARED)
    if prototype_dir is not None:
        # The prototype directory may keep the limits of its own hosts next to its entries (M5-36 §3.1).
        entries += _entries(prototype_dir, LegalStatus.UNCLEAR, beside=frozenset({HOSTS_FILE}))
    known = read_categories(catalog_dir / CATEGORIES_FILE.name).ids
    for entry in entries:
        if entry.category not in known:
            raise EntryFileError(f"{entry.dataset_id}: category {entry.category} is not one of categories.yaml")
    hosts = dict(load_host_limits(catalog_dir / HOSTS_FILE))
    if prototype_dir is not None:
        hosts = _with_prototype_hosts(hosts, prototype_dir / HOSTS_FILE)
    # The hosts of the harvest seed have their limits in the same file (M5-19 F6); only `discovery` reads the sources
    # for more than their hosts.
    sources = read_sources(catalog_dir / "sources")
    seed_hosts = frozenset(source.host for source in sources.values())
    # The files of the boundary sets are read by the worker through `gateway` like any other (A21a).
    from earthx.catalog.boundaries import boundary_hosts  # boundaries.py takes CATALOG_DIR from here

    seed_hosts |= boundary_hosts(catalog_dir / "boundaries.yaml")
    # Checked with the registry, so that a wrong line fails in CI and in catalog-load; `gateway` reads the hosts of the
    # list itself (M6-31).
    load_blocked(catalog_dir / HOSTS_FILE)
    return DatasetRegistry(
        entries,
        retired=load_retired(catalog_dir / "retired.yaml"),
        hosts=hosts,
        seed_hosts=seed_hosts,
        source_ids=frozenset(sources),
        address_separate=load_address_separate(catalog_dir / HOSTS_FILE),
        providers=load_providers(catalog_dir / PROVIDERS_FILE),
    )


def _with_prototype_hosts(hosts: dict[str, HostLimit], path: Path) -> dict[str, HostLimit]:
    """The released limits and those of the prototype directory's own hosts.yaml, if it has one; a host in both is an error."""
    if not path.is_file():
        return hosts
    own = load_host_limits(path)
    if load_address_separate(path):
        raise EntryFileError(f"prototype {HOSTS_FILE}: address_separate is kept in the released file only")
    if load_blocked(path):
        raise EntryFileError(f"prototype {HOSTS_FILE}: blocked is kept in the released file only")
    if keyed := sorted(host for host, limit in own.items() if limit.credential is not None):
        # A prototype reads with Otto's own account (W5), never with a user's key (M5-44 plan, R8 = 1).
        raise EntryFileError(f"prototype {HOSTS_FILE}: a prototype host takes no credential: {', '.join(keyed)}")
    if twice := sorted(hosts.keys() & own.keys()):
        raise EntryFileError(f"prototype {HOSTS_FILE}: a host has limits in the released file already: {', '.join(twice)}")
    return {**hosts, **own}


def registry(*, prototype: bool = True) -> DatasetRegistry:
    """The registry of this process, read once, with the start check of adr/0024 R5.

    The runner asks with ``prototype=False``: it is built to be handed on (adr/0016), so it never reads the
    prototype directory and only warns where the variable is set (A7); a recipe of a prototype dataset is unknown
    there. It does not check ``EARTHX_PROFILE`` either, which means nothing to it.
    """
    return _with_prototypes() if prototype else _released()


@cache
def _with_prototypes() -> DatasetRegistry:
    return read_registry(prototype_dir=prototype_dir_from_env())


@cache
def _released() -> DatasetRegistry:
    if os.environ.get(PROTOTYPE_VARIABLE, "").strip():
        LOGGER.warning("%s is set and ignored: this process never reads prototype entries", PROTOTYPE_VARIABLE)
    return read_registry()


def forget_registry() -> None:
    """Forget the registries read so far, so the next :func:`registry` reads the environment again (tests)."""
    _with_prototypes.cache_clear()
    _released.cache_clear()
