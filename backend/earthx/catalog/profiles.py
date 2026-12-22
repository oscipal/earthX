"""Onboarding profiles: a template per kind of dataset and how an entry departs from it (adr/0031 §7.1, V2).

A profile is one file under ``backend/catalog/profiles/``. An entry still writes out every field (KLAERUNGEN B10); it
names the profile it was written from and lists every field in which it departs from it, each with a reason. The
comparison here makes a change to a profile visible in every entry: each field of the profile either equals the entry
or stands in its ``deviations`` (docs/plans/m5/v2-profile.md §4.3).

The fields of an entry fall in three classes (plan §3): fields of the dataset (from the probe), fields a profile never
sets, and fields of the profile. The comparison works on plain data and knows nothing of ``DatasetConfig`` beyond the
classes, so a display block of adr/0039 can later be held against its profile the same way (plan §6).

No process reads the profiles: they are not in the image, and only the tests and the onboarding session use them.
"""

from __future__ import annotations

import copy
import dataclasses
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import earthx
from earthx.catalog.entry_files import EntryFileError, read_yaml, to_plain
from earthx.catalog.registry import PROFILE_NAME, DatasetConfig

__all__ = [
    "DATASET_FIELDS",
    "NEVER_FROM_PROFILE",
    "PROFILES_DIR",
    "CheckStep",
    "Finding",
    "Profile",
    "ProfileError",
    "check_entries",
    "check_entry",
    "compare",
    "entry_fields",
    "profile_fields",
    "read_profile",
    "read_profiles",
]

PROFILES_DIR = Path(earthx.__file__).resolve().parents[1] / "catalog" / "profiles"
_README = "README.md"

#: The ways a profile here serves. The display profiles per form (adr/0039 §8.2) lie in ``display/`` and are read by
#: ``catalog.display_profiles`` (A2 plan §5).
WAYS = ("full",)
_DISPLAY = "display"
_FILE_KEYS = ("profile", "way", "derived_from", "check_step", "fields")

#: Fields of the dataset, from the probe and never from a profile: adr/0031 §7.1, then the reading of plan §3 (F1) for
#: band names, the legend of the source, what follows from the footprint or the adapter, texts of the source and the
#: listings. ``[]`` stands for each element of a list.
DATASET_FIELDS = (
    "dataset_id",
    "title",
    "description",
    "keywords",
    "providers",
    "gsd",
    "doi",
    "citation",
    "spatial_extent",
    "temporal_extent",
    "license",
    "access",
    "source",
    "coverage.typical_footprint_km",
    "band_units",
    "band_descriptions",
    "mask.classes",
    # F1: band names
    "band_classes",
    "band_looks",
    "band_scaling",
    "sar_quantity",
    "auxiliary_assets",
    "default_render.assets",
    "mask.asset",
    "mask.band",
    "step_presets[].params.bands",
    # F1: the legend of the source, what is derived, texts of the source, listings
    "mask.note",
    "mask.reference",
    "coverage.max_geotile_level",
    "coverage.same_as",
    "viewer.group_by",
    "viewer.results_group_by",
    "limitations",
    "notices",
    "also_listed_as",
)
#: Fields a profile never sets (adr/0031 §7.2); licence, account, hosts, data region and item states lie in the dataset
#: fields `license`, `access` and `source` already.
NEVER_FROM_PROFILE = ("legal_status", "legal_note")
#: The fields of the comparison itself.
_OWN_FIELDS = ("profile", "deviations")

DIFFERS = "differs from the profile"
STALE = "is named as a deviation but equals the profile"
NOT_IN_PROFILE = "is named as a deviation but is no field of the profile"
UNKNOWN_PROFILE = "names a profile that does not exist"
NOT_DERIVED = "is held by none of the entries the profile is derived from"
NOT_A_MODEL = "is named in derived_from but is no entry of this profile"


class ProfileError(EntryFileError):
    """A profile file that cannot be read into a profile."""


@dataclass(frozen=True, slots=True)
class CheckStep:
    """The operator that proves checklist point 9 for every entry of a profile (adr/0031 §6.3, §7.2; V3).

    Only its name and version: the parameters follow from each entry (a class of its legend, its range of values),
    which the tests derive. Whether the operator exists is for the tests as well, since `catalog` knows no operators.
    """

    op: str
    op_version: int


@dataclass(frozen=True, slots=True)
class Profile:
    """One profile: its name, the way it serves, the entries it is derived from, its check step and the value of every
    profile field."""

    name: str
    way: str
    derived_from: tuple[str, ...]
    check_step: CheckStep
    fields: Mapping[str, Any]


