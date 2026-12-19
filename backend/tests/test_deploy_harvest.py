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
import shutil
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
# The run of the guard against the pattern of a scan (M6-30 §2.9), which compose hands to every step.
entry["harvest_run"] = os.environ.get("EARTHX_HARVEST_RUN")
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
if scenario.get("stop_at") == name:
    # The immediate stop, set while this step runs (M6-31): the step ends with its code, 76 when the stop ended it.
    pathlib.Path(os.environ["EARTHX_HARVEST_STOP"]).touch()
    if scenario.get("stop_code"):
        print("stopped: sources are stopped on this server (earthx-harvest status)")
        sys.exit(scenario["stop_code"])
failure = scenario.get("fail", {}).get(name if name in scenario.get("fail", {}) else f"{service} {' '.join(words)}")
if failure:
    print(failure.get("say", "failed"))
    sys.exit(failure["code"])
sys.exit(0)
'''

CURL_STUB = r'''#!PYTHON
"""Stand-in for curl against the API of GitHub: reads its config from stdin as `curl -K -`, logs the call, answers
after the scenario. Never on its command line: an address, a header or a token (the test checks the arguments)."""
import base64, json, os, pathlib, re, subprocess, sys

argv = sys.argv[1:]
scenario = json.loads(pathlib.Path(os.environ["FAKE_SCENARIO"]).read_text())
api = scenario.setdefault("api", {})
out = argv[argv.index("-o") + 1]
config = {"header": []}
for line in sys.stdin.read().splitlines():
    key, _, value = line.partition(" = ")
    value = json.loads(value)
    if key == "header":
        config["header"].append(value)
    else:
        config[key] = value
url, method = config["url"], config.get("request", "GET")
path = url.split("://", 1)[1].split("/", 1)[1]
auth = next(h for h in config["header"] if h.startswith("Authorization: "))[len("Authorization: Bearer "):]
body = None
if "data-binary" in config:
    body = json.loads(pathlib.Path(config["data-binary"][1:]).read_text())
entry = {"method": method, "path": "/" + path, "argv": argv, "body": body,
         "auth": "jwt" if auth.count(".") == 2 else ("token" if auth == "ghs_fake_token" else auth),
         "fds": [fd for fd in (8, 9) if os.path.exists(f"/proc/self/fd/{fd}")]}
if "/check-runs" in path:
    lock = os.environ["EARTHX_LOCK"]
    entry["deploy_could_lock"] = subprocess.run(["flock", "-n", "-x", lock, "true"]).returncode == 0
if entry["auth"] == "jwt":
    payload = json.loads(base64.urlsafe_b64decode(auth.split(".")[1] + "=="))
    entry["iss"] = payload["iss"]
with open(os.environ["FAKE_API_LOG"], "a") as log:
    log.write(json.dumps(entry) + "\n")


def answer(status, data=None):
    pathlib.Path(out).write_text(json.dumps(data) if data is not None else "")
    sys.stdout.write(str(status))
    sys.exit(0)


repo = scenario.get("repo", "owner/earthx")
p = "/" + path
if p == "/app" and entry["auth"] == "jwt":
    answer(200, {"slug": "earthx-harvest"})
if p == f"/repos/{repo}/installation" and entry["auth"] == "jwt":
    answer(*api.get("installation", [200, {"id": 4711}]))
if p == "/app/installations/4711/access_tokens" and method == "POST":
    answer(201, {"token": "ghs_fake_token"})
if entry["auth"] != "token":
    answer(401, {"message": "Bad credentials"})
if p.startswith(f"/repos/{repo}/pulls?state=open"):
    answer(*api.get("open_answer", [200, api.get("open", [])]))
if p == f"/repos/{repo}/pulls" and method == "POST":
    answer(*api.get("create", [201, {"number": 77}]))
m = re.fullmatch(rf"/repos/{re.escape(repo)}/commits/([0-9a-f]+)/check-runs\?per_page=100", p)
if m and "checks_answer" in api:
    answer(*api["checks_answer"])
if m:
    runs = api.get("checks", {}).get(m.group(1), api.get("checks_default", "green"))
    if "checks_sequence" in api:  # one state per look, the last one stays
        looked = pathlib.Path(os.environ["FAKE_API_LOG"] + ".checks")
        n = int(looked.read_text()) if looked.exists() else 0
        looked.write_text(str(n + 1))
        runs = api["checks_sequence"][min(n, len(api["checks_sequence"]) - 1)]
    if runs == "green":
        runs = [{"name": n, "status": "completed", "conclusion": "success"} for n in scenario["required"]]
    for r in runs:
        r.setdefault("app", {"slug": "github-actions"})
    answer(200, {"total_count": len(runs), "check_runs": runs})
if re.fullmatch(rf"/repos/{re.escape(repo)}/pulls/\d+/merge", p) and method == "PUT":
    answer(*api.get("merge", [200, {"merged": True}]))
