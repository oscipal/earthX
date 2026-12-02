"""The harvest run on the server (M6-10, `deploy/harvest-cycle.sh`; docs/plans/m6/m6-10-harvest-server.md §3–§6, §9).

The parity of the two scripts is read from their text: both call the same compose services in the same order, so a
step the A series adds to `scripts/harvest-cycle.ps1` turns the test red until the Linux run has it too.

The run itself goes with stand-ins, no server, no Docker, no network (adr/0002). Each test builds in `tmp_path`:

* an `origin` repository with one commit on `main` and the harvest clone made from it; `current.env` names that
  commit, as release.sh writes it;
* stand-ins for `docker` and `earthx-heartbeat` in front of `PATH`. The one for `docker` writes each call to a log
  and answers after a scenario: the sources, exit codes per step, files a step writes into the clone or the folder
  of the run, and a look at the shared lock while a step runs.

`git` and `flock` are the real ones.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "deploy" / "harvest-cycle.sh"
PS = REPO / "scripts" / "harvest-cycle.ps1"
SERVICE = REPO / "deploy" / "systemd" / "earthx-harvest.service"
TIMER = REPO / "deploy" / "systemd" / "earthx-harvest.timer"
SETUP = REPO / "deploy" / "setup.sh"
SERVICES = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))["services"]


def code_of(path: Path) -> str:
    return "\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))


def compose_steps(code: str) -> list[str]:
    """The compose services a script names, in the order of its text; `harvest-cycle` with its subcommand.

    Every service stands in single quotes in both scripts. Left out of harvest-cycle.ps1: the list of images it builds
    (`$HarvestServices`) and the profile of its build steps, which the server does not have (plan §3.1).
    """
    code = re.sub(r"^\$HarvestServices = .*$", "", code, flags=re.M).replace("'--profile', 'harvest'", "")
    tokens = re.findall(r"'([^'\n]*)'", code)
    return [f"{token} {tokens[i + 1]}" if token == "harvest-cycle" else token
            for i, token in enumerate(tokens) if token in SERVICES]


# --- parity with scripts/harvest-cycle.ps1 ---------------------------------------------------------------------

def test_both_scripts_call_the_same_services_in_the_same_order() -> None:
    windows, linux = compose_steps(code_of(PS)), compose_steps(code_of(SCRIPT))
    assert windows == linux
    # The run as M5-67 and adr/0039 A2 have it, so an empty extraction cannot pass.
    assert linux == [
        "harvest-tick", "harvest-cycle summary", "harvest-cycle sources", "harvest", "harvest-cycle sources",
        "harvest-spellings", "harvest-grants", "harvest-report", "harvest-report", "harvest-linkcheck",
        "harvest-display", "harvest-propose", "harvest-registers", "harvest-cycle decide",
    ]
    for name in {step.split()[0] for step in linux}:
        assert SERVICES[name]["profiles"] == ["harvest"], name


@pytest.mark.parametrize("insert", [
    # A3 or A4 add a step with a service of their own ...
    "    $code = Compose 'probe' (@('run', '--rm') + $AsOwner + @('harvest-probe'))\n",
    # ... or a subcommand of the cycle.
    "    Compose 'import' (@('run', '--rm', 'harvest-cycle', 'import')) | Out-Null\n",
])
def test_a_step_added_to_the_windows_script_turns_the_parity_red(insert: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(SERVICES, "harvest-probe", {"profiles": ["harvest"]})
    code = code_of(PS)
    at = code.index("    $Step = 'Freigabe'")
    changed = code[:at] + insert + code[at:]
    assert compose_steps(changed) != compose_steps(code_of(SCRIPT))


def test_the_windows_script_still_pushes_and_merges() -> None:
    # R10: unchanged in this task; until the go-live the double click is the one harvest that makes pull requests.
    assert "'gh', 'pr', 'merge', $Pr, '--merge', '--delete-branch'" in code_of(PS)


def test_every_compose_call_of_the_server_is_a_run_without_dependencies_or_a_look() -> None:
    code = code_of(SCRIPT)
    assert "up -d" not in code and " build" not in code and "--build" not in code
    calls = re.findall(r"\bdc ([a-z]+)", code)
    assert set(calls) <= {"run", "ps"}, calls
    for line in code.splitlines():
        if re.search(r"\bdc run\b", line):
            assert "dc run --rm --no-deps" in line, line


# --- the run with stand-ins ------------------------------------------------------------------------------------

DOCKER_STUB = r'''#!PYTHON
"""Stand-in for docker: logs the call, answers after the scenario."""
import json, os, pathlib, subprocess, sys

args = sys.argv[1:]
scenario = json.loads(pathlib.Path(os.environ["FAKE_SCENARIO"]).read_text())
assert args[0] == "compose", args
rest = args[1:]
entry = {"project": None, "files": [], "env_files": [], "user": None, "mounts": []}
while rest and rest[0] in ("--project-directory", "-f", "--env-file", "--progress"):
    key = {"--project-directory": "project", "-f": "files", "--env-file": "env_files", "--progress": None}[rest[0]]
    if key == "project":
        entry["project"] = rest[1]
    elif key:
        entry[key].append(rest[1])
    rest = rest[2:]
command = rest[0]
entry["command"] = command
# The locks of the run must not reach a step: a container outliving the run would hold them.
entry["fds"] = [fd for fd in (8, 9) if os.path.exists(f"/proc/self/fd/{fd}")]
if command == "ps":
    entry["args"] = rest[1:]
    with open(os.environ["FAKE_LOG"], "a") as log:
        log.write(json.dumps(entry) + "\n")
    if scenario.get("ps_fails"):
        print("Error response from daemon: not reachable")
        sys.exit(1)
    if not scenario.get("postgres_down"):
        print("c0ffee" * 8)
    sys.exit(0)
assert command == "run", rest
rest = rest[1:]
flags = []
while rest and rest[0].startswith("-"):
    if rest[0] == "--user":
        entry["user"] = rest[1]
        rest = rest[2:]
    elif rest[0] == "-v":
        entry["mounts"].append(rest[1])
        rest = rest[2:]
    else:
        flags.append(rest[0])
        rest = rest[1:]
entry["flags"] = flags
service, words = rest[0], rest[1:]
entry["service"] = service
entry["args"] = words
name = service + (" " + words[0] if service == "harvest-cycle" else "")
entry["step"] = name
project = pathlib.Path(entry["project"])
run_dir = next((pathlib.Path(m.split(":")[0]) for m in entry["mounts"] if m.endswith(":/lauf")), None)
if scenario.get("probe_lock") == name:
    lock = os.environ["EARTHX_LOCK"]
    entry["deploy_could_lock"] = subprocess.run(["flock", "-n", "-x", lock, "true"]).returncode == 0
    entry["backup_could_lock"] = subprocess.run(["flock", "-n", "-s", lock, "true"]).returncode == 0
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(entry) + "\n")

day = scenario["day"]
if scenario.get("hang") == name:
    import time
    time.sleep(60)
if name == "harvest-tick":
    print("schedule: health done, materialize 0")
elif name == "harvest-cycle sources":
    print("\n".join(scenario["listing"] if "--listing" in words else scenario["sources"]))
elif service == "harvest-report" and "--classify" not in words and scenario.get("new", True):
    (project / "backend/catalog/approvals" / f"{day}-{words[0]}.yaml").write_text("decision: pending\n")
elif name == "harvest-spellings" and scenario.get("new_spelling"):
    with open(project / "backend/catalog/licenses/spellings.yaml", "a") as spellings:
        spellings.write("- license_ref: cc-by-4.0\n  statement: CC BY 4.0\n  rule: S2\n")
elif name == "harvest-cycle summary" and scenario.get("new", True):
    folder = project / "docs/harvest/laeufe" / day
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "lauf.md").write_text("run\n")
    (run_dir / "pr-body.md").write_text("body\n")
    (run_dir / "ergebnis.txt").write_text("1 Quelle veroeffentlicht.\n")
failure = scenario.get("fail", {}).get(name if name in scenario.get("fail", {}) else f"{service} {' '.join(words)}")
if failure:
    print(failure.get("say", "failed"))
    sys.exit(failure["code"])
sys.exit(0)
'''

HEARTBEAT_STUB = r'''#!/usr/bin/env bash
body=""
if [ "${3:-}" = --body ]; then body=$(cat "$4"); fi
printf '%s\t%s\n' "$*" "$body" >>"$FAKE_HEARTBEATS"
'''


@dataclass
class Run:
    tmp: Path
    clone: Path
    origin: Path
    out: Path
    lock: Path
    base: str
    scenario: dict

    @property
    def env(self) -> dict[str, str]:
        return {
            "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}",
            "HOME": str(self.tmp / "home"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "EARTHX_HARVEST_CLONE": str(self.clone),
            "EARTHX_OPERATION_CLONE": str(self.tmp / "betrieb"),
            "EARTHX_SETTINGS": str(self.tmp / "secrets" / "compose.env"),
            "EARTHX_RELEASE_STATE": str(self.tmp / "release" / "current.env"),
            "EARTHX_HARVEST_OUT": str(self.out),
            "EARTHX_LOCK": str(self.lock),
            "EARTHX_HARVEST_LOCK_WAIT": "1",
            "FAKE_SCENARIO": str(self.tmp / "scenario.json"),
            "FAKE_LOG": str(self.tmp / "docker.log"),
            "FAKE_HEARTBEATS": str(self.tmp / "heartbeats.log"),
        }

    def __call__(self, *args: str, **scenario: object) -> subprocess.CompletedProcess[str]:
        (self.tmp / "scenario.json").write_text(json.dumps({**self.scenario, **scenario}))
        return subprocess.run(["bash", str(SCRIPT), *args], env=self.env, capture_output=True, text=True, timeout=120)

    def calls(self) -> list[dict]:
        path = self.tmp / "docker.log"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def steps(self) -> list[str]:
        return [call["step"] for call in self.calls() if call["command"] == "run"]

    def heartbeats(self) -> list[str]:
        path = self.tmp / "heartbeats.log"
        return path.read_text().splitlines() if path.exists() else []

    def git(self, *args: str, where: Path | None = None) -> str:
        return git(where or self.clone, *args)

    def run_dirs(self) -> list[Path]:
        return sorted(p for p in self.out.iterdir() if p.is_dir())


def release(run: Run, commit: str) -> None:
    """Make COMMIT the running release, as release.sh writes current.env."""
    (run.tmp / "release" / "current.env").write_text(f"EARTHX_RELEASE_COMMIT={commit}\nEARTHX_IMAGE_APP=app@sha256:0\n")


def git(where: Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid"}
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


@pytest.fixture
def run(tmp_path: Path) -> Iterator[Run]:
    work = tmp_path / "work"
    for rel, body in {
        ".gitignore": ".env\n",
        "docker-compose.yml": "services: {}\n",
        "compose.prod.yaml": "name: earthx\n",
        "backend/catalog/approvals/.keep": "",
        "backend/catalog/candidates/.keep": "",
        "backend/catalog/source_candidates/.keep": "",
        "backend/catalog/licenses/spellings.yaml": "[]\n",
        "docs/harvest/laeufe/2026-11-25/lauf.md": "run\n",
    }.items():
        path = work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "start")
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(origin)], check=True)
    clone = tmp_path / "harvest"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)
    base = git(clone, "rev-parse", "HEAD")
    (tmp_path / "betrieb").mkdir()
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "compose.env").write_text("EARTHX_DOMAIN=platform.invalid\n")
    (tmp_path / "release").mkdir()
    (tmp_path / "release" / "current.env").write_text(f"EARTHX_RELEASE_COMMIT={base}\nEARTHX_IMAGE_APP=app@sha256:0\n")
    (tmp_path / "home").mkdir()
    out = tmp_path / "ausgaben"
    out.mkdir()
    lock = tmp_path / "earthx.lock"
    lock.touch()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(DOCKER_STUB.replace("#!PYTHON", f"#!{sys.executable}"))
    (bin_dir / "earthx-heartbeat").write_text(HEARTBEAT_STUB)
    for stub in bin_dir.iterdir():
        stub.chmod(0o755)
    scenario = {"day": datetime.now(UTC).strftime("%Y-%m-%d"), "sources": ["src-a", "src-b", "stac-index"],
                "listing": ["src-a", "src-b"]}
    yield Run(tmp_path, clone, origin, out, lock, base, scenario)


EXPECTED = [
    "harvest-tick", "harvest-cycle sources", "harvest", "harvest", "harvest", "harvest-cycle sources",
    "harvest-spellings", "harvest-grants", "harvest-report", "harvest-report", "harvest-report", "harvest-report",
    "harvest-linkcheck", "harvest-display", "harvest-propose", "harvest-registers", "harvest-cycle decide",
    "harvest-cycle summary",
]


def collapse(steps: list[str]) -> list[str]:
    return [step for i, step in enumerate(steps) if i == 0 or steps[i - 1] != step]


def test_a_run_calls_the_steps_in_the_order_of_both_scripts(run: Run) -> None:
    result = run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert run.steps() == EXPECTED
    # The order of execution is the order of the text, but for the summary, which the text names at the branch.
    static = [s for s in compose_steps(code_of(PS)) if s != "harvest-cycle summary"] + ["harvest-cycle summary"]
    assert collapse(run.steps()) == collapse(static)
    assert "FERTIG ohne Push" in result.stdout and "1 Quelle veroeffentlicht." in result.stdout


def test_every_step_runs_in_the_harvest_clone_with_the_settings_and_the_release(run: Run) -> None:
    assert run().returncode == 0
    for call in run.calls():
        assert call["project"] == str(run.clone)
        assert call["files"] == [f"{run.clone}/docker-compose.yml", f"{run.clone}/compose.prod.yaml"]
        assert call["env_files"] == [run.env["EARTHX_SETTINGS"], run.env["EARTHX_RELEASE_STATE"]]
        if call["command"] == "run":
            assert call["flags"] == ["--rm", "--no-deps"], call


def test_writing_steps_run_as_the_owner_and_only_they(run: Run) -> None:
    assert run().returncode == 0
    owner = f"{os.getuid()}:{os.getgid()}"
    for call in run.calls():
        if call["command"] != "run":
            continue
        reads_only = call["service"] == "harvest" or call["step"] == "harvest-cycle sources"
        assert call["user"] == (None if reads_only else owner), call["step"]


def test_after_the_licences_the_steps_read_those_of_the_clone(run: Run) -> None:
    # R2 = 1: the local run rebuilds its images here; the server cannot build, so it mounts them.
    assert run().returncode == 0
    mount = f"{run.clone}/backend/catalog/licenses:/app/catalog/licenses:ro"
    seen = False
    for call in run.calls():
        if call["command"] != "run":
            continue
        assert (mount in call["mounts"]) == seen, call["step"]
        seen = seen or call["step"] == "harvest-grants"
    assert seen


def test_the_run_commits_on_a_branch_from_the_release_and_never_pushes(run: Run) -> None:
    result = run(new_spelling=True)
    assert result.returncode == 0, result.stdout + result.stderr
    branches = run.git("branch", "--format=%(refname:short)").splitlines()
    branch = next(b for b in branches if b.startswith("harvest/"))
    assert re.fullmatch(r"harvest/\d{4}-\d{2}-\d{2}-\d{4}", branch)
    log = run.git("log", "--format=%s", f"{run.base}..{branch}").splitlines()
    assert log == [
        f"Add the files of the harvest run {run.scenario['day']} and update the harvest findings",
        f"Add the approval files of the harvest run {run.scenario['day']}",
        f"Grant licences to new publishers and add licence spellings, harvest run {run.scenario['day']}",
    ]
    assert run.git("log", "-1", "--format=%an <%ae>", branch) == "EarthX harvest run <harvest-run@earthx.invalid>"
    # PR 1 has no Git path: nothing on origin but main, and the clone is back on its base, clean.
    assert git(run.origin, "branch", "--format=%(refname:short)") == "main"
    assert run.git("rev-parse", "HEAD") == run.base and run.git("status", "--porcelain") == ""


def test_the_base_is_the_released_commit_not_the_newer_main(run: Run, tmp_path: Path) -> None:
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(run.origin), str(other)], check=True)
    (other / "newer.txt").write_text("x\n")
    git(other, "add", "-A")
    git(other, "commit", "-q", "-m", "newer")
    git(other, "push", "-q", "origin", "main")
    assert run().returncode == 0
    branch = next(b for b in run.git("branch", "--format=%(refname:short)").splitlines() if b.startswith("harvest/"))
    assert run.git("merge-base", branch, "origin/main") == run.base
    assert not (run.clone / "newer.txt").exists()


def test_a_release_commit_beside_main_stops_the_run(run: Run) -> None:
    # A commit the clone knows, but not on main (a branch deployed by hand).
    beside = run.git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "beside")
    release(run, beside)
    result = run()
    assert result.returncode == 1 and "nicht auf main" in result.stdout
    assert run.steps() == [] and run.git("rev-parse", "HEAD") == run.base


@pytest.mark.parametrize("line,message", [
    ("EARTHX_RELEASE_COMMIT=abc", "nennt keinen Commit"),
    ("EARTHX_RELEASE_COMMIT=$(touch /tmp/x)", "nennt keinen Commit"),
    ("EARTHX_RELEASE_COMMIT=" + "1" * 40, "nicht auf main"),
])
def test_a_broken_release_commit_stops_the_run(run: Run, line: str, message: str) -> None:
    (run.tmp / "release" / "current.env").write_text(line + "\n")
    result = run()
    assert result.returncode == 1 and message in result.stdout
    assert run.steps() == []


def test_an_origin_out_of_reach_stops_the_run(run: Run) -> None:
    run.git("remote", "set-url", "origin", str(run.tmp / "gone.git"))
    result = run()
    assert result.returncode == 1 and "main laesst sich nicht holen" in result.stdout
    assert run.steps() == []


def test_nothing_new_leaves_no_branch(run: Run) -> None:
    result = run(new=False)
    assert result.returncode == 0
    assert "FERTIG: nichts Neues, kein PR." in result.stdout
    assert [b for b in run.git("branch", "--format=%(refname:short)").splitlines() if b.startswith("harvest/")] == []
    assert run.heartbeats()[-1].startswith("harvest ok")


def test_the_heartbeat_starts_and_ends_with_the_run(run: Run) -> None:
    assert run().returncode == 0
    assert [line.split("\t")[0] for line in run.heartbeats()] == ["harvest start", "harvest ok"]


@pytest.mark.parametrize("code,word", [(1, "gescheitert"), (75, "pausiert")])
def test_a_failed_or_paused_source_does_not_stop_the_run(run: Run, code: int, word: str) -> None:
    result = run(fail={"harvest src-b": {"code": code, "say": "error: host refused"}})
    assert result.returncode == 0, result.stdout
    assert "src-b" in result.stdout and word in result.stdout
    reports = [c["args"][0] for c in run.calls() if c.get("service") == "harvest-report" and "--classify" not in c["args"]]
    assert reports == (["src-a"] if code == 1 else ["src-a", "src-b"])
    folder = run.run_dirs()[0]
    assert (folder / ("quellen-fehler.txt" if code == 1 else "quellen-pause.txt")).read_text().startswith("src-b")


@pytest.mark.parametrize("step,file", [
    ("harvest-linkcheck", "linkpruefung-fehler.txt"), ("harvest-display", "anzeige-fehler.txt"),
    ("harvest-propose", "kandidaten-fehler.txt"), ("harvest-registers", "register-fehler.txt"),
])
def test_a_failed_check_step_is_a_finding_not_an_error(run: Run, step: str, file: str) -> None:
    result = run(fail={step: {"code": 1}})
    assert result.returncode == 0, result.stdout
    assert (run.run_dirs()[0] / file).is_file()
    assert run.steps()[-1] == "harvest-cycle summary"


def test_a_failed_decision_ends_the_run_with_its_files_on_the_branch_and_a_clean_heartbeat(run: Run) -> None:
    secret_line = ("Traceback: failed at https://source.invalid/x?sig=abc 0123456789abcdef0123, "
                   "could not resolve host: data.example.org (10.1.2.3)")
    result = run(fail={"harvest-cycle decide": {"code": 1, "say": secret_line}})
    assert result.returncode == 1
    assert "FEHLER in Freigabe: Die Freigabe nach Regeln ist gescheitert." in result.stdout
    # The summary runs once, after the error, and its files are committed on the branch, which stays in the clone.
    assert run.steps()[-2:] == ["harvest-cycle decide", "harvest-cycle summary"]
    branch = next(b for b in run.git("branch", "--format=%(refname:short)").splitlines() if b.startswith("harvest/"))
    assert "Add the files of the failed harvest run" in run.git("log", "-1", "--format=%s", branch)
    assert run.git("rev-parse", "HEAD") == run.base
    # Journal and heartbeat: no address and no long hex from the line of the container.
    for hidden in ("source.invalid", "0123456789abcdef", "data.example.org", "10.1.2.3"):
        assert hidden not in result.stdout, hidden
    assert "<url>" in result.stdout and "<host>" in result.stdout and "<ip>" in result.stdout
    last = run.heartbeats()[-1]
    assert last.startswith("harvest fail --body") and "FEHLER in Freigabe (Exit 1)" in last
    assert "Traceback" not in last and "source" not in last
    folder = run.run_dirs()[0]
    assert "source.invalid" in (folder / "protokoll.txt").read_text()  # the full line stays in the folder of the run
    assert "source.invalid" not in (folder / "lauf-fehler.txt").read_text()
    # The clone is clean again, and the next run starts (in a folder and on a branch of its own).
    assert run.git("status", "--porcelain") == ""
    again = run()
    assert again.returncode == 0, again.stdout
    assert len(run.run_dirs()) == 2


def test_a_failed_summary_runs_once(run: Run) -> None:
    result = run(fail={"harvest-cycle summary": {"code": 1}})
    assert result.returncode == 1 and "FEHLER in Laufdateien" in result.stdout
    assert run.steps().count("harvest-cycle summary") == 1


@pytest.mark.parametrize("fail,message", [
    ({"harvest-spellings": {"code": 1}}, "FEHLER in Lizenzen: Schreibweisen gescheitert."),
    ({"harvest-grants": {"code": 1}}, "FEHLER in Lizenzen: Freigaben je Herausgeber gescheitert."),
    ({"harvest-report": {"code": 1}}, "FEHLER in Bericht: Der Bericht von src-a ist gescheitert."),
])
def test_a_failed_licence_or_report_step_ends_the_run(run: Run, fail: dict, message: str) -> None:
    result = run(fail=fail)
    assert result.returncode == 1 and message in result.stdout
    assert "harvest-cycle decide" not in run.steps() and run.steps()[-1] == "harvest-cycle summary"
    assert run.heartbeats()[-1].startswith("harvest fail --body")


def test_an_error_before_any_file_leaves_no_empty_branch(run: Run) -> None:
    result = run(new=False, fail={"harvest-cycle sources": {"code": 1}})
    assert result.returncode == 1 and "keine freigegebene Quelle" in result.stdout
    assert "liegt im Klon" not in result.stdout
    assert [b for b in run.git("branch", "--format=%(refname:short)").splitlines() if b.startswith("harvest/")] == []


@pytest.mark.parametrize("name", ["../x", "src a", "-rf", "Src"])
def test_a_strange_source_name_stops_the_run(run: Run, name: str) -> None:
    result = run(sources=["src-a", name])
    assert result.returncode == 1 and "unerwarteter Name einer Quelle" in result.stdout
    assert [c["args"] for c in run.calls() if c.get("service") == "harvest"] == [["src-a"]]


def test_a_failed_schedule_is_a_note_not_an_error(run: Run) -> None:
    result = run(fail={"harvest-tick": {"code": 1, "say": "error: schedule"}})
    assert result.returncode == 0
    assert result.stdout.rstrip().endswith("Takt mit Fehler (takt.txt).")
    assert (run.run_dirs()[0] / "takt-fehler.txt").is_file()


def test_a_taken_branch_name_gets_a_number(run: Run) -> None:
    now = datetime.now(UTC)
    for minute in (now, now + timedelta(minutes=1)):
        run.git("branch", f"harvest/{minute:%Y-%m-%d-%H%M}")
    assert run().returncode == 0
    made = [b for b in run.git("branch", "--format=%(refname:short)").splitlines() if b.endswith("-2")]
    assert len(made) == 1 and run.git("rev-list", "--count", f"{run.base}..{made[0]}") != "0"


def test_the_first_run_is_a_trial(run: Run) -> None:
    other = run.tmp / "other"
    subprocess.run(["git", "clone", "-q", str(run.origin), str(other)], check=True)
    git(other, "rm", "-q", "-r", "docs/harvest/laeufe")
    git(other, "commit", "-q", "-m", "no runs yet")
    git(other, "push", "-q", "origin", "main")
    run.git("fetch", "-q", "origin", "main")
    release(run, run.git("rev-parse", "FETCH_HEAD"))
    result = run()
    assert result.returncode == 0 and "Probelauf (erster Lauf)" in result.stdout
    trial = {c["step"]: c["args"] for c in run.calls() if c["command"] == "run"}
    for step, flag in (("harvest-linkcheck", "--dry-run"), ("harvest-display", "--dry-run"),
                       ("harvest-propose", "--trial"), ("harvest-cycle decide", "--trial"),
                       ("harvest-cycle summary", "--trial")):
        assert flag in trial[step], step


def test_a_normal_run_is_no_trial(run: Run) -> None:
    assert run().returncode == 0
    for call in run.calls():
        assert "--trial" not in call.get("args", []) and "--dry-run" not in call.get("args", []), call["step"]


def test_no_step_inherits_a_lock(run: Run) -> None:
    assert run().returncode == 0
    assert [c.get("step", c["command"]) for c in run.calls() if c["fds"]] == []


def test_a_stop_by_systemd_ends_the_run_without_a_new_container(run: Run) -> None:
    (run.tmp / "scenario.json").write_text(json.dumps({**run.scenario, "hang": "harvest-linkcheck"}))
    process = subprocess.Popen(["bash", str(SCRIPT)], env=run.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, start_new_session=True)
    deadline = time.monotonic() + 60
    while "harvest-linkcheck" not in run.steps():
        assert time.monotonic() < deadline and process.poll() is None
        time.sleep(0.1)
    os.killpg(process.pid, signal.SIGTERM)  # as systemd stops the whole unit
    out, _ = process.communicate(timeout=60)
    assert process.returncode == 143
    assert "FEHLER in Linkpruefung: Abbruch durch ein Signal" in out
    assert run.steps()[-1] == "harvest-linkcheck"  # no summary after the stop
    assert run.heartbeats()[-1].startswith("harvest fail --body")


def test_a_failing_compose_is_not_reported_as_a_stopped_postgres(run: Run) -> None:
    result = run(ps_fails=True)
    assert result.returncode == 1 and "docker compose ps gescheitert" in result.stdout
    assert "postgres laeuft nicht" not in result.stdout


def test_an_error_before_the_folder_of_the_run_still_sends_a_failure(run: Run) -> None:
    run.out.rmdir()
    result = run()
    assert result.returncode == 1 and "Ordner der Ausgaben" in result.stdout
    assert [line.split("\t")[0] for line in run.heartbeats()] == ["harvest fail"]


def test_the_shared_lock_lets_a_backup_in_but_never_a_deploy_or_a_reboot(run: Run) -> None:
    assert run(probe_lock="harvest-linkcheck").returncode == 0
    probe = next(c for c in run.calls() if c.get("step") == "harvest-linkcheck")
    assert probe["backup_could_lock"] is True and probe["deploy_could_lock"] is False


def test_a_deploy_holding_the_shared_lock_makes_the_run_wait_and_end_busy(run: Run) -> None:
    with open(run.lock) as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        result = run()
    assert result.returncode == 4 and "BELEGT" in result.stdout
    assert run.steps() == []
    assert run.heartbeats()[-1].startswith("harvest fail --body") and "BELEGT in Sperre" in run.heartbeats()[-1]


def test_a_second_run_at_the_same_time_is_busy(run: Run) -> None:
    with open(run.out / "lauf.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        result = run()
    assert result.returncode == 4 and "Ein Lauf laeuft schon." in result.stdout
    assert run.steps() == [] and run.heartbeats() == [] and run.run_dirs() == []


@pytest.mark.parametrize("prepare,message", [
    (lambda r: (r.tmp / "release" / "current.env").unlink(), "kein Release"),
    (lambda r: (r.clone / "stray.txt").write_text("x"), "ungesicherte Aenderungen"),
    (lambda r: (r.tmp / "secrets" / "compose.env").unlink(), "Einstellungen"),
])
def test_it_stops_before_any_step(run: Run, prepare, message: str) -> None:  # noqa: ANN001
    prepare(run)
    result = run()
    assert result.returncode == 1 and message in result.stdout
    assert run.steps() == []
    assert run.heartbeats()[-1].startswith("harvest fail")


def test_without_a_running_postgres_nothing_runs(run: Run) -> None:
    result = run(postgres_down=True)
    assert result.returncode == 1 and "postgres laeuft nicht" in result.stdout
    assert run.steps() == []


def test_it_never_runs_in_the_clone_of_the_operation(run: Run) -> None:
    env = {**run.env, "EARTHX_OPERATION_CLONE": str(run.clone)}
    (run.tmp / "scenario.json").write_text(json.dumps(run.scenario))
    result = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 1 and "Klon des Betriebs" in result.stdout
    assert run.steps() == []


def test_wrong_arguments_change_nothing(run: Run) -> None:
    result = run("--push")
    assert result.returncode == 2 and run.steps() == [] and run.run_dirs() == []


def test_outputs_stay_in_the_folder_of_the_run(run: Run) -> None:
    assert run().returncode == 0
    [folder] = run.run_dirs()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{4}", folder.name)
    for name in ("protokoll.txt", "takt.txt", "harvest-src-a.txt", "classify-src-a.txt", "pr-body.md"):
        assert (folder / name).is_file(), name
    assert {m for c in run.calls() for m in c.get("mounts", []) if m.endswith(":/lauf")} == {f"{folder}:/lauf"}


# --- units and setup ---------------------------------------------------------------------------------------------

def test_the_unit_runs_the_released_script_as_the_service_user() -> None:
    unit = SERVICE.read_text(encoding="utf-8")
    for line in ("Type=oneshot", "User=earthx", "Group=earthx", "ExecStart=/srv/earthx/betrieb/deploy/harvest-cycle.sh",
                 "SyslogIdentifier=earthx-harvest", "TimeoutStartSec=14h"):
        assert f"\n{line}\n" in unit, line


def test_the_timer_runs_nightly_at_the_answered_time() -> None:
    timer = TIMER.read_text(encoding="utf-8")
    assert "\nOnCalendar=*-*-* 20:15:00 UTC\n" in timer and "\nPersistent=true\n" in timer


def test_setup_installs_the_units_but_does_not_switch_the_timer_on_yet() -> None:
    # R6 = 1: the timer comes on with the Git path (PR 2).
    setup = SETUP.read_text(encoding="utf-8")
    assert 'put /etc/systemd/system/earthx-harvest.service 0644 <"$HERE/systemd/earthx-harvest.service"' in setup
    assert 'put /etc/systemd/system/earthx-harvest.timer 0644 <"$HERE/systemd/earthx-harvest.timer"' in setup
    assert not re.search(r"enable[^\n]*earthx-harvest", setup)


def test_the_script_is_executable_and_documented() -> None:
    assert os.access(SCRIPT, os.X_OK)
    handbook = (REPO / "docs" / "betrieb.md").read_text(encoding="utf-8")
    assert "earthx-harvest.timer" in handbook and "deploy/harvest-cycle.sh" in handbook