@dataclass(frozen=True, slots=True, order=True)
class Finding:
    """What is wrong with a field of an entry or of a profile; names the field, never its value."""

    subject: str
    field: str
    problem: str

    def __str__(self) -> str:
        return f"{self.subject}: {self.field} {self.problem}"


def _excluded() -> tuple[str, ...]:
    return (*DATASET_FIELDS, *NEVER_FROM_PROFILE, *_OWN_FIELDS)


def profile_fields() -> tuple[str, ...]:
    """The top-level fields a profile of the full way holds: every field of ``DatasetConfig`` outside the other classes."""
    whole = {pattern for pattern in _excluded() if "." not in pattern and "[]" not in pattern}
    return tuple(field.name for field in dataclasses.fields(DatasetConfig) if field.name not in whole)


def _parts(pattern: str) -> list[tuple[str, bool]]:
    return [(part.removesuffix("[]"), part.endswith("[]")) for part in pattern.split(".")]


def _drop(data: Any, parts: list[tuple[str, bool]]) -> None:
    if not parts or not isinstance(data, Mapping):
        return
    (name, each), rest = parts[0], parts[1:]
    if name not in data:
        return
    if not rest:
        del data[name]
    elif each:
        for item in data[name] if isinstance(data[name], list) else ():
            _drop(item, rest)
    else:
        _drop(data[name], rest)


def _holds(data: Any, parts: list[tuple[str, bool]]) -> bool:
    if not parts:
        return True
    if not isinstance(data, Mapping):
        return False
    (name, each), rest = parts[0], parts[1:]
    if name not in data:
        return False
    if each and rest:
        return any(_holds(item, rest) for item in data[name] if isinstance(data[name], list))
    return _holds(data[name], rest)


def _without_excluded(data: Mapping[str, Any]) -> dict[str, Any]:
    plain = copy.deepcopy(dict(data))
    for pattern in _excluded():
        _drop(plain, _parts(pattern))
    return plain


def entry_fields(entry: DatasetConfig) -> dict[str, Any]:
    """The profile fields of ``entry`` as plain data, defaults included and the other classes left out."""
    return _without_excluded(to_plain(entry, keep_defaults=True))


