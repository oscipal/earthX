"""Otto's steering of the onboarding queue: ``backend/catalog/onboarding.yaml`` (adr/0031 §4.2; V6 plan §3).

Every line names a candidate by its listed id (the file name under ``candidates/<source>/`` without ``.yaml``):

* ``pin``: before all others, in this order;
* ``hold``: waits, with a reason and the day;
* ``way``: a way forced against the rule of adr/0031 §8 (``full`` or ``listed``; ``display`` comes with adr/0039 A2);
* ``hosts_confirmed``: new hosts Otto confirmed for the full way (adr/0031 §9 case 7, F11).

Read as strictly as an entry: no anchors, no key twice, every key present, no other key. A licence grade, a legal
status or the limits of a host never stand here; they stay in ``licenses/terms.yaml`` and ``hosts.yaml``. The file is
part of no image.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from earthx.catalog.datasets import CATALOG_DIR
from earthx.catalog.entry_files import EntryFileError, _validate, read_yaml
from earthx.catalog.listed import _HOST
from earthx.catalog.registry import ENTRY_FILE_CONFIG

__all__ = ["STEERABLE_WAYS", "STEERING_FILE", "ConfirmedHost", "Hold", "Steering", "load_steering"]

STEERING_FILE = CATALOG_DIR / "onboarding.yaml"
#: The ways ``way`` may force today. ``display`` is adr/0039 A2's: read then, refused before.
STEERABLE_WAYS = ("full", "listed")
_LATER_WAYS = {"display": "the display way comes with adr/0039 A2"}
_ID = re.compile(r"[a-z0-9][a-z0-9-]*\.[A-Za-z0-9][A-Za-z0-9._:@-]{0,254}")


@dataclass(frozen=True, slots=True)
class Hold:
    id: str
    reason: str
    since: date


@dataclass(frozen=True, slots=True)
class ConfirmedHost:
    host: str
    confirmed_on: date


@dataclass(frozen=True, slots=True)
class Steering:
    pin: tuple[str, ...] = ()
    hold: tuple[Hold, ...] = ()
    way: Mapping[str, str] = field(default_factory=dict)
    hosts_confirmed: tuple[ConfirmedHost, ...] = ()

    @property
    def held(self) -> Mapping[str, Hold]:
        return {line.id: line for line in self.hold}

    @property
    def confirmed_hosts(self) -> frozenset[str]:
        return frozenset(line.host for line in self.hosts_confirmed)

    def ids(self) -> frozenset[str]:
        """Every candidate id a line names."""
        return frozenset(self.pin) | frozenset(self.held) | frozenset(self.way)


@dataclass(frozen=True, slots=True)
class _File:
    pin: list[str]
    hold: list[Hold]
    way: dict[str, str]
    hosts_confirmed: list[ConfirmedHost]


for _part in (Hold, ConfirmedHost, _File):
    _part.__pydantic_config__ = ENTRY_FILE_CONFIG  # type: ignore[attr-defined]
del _part


def _bad(name: str, where: str, problem: str) -> EntryFileError:
    return EntryFileError(f"{name}: {where}: {problem}")


def _once(name: str, values: list[str], where: str) -> None:
    seen: set[str] = set()
    for index, value in enumerate(values):
        if value in seen:
            raise _bad(name, f"{where}[{index}]", "names the same line as one before it")
        seen.add(value)


def _past(name: str, day: date, where: str, today: date) -> None:
    if day > today:
        raise _bad(name, where, "is a day after today")


def _check(name: str, steering: _File, today: date) -> None:
    for where, ids in (("pin", steering.pin), ("hold", [h.id for h in steering.hold]), ("way", list(steering.way))):
        for index, value in enumerate(ids):
            if not _ID.fullmatch(value):
                raise _bad(name, f"{where}[{index}]", "is no listed id (<source id>.<key at the source>)")
        _once(name, ids, where)
    if both := sorted(set(steering.pin) & {h.id for h in steering.hold}):
        raise _bad(name, "pin", f"{len(both)} id(s) stand in pin and in hold at once")
    for index, line in enumerate(steering.hold):
        if not line.reason.strip() or "\n" in line.reason or line.reason != line.reason.strip():
            raise _bad(name, f"hold[{index}].reason", "is one sentence on one line")
        _past(name, line.since, f"hold[{index}].since", today)
    for key, way in steering.way.items():
        if way in _LATER_WAYS:
            raise _bad(name, f"way.{key}", _LATER_WAYS[way])
        if way not in STEERABLE_WAYS:
            raise _bad(name, f"way.{key}", f"is one of {', '.join(STEERABLE_WAYS)}")
    for index, line in enumerate(steering.hosts_confirmed):
        if not _HOST.fullmatch(line.host):
            raise _bad(name, f"hosts_confirmed[{index}].host", "is a lower-case host name, without scheme, port or path")
        _past(name, line.confirmed_on, f"hosts_confirmed[{index}].confirmed_on", today)
    _once(name, [line.host for line in steering.hosts_confirmed], "hosts_confirmed")


def load_steering(path: Path = STEERING_FILE, *, today: date | None = None) -> Steering:
    """The steering of ``path``, or :class:`EntryFileError` naming the place, never a value."""
    data = read_yaml(path)
    if not isinstance(data, Mapping):
        raise EntryFileError(f"{path.name}: a mapping of pin, hold, way and hosts_confirmed")
    parsed = _validate(_File, data, path.name)
    _check(path.name, parsed, today or date.today())
    return Steering(
        pin=tuple(parsed.pin),
        hold=tuple(parsed.hold),
        way=dict(parsed.way),
        hosts_confirmed=tuple(parsed.hosts_confirmed),
    )
