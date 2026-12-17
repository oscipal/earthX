"""The limits of the guard against the pattern of a scan, from ``backend/catalog/source_guard.yaml`` (M6-30 §2.7).

Read strictly, like ``linkcheck.yaml``: a missing or unknown key, or a value outside its bounds, stops the start with the
key's name (:class:`~earthx.catalog.entry_files.EntryFileError`). The values go to the gateway as
:class:`~earthx.gateway.GuardLimits`, which checks its bounds once more; `gateway` reads no file itself.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache
from pathlib import Path

from earthx.catalog.datasets import CATALOG_DIR
from earthx.catalog.entry_files import EntryFileError, read_yaml
from earthx.gateway import GuardLimits
from earthx.gateway.guard import MAX_DEAD, MAX_FAILED, MAX_PAUSES_PER_RUN, MAX_PER_MINUTE, MAX_SECONDS, MAX_WAIT_S

__all__ = ["SOURCE_GUARD_FILE", "load_source_guard", "read_source_guard"]

SOURCE_GUARD_FILE = CATALOG_DIR / "source_guard.yaml"

_SECTIONS = {
    "failed_connects": {"max", "window_s", "pause_s", "pauses_per_run"},
    "new_addresses": {"per_minute", "max_wait_s"},
    "net24": {"new_per_minute", "max_wait_s", "dead", "dead_window_s", "rest_s"},
}


def _section(path: Path, data: Mapping[str, object], name: str) -> Mapping[str, object]:
    section = data[name]
    keys = _SECTIONS[name]
    if not isinstance(section, dict) or set(section) != keys:
        raise EntryFileError(f"{path.name}: {name} holds exactly {', '.join(sorted(keys))}")
    return section


def _number(path: Path, where: str, value: object, high: float, *, whole: bool) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (whole and not isinstance(value, int)):
        raise EntryFileError(f"{path.name}: {where} is a {'whole ' if whole else ''}number")
    if not 1 <= value <= high:
        raise EntryFileError(f"{path.name}: {where} lies between 1 and {high:g}")
    return value


def read_source_guard(path: Path) -> GuardLimits:
    data = read_yaml(path)
    if not isinstance(data, dict) or set(data) != set(_SECTIONS):
        raise EntryFileError(f"{path.name}: holds exactly {', '.join(sorted(_SECTIONS))}")

    def value(name: str, key: str, high: float, *, whole: bool) -> float:
        return _number(path, f"{name}.{key}", _section(path, data, name)[key], high, whole=whole)

    return GuardLimits(
        failed_max=int(value("failed_connects", "max", MAX_FAILED, whole=True)),
        failed_window_s=value("failed_connects", "window_s", MAX_SECONDS, whole=False),
        failed_pause_s=value("failed_connects", "pause_s", MAX_SECONDS, whole=False),
        pauses_per_run=int(value("failed_connects", "pauses_per_run", MAX_PAUSES_PER_RUN, whole=True)),
        new_per_minute=int(value("new_addresses", "per_minute", MAX_PER_MINUTE, whole=True)),
        new_max_wait_s=value("new_addresses", "max_wait_s", MAX_WAIT_S, whole=False),
        net_new_per_minute=int(value("net24", "new_per_minute", MAX_PER_MINUTE, whole=True)),
        net_max_wait_s=value("net24", "max_wait_s", MAX_WAIT_S, whole=False),
        net_dead=int(value("net24", "dead", MAX_DEAD, whole=True)),
        net_dead_window_s=value("net24", "dead_window_s", MAX_SECONDS, whole=False),
        net_rest_s=value("net24", "rest_s", MAX_SECONDS, whole=False),
    )


@cache
def load_source_guard() -> GuardLimits:
    return read_source_guard(SOURCE_GUARD_FILE)
