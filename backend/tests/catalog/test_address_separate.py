"""The list ``address_separate`` of ``backend/catalog/hosts.yaml`` and the policies that read it (Takt je Adresse §3.3,
§5.2, QS-1b). Files with mistakes are written to ``tmp_path``; the released file is only read.
"""

from __future__ import annotations

import ast
import shutil
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

import pytest

from earthx.api.dependencies import policy_from_registry
from earthx.catalog.datasets import CATALOG_DIR, read_registry
from earthx.catalog.entry_files import EntryFileError
from earthx.catalog.hosts import (
    HostLimit,
    HostLimits,
    address_separate_of,
    load_address_separate,
    load_host_limits,
)
from earthx.discovery import display_run, linkcheck, propose, registers
from earthx.gateway.policy import Policy, host_of
from earthx.readers import mapimage

BUCKET = "copernicus-dem-30m.s3.amazonaws.com"
LINE = f"hosts:\n  {BUCKET}:\n    connections: 1\n    reason: x\n"
BACKEND = Path(__file__).resolve().parents[2]


def _hosts(tmp_path: Path, extra: str = "") -> Path:
    path = tmp_path / "hosts.yaml"
    path.write_text(extra + LINE, encoding="utf-8")
    return path


def test_the_released_file_names_none_yet() -> None:
    assert load_address_separate(CATALOG_DIR / "hosts.yaml") == frozenset()
    assert read_registry().host_limits.address_separate == frozenset()


def test_a_file_without_the_list_names_none_and_still_loads(tmp_path: Path) -> None:
    path = _hosts(tmp_path)
    assert load_address_separate(path) == frozenset() and BUCKET in load_host_limits(path)


def test_the_list_is_read_with_its_hosts(tmp_path: Path) -> None:
    path = _hosts(tmp_path, "address_separate:\n  - cdn.example.org\n  - img.example.net\n")
    assert load_address_separate(path) == {"cdn.example.org", "img.example.net"}
    assert set(load_host_limits(path)) == {BUCKET}, "the list is no host with limits"


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ("[127.0.0.1]", "not a host name"),
        ("['::1']", "not a host name"),
        ("['*.example.org']", "not a host name"),
        ("['']", "not a host name"),
        ("[no-dot]", "not a host name"),
        ("[CDN.example.org]", "write the host as cdn.example.org"),
        ("[cdn.example.org, cdn.example.org]", "stands twice"),
        (f"[{BUCKET}]", "has a line in hosts already"),
        (f"[www.{BUCKET}]", "has a line in hosts already"),
        ("[12]", "a host name is text"),
        ("[[cdn.example.org]]", "a host name is text"),
        ("cdn.example.org", "is a list of host names"),
        ("{cdn.example.org: 1}", "is a list of host names"),
        ("[addr:93.184.216.34]", "not a host name"),
    ],
)
def test_a_mistake_in_the_list_is_refused_naming_the_file(tmp_path: Path, entry: str, message: str) -> None:
    with pytest.raises(EntryFileError, match=message) as raised:
        load_address_separate(_hosts(tmp_path, f"address_separate: {entry}\n"))
    assert "hosts.yaml" in str(raised.value)


def test_another_key_is_still_refused(tmp_path: Path) -> None:
    with pytest.raises(EntryFileError, match="one key 'hosts'"):
        load_host_limits(_hosts(tmp_path, "address_separates: []\n"))


def test_the_registry_carries_the_list(tmp_path: Path) -> None:
    copy = tmp_path / "catalog"
    shutil.copytree(CATALOG_DIR / "datasets", copy / "datasets")
    for name in ("retired.yaml", "categories.yaml", "providers.yaml"):
        shutil.copy(CATALOG_DIR / name, copy / name)
    shutil.copytree(CATALOG_DIR / "sources", copy / "sources")
    shutil.copy(CATALOG_DIR / "boundaries.yaml", copy / "boundaries.yaml")
    text = (CATALOG_DIR / "hosts.yaml").read_text(encoding="utf-8").replace(
        "address_separate: []", "address_separate:\n  - cdn.example.org")
    (copy / "hosts.yaml").write_text(text, encoding="utf-8")
    loaded = read_registry(copy)
    assert isinstance(loaded.host_limits, HostLimits)
    assert loaded.host_limits.address_separate == {"cdn.example.org"}
    assert address_separate_of(loaded.host_limits) == set(loaded.host_limits) | {"cdn.example.org"}


def test_a_prototype_file_may_not_keep_the_list(tmp_path: Path) -> None:
    from earthx.catalog.datasets import _with_prototype_hosts

    path = _hosts(tmp_path, "address_separate: [cdn.example.org]\n")
    with pytest.raises(EntryFileError, match="released file only"):
        _with_prototype_hosts({}, path)


def test_a_plain_mapping_has_the_hosts_with_a_line_only() -> None:
    limits = {BUCKET: HostLimit(1, None, "x")}
    assert address_separate_of(limits) == {BUCKET}
    assert address_separate_of(MappingProxyType(limits)) == {BUCKET}
    assert address_separate_of(HostLimits(limits, frozenset({"cdn.example.org"}))) == {BUCKET, "cdn.example.org"}
    assert address_separate_of({}) == frozenset()


def test_host_limits_behave_as_the_mapping_they_wrap() -> None:
    limit = HostLimit(2, 1.0, "x")
    limits = HostLimits({BUCKET: limit}, frozenset({"cdn.example.org"}))
    assert (len(limits), list(limits), limits[BUCKET], BUCKET in limits) == (1, [BUCKET], limit, True)
    assert limits == {BUCKET: limit}
    with pytest.raises(KeyError):
        limits["missing.example.org"]
    with pytest.raises(TypeError):
        limits[BUCKET] = limit  # type: ignore[index]


