"""The approval files of the display way: ``backend/catalog/approvals/display/<day>-<n>.yaml`` (adr/0039 §8.4; A2 plan
§6.4, F3).

One file per harvest run with a stack: how many blocks, from which sources, the fingerprint of the stack (the sorted
pairs of entry and version), the decision by the rules of ``display_rules.yaml`` (``decided_by: rules``) and the
sample with the result of its deeper check. The entries of the stack stand in Postgres (``earthx_display_check.batch``
= the stem of the file), not here: no address, no title. ``rejected`` and ``revoked_on`` are Otto's alone; a run never
writes them. ``catalog-load`` reads every file (``catalog.display_checks.apply_display_approvals``).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from earthx.catalog.approvals import APPROVALS_DIR, DECIDERS
from earthx.catalog.entry_files import EntryFileError, dump_yaml, read_yaml

__all__ = [
    "DISPLAY_APPROVALS_DIR",
    "DisplayApproval",
    "SampleNote",
    "dump_display_approval",
    "next_stem",
    "read_display_approvals",
    "stack_fingerprint",
]

DISPLAY_APPROVALS_DIR = APPROVALS_DIR / "display"
_README = "README.md"
_STEM = re.compile(r"(\d{4}-\d{2}-\d{2})-([1-9][0-9]*)")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_CODE = re.compile(r"[a-z0-9_]{2,40}")
_KEYS = {"created_on", "run", "entries", "sources", "fingerprint", "decision", "decided_on", "decided_by",
         "revoked_on", "reasons", "sample"}
_SAMPLE_KEYS = {"dataset_id", "profile", "why", "check"}
WHYS = ("random", "new_host", "new_profile", "narrow")
_HEAD = (
    "# A stack of display blocks of one harvest run (adr/0039 §8.4; A2 plan §6.4). Written by harvest-display, decided\n"
    "# by the rules of display_rules.yaml. Otto alone sets rejected or revoked_on; a run never does.\n"
)


@dataclass(frozen=True, slots=True)
class SampleNote:
    dataset_id: str
    profile: str
    why: str
    #: ``{outcome, reason}`` of the deeper check.
    check: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class DisplayApproval:
    stem: str
    created_on: date
    run: int
    entries: int
    sources: Mapping[str, int]
    fingerprint: str
    decision: str
    decided_on: date | None
    decided_by: str | None
    revoked_on: date | None
    reasons: tuple[str, ...]
    sample: tuple[SampleNote, ...]

    @property
    def in_force(self) -> bool:
        return self.decision == "approved" and self.revoked_on is None


def stack_fingerprint(pairs: Iterable[tuple[str, str]]) -> str:
    """SHA-256 over the sorted lines ``<dataset_id>\\t<version>`` of a stack."""
    return hashlib.sha256("\n".join(f"{i}\t{v}" for i, v in sorted(pairs)).encode("utf-8")).hexdigest()


def _date(name: str, value: object, key: str, *, nullable: bool) -> date | None:
    if value is None and nullable:
        return None
    if isinstance(value, date):
        return value
    try:
        # read_yaml keeps days as text, like every file of the catalogue.
        return date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else _not_a_day(name, key)
    except ValueError:
        return _not_a_day(name, key)


def _not_a_day(name: str, key: str) -> date:
    raise EntryFileError(f"{name}: {key} is a day")


def _sample(name: str, value: object) -> tuple[SampleNote, ...]:
    if not isinstance(value, list):
        raise EntryFileError(f"{name}: sample is a list")
    notes = []
    for item in value:
        if not isinstance(item, dict) or set(item) != _SAMPLE_KEYS:
            raise EntryFileError(f"{name}: each entry of the sample holds exactly {', '.join(sorted(_SAMPLE_KEYS))}")
        check = item["check"]
        if (not isinstance(check, dict) or set(check) != {"outcome", "reason"}
                or check["outcome"] not in ("passed", "failed", "unchecked")
                or not isinstance(check["reason"], str) or not _CODE.fullmatch(check["reason"])):
            raise EntryFileError(f"{name}: check of a sample entry is {{outcome, reason}} as codes")
        if item["why"] not in WHYS or not all(isinstance(item[k], str) and item[k] for k in ("dataset_id", "profile")):
            raise EntryFileError(f"{name}: a sample entry names dataset_id, profile and why ({', '.join(WHYS)})")
        notes.append(SampleNote(item["dataset_id"], item["profile"], item["why"], dict(check)))
    return tuple(notes)


def read_display_approval(path: Path) -> DisplayApproval:
    name = f"approvals/display/{path.name}"
    match = _STEM.fullmatch(path.stem)
    if match is None or path.suffix != ".yaml":
        raise EntryFileError(f"{name}: only <day>-<n>.yaml files and a README belong here")
    data = read_yaml(path)
    if not isinstance(data, dict) or set(data) != _KEYS:
        raise EntryFileError(f"{name}: holds exactly {', '.join(sorted(_KEYS))}")
    created_on = _date(name, data["created_on"], "created_on", nullable=False)
    if isinstance(data["run"], bool) or (created_on.isoformat(), data["run"]) != (match[1], int(match[2])):
        raise EntryFileError(f"{name}: the name is <created_on>-<run>.yaml")
    sources = data["sources"]
    if (not isinstance(sources, dict)
            or not all(isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v > 0
                       for k, v in sources.items())
            or isinstance(data["entries"], bool) or data["entries"] != sum(sources.values())):
        raise EntryFileError(f"{name}: sources counts the entries per source, and entries is their sum")
    if not isinstance(data["fingerprint"], str) or not _SHA256.fullmatch(data["fingerprint"]):
        raise EntryFileError(f"{name}: fingerprint is a SHA-256 in lower-case hex")
    decision, decided_by = data["decision"], data["decided_by"]
    decided_on = _date(name, data["decided_on"], "decided_on", nullable=True)
    revoked_on = _date(name, data["revoked_on"], "revoked_on", nullable=True)
    if decision not in ("pending", "approved", "rejected"):
        raise EntryFileError(f"{name}: decision is pending, approved or rejected")
    if (decision == "pending") != (decided_on is None) or (decided_on is None) != (decided_by is None):
        raise EntryFileError(f"{name}: decided_on and decided_by are set exactly when it is decided")
    if decided_by is not None and decided_by not in DECIDERS:
        raise EntryFileError(f"{name}: decided_by is one of {', '.join(DECIDERS)}")
    if revoked_on is not None and decision != "approved":
        raise EntryFileError(f"{name}: only an approved file can be revoked")
    if revoked_on is not None and decided_on is not None and revoked_on < decided_on:
        raise EntryFileError(f"{name}: revoked_on lies on or after decided_on")
    reasons = data["reasons"]
    if not isinstance(reasons, list) or not all(isinstance(r, str) and r for r in reasons):
        raise EntryFileError(f"{name}: reasons is a list of sentences")
    sample = _sample(name, data["sample"])
    if decision == "approved" and decided_by == "rules" and (reasons or not sample):
        raise EntryFileError(f"{name}: the rules approve only a stack with its sample checked and no reason against")
    return DisplayApproval(path.stem, created_on, data["run"], data["entries"], dict(sources), data["fingerprint"],
                           decision, decided_on, decided_by, revoked_on, tuple(reasons), sample)


def read_display_approvals(directory: Path = DISPLAY_APPROVALS_DIR) -> tuple[DisplayApproval, ...]:
    """Every file of ``directory`` in the order written; none where the folder does not exist."""
    if not directory.is_dir():
        return ()
    found = []
    for path in sorted(directory.iterdir()):
        if path.name == _README:
            continue
        if not path.is_file():
            raise EntryFileError(f"approvals/display/{path.name}: only <day>-<n>.yaml files and a README belong here")
        found.append(read_display_approval(path))
    return tuple(sorted(found, key=lambda a: (a.created_on, a.run)))


def next_stem(directory: Path, day: date, used: Iterable[str] = ()) -> str:
    """The stem of the next file of ``day``: ``<day>-1``, ``<day>-2`` …, past the files of ``directory`` and the stems
    ``used`` (rows of a run whose file lies only on an unmerged branch)."""
    stems = [p.stem for p in directory.glob(f"{day.isoformat()}-*.yaml")] + list(used)
    taken = [int(m[2]) for stem in stems if (m := _STEM.fullmatch(stem)) and m[1] == day.isoformat()]
    return f"{day.isoformat()}-{max(taken, default=0) + 1}"


def dump_display_approval(document: Mapping[str, Any]) -> str:
    return _HEAD + dump_yaml(dict(document), width=120)