def _same(a: Any, b: Any) -> bool:
    """Equal as plain data, with a boolean never equal to a number (``True == 1`` in Python)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        return a.keys() == b.keys() and all(_same(a[key], b[key]) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    return a == b


def compare(profile: Mapping[str, Any], fields: Mapping[str, Any], deviations: Iterable[str]) -> list[tuple[str, str]]:
    """The fields in which ``fields`` departs from ``profile`` without a deviation, and the deviations that do not
    deviate, as (path, problem). Mappings are compared key by key, anything else as a whole; a deviation covers every
    field below its path."""
    named = set(deviations)
    reached: set[str] = set()
    found: list[tuple[str, str]] = []

    def walk(expected: Any, actual: Any, path: str) -> None:
        if path in named:
            reached.add(path)
            if _same(expected, actual):
                found.append((path, STALE))
            return
        if isinstance(expected, Mapping) and isinstance(actual, Mapping):
            for key in [*expected, *(key for key in actual if key not in expected)]:
                below = f"{path}.{key}" if path else key
                if key in expected and key in actual:
                    walk(expected[key], actual[key], below)
                elif below in named:
                    reached.add(below)
                else:
                    found.append((below, DIFFERS))
        elif not _same(expected, actual):
            found.append((path, DIFFERS))

    walk(profile, fields, "")
    found.extend((path, NOT_IN_PROFILE) for path in sorted(named - reached))
    return found


def check_entry(entry: DatasetConfig, profiles: Mapping[str, Profile]) -> list[Finding]:
    """What keeps ``entry`` from following its profile; nothing for an entry without one."""
    if entry.profile is None:
        return []
    profile = profiles.get(entry.profile)
    if profile is None:
        return [Finding(entry.dataset_id, "profile", UNKNOWN_PROFILE)]
    deviations = [deviation.field for deviation in entry.deviations]
    return [
        Finding(entry.dataset_id, path, problem)
        for path, problem in compare(profile.fields, entry_fields(entry), deviations)
    ]


def _leaves(data: Any, path: str = "") -> list[str]:
    if isinstance(data, Mapping) and data:
        return [leaf for key, value in data.items() for leaf in _leaves(value, f"{path}.{key}" if path else key)]
    return [path]


def _touches(path: str, other: str) -> bool:
    return path == other or path.startswith(f"{other}.") or other.startswith(f"{path}.")


def check_entries(entries: Iterable[DatasetConfig], profiles: Mapping[str, Profile]) -> list[Finding]:
    """Every finding of every entry, and of every profile: each entry it is derived from names it, and each of its
    values is held by at least one of them without a deviation (adr/0031 §7.2: a profile is derived from entries)."""
    by_id = {entry.dataset_id: entry for entry in entries}
    found = [finding for entry in by_id.values() for finding in check_entry(entry, profiles)]
    for profile in profiles.values():
        subject = f"profile {profile.name}"
        models = []
        for dataset_id in profile.derived_from:
            entry = by_id.get(dataset_id)
            if entry is None or entry.profile != profile.name:
                found.append(Finding(subject, dataset_id, NOT_A_MODEL))
                continue
            departed = {finding.field for finding in check_entry(entry, profiles)}
            departed |= {deviation.field for deviation in entry.deviations}
            models.append(departed)
        for leaf in _leaves(profile.fields):
            if not any(not any(_touches(leaf, path) for path in departed) for departed in models):
                found.append(Finding(subject, leaf, NOT_DERIVED))
    return sorted(found)


def read_profile(path: Path) -> Profile:
    """The profile in ``path``, checked on its own; whether it fits its entries is :func:`check_entries`."""
    data = read_yaml(path)
    if not isinstance(data, Mapping):
        raise ProfileError(f"{path.name}: a profile is a mapping of {', '.join(_FILE_KEYS)}")
    if set(data) != set(_FILE_KEYS):
        missing = sorted(set(_FILE_KEYS) - set(data))
        unknown = sorted(set(data) - set(_FILE_KEYS))
        raise ProfileError(
            f"{path.name}: a profile holds exactly {', '.join(_FILE_KEYS)} (missing {missing}, unknown {unknown})"
        )
    name = data["profile"]
    if not isinstance(name, str) or not PROFILE_NAME.fullmatch(name) or path.name != f"{name}.yaml":
        raise ProfileError(f"{path.name}: the file of a profile is named <profile>.yaml, lower case with hyphens")
    if data["way"] not in WAYS:
        raise ProfileError(f"{path.name}: way is one of {', '.join(WAYS)}")
    derived_from = data["derived_from"]
    if (
        not isinstance(derived_from, list)
        or not derived_from
        or not all(isinstance(item, str) for item in derived_from)
        or len(set(derived_from)) != len(derived_from)
    ):
        raise ProfileError(f"{path.name}: derived_from lists the entries the profile comes from, each once")
    step = data["check_step"]
    if (
        not isinstance(step, Mapping)
        or set(step) != {"op", "op_version"}
        or not isinstance(step["op"], str)
        or not step["op"]
        or isinstance(step["op_version"], bool)
        or not isinstance(step["op_version"], int)
        or step["op_version"] < 1
    ):
        raise ProfileError(f"{path.name}: check_step names the operator of the check, op and op_version")
    fields = data["fields"]
    if not isinstance(fields, Mapping):
        raise ProfileError(f"{path.name}: fields is a mapping of the profile fields")
    expected = profile_fields()
    missing = sorted(set(expected) - set(fields))
    if missing:
        raise ProfileError(f"{path.name}: fields lacks the profile fields {missing}")
    foreign = sorted(set(fields) - set(expected))
    foreign += [pattern for pattern in _excluded() if "." in pattern and _holds(fields, _parts(pattern))]
    if foreign:
        raise ProfileError(f"{path.name}: fields holds what is no profile field: {foreign}")
    return Profile(name, data["way"], tuple(derived_from), CheckStep(step["op"], step["op_version"]), fields)


def read_profiles(directory: Path = PROFILES_DIR) -> dict[str, Profile]:
    """Every profile of ``directory`` by its name; a README may lie beside them, nothing else."""
    try:
        listing = sorted(directory.iterdir())
    except OSError as error:
        raise ProfileError(f"{directory.name}: the directory cannot be read ({type(error).__name__})") from None
    profiles = {}
    for path in listing:
        if path.name == _README or (path.name == _DISPLAY and path.is_dir()):
            continue
        if path.is_dir():
            raise ProfileError(
                f"{directory.name}/{path.name}: profiles of the full way lie here directly, the display profiles of"
                f" adr/0039 §8.2 in {_DISPLAY}/"
            )
        if path.suffix != ".yaml":
            raise ProfileError(f"{directory.name}/{path.name}: only <profile>.yaml files and a README belong here")
        profile = read_profile(path)
        profiles[profile.name] = profile
    return profiles