# --- the policies of the steps that read listed hosts ------------------------------------------------------------------

LINED = "maps.example.org"
LISTED = "www.geoportal-a.example.org"
LIMITS = HostLimits({LINED: HostLimit(3, 2.0, "x"), "bare.example.org": HostLimit(4, None, "x")},
                    frozenset({"cdn.example.org"}))
ALLOWED = frozenset({LINED, "bare.example.org", "cdn.example.org", LISTED})
RULES = SimpleNamespace(max_page_bytes=1024)


def _policies() -> dict[str, Policy]:
    return {
        "display probe": display_run.display_policy(ALLOWED, LIMITS, probe=True, max_bytes=1024),
        "display tiles": display_run.display_policy(ALLOWED, LIMITS, probe=False, max_bytes=1024),
        "links": linkcheck.link_policy(ALLOWED, LIMITS, RULES),  # type: ignore[arg-type]
        "files": propose.file_policy(ALLOWED, LIMITS),
        "map images": mapimage.map_image_policy(
            ALLOWED, connections={h: limit.connections for h, limit in LIMITS.items()},
            address_separate=LIMITS.address_separate),
    }


@pytest.mark.parametrize("name", ["display probe", "display tiles", "links", "files", "map images"])
def test_a_listed_host_is_grouped_and_a_host_with_a_line_or_in_the_list_is_not(name: str) -> None:
    policy = _policies()[name]
    assert policy.group_by_address is True
    assert [policy.groups_by_address(h) for h in (LISTED, LINED, "bare.example.org", "cdn.example.org",
                                                  "img.cdn.example.org", "www." + LINED)] == [
        True, False, False, False, False, False]


def test_the_check_of_the_tiles_keeps_one_second_for_a_host_without_a_line_and_its_line_otherwise() -> None:
    """F13 = 1: 1 s in every step of the run for a host without a line; the user's tiles keep none."""
    policies = _policies()
    for name in ("display probe", "display tiles", "links", "files"):
        assert policies[name].interval_for(LISTED) == 1.0, name
    assert policies["display tiles"].interval_for(LINED) == 2.0, "a line with an interval overrides it"
    assert policies["display tiles"].interval_for("bare.example.org") == 0.0, "a line without one leaves the tiles as before"
    assert policies["display probe"].interval_for("bare.example.org") == 1.0
    assert policies["display tiles"].max_connections_per_host == 2 and policies["display probe"].max_connections_per_host == 1
    assert policies["map images"].interval_for(LISTED) == 0.0, "the tile route of a user stays without spacing"
    assert policies["map images"].max_connections_per_host == 2


def test_a_policy_built_without_the_list_still_groups_every_host_without_a_line() -> None:
    plain = {LINED: HostLimit(3, 2.0, "x")}
    assert display_run.display_policy(frozenset({LINED, LISTED}), plain, probe=True, max_bytes=1).groups_by_address(LISTED)
    assert not mapimage.map_image_policy(frozenset({LISTED}), connections={LINED: 3}).groups_by_address(LINED)
    assert mapimage.map_image_policy(frozenset({LISTED})).groups_by_address(LISTED)


def _policy_builders() -> dict[str, bool]:
    """``module:function`` of every function in backend/earthx that builds a Policy, and whether it names
    ``group_by_address=True``."""
    found: dict[str, bool] = {}
    for path in sorted((BACKEND / "earthx").rglob("*.py")):
        module = ".".join(path.relative_to(BACKEND).with_suffix("").parts)
        for function in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for call in ast.walk(function):
                if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "Policy"):
                    continue
                grouped = any(
                    keyword.arg == "group_by_address" and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value is True
                    for keyword in call.keywords
                )
                found[f"{module}:{function.name}"] = found.get(f"{module}:{function.name}", False) or grouped
    return found


def test_exactly_the_policies_of_the_steps_with_listed_hosts_group() -> None:
    """A function that builds a Policy and groups is one of these five; the catalogues never do (§3.3 rule 1, M6-11
    §3.1: found in the code, not listed by hand). ``policy_from_registry`` groups since M6-26 F6 = 1 (Otto,
    17.12.2026), with ``address_separate`` from hosts.yaml, so that every host of a full entry stays apart
    (:func:`test_the_tile_route_groups_and_keeps_every_host_of_a_full_entry_apart`)."""
    grouping = {name for name, grouped in _policy_builders().items() if grouped}
    assert grouping == {
        "earthx.api.dependencies:policy_from_registry",
        "earthx.discovery.display_run:display_policy",
        "earthx.discovery.linkcheck:link_policy",
        "earthx.discovery.propose:file_policy",
        "earthx.readers.mapimage:map_image_policy",
    }
    assert {"earthx.discovery.harvest:source_policy", "earthx.discovery.registers:root_policy"} <= set(_policy_builders())


def test_the_tile_route_groups_and_keeps_every_host_of_a_full_entry_apart() -> None:
    """M6-26 F6: the route groups, and today groups none, as every host a full entry reads has a line (§1.2)."""
    registry = read_registry()
    policy = policy_from_registry(registry)
    assert policy.group_by_address is True
    hosts = {host for config in registry for host in (host_of(config.source.endpoint), *config.source.asset_hosts)}
    assert hosts and not [host for host in hosts if policy.groups_by_address(host)]
    assert policy.interval_for("data.geo.admin.ch") == 0.0, "no spacing for tiles (G3)"


def test_the_register_and_the_catalogues_read_hosts_with_a_line_and_do_not_group() -> None:
    assert registers.root_policy(frozenset({LINED}), LIMITS).group_by_address is False
    assert Policy(allowed_hosts=frozenset({LISTED})).group_by_address is False
