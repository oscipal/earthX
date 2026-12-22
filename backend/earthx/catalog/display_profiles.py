"""The display profiles: one file per form under ``backend/catalog/profiles/display/`` (adr/0039 §8.2; A2 plan §5).

A display profile recognises a resource of a listed entry by its form and says what the check step does with it: which
kind of display block a probe makes of it, its cost in the order of the queue (adr/0039 §8.3), how many go per run,
and which task hooks in its probe. A resource is recognised as the count of adr/0039 Anhang A recognised it: first by
its format, then by its media type, then by its address (``service=wms``, the extension of the path). The address is
only read, never written anywhere.

``sniffed`` names the formats of a file's first bytes (``discovery.probe``) a candidate file of the full way may show,
so that the display way of the file queue recognises it the same way. Nothing here fetches.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from earthx.catalog.display import DisplayKind
from earthx.catalog.entry_files import EntryFileError, read_yaml
from earthx.catalog.profiles import PROFILES_DIR

__all__ = [
    "DISPLAY_PROFILES_DIR",
    "DisplayProfile",
    "format_token",
    "read_display_profiles",
    "recognise",
]

DISPLAY_PROFILES_DIR = PROFILES_DIR / "display"
_README = "README.md"
_KEYS = {"profile", "way", "kind", "cost", "per_run", "probe_from", "recognizes", "probe"}
_OPTIONAL = {"proprietary"}
_RECOGNISES = {"formats", "media_types", "services", "extensions", "sniffed"}
_NAME = re.compile(r"[a-z][a-z0-9-]{1,31}")
_TOKEN = re.compile(r"[A-Z0-9]{2,32}")
_MEDIA = re.compile(r"[a-z0-9.+-]+/[a-z0-9._+-]+")
_WORD = re.compile(r"[a-z0-9_]{2,32}")
_EXTENSION = re.compile(r"\.[a-z0-9]{1,10}")
#: The tasks of adr/0039 §10.2 that hook in a probe.
_TASKS = re.compile(r"A[0-9]{1,2}")


@dataclass(frozen=True, slots=True)
class DisplayProfile:
    name: str
    kind: DisplayKind
    #: The order of the forms in the queue: map image, vector file, raster, vector service (adr/0039 §8.3).
    cost: int
    per_run: int
    #: The task that hooks in the probe of this profile (``discovery.display_probe``).
    probe_from: str
    formats: frozenset[str]
    media_types: frozenset[str]
    services: frozenset[str]
    extensions: frozenset[str]
    sniffed: frozenset[str]
    max_bytes: int
    #: Formats of this form with a proprietary SDK: recognised, never shown (abort rule 12).
    proprietary: frozenset[str] = frozenset()


def format_token(value: object) -> str:
    """A format as the count reads it: the last part of a URI, upper case, letters and digits only."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if "://" in text:
        text = text.rstrip("/").rsplit("/", 1)[-1]
    return re.sub(r"[^A-Za-z0-9]", "", text).upper()


def _words(path: Path, data: Mapping[str, Any], key: str, shape: re.Pattern[str]) -> frozenset[str]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and shape.fullmatch(v) for v in value):
        raise EntryFileError(f"{path.name}: {key} is a list of values like {shape.pattern}")
    if len(set(value)) != len(value):
        raise EntryFileError(f"{path.name}: {key} names a value twice")
    return frozenset(value)


def _whole(path: Path, data: Mapping[str, Any], key: str, low: int, high: int) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise EntryFileError(f"{path.name}: {key} is a whole number from {low} to {high}")
    return value