if re.fullmatch(rf"/repos/{re.escape(repo)}/pulls/\d+", p) and method == "PATCH":
    answer(200, {})
if re.fullmatch(rf"/repos/{re.escape(repo)}/issues/\d+/comments", p) and method == "POST":
    answer(201, {})
if p.startswith(f"/repos/{repo}/git/refs/heads/") and method == "DELETE":
    answer(204)
answer(404, {"message": "Not Found"})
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
            "FAKE_API_LOG": str(self.tmp / "api.log"),
            "EARTHX_GITHUB_API": "https://api.invalid",
            "EARTHX_HARVEST_APP_KEY": str(self.tmp / "secrets" / "github-app" / "private_key.pem"),
            "EARTHX_HARVEST_CHECK_INTERVAL": "0",
            "EARTHX_HARVEST_STOP": str(self.tmp / "stopp" / "harvest"),
        }

    def __call__(self, *args: str, **scenario: object) -> subprocess.CompletedProcess[str]:
        (self.tmp / "scenario.json").write_text(json.dumps({**self.scenario, **scenario}))
        return subprocess.run(["bash", str(SCRIPT), *args], env=self.env, capture_output=True, text=True, timeout=120)

    def calls(self) -> list[dict]:
        path = self.tmp / "docker.log"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def steps(self) -> list[str]:
        return [call["step"] for call in self.calls() if call["command"] == "run"]

    def api(self) -> list[dict]:
        path = self.tmp / "api.log"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def requests(self, method: str, part: str) -> list[dict]:
        return [call for call in self.api() if call["method"] == method and part in call["path"]]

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


def make_first_run(run: Run) -> None:
    """A release without runs in docs/harvest/laeufe: the next run is the first, a trial."""
    other = run.tmp / "other"
    subprocess.run(["git", "clone", "-q", str(run.origin), str(other)], check=True)
    git(other, "rm", "-q", "-r", "docs/harvest/laeufe")
    git(other, "commit", "-q", "-m", "no runs yet")
    git(other, "push", "-q", "origin", "main")
    release(run, git(other, "rev-parse", "HEAD"))


def rerun(run: Run, env: dict[str, str], **scenario: object) -> subprocess.CompletedProcess[str]:
    """A run with other settings of the environment."""
    (run.tmp / "scenario.json").write_text(json.dumps({**run.scenario, **scenario}))
    return subprocess.run(["bash", str(SCRIPT)], env={**run.env, **env}, capture_output=True, text=True, timeout=120)


