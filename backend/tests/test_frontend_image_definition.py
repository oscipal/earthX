"""frontend/Dockerfile builds the static files for the proxy and nothing else (M6-03 PR 2).

Docker does not run in the CI's test jobs (adr/0002 §1); these checks hold the definition in place. The build itself
ran in the session of M6-03 (docs/plans/m6/m6-03-produktions-compose.md §4.1).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
FRONTEND = REPO / "frontend"
DOCKERFILE = (FRONTEND / "Dockerfile").read_text(encoding="utf-8")
IGNORED = {
    line.strip()
    for line in (FRONTEND / ".dockerignore").read_text(encoding="utf-8").splitlines()
    if line.strip() and not line.startswith("#")
}
FROM_LINES = re.findall(r"^FROM\s+(\S+)(?:\s+AS\s+(\S+))?\s*$", DOCKERFILE, flags=re.MULTILINE)
RUN_LINES = re.findall(r"^RUN\s+(.+)$", DOCKERFILE, flags=re.MULTILINE)


def test_the_build_stage_is_node_of_ci_pinned_by_digest() -> None:
    base, name = FROM_LINES[0]
    assert name == "build"
    match = re.fullmatch(r"node:(\d+)\.\d+\.\d+-[a-z]+-slim@sha256:[0-9a-f]{64}", base)
    assert match, base
    ci = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert match.group(1) == ci["env"]["NODE_VERSION"], "the image builds with the Node the CI tests"


def test_the_node_version_meets_the_engines_of_package_json() -> None:
    version = tuple(int(part) for part in re.search(r"node:(\d+\.\d+\.\d+)", FROM_LINES[0][0]).group(1).split("."))
    engines = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))["engines"]["node"]
    floors = [tuple(int(p) for p in floor.split(".")) for floor in re.findall(r"\^(\d+\.\d+\.\d+)", engines)]
    assert any(version[0] == floor[0] and version >= floor for floor in floors), engines


def test_dependencies_come_from_the_lock_file() -> None:
    assert "COPY package.json package-lock.json ./" in DOCKERFILE
    installs = [line for line in RUN_LINES if re.search(r"\bnpm (ci|install|i)\b", line)]
    assert len(installs) == 1 and installs[0].startswith("npm ci"), installs


def test_the_last_stage_holds_only_the_built_files() -> None:
    assert [base for base, _ in FROM_LINES] == [FROM_LINES[0][0], "scratch"]
    last = re.split(r"^FROM scratch\s*$", DOCKERFILE, flags=re.MULTILINE)[1]
    assert re.findall(r"^[A-Z]+\b.*$", last, flags=re.MULTILINE) == ["COPY --from=build /app/dist /srv"]
    assert "vite build" in RUN_LINES[-1]


def test_local_and_built_files_stay_out_of_the_context() -> None:
    """Vite reads .env files at build time; node_modules of the host would replace the locked install."""
    assert {"node_modules/", "dist/", ".env", ".env.*", "*.local"} <= IGNORED
    assert not {"src/", "public/", "index.html", "package-lock.json", "THIRD_PARTY_NOTICES.md"} & IGNORED