def read_display_profile(path: Path) -> DisplayProfile:
    data = read_yaml(path)
    if not isinstance(data, dict) or not _KEYS <= set(data) <= _KEYS | _OPTIONAL:
        raise EntryFileError(f"{path.name}: holds exactly {', '.join(sorted(_KEYS))} (and perhaps proprietary)")
    name = data["profile"]
    if not isinstance(name, str) or not _NAME.fullmatch(name) or path.name != f"{name}.yaml":
        raise EntryFileError(f"{path.name}: profile is the name of the file without .yaml")
    if data["way"] != "display":
        raise EntryFileError(f"{path.name}: way is display")
    try:
        kind = DisplayKind(data["kind"])
    except ValueError:
        raise EntryFileError(f"{path.name}: kind is one of {', '.join(k.value for k in DisplayKind)}") from None
    if not isinstance(data["probe_from"], str) or not _TASKS.fullmatch(data["probe_from"]):
        raise EntryFileError(f"{path.name}: probe_from names a task of adr/0039 §10.2 (A3, A4 ...)")
    recognises, probe = data["recognizes"], data["probe"]
    if not isinstance(recognises, dict) or not set(recognises) <= _RECOGNISES or not recognises:
        raise EntryFileError(f"{path.name}: recognizes holds some of {', '.join(sorted(_RECOGNISES))}")
    if not isinstance(probe, dict) or set(probe) != {"max_bytes"}:
        raise EntryFileError(f"{path.name}: probe holds exactly max_bytes")
    return DisplayProfile(
        name=name,
        kind=kind,
        cost=_whole(path, data, "cost", 0, 9),
        per_run=_whole(path, data, "per_run", 1, 100_000),
        probe_from=data["probe_from"],
        formats=_words(path, recognises, "formats", _TOKEN),
        media_types=_words(path, recognises, "media_types", _MEDIA),
        services=_words(path, recognises, "services", _WORD),
        extensions=_words(path, recognises, "extensions", _EXTENSION),
        sniffed=_words(path, recognises, "sniffed", _WORD),
        max_bytes=_whole(path, probe, "max_bytes", 1024, 64 * 1024 * 1024),
        proprietary=_words(path, data, "proprietary", _TOKEN),
    )


def read_display_profiles(directory: Path = DISPLAY_PROFILES_DIR) -> dict[str, DisplayProfile]:
    """Every display profile by its name. No value of ``recognizes`` may stand in two profiles: a resource has one form."""
    try:
        listing = sorted(directory.iterdir())
    except OSError as error:
        raise EntryFileError(f"{directory.name}: the directory cannot be read ({type(error).__name__})") from None
    profiles: dict[str, DisplayProfile] = {}
    seen: dict[tuple[str, str], str] = {}
    for path in listing:
        if path.name == _README:
            continue
        if path.suffix != ".yaml" or not path.is_file():
            raise EntryFileError(f"{directory.name}/{path.name}: only <profile>.yaml files and a README belong here")
        profile = read_display_profile(path)
        for key in ("formats", "media_types", "services", "extensions", "sniffed", "proprietary"):
            for value in getattr(profile, key):
                other = seen.setdefault((key, value), profile.name)
                if other != profile.name:
                    raise EntryFileError(f"{path.name}: {key} {value} stands in {other} too")
        profiles[profile.name] = profile
    return profiles


def _first(profiles: Iterable[DisplayProfile], test: Any) -> DisplayProfile | None:
    return next((profile for profile in profiles if test(profile)), None)


def recognise(resource: Mapping[str, Any], profiles: Mapping[str, DisplayProfile]) -> DisplayProfile | None:
    """The profile of one distribution (``format``, ``media_type``, ``href``): by format, by media type, then by its
    address; ``None`` where no profile recognises it. A table found by format or media type yields to the extension of
    another profile (A21c): ``JSON`` and ``CSV`` label a GeoJSON or a zipped shape as well as a table."""
    ordered = sorted(profiles.values(), key=lambda p: p.name)
    href = resource.get("href")
    token = format_token(resource.get("format"))
    if token and (found := _first(ordered, lambda p: token in p.formats or token in p.proprietary)):
        return _unless_extension(found, ordered, href)
    media = resource.get("media_type")
    media = media.split(";", 1)[0].strip().lower() if isinstance(media, str) else ""
    if media and (found := _first(ordered, lambda p: media in p.media_types)):
        return _unless_extension(found, ordered, href)
    if not isinstance(href, str):
        return None
    # Split by hand: urllib is the gateway's alone (.importlinter, http-only-in-gateway).
    address, _, query = href.strip().split("#", 1)[0].partition("?")
    services = {
        value.strip().lower()
        for key, _, value in (pair.partition("=") for pair in query.split("&"))
        if key.strip().lower() == "service"
    }
    if services and (found := _first(ordered, lambda p: bool(services & p.services))):
        return found
    return _by_extension(ordered, address)


def _by_extension(ordered: Iterable[DisplayProfile], address: str) -> DisplayProfile | None:
    path = address.strip().split("#", 1)[0].partition("?")[0].lower()
    return _first(ordered, lambda p: any(path.endswith(extension) for extension in p.extensions))


def _unless_extension(found: DisplayProfile, ordered: Iterable[DisplayProfile], href: object) -> DisplayProfile:
    if found.kind is not DisplayKind.TABLE or not isinstance(href, str):
        return found
    other = _by_extension(ordered, href)
    return other if other is not None and other.kind is not DisplayKind.TABLE else found