def git(where: Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid"}
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


GITHUB = "https://github.com/owner/earthx.git"
# A client ID of the shape GitHub gives; drawn, no real App.
CLIENT_ID = "Iv23liTestOnly0000"
REQUIRED = ["Backend — lint and tests", "Frontend — lint, types and tests", "Module boundaries (import-linter)",
            "Compose topology", "Harvest data paths"]


@pytest.fixture(scope="module")
def app_key(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A throwaway RSA key for the JWT of the App, made once per module."""
    path = tmp_path_factory.mktemp("app") / "key.pem"
    subprocess.run(["openssl", "genrsa", "-traditional", "-out", str(path), "2048"], check=True, capture_output=True)
    return path


@pytest.fixture
def run(tmp_path: Path, app_key: Path) -> Iterator[Run]:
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
    # The clone names GitHub, as on the server; git itself goes to the repository beside it.
    git(clone, "remote", "set-url", "origin", GITHUB)
    git(clone, "config", f"url.{origin}.insteadOf", GITHUB)
    base = git(clone, "rev-parse", "HEAD")
    (tmp_path / "betrieb").mkdir()
    (tmp_path / "secrets" / "github-app").mkdir(parents=True)
    (tmp_path / "secrets" / "github-app" / "private_key.pem").write_text(app_key.read_text())
    (tmp_path / "secrets" / "compose.env").write_text(
        f"EARTHX_DOMAIN=platform.invalid\nEARTHX_HARVEST_APP_CLIENT_ID={CLIENT_ID}\n")
    (tmp_path / "release").mkdir()
    (tmp_path / "release" / "current.env").write_text(f"EARTHX_RELEASE_COMMIT={base}\nEARTHX_IMAGE_APP=app@sha256:0\n")
    (tmp_path / "home").mkdir()
    out = tmp_path / "ausgaben"
    out.mkdir()
    (tmp_path / "stopp").mkdir()
    lock = tmp_path / "earthx.lock"
    lock.touch()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(DOCKER_STUB.replace("#!PYTHON", f"#!{sys.executable}"))
    (bin_dir / "earthx-heartbeat").write_text(HEARTBEAT_STUB)
    (bin_dir / "curl").write_text(CURL_STUB.replace("#!PYTHON", f"#!{sys.executable}"))
    for stub in bin_dir.iterdir():
        stub.chmod(0o755)
    scenario = {"day": datetime.now(UTC).strftime("%Y-%m-%d"), "sources": ["src-a", "src-b", "stac-index"],
                "listing": ["src-a", "src-b"], "repo": "owner/earthx", "required": REQUIRED}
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
    assert result.stdout.rstrip().endswith("FERTIG: PR 77 gemergt. 1 Quelle veroeffentlicht.")


def test_every_step_runs_in_the_harvest_clone_with_the_settings_and_the_release(run: Run) -> None:
    assert run().returncode == 0
    for call in run.calls():
        assert call["project"] == str(run.clone)
        assert call["files"] == [f"{run.clone}/docker-compose.yml", f"{run.clone}/compose.prod.yaml"]
        assert call["env_files"] == [run.env["EARTHX_SETTINGS"], run.env["EARTHX_RELEASE_STATE"]]
        if call["command"] == "run":
            assert call["flags"] == ["--rm", "--no-deps"], call


def test_every_step_knows_the_run_by_its_stamp(run: Run) -> None:
    # M6-30 F4: the guard admits new addresses per run; the stamp is the folder of the run, never a person.
    assert run().returncode == 0
    (folder,) = run.run_dirs()
    steps = [call for call in run.calls() if call["command"] == "run"]
    assert steps and {call["harvest_run"] for call in steps} == {folder.name}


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


def test_the_run_pushes_its_branch_from_the_release_and_merges_after_green_checks(run: Run) -> None:
    result = run(new_spelling=True)
    assert result.returncode == 0, result.stdout + result.stderr
    [branch] = [b for b in git(run.origin, "branch", "--format=%(refname:short)").splitlines() if b != "main"]
    assert re.fullmatch(r"harvest/\d{4}-\d{2}-\d{2}-\d{4}", branch)
    log = git(run.origin, "log", "--format=%s", f"{run.base}..{branch}").splitlines()
    assert log == [
        f"Add the files of the harvest run {run.scenario['day']} and update the harvest findings",
        f"Add the approval files of the harvest run {run.scenario['day']}",
        f"Grant licences to new publishers and add licence spellings, harvest run {run.scenario['day']}",
    ]
    assert git(run.origin, "log", "-1", "--format=%an <%ae>", branch) == "EarthX harvest run <harvest-run@earthx.invalid>"
    head = git(run.origin, "rev-parse", branch)
    [create] = run.requests("POST", "/repos/owner/earthx/pulls")
    label = branch.removeprefix("harvest/")
    assert create["body"]["title"] == f"Harvest run {label[:10]} {label[11:13]}:{label[13:]}"
    assert create["body"]["head"] == branch and create["body"]["base"] == "main" and create["body"]["draft"] is False
    # R8: every change in licenses/ listed for Otto, under the text the summary wrote.
    body = create["body"]["body"]
    assert body.startswith("body\n") and "## Änderungen in `licenses/`" in body
    assert "- `spellings.yaml` neu: `- license_ref: cc-by-4.0`" in body and "- `spellings.yaml` neu: `  rule: S2`" in body
    [merge] = run.requests("PUT", "/pulls/77/merge")
    assert merge["body"] == {"merge_method": "merge", "sha": head}
    assert [c["path"] for c in run.requests("DELETE", "/git/refs/heads/")] == [f"/repos/owner/earthx/git/refs/heads/{branch}"]
    # The clone is back on its base, clean, without the branch, which lives on origin.
    assert run.git("rev-parse", "HEAD") == run.base and run.git("status", "--porcelain") == ""
    assert [b for b in run.git("branch", "--format=%(refname:short)").splitlines() if b.startswith("harvest/")] == []


def test_the_token_of_the_app_goes_nowhere_but_to_the_api(run: Run) -> None:
    result = run()
    assert result.returncode == 0, result.stdout
    calls = run.api()
    jwt = [c for c in calls if c["auth"] == "jwt"]
    # The JWT only asks for the App, its installation and the token; everything else goes with the token.
    assert {c["path"] for c in jwt} == {"/app", "/repos/owner/earthx/installation", "/app/installations/4711/access_tokens"}
    assert {c["iss"] for c in jwt} == {CLIENT_ID}
    [token] = run.requests("POST", "/access_tokens")
    assert token["body"] == {"repositories": ["earthx"], "permissions": {"contents": "write", "pull_requests": "write"}}
    assert all(c["auth"] == "token" for c in calls if c not in jwt)
    for call in calls:  # neither address nor header nor token on a command line
        assert not any("api.invalid" in a or "Bearer" in a or "ghs_" in a for a in call["argv"]), call["argv"]
    folder = run.run_dirs()[0]
    for text in (result.stdout, result.stderr, (folder / "protokoll.txt").read_text()):
        for hidden in ("ghs_fake_token", "4711", CLIENT_ID, "api.invalid"):
            assert hidden not in text, hidden
    assert sorted(p.name for p in folder.iterdir() if p.is_file() and "ghs_" in p.read_text(errors="replace")) == []


def test_the_shared_lock_is_free_while_the_checks_run(run: Run) -> None:
    assert run().returncode == 0
    [checks] = run.requests("GET", "/check-runs")
    assert checks["deploy_could_lock"] is True and checks["fds"] == []


def test_the_open_harvest_pull_requests_go_to_the_findings(run: Run) -> None:
    open_prs = [{"number": 12, "head": {"ref": "harvest/2026-11-30-2015"}}, {"number": 13, "head": {"ref": "claude/x"}}]
    assert run(api={"open": open_prs}).returncode == 0
    assert (run.run_dirs()[0] / "offene-prs.txt").read_text() == "12\n"


def test_a_trial_run_says_so_in_the_title(run: Run) -> None:
    make_first_run(run)
    assert run().returncode == 0
    [create] = run.requests("POST", "/repos/owner/earthx/pulls")
    assert create["body"]["title"].endswith(" (trial)")


@pytest.mark.parametrize("runs,state", [
    ([{"name": n, "status": "completed", "conclusion": "success"} for n in REQUIRED[:4]], "pending"),
    ([{"name": n, "status": "completed", "conclusion": "success"} for n in REQUIRED[:4]]
     + [{"name": REQUIRED[4], "status": "completed", "conclusion": "failure"}], "fail"),
    ([{"name": n, "status": "completed", "conclusion": "success"} for n in REQUIRED[1:]]
     + [{"name": REQUIRED[0], "status": "completed", "conclusion": "skipped"}], "fail"),
    ([{"name": n, "status": "in_progress", "conclusion": None} for n in REQUIRED], "pending"),
])
def test_only_green_required_checks_merge(run: Run, runs: list, state: str) -> None:
    # With 0 minutes the run looks once and gives up while a check is missing or running.
    result = rerun(run, {"EARTHX_HARVEST_CHECK_MINUTES": "0"}, api={"checks_default": runs})
    assert result.returncode == 1
    assert f"FEHLER in Checks: nicht gruen ({state}). PR 77 bleibt offen, nichts gemergt." in result.stdout
    assert run.requests("PUT", "/merge") == []
    assert len(run.requests("POST", "/repos/owner/earthx/pulls")) == 1  # no draft on top of the open pull request


def test_the_run_waits_until_the_checks_turn_green(run: Run) -> None:
    running = [{"name": n, "status": "in_progress", "conclusion": None} for n in REQUIRED]
    result = run(api={"checks_sequence": [running, running, "green"]})
    assert result.returncode == 0 and "FERTIG: PR 77 gemergt." in result.stdout
    assert len(run.requests("GET", "/check-runs")) == 3 and len(run.requests("PUT", "/merge")) == 1


def test_a_check_of_another_app_with_the_same_name_does_not_count(run: Run) -> None:
    runs = [{"name": n, "status": "completed", "conclusion": "success",
             "app": {"slug": "github-actions" if n != REQUIRED[4] else "someone-else"}} for n in REQUIRED]
    result = rerun(run, {"EARTHX_HARVEST_CHECK_MINUTES": "0"}, api={"checks_default": runs})
    assert result.returncode == 1 and "nicht gruen (pending)" in result.stdout
    assert run.requests("PUT", "/merge") == []


def test_checks_the_token_may_not_read_end_the_wait_at_once(run: Run) -> None:
    # R12: if the App lacks the right to read checks, waiting 90 minutes would not help.
    result = run(api={"checks_answer": [403, {"message": "Resource not accessible by integration"}]})
    assert result.returncode == 1
    assert "FEHLER in Checks: nicht lesbar (HTTP 403, Recht der App?). PR 77 bleibt offen, nichts gemergt." in result.stdout
    assert len(run.requests("GET", "/check-runs")) == 1 and run.requests("PUT", "/merge") == []


def test_a_refused_merge_leaves_the_pull_request_open(run: Run) -> None:
    result = run(api={"merge": [405, {"message": "Required status check is expected."}]})
    assert result.returncode == 1 and "FEHLER in Merge: abgelehnt (HTTP 405, Branch-Schutz?). PR 77 bleibt offen." in result.stdout
    assert run.requests("DELETE", "/git/refs/heads/") == []


def test_a_pull_request_that_cannot_be_opened_leaves_the_pushed_branch(run: Run) -> None:
    result = run(api={"create": [422, {"message": "Validation Failed"}]})
    assert result.returncode == 1 and "FEHLER in PR: anlegen gescheitert (HTTP 422)." in result.stdout
    assert len(run.requests("POST", "/repos/owner/earthx/pulls")) == 1
    assert any(b.startswith("harvest/") for b in git(run.origin, "branch", "--format=%(refname:short)").splitlines())


def test_a_failed_push_keeps_the_branch_in_the_clone(run: Run) -> None:
    run.git("config", "remote.origin.pushurl", str(run.tmp / "gone.git"))
    result = run()
    assert result.returncode == 1 and "FEHLER in Git: Push gescheitert (Grund in protokoll.txt)." in result.stdout
    [last] = [line for line in result.stdout.splitlines() if "FEHLER" in line]
    assert last.endswith("liegt lokal.") and last.count("liegt lokal") == 1 and "Grund:" not in last
    assert run.requests("POST", "/repos/owner/earthx/pulls") == []
    assert any(b.startswith("harvest/") for b in run.git("branch", "--format=%(refname:short)").splitlines())


def test_earlier_runs_that_no_run_can_finish_are_closed(run: Run) -> None:
    def pr(number: int, ref: str, title: str, login: str = "earthx-harvest[bot]", draft: bool = False) -> dict:
        return {"number": number, "draft": draft, "title": title, "user": {"login": login},
                "head": {"ref": ref, "sha": f"{number:040x}", "repo": {"full_name": "owner/earthx"}}}
    red = [{"name": n, "status": "completed", "conclusion": "success"} for n in REQUIRED[1:]]
    red.append({"name": REQUIRED[0], "status": "completed", "conclusion": "failure"})
    cancelled = [{**r, "conclusion": "cancelled"} if r["conclusion"] == "failure" else r for r in red]
    open_prs = [
        pr(1, "harvest/2026-11-29-2015", "Harvest run 2026-11-29 20:15 (failed)", draft=True),
        pr(2, "harvest/2026-11-30-2015", "Harvest run 2026-11-30 20:15"),
        pr(3, "harvest/2026-12-01-2015", "Harvest run 2026-12-01 20:15"),
        pr(4, "harvest/2026-11-28-0900", "Harvest run 2026-11-28 09:00 (failed)", login="otto", draft=True),
        pr(5, "claude/m6-10", "Harvest run of nothing (failed)", draft=True),
        pr(6, "harvest/2026-11-27-2015", "Harvest run 2026-11-27 20:15"),
    ]
    checks = {f"{2:040x}": red, f"{3:040x}": "green", f"{6:040x}": cancelled}
    result = run(api={"open": open_prs, "checks": checks})
    assert result.returncode == 0, result.stdout
    assert "PRs frueherer Laeufe geschlossen (gescheitert oder Pflicht-Check rot): 1, 2." in result.stdout
    assert [c["path"].rsplit("/", 1)[1] for c in run.requests("PATCH", "/pulls/")] == ["1", "2"]
    comments = run.requests("POST", "/comments")
    assert "Dieser Lauf ist gescheitert." in comments[0]["body"]["body"]
    assert "Pflicht-Check rot: Backend - lint and tests." in comments[1]["body"]["body"]
    assert [c["path"] for c in run.requests("DELETE", "/git/refs/heads/harvest/2026-11")] == [
        "/repos/owner/earthx/git/refs/heads/harvest/2026-11-29-2015",
        "/repos/owner/earthx/git/refs/heads/harvest/2026-11-30-2015",
    ]


@pytest.mark.parametrize("answer", [[500, {"message": "error"}], [200, {"not": "a list"}], [200, None]])
def test_an_unreadable_list_of_pull_requests_stops_nothing(run: Run, answer: list) -> None:
    result = run(api={"open_answer": answer})
    assert result.returncode == 0, result.stdout
    assert not (run.run_dirs()[0] / "offene-prs.txt").exists()


@pytest.mark.parametrize("change,message", [
    (lambda r: (r.tmp / "secrets" / "github-app" / "private_key.pem").write_text(""), "nicht eingerichtet"),
    (lambda r: (r.tmp / "secrets" / "compose.env").write_text("EARTHX_DOMAIN=platform.invalid\n"), "nicht eingerichtet"),
    (lambda r: (r.tmp / "secrets" / "compose.env").write_text("EARTHX_HARVEST_APP_CLIENT_ID=a b\n"), "nicht eingerichtet"),
    (lambda r: r.git("remote", "set-url", "origin", str(r.origin)), "origin ist kein Repo auf GitHub"),
    (lambda r: r.git("remote", "set-url", "origin", "https://github.com/owner/earthx/../other"), "kein Repo auf GitHub"),
    (lambda r: r.git("remote", "set-url", "origin", "git@github.com:owner/earthx.git"), "kein Repo auf GitHub (https)"),
])
def test_without_the_app_or_github_no_run_starts(run: Run, change, message: str) -> None:  # noqa: ANN001
    change(run)
    result = run()
    assert result.returncode == 1 and message in result.stdout
    assert run.steps() == [] and run.api() == []


@pytest.mark.parametrize("line", [f'EARTHX_HARVEST_APP_CLIENT_ID="{CLIENT_ID}"\r', f"EARTHX_HARVEST_APP_CLIENT_ID='{CLIENT_ID}'"])
def test_the_client_id_is_read_as_check_secrets_reads_it(run: Run, line: str) -> None:
    (run.tmp / "secrets" / "compose.env").write_text(f"EARTHX_DOMAIN=platform.invalid\n{line}\n")
    result = run()
    assert result.returncode == 0, result.stdout
    assert {r["iss"] for r in run.requests("GET", "/app")} == {CLIENT_ID}


def test_a_long_list_of_licence_changes_keeps_the_text_within_the_limit(run: Run) -> None:
    result = rerun(run, {"EARTHX_HARVEST_LICENCE_LINES": "2", "EARTHX_HARVEST_TEXT_BYTES": "60"}, new_spelling=True)
    assert result.returncode == 0, result.stdout
    body = run.requests("POST", "/repos/owner/earthx/pulls")[-1]["body"]["body"]
    assert len(body.encode()) < 200 and body.endswith("im Ordner des Laufs auf dem Server.\n")
    text = (run.run_dirs()[-1] / "pr-text.md").read_text()
    assert text == body


@pytest.mark.parametrize("answer,message", [
    ({"installation": [404, {"message": "Not Found"}]}, "die App ist fuer dieses Repo nicht installiert (HTTP 404)"),
])
def test_an_app_without_its_installation_stops_the_run(run: Run, answer: dict, message: str) -> None:
    result = run(api=answer)
    assert result.returncode == 1 and message in result.stdout
    assert run.steps() == ["harvest-tick"]


def test_a_broken_key_stops_the_run(run: Run) -> None:
    (run.tmp / "secrets" / "github-app" / "private_key.pem").write_text("-----BEGIN RSA PRIVATE KEY-----\nAAAA\n")
    result = run()
    assert result.returncode == 1 and "der Schluessel der App laesst sich nicht nutzen" in result.stdout



def test_the_base_is_the_released_commit_not_the_newer_main(run: Run, tmp_path: Path) -> None:
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(run.origin), str(other)], check=True)
    (other / "newer.txt").write_text("x\n")
    git(other, "add", "-A")
    git(other, "commit", "-q", "-m", "newer")
    git(other, "push", "-q", "origin", "main")
    assert run().returncode == 0
    [branch] = [b for b in git(run.origin, "branch", "--format=%(refname:short)").splitlines() if b != "main"]
    assert git(run.origin, "merge-base", branch, "main") == run.base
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
    run.git("config", "--unset", f"url.{run.origin}.insteadOf")
    run.git("config", f"url.{run.tmp / 'gone.git'}.insteadOf", GITHUB)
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


@pytest.mark.parametrize("code,word", [(1, "gescheitert"), (75, "pausiert"), (77, "ruht")])
def test_a_failed_or_paused_source_does_not_stop_the_run(run: Run, code: int, word: str) -> None:
    result = run(fail={"harvest src-b": {"code": code, "say": "error: host refused"}})
    assert result.returncode == 0, result.stdout
    assert "src-b" in result.stdout and word in result.stdout
    reports = [c["args"][0] for c in run.calls() if c.get("service") == "harvest-report" and "--classify" not in c["args"]]
    # A resting host (77, QS-4) is a pause like 75, but its source gets no report in this run: no stack, no entry changes.
    assert reports == (["src-a", "src-b"] if code == 75 else ["src-a"])
    folder = run.run_dirs()[0]
    assert (folder / ("quellen-fehler.txt" if code == 1 else "quellen-pause.txt")).read_text().startswith("src-b")
    assert (folder / "quellen-fehler.txt").exists() == (code == 1)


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
    # The summary runs once, after the error; its files are committed and go into a draft pull request (F10 = 1).
    assert run.steps()[-2:] == ["harvest-cycle decide", "harvest-cycle summary"]
    [branch] = [b for b in git(run.origin, "branch", "--format=%(refname:short)").splitlines() if b != "main"]
    assert "Add the files of the failed harvest run" in git(run.origin, "log", "-1", "--format=%s", branch)
    [draft] = run.requests("POST", "/repos/owner/earthx/pulls")
    assert draft["body"]["draft"] is True and draft["body"]["title"].endswith(" (failed)")
    assert run.requests("PUT", "/merge") == [] and f"Branch {branch} mit Draft-PR." in result.stdout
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


# Canaries (M6-16 E9): a path with a scene, IPv4, IPv6 and the domain, which only EARTHX_DOMAIN names.
SCENE = "S2B_MSIL2A_20261201T101329_N0511_R022_T32UNE_20261201T120000"
CANARY_DOMAIN = "karte.fangwert.test"
ADDRESSES = ("198.51.100.23", "2001:db8:4f2a::17", "4f2a", CANARY_DOMAIN)


def test_no_canary_reaches_the_heartbeat_and_no_address_or_domain_the_journal(run: Run) -> None:
    (run.tmp / "secrets" / "compose.env").write_text(
        f"EARTHX_DOMAIN={CANARY_DOMAIN}\nEARTHX_HARVEST_APP_CLIENT_ID={CLIENT_ID}\n"
    )
    line = (
        f"Traceback: failed to read /data/items/{SCENE}/B04.tif from 198.51.100.23, "
        f"then [2001:db8:4f2a::17]:443, fe80::1 and {CANARY_DOMAIN.upper()} at 10:42:07"
    )
    result = run(fail={"harvest-cycle decide": {"code": 1, "say": line}})
    assert result.returncode == 1
    folder = run.run_dirs()[0]
    body = run.heartbeats()[-1]
    assert body.startswith("harvest fail --body") and "FEHLER in Freigabe (Exit 1)" in body
    for text in (body, (folder / "herzschlag.txt").read_text()):
        for canary in (SCENE, *ADDRESSES):
            assert canary.lower() not in text.lower(), (canary, text)
    # The journal and the file of the error name the scene of a public catalog, never an address or the domain.
    for text in (result.stdout + result.stderr, (folder / "lauf-fehler.txt").read_text()):
        for canary in ADDRESSES:
            assert canary.lower() not in text.lower(), (canary, text)
    assert "from <ip>, then [<ip>]:443, <ip> and <domain> at 10:42:07" in result.stdout
    assert "198.51.100.23" in (folder / "protokoll.txt").read_text()  # the whole line stays in the folder of the run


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
    made = [b for b in git(run.origin, "branch", "--format=%(refname:short)").splitlines() if b.endswith("-2")]
    assert len(made) == 1 and git(run.origin, "rev-list", "--count", f"{run.base}..{made[0]}") != "0"


def test_the_first_run_is_a_trial(run: Run) -> None:
    make_first_run(run)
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


# --- the immediate stop (M6-31, F2 = 1) ------------------------------------------------------------------------------


def _stopped(run: Run, result: subprocess.CompletedProcess[str], step: str) -> None:
    """A run the stop ended: exit 5, GESTOPPT, no push and no pull request, a failed heartbeat, a clean clone."""
    assert result.returncode == 5, result.stdout
    assert f"GESTOPPT: Sofortstopp gesetzt, Lauf in {step} beendet (earthx-harvest status)." in result.stdout
    assert git(run.origin, "branch", "--format=%(refname:short)").splitlines() == ["main"]
    assert run.requests("POST", "/pulls") == [] and run.requests("PUT", "/merge") == []
    beats = run.heartbeats()
    assert beats[0].split("\t")[0] == "harvest start"
    assert beats[-1].startswith("harvest fail --body") and f"GESTOPPT in {step}" in beats[-1]
    assert run.git("status", "--porcelain") == ""
    assert not (run.run_dirs()[0] / "fertig").exists()


@pytest.mark.parametrize("entry", ["file", "dangling-link"])
def test_a_stop_set_before_the_run_starts_no_step(run: Run, entry: str) -> None:
    stop = run.tmp / "stopp" / "harvest"
    if entry == "file":
        stop.touch()
    else:
        stop.symlink_to(run.tmp / "nowhere")
    result = run()
    _stopped(run, result, "Pruefen")
    assert run.steps() == []


def test_a_step_the_stop_ended_ends_the_run_and_starts_no_other(run: Run) -> None:
    result = run(stop_at="harvest", stop_code=76)
    _stopped(run, result, "Ernten")
    assert run.steps()[-1] == "harvest" and run.steps().count("harvest") == 1


def test_a_stop_set_while_a_step_ran_well_starts_no_next_step(run: Run) -> None:
    result = run(stop_at="harvest-spellings", new_spelling=True)
    _stopped(run, result, "Lizenzen")
    assert run.steps()[-1] == "harvest-spellings"
    # The spelling the step wrote went with the reset; the next run makes it anew.
    assert "cc-by-4.0" not in (run.clone / "backend/catalog/licenses/spellings.yaml").read_text()


def test_a_stop_before_the_commits_pushes_nothing(run: Run) -> None:
    result = run(stop_at="harvest-cycle summary")
    _stopped(run, result, "Laufdateien")
    assert not (run.clone / "docs/harvest/laeufe" / run.scenario["day"]).exists()


def test_a_lifted_stop_lets_the_next_run_go(run: Run) -> None:
    assert run(stop_at="harvest-tick").returncode == 5
    (run.tmp / "stopp" / "harvest").unlink()
    assert run().returncode == 0


def test_the_unit_counts_a_stop_as_a_finding_and_the_codes_match_the_backend() -> None:
    from earthx.discovery.source_gateway import EXIT_STOPPED

    assert re.search(r"^SuccessExitStatus=4 5$", SERVICE.read_text(encoding="utf-8"), re.MULTILINE)
    code = SCRIPT.read_text(encoding="utf-8")
    assert f"STOPPED_CODE={EXIT_STOPPED}\n" in code
    assert "STOP_FILE=${EARTHX_HARVEST_STOP:-/var/lib/earthx/stopp/harvest}" in code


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


def test_without_the_key_of_the_app_the_unit_is_skipped_not_failed(tmp_path: Path) -> None:
    # Before the go-live the key file is empty (docs/betrieb.md §9.2): a skipped start, not a failed unit every night.
    unit = SERVICE.read_text(encoding="utf-8")
    [condition] = [line for line in unit.splitlines() if line.startswith("Condition")]
    key = re.search(r'APP_KEY=\$\{EARTHX_HARVEST_APP_KEY:-([^}]+)\}', SCRIPT.read_text(encoding="utf-8")).group(1)
    assert condition == f"ConditionFileNotEmpty={key}"
    assert unit.index(condition) < unit.index("[Service]")
    watch = (REPO / "deploy" / "monitoring" / "watch.sh").read_text(encoding="utf-8")
    # The watcher names the command of the immediate stop (M6-31), never the unit of the run.
    assert "--failed" not in watch and "is-failed" not in watch
    assert not re.search(r"earthx-harvest\.(service|timer)", watch)
    analyze = shutil.which("systemd-analyze")
    if analyze is None:
        pytest.skip("systemd-analyze is not installed")
    for content, holds in (("", False), ("-----BEGIN PRIVATE KEY-----\n", True), (None, False)):
        path = tmp_path / "private_key.pem"
        path.unlink(missing_ok=True)
        if content is not None:
            path.write_text(content)
        result = subprocess.run([analyze, "condition", condition.replace(key, str(path))],
                                capture_output=True, text=True, check=False)
        assert (result.returncode == 0) is holds, (content, result.stdout + result.stderr)


def test_the_timer_runs_nightly_at_the_answered_time() -> None:
    timer = TIMER.read_text(encoding="utf-8")
    assert "\nOnCalendar=*-*-* 20:15:00 UTC\n" in timer and "\nPersistent=true\n" in timer


def test_setup_installs_the_units_and_switches_the_timer_on() -> None:
    # R6 = 1: on with the Git path; without the key of the App its start is skipped (§10.5).
    setup = SETUP.read_text(encoding="utf-8")
    assert 'put /etc/systemd/system/earthx-harvest.service 0644 <"$HERE/systemd/earthx-harvest.service"' in setup
    assert 'put /etc/systemd/system/earthx-harvest.timer 0644 <"$HERE/systemd/earthx-harvest.timer"' in setup
    assert "\nsystemctl enable -q --now earthx-harvest.timer\n" in setup



def test_the_script_is_executable_and_documented() -> None:
    assert os.access(SCRIPT, os.X_OK)
    handbook = (REPO / "docs" / "betrieb.md").read_text(encoding="utf-8")
    assert "earthx-harvest.timer" in handbook and "deploy/harvest-cycle.sh" in handbook


def test_git_gets_the_token_only_from_the_helper_and_its_environment(tmp_path: Path) -> None:
    # The local origin of the other tests asks for no credentials; here git asks the helper of the script itself.
    [helper] = re.findall(r"-c '(credential\.https://github\.com/\.helper=![^']+)'", SCRIPT.read_text(encoding="utf-8"))
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "GIT_CONFIG_NOSYSTEM": "1",
           "EARTHX_GIT_AUTH": "ghs_from_the_environment", "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "false"}

    def fill(host: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-c", "credential.helper=", "-c", helper, "credential", "fill"],
                              input=f"protocol=https\nhost={host}\npath=owner/earthx.git\n\n",
                              capture_output=True, text=True, check=False, env=env)

    assert "username=x-access-token\npassword=ghs_from_the_environment\n" in fill("github.com").stdout
    assert "ghs_" not in fill("elsewhere.invalid").stdout  # a pushurl or insteadOf to another host gets nothing
    assert "ghs_" not in helper


def test_a_finished_run_leaves_the_mark_the_retention_keeps(run: Run) -> None:
    # harvest-prune.sh (M6-22) keeps the newest folder with `fertig` beyond its deadline.
    assert run().returncode == 0
    assert (run.run_dirs()[0] / "fertig").is_file()


def test_a_failed_run_and_a_busy_one_leave_no_mark(run: Run) -> None:
    result = run(fail={"harvest-cycle decide": {"code": 1}})
    assert result.returncode == 1
    assert not (run.run_dirs()[0] / "fertig").exists()
    with open(run.out / "lauf.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert run().returncode == 4
    assert [p for p in run.run_dirs() if (p / "fertig").exists()] == []
