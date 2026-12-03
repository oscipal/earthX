#!/usr/bin/env python3
"""The required check "Harvest data paths" (M6-10; docs/plans/m6/m6-10-harvest-server.md §7.3, R8, R9).

    harvest-paths.py --base <sha> --head <sha> --branch <head ref> --author <login> [--sender <login>]
                     [--app-login <login>] [--repo <dir>]

Run by .github/workflows/harvest-paths.yml from the checkout of the base (main), so a pull request cannot change the
rules it is checked by; the head is only data, read with git. Strict for a pull request from a branch harvest/* and
for every pull request the harvest App opened or pushed to or edited last (its login in the repository variable
HARVEST_APP_LOGIN, as author or as sender of the event); every other pull request passes at once, so the required
check never stays missing. The workflow runs again when the base of a pull request changes (`edited`).

Strict means:
* the App works on branches harvest/<day>-<HHMM>[-<n>] only;
* every changed path lies under the data of a harvest run (PATHS), is a plain file (no link, not executable);
* in backend/catalog/licenses/ only new lines (adr/0033 §8.5, R8 = 1): new spellings in spellings.yaml whose licence
  is in terms.yaml and whose rule is S1, S2 or S3, and new publishers in an existing grants/<source>.yaml with licences
  of grant-to-all.yaml only. No line of the merge base changes or goes; every other file there stays as it is.
  terms.yaml and grant-to-all.yaml are read from the base (main), the lines before the change from the merge base:
  a harvest branch starts at the running release, which can be behind main.

Exit 0: passed; 1: refused, one line per finding; 2: wrong arguments, git failed or PyYAML missing. Needs PyYAML and
nothing else outside the standard library.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import PurePosixPath

try:
    import yaml
except ModuleNotFoundError:  # a refusal, never a pass: the workflow installs PyYAML into its own venv
    print("Cannot run: PyYAML is missing; run with the interpreter of .github/workflows/harvest-paths.yml.")
    sys.exit(2)

PATHS = (
    "backend/catalog/approvals/",
    "backend/catalog/candidates/",
    "backend/catalog/source_candidates/",
    "backend/catalog/licenses/",
    "docs/harvest/",
)
LICENSES = "backend/catalog/licenses/"
SPELLINGS = LICENSES + "spellings.yaml"
TERMS = LICENSES + "terms.yaml"
GRANT_TO_ALL = LICENSES + "grant-to-all.yaml"
GRANTS = re.compile(r"^backend/catalog/licenses/grants/[a-z0-9][a-z0-9_-]*\.yaml$")
BRANCH = re.compile(r"^harvest/\d{4}-\d{2}-\d{2}-\d{4}(-\d+)?$")
RULES = {"S1", "S2", "S3"}
SPELLING_KEYS = {"license_ref", "statement", "rule", "added_on"}
GRANT_KEYS = {"publisher", "licenses", "approved_on"}
PLAIN, ABSENT = "100644", "000000"


class GitError(Exception):
    pass


def git(repo: str, *args: str) -> bytes:
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, check=False)
    if result.returncode:
        raise GitError(f"git {args[0]} failed: {result.stderr.decode(errors='replace').strip()[:200]}")
    return result.stdout


def changes(repo: str, base: str, head: str) -> list[tuple[str, str, str]]:
    """(status, new mode, path) of every path the head changes against the merge base, renames as delete and add."""
    raw = git(repo, "diff", "--raw", "--no-renames", "--no-abbrev", "-z", f"{base}...{head}").split(b"\0")
    out = []
    for meta, path in zip(raw[0::2], raw[1::2], strict=False):
        if not meta:
            continue
        fields = meta.decode().lstrip(":").split()
        out.append((fields[4], fields[1], path.decode("utf-8", errors="replace")))
    return out


def load(repo: str, rev: str, path: str) -> object:
    return yaml.safe_load(git(repo, "show", f"{rev}:{path}"))


def entries(data: object, path: str, findings: list[str]) -> list[dict]:
    if data is None:
        return []
    if not isinstance(data, list) or not all(isinstance(entry, dict) for entry in data):
        findings.append(f"{path}: not a list of entries")
        return []
    return data


def only_new(old: list[dict], new: list[dict], path: str, findings: list[str]) -> list[dict]:
    """The entries the head adds; a finding for every entry of the base that changed or went."""
    remaining = list(new)
    for entry in old:
        if entry in remaining:
            remaining.remove(entry)
        else:
            findings.append(f"{path}: an entry of the base changed or was removed")
    return remaining


def check_spellings(repo: str, base: str, fork: str, head: str, findings: list[str]) -> None:
    refs = {entry.get("license_ref") for entry in entries(load(repo, base, TERMS), TERMS, findings)}
    old = entries(load(repo, fork, SPELLINGS), SPELLINGS, findings)
    new = entries(load(repo, head, SPELLINGS), SPELLINGS, findings)
    for entry in only_new(old, new, SPELLINGS, findings):
        if set(entry) != SPELLING_KEYS:
            findings.append(f"{SPELLINGS}: a new spelling with other fields than {sorted(SPELLING_KEYS)}")
        elif entry["license_ref"] not in refs:
            findings.append(f"{SPELLINGS}: a new spelling of a licence not in terms.yaml")
        elif entry["rule"] not in RULES:
            findings.append(f"{SPELLINGS}: a new spelling with a rule other than S1, S2, S3")
        elif not isinstance(entry["statement"], str) or not entry["statement"].strip():
            findings.append(f"{SPELLINGS}: a new spelling without a statement")


def check_grants(repo: str, base: str, fork: str, head: str, path: str, findings: list[str]) -> None:
    data = load(repo, base, GRANT_TO_ALL)
    allowed = set(data.get("licenses", [])) if isinstance(data, dict) else set()
    old = entries(load(repo, fork, path), path, findings)
    new = entries(load(repo, head, path), path, findings)
    publishers = {entry.get("publisher") for entry in old}
    for entry in only_new(old, new, path, findings):
        licences = entry.get("licenses")
        if set(entry) != GRANT_KEYS:
            findings.append(f"{path}: a new publisher with other fields than {sorted(GRANT_KEYS)}")
        elif not isinstance(entry["publisher"], str) or not entry["publisher"].strip():
            findings.append(f"{path}: a new publisher without a name")
        elif entry["publisher"] in publishers:
            findings.append(f"{path}: a publisher of the base listed again")
        elif not isinstance(licences, list) or not licences or not set(licences) <= allowed:
            findings.append(f"{path}: a new publisher with a licence not in grant-to-all.yaml")
        publishers.add(entry.get("publisher"))


def by_app(author: str, sender: str, app_login: str) -> bool:
    return bool(app_login) and app_login in (author, sender)


def check(repo: str, base: str, head: str, branch: str, author: str, app_login: str, sender: str = "") -> list[str]:
    findings: list[str] = []
    if by_app(author, sender, app_login) and not BRANCH.match(branch):
        findings.append("the harvest App works on branches harvest/<day>-<HHMM> only")
    fork = git(repo, "merge-base", base, head).decode().strip()
    for status, mode, path in changes(repo, base, head):
        if not path.startswith(PATHS) or ".." in PurePosixPath(path).parts:
            findings.append(f"{path}: outside the data of a harvest run")
            continue
        if mode not in (PLAIN, ABSENT):
            findings.append(f"{path}: not a plain file (mode {mode})")
            continue
        if not path.startswith(LICENSES):
            continue
        if status != "M":
            findings.append(f"{path}: added or removed in licenses/ (only new lines in existing files)")
        elif path == SPELLINGS:
            check_spellings(repo, base, fork, head, findings)
        elif GRANTS.match(path):
            check_grants(repo, base, fork, head, path, findings)
        else:
            findings.append(f"{path}: changed (in licenses/ only spellings.yaml and grants/<source>.yaml)")
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="harvest-paths.py", description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--author", required=True)
    parser.add_argument("--sender", default="")
    parser.add_argument("--app-login", default="")
    parser.add_argument("--repo", default=".")
    args = parser.parse_args(argv)
    if not (args.branch.startswith("harvest/") or by_app(args.author, args.sender, args.app_login)):
        print("Not a pull request of a harvest run: nothing to check.")
        return 0
    try:
        findings = check(args.repo, args.base, args.head, args.branch, args.author, args.app_login, args.sender)
    except (GitError, yaml.YAMLError) as error:
        print(f"Cannot read the pull request: {str(error).splitlines()[0]}")
        return 2
    for finding in findings:
        print(f"REFUSED  {finding}")
    if not findings:
        print("Only data of a harvest run, licences with new lines only.")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
