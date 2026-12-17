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
from earthx.gateway.guard import MAX_FAILED, MAX_PAUSES_PER_RUN, MAX_SECONDS

__all__ = ["SOURCE_GUARD_FILE", "load_source_guard", "read_source_guard"]

SOURCE_GUARD_FILE = CATALOG_DIR / "source_guard.yaml"

_SECTIONS = {"failed_connects": {"max", "window_s", "pause_s", "pauses_per_run"}}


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
    failed = _section(path, data, "failed_connects")
    return GuardLimits(
        failed_max=int(_number(path, "failed_connects.max", failed["max"], MAX_FAILED, whole=True)),
        failed_window_s=_number(path, "failed_connects.window_s", failed["window_s"], MAX_SECONDS, whole=False),
        failed_pause_s=_number(path, "failed_connects.pause_s", failed["pause_s"], MAX_SECONDS, whole=False),
        pauses_per_run=int(
            _number(path, "failed_connects.pauses_per_run", failed["pauses_per_run"], MAX_PAUSES_PER_RUN, whole=True)
        ),
    )


@cache
def load_source_guard() -> GuardLimits:
    return read_source_guard(SOURCE_GUARD_FILE)
