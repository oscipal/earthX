"""The list ``blocked`` of ``backend/catalog/hosts.yaml`` (M6-31 §2.2, F3 = 1): the catalogue checks each line, the
gateway reads the host names from the same file in the image. Files with mistakes are written to ``tmp_path``.
"""

from __future__ import annotations

import datetime
import re
import shutil
from pathlib import Path

import pytest

from earthx.catalog.datasets import CATALOG_DIR, read_registry
from earthx.catalog.entry_files import EntryFileError
from earthx.catalog.hosts import BLOCK_REASONS, BlockedHost, load_blocked, load_host_limits
from earthx.gateway import BLOCKED_HOSTS_ENV, blocked_hosts_from_env
from earthx.gateway.policy import _blocked_hosts_in

BACKEND = Path(__file__).resolve().parents[2]
LINE = "hosts:\n  data.example.com:\n    connections: 1\n    reason: x\n"


def _hosts(tmp_path: Path, blocked: str) -> Path:
    path = tmp_path / "hosts.yaml"
    path.write_text(LINE + blocked, encoding="utf-8")
    return path


def test_the_released_file_blocks_none_yet_and_both_readers_agree() -> None:
    released = CATALOG_DIR / "hosts.yaml"
    assert load_blocked(released) == {}
    _blocked_hosts_in.cache_clear()
    assert blocked_hosts_from_env({BLOCKED_HOSTS_ENV: str(released)}) == frozenset()


def test_the_image_points_the_gateway_at_the_file_it_copies() -> None:
    dockerfile = (BACKEND / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY catalog/hosts.yaml ./catalog/hosts.yaml" in dockerfile
    assert re.search(rf"^ENV {BLOCKED_HOSTS_ENV}=/app/catalog/hosts\.yaml$", dockerfile, re.MULTILINE)


def test_a_blocked_host_is_read_with_its_reason_and_day(tmp_path: Path) -> None:
    path = _hosts(
        tmp_path,
        "blocked:\n  bad.example.org:\n    reason: provider_request\n    blocked_on: '2026-12-16'\n"
        "  data.example.com:\n    reason: misbehaving\n    blocked_on: '2026-12-15'\n",
    )
    assert load_blocked(path) == {
        "bad.example.org": BlockedHost("provider_request", datetime.date(2026, 12, 16)),
        "data.example.com": BlockedHost("misbehaving", datetime.date(2026, 12, 15)),
    }
    assert "bad.example.org" not in load_host_limits(path), "a blocked host is no host with limits"
    _blocked_hosts_in.cache_clear()
    assert blocked_hosts_from_env({BLOCKED_HOSTS_ENV: str(path)}) == {"bad.example.org", "data.example.com"}


@pytest.mark.parametrize("blocked", ["", "blocked:\n", "blocked: {}\n"], ids=["absent", "null", "empty"])
def test_no_list_blocks_nothing(tmp_path: Path, blocked: str) -> None:
    assert load_blocked(_hosts(tmp_path, blocked)) == {}


@pytest.mark.parametrize(
    ("blocked", "message"),
    [
        ("blocked: [bad.example.org]\n", "blocked is a mapping"),
        ("blocked:\n  Bad.Example.org: {reason: other, blocked_on: '2026-12-16'}\n", "write the host as bad.example.org"),
        ("blocked:\n  192.0.2.7: {reason: other, blocked_on: '2026-12-16'}\n", "not a host name"),
        ("blocked:\n  '*.example.org': {reason: other, blocked_on: '2026-12-16'}\n", "not a host name"),
        ("blocked:\n  bad.example.org: {reason: other}\n", "needs reason and blocked_on, nothing else"),
        ("blocked:\n  bad.example.org: {reason: other, blocked_on: '2026-12-16', by: otto}\n", "nothing else"),
        ("blocked:\n  bad.example.org: {reason: annoying, blocked_on: '2026-12-16'}\n", "reason is one of"),
        ("blocked:\n  bad.example.org: {reason: other, blocked_on: '16.12.2026'}\n", "blocked_on is a day"),
        ("blocked:\n  bad.example.org: {reason: other, blocked_on: '2026-02-30'}\n", "blocked_on is a day"),
        ("blocked:\n  bad.example.org: {reason: other, blocked_on: 20261216}\n", "blocked_on is a day"),
        ("blocked:\n  bad.example.org: on\n", "needs reason and blocked_on"),
    ],
    ids=["list", "spelling", "ip", "pattern", "no-day", "extra", "reason", "german-day", "no-such-day", "number",
         "no-mapping"],
)
def test_a_wrong_line_is_refused_with_its_reason(tmp_path: Path, blocked: str, message: str) -> None:
    with pytest.raises(EntryFileError, match=re.escape(message)):
        load_blocked(_hosts(tmp_path, blocked))


def test_the_reasons_say_why_and_never_who() -> None:
    assert BLOCK_REASONS == {"provider_request", "misbehaving", "other"}


def _catalog(tmp_path: Path, blocked: str) -> Path:
    copy = tmp_path / "catalog"
    shutil.copytree(CATALOG_DIR / "datasets", copy / "datasets")
    for name in ("retired.yaml", "categories.yaml", "providers.yaml"):
        shutil.copy(CATALOG_DIR / name, copy / name)
    shutil.copytree(CATALOG_DIR / "sources", copy / "sources")
    shutil.copy(CATALOG_DIR / "boundaries.yaml", copy / "boundaries.yaml")
    text = (CATALOG_DIR / "hosts.yaml").read_text(encoding="utf-8")
    assert "\nblocked: {}\n" in text
    (copy / "hosts.yaml").write_text(text.replace("\nblocked: {}\n", f"\n{blocked}"), encoding="utf-8")
    return copy


def test_the_registry_reads_a_good_list_and_refuses_a_wrong_one(tmp_path: Path) -> None:
    read_registry(_catalog(tmp_path / "good", "blocked:\n  bad.example.org: {reason: other, blocked_on: '2026-12-16'}\n"))
    with pytest.raises(EntryFileError, match="reason is one of"):
        read_registry(_catalog(tmp_path / "bad", "blocked:\n  bad.example.org: {reason: nope, blocked_on: '2026-12-16'}\n"))


def test_a_prototype_file_may_not_keep_the_list(tmp_path: Path) -> None:
    from earthx.catalog.datasets import _with_prototype_hosts

    path = _hosts(tmp_path, "blocked:\n  bad.example.org: {reason: other, blocked_on: '2026-12-16'}\n")
    with pytest.raises(EntryFileError, match="released file only"):
        _with_prototype_hosts({}, path)
