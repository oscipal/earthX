"""The required check "Harvest data paths" (M6-10 PR 2; deploy/harvest-paths.py, .github/workflows/harvest-paths.yml).

Each test builds a small repository in tmp_path with the licence files of the base and a head with the change of a
pull request, and runs the check as the workflow does, from the base, with base and head as commits.
"""

from __future__ import annotations

import ast
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
CHECK = REPO / "deploy" / "harvest-paths.py"
WORKFLOW = REPO / ".github" / "workflows" / "harvest-paths.yml"
APP = "earthx-harvest[bot]"
BRANCH = "harvest/2026-12-02-2015"

SPELLINGS = [{"license_ref": "cc-by-4.0", "statement": "CC-BY 4.0", "rule": "S2", "added_on": "2026-11-25"}]
GRANTS = [{"publisher": "ESA", "licenses": ["cc-by-4.0"], "approved_on": "2026-11-30"}]
NEW_SPELLING = {"license_ref": "cc0-1.0", "statement": "CC0 1.0", "rule": "S2", "added_on": "2026-12-02"}
NEW_GRANT = {"publisher": "NASA", "licenses": ["cc0-1.0", "cc-by-4.0"], "approved_on": "2026-12-02"}


def git(where: Path, *args: str) -> str:
    env = {"GIT_CONFIG_NOSYSTEM": "1", "HOME": str(where), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid", "PATH": "/usr/bin:/bin"}
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True,
                          env=env).stdout.strip()


def dump(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    licenses = root / "backend/catalog/licenses"
    dump(licenses / "terms.yaml", [{"license_ref": "cc0-1.0"}, {"license_ref": "cc-by-4.0"}])
    dump(licenses / "grant-to-all.yaml", {"licenses": ["cc0-1.0", "cc-by-4.0"]})
    dump(licenses / "not_a_licence.yaml", [])
    dump(licenses / "spellings.yaml", SPELLINGS)
    dump(licenses / "grants/earth-search.yaml", GRANTS)
    for rel in ("backend/catalog/approvals/.keep", "docs/harvest/laeufe/2026-11-25/lauf.md", "backend/app.py"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("x\n")
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "switch", "-q", "-c", "head")
    return root


def commit(repo: Path) -> tuple[str, str]:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", "head")
    return git(repo, "rev-parse", "main"), git(repo, "rev-parse", "HEAD")


def check(repo: Path, branch: str = BRANCH, author: str = APP, app: str = APP,
          sender: str = "") -> subprocess.CompletedProcess[str]:
    base, head = commit(repo)
    return run_check(repo, base, head, branch, author, app, sender)


def run_check(repo: Path, base: str, head: str, branch: str = BRANCH, author: str = APP, app: str = APP,
              sender: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(CHECK), "--repo", str(repo), "--base", base, "--head", head,
                           "--branch", branch, "--author", author, "--sender", sender, "--app-login", app],
                          capture_output=True, text=True, check=False)


def write(repo: Path, rel: str, data: object) -> None:
    dump(repo / rel, data)


# --- what a run may change -------------------------------------------------------------------------------------

def test_the_data_of_a_run_passes(repo: Path) -> None:
    (repo / "backend/catalog/approvals/2026-12-02-src.yaml").write_text("decision: pending\n")
    (repo / "docs/harvest/laeufe/2026-12-02").mkdir(parents=True)
    (repo / "docs/harvest/laeufe/2026-12-02/lauf.md").write_text("run\n")
    (repo / "backend/catalog/candidates").mkdir(parents=True)
    (repo / "backend/catalog/candidates/x.yaml").write_text("a: 1\n")
    (repo / "docs/harvest/laeufe/2026-11-25/lauf.md").unlink()  # the findings may drop a file of their own
    result = check(repo)
    assert result.returncode == 0, result.stdout


def test_new_spellings_and_new_publishers_pass(repo: Path) -> None:
    write(repo, "backend/catalog/licenses/spellings.yaml", [NEW_SPELLING, *SPELLINGS])  # sorted: new ones anywhere
    write(repo, "backend/catalog/licenses/grants/earth-search.yaml", [*GRANTS, NEW_GRANT])
    result = check(repo)
    assert result.returncode == 0, result.stdout


def test_new_lines_pass_when_main_moved_on_since_the_release(repo: Path) -> None:
    # The branch starts at the running release; main got a spelling of its own since. The lines before the change are
    # those of the merge base, so the run's new line passes and main's line is no removal.
    write(repo, "backend/catalog/licenses/spellings.yaml", [*SPELLINGS, NEW_SPELLING])
    _, head = commit(repo)
    git(repo, "switch", "-q", "main")
    write(repo, "backend/catalog/licenses/spellings.yaml", [*SPELLINGS, {**NEW_SPELLING, "statement": "CC0"}])
    git(repo, "commit", "-qam", "main moves on")
    result = run_check(repo, git(repo, "rev-parse", "main"), head)
    assert result.returncode == 0, result.stdout


def test_any_other_pull_request_passes_at_once(repo: Path) -> None:
    (repo / "backend/app.py").write_text("changed\n")
    result = check(repo, branch="claude/some-task", author="otto")
    assert result.returncode == 0 and "nothing to check" in result.stdout


# --- what is refused --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rel", ["backend/app.py", ".github/workflows/ci.yml", "deploy/harvest-paths.py",
                                 "backend/catalog/datasets/x.yaml", "docs/harvestx/a.md"])
def test_a_path_outside_the_data_of_a_run_is_refused(repo: Path, rel: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("changed\n")
    result = check(repo)
    assert result.returncode == 1 and "outside the data of a harvest run" in result.stdout


def test_a_move_from_code_into_the_data_is_refused(repo: Path) -> None:
    git(repo, "mv", "backend/app.py", "docs/harvest/app.py")
    result = check(repo)
    assert result.returncode == 1 and "backend/app.py: outside the data of a harvest run" in result.stdout


def test_a_data_file_made_executable_is_refused(repo: Path) -> None:
    (repo / "docs/harvest/laeufe/2026-11-25/lauf.md").chmod(0o755)
    result = check(repo)
    assert result.returncode == 1 and "lauf.md: not a plain file (mode 100755)" in result.stdout


def test_a_link_in_licenses_is_refused(repo: Path) -> None:
    (repo / "backend/catalog/licenses/grants/link.yaml").symlink_to("earth-search.yaml")
    result = check(repo)
    assert result.returncode == 1 and "grants/link.yaml: not a plain file (mode 120000)" in result.stdout


def test_a_link_or_an_executable_is_refused(repo: Path) -> None:
    (repo / "docs/harvest/link.md").symlink_to("/etc/passwd")
    (repo / "docs/harvest/run.sh").write_text("#!/bin/sh\n")
    (repo / "docs/harvest/run.sh").chmod(0o755)
    result = check(repo)
    assert result.returncode == 1
    assert "docs/harvest/link.md: not a plain file (mode 120000)" in result.stdout
    assert "docs/harvest/run.sh: not a plain file (mode 100755)" in result.stdout


@pytest.mark.parametrize("change,message", [
    (lambda r: write(r, "backend/catalog/licenses/terms.yaml", [{"license_ref": "mine"}]), "terms.yaml: changed"),
    (lambda r: write(r, "backend/catalog/licenses/grant-to-all.yaml", {"licenses": ["x"]}), "grant-to-all.yaml: changed"),
    (lambda r: write(r, "backend/catalog/licenses/not_a_licence.yaml", ["x"]), "not_a_licence.yaml: changed"),
    (lambda r: write(r, "backend/catalog/licenses/grants/new-source.yaml", [NEW_GRANT]), "added or removed"),
    (lambda r: (r / "backend/catalog/licenses/grants/earth-search.yaml").unlink(), "added or removed"),
    (lambda r: write(r, "backend/catalog/licenses/spellings.yaml", []), "changed or was removed"),
    (lambda r: write(r, "backend/catalog/licenses/spellings.yaml", [{**SPELLINGS[0], "rule": "S3"}]),
     "changed or was removed"),
    (lambda r: write(r, "backend/catalog/licenses/spellings.yaml", [*SPELLINGS, {**NEW_SPELLING, "license_ref": "x"}]),
     "not in terms.yaml"),
    (lambda r: write(r, "backend/catalog/licenses/spellings.yaml", [*SPELLINGS, {**NEW_SPELLING, "rule": "S4"}]),
     "rule other than"),
    (lambda r: write(r, "backend/catalog/licenses/spellings.yaml", [*SPELLINGS, {**NEW_SPELLING, "withdrawn_on": 1}]),
     "other fields"),
    (lambda r: write(r, "backend/catalog/licenses/spellings.yaml", [*SPELLINGS, {**NEW_SPELLING, "statement": " "}]),
     "without a statement"),
    (lambda r: write(r, "backend/catalog/licenses/grants/earth-search.yaml", [{**GRANTS[0], "licenses": ["cc0-1.0"]}]),
     "changed or was removed"),
    (lambda r: write(r, "backend/catalog/licenses/grants/earth-search.yaml", [*GRANTS, {**NEW_GRANT, "licenses": ["x"]}]),
     "not in grant-to-all.yaml"),
    (lambda r: write(r, "backend/catalog/licenses/grants/earth-search.yaml", [*GRANTS, {**NEW_GRANT, "licenses": []}]),
     "not in grant-to-all.yaml"),
    (lambda r: write(r, "backend/catalog/licenses/grants/earth-search.yaml", [*GRANTS, {**GRANTS[0], "licenses": ["cc0-1.0"]}]),
     "listed again"),
    (lambda r: write(r, "backend/catalog/licenses/grants/earth-search.yaml", {"publisher": "x"}), "not a list"),
])
def test_licences_only_get_new_lines(repo: Path, change, message: str) -> None:  # noqa: ANN001
    change(repo)
    result = check(repo)
    assert result.returncode == 1 and message in result.stdout, result.stdout


def test_a_licence_file_that_is_no_yaml_is_refused(repo: Path) -> None:
    (repo / "backend/catalog/licenses/spellings.yaml").write_text("- a: [\n")
    result = check(repo)
    assert result.returncode == 2 and "Cannot read" in result.stdout


@pytest.mark.parametrize("branch", ["main", "harvest/x", "harvest/2026-12-02", "claude/harvest-2026-12-02-2015",
                                    "harvest/2026-12-02-2015/../x"])
def test_the_app_on_another_branch_is_refused(repo: Path, branch: str) -> None:
    (repo / "docs/harvest/a.md").write_text("x\n")
    result = check(repo, branch=branch)
    assert result.returncode == 1 and "branches harvest/<day>-<HHMM> only" in result.stdout


@pytest.mark.parametrize("branch", ["claude/some-task", "feature/x"])
def test_the_app_pushing_to_or_editing_someone_elses_pull_request_is_strict(repo: Path, branch: str) -> None:
    # The App as sender of the event (a push, a new base) makes the check strict, whoever opened the pull request.
    (repo / "backend/app.py").write_text("changed\n")
    result = check(repo, branch=branch, author="otto", sender=APP)
    assert result.returncode == 1
    assert "branches harvest/<day>-<HHMM> only" in result.stdout and "backend/app.py: outside" in result.stdout


def test_a_branch_harvest_by_someone_else_is_strict(repo: Path) -> None:
    (repo / "backend/app.py").write_text("changed\n")
    result = check(repo, author="otto", app="")
    assert result.returncode == 1 and "backend/app.py: outside" in result.stdout


def test_a_head_that_is_not_there_is_refused(repo: Path) -> None:
    base, _ = commit(repo)
    result = subprocess.run([sys.executable, str(CHECK), "--repo", str(repo), "--base", base, "--head", "0" * 40,
                             "--branch", BRANCH, "--author", APP], capture_output=True, text=True, check=False)
    assert result.returncode == 2


def test_wrong_arguments_are_refused() -> None:
    result = subprocess.run([sys.executable, str(CHECK), "--base", "x"], capture_output=True, text=True, check=False)
    assert result.returncode == 2


# --- the workflow ------------------------------------------------------------------------------------------------

def test_the_workflow_checks_with_the_rules_of_the_base_and_holds_nothing() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    flow = yaml.safe_load(text)
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert "pull_request_target" not in code and "secrets." not in code and "GITHUB_TOKEN" not in code
    assert flow[True]["pull_request"]["types"]  # `on:` reads as True in YAML 1.1
    assert flow["permissions"] == {"contents": "read"}
    [job] = flow["jobs"].values()
    assert job["name"] == "Harvest data paths"
    [checkout] = [step for step in job["steps"] if step.get("uses", "").startswith("actions/checkout@")]
    assert checkout["with"]["ref"] == "${{ github.event.pull_request.base.sha }}"
    assert checkout["with"]["persist-credentials"] is False
    run = "\n".join(step.get("run", "") for step in job["steps"])
    assert "deploy/harvest-paths.py" in run and "${{" not in run  # values only through env, never into the script
    assert "vars.HARVEST_APP_LOGIN" in text and '--sender "$SENDER"' in run
    assert "edited" in flow[True]["pull_request"]["types"]  # a new base is checked again


# --- the workflow, step by step ----------------------------------------------------------------------------------
# A small runner for the steps of harvest-paths.yml: `if`, `env` with the values of the event, `run` under bash -e as
# on GitHub, RUNNER_TEMP and GITHUB_OUTPUT. The checkout is the test's repository on its base. Two steps need the
# network and are stood in for: the venv of the check becomes a wrapper around the interpreter of these tests
# (sys.executable, which has PyYAML), and the head is a local commit, so nothing is fetched. A `python` of the PATH
# fails loudly: the check must run with the interpreter of its venv.

STRICT = "steps.scope.outputs.strict == 'true'"
VENV_STEP = "PyYAML from the lock file"
FETCH_STEP = "Head of the pull request, as data"
VENV_PYTHON = "$RUNNER_TEMP/harvest-paths/bin/python"


def run_workflow(repo: Path, tmp: Path, branch: str, author: str, sender: str, app: str, base: str = "",
                 head: str = "") -> tuple[int, str, list[str]]:
    """(exit code, output, names of the steps that ran) of the job for one pull request."""
    flow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    [job] = flow["jobs"].values()
    event = {"github.event.pull_request.head.ref": branch, "github.event.pull_request.user.login": author,
             "github.event.sender.login": sender, "vars.HARVEST_APP_LOGIN": app,
             "github.event.pull_request.base.sha": base, "github.event.pull_request.head.sha": head,
             "github.event.pull_request.number": "7"}
    bin_dir, runner_temp = tmp / "bin", tmp / "runner"
    for name in ("python", "python3"):
        stub = bin_dir / name
        stub.parent.mkdir(exist_ok=True)
        stub.write_text("#!/bin/sh\necho 'a python of the PATH was used' >&2\nexit 97\n")
        stub.chmod(0o755)
    output_file = tmp / "github_output"
    output_file.write_text("")
    outputs: dict[str, str] = {}
    log, ran, where = [], [], tmp
    for step in job["steps"]:
        name = step.get("name") or step["uses"]
        if "if" in step:
            assert step["if"] == STRICT, name
            if outputs.get("strict") != "true":
                continue
        ran.append(name)
        if "uses" in step:
            if step["uses"].startswith("actions/checkout@"):
                where = repo
            continue
        if name == FETCH_STEP:
            continue
        if name == VENV_STEP:
            venv_python = Path(VENV_PYTHON.replace("$RUNNER_TEMP", str(runner_temp)))
            venv_python.parent.mkdir(parents=True, exist_ok=True)
            venv_python.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} \"$@\"\n")
            venv_python.chmod(0o755)
            continue
        env = {key: re.sub(r"\$\{\{ *([^} ]+) *\}\}", lambda m: event[m.group(1)], str(value))
               for key, value in step.get("env", {}).items()}
        result = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]], cwd=where,
                                env={"PATH": f"{bin_dir}:/usr/bin:/bin", "GITHUB_OUTPUT": str(output_file),
                                     "RUNNER_TEMP": str(runner_temp), **env},
                                capture_output=True, text=True, check=False)
        log.append(result.stdout + result.stderr)
        outputs.update(line.split("=", 1) for line in output_file.read_text().splitlines() if "=" in line)
        if result.returncode:
            return result.returncode, "".join(log), ran
    return 0, "".join(log), ran


def on_main(repo: Path, with_script: bool) -> tuple[str, str]:
    """Commit the head, put main (with or without the script) into the work tree; (base, head)."""
    _, head = commit(repo)
    git(repo, "switch", "-q", "main")
    if with_script:
        (repo / "deploy").mkdir(exist_ok=True)
        shutil.copy(CHECK, repo / "deploy" / "harvest-paths.py")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "the check on main")
    return git(repo, "rev-parse", "main"), head


@pytest.mark.parametrize("with_script", [False, True])
def test_any_other_pull_request_passes_without_the_script(repo: Path, tmp_path: Path, with_script: bool) -> None:
    (repo / "backend/app.py").write_text("changed\n")
    base, head = on_main(repo, with_script)
    code, out, ran = run_workflow(repo, tmp_path, "claude/some-task", "otto", "otto", APP, base, head)
    assert code == 0 and "nothing to check" in out
    assert ran == ["Pull request of a harvest run?"]  # no checkout, no script, no Python


@pytest.mark.parametrize("branch,author,sender", [(BRANCH, APP, APP), ("claude/some-task", "otto", APP),
                                                  ("harvest/2026-12-03-2015", "otto", "otto")])
def test_a_pull_request_of_a_harvest_run_fails_while_main_has_no_script(repo: Path, tmp_path: Path, branch: str,
                                                                        author: str, sender: str) -> None:
    (repo / "docs/harvest/a.md").write_text("x\n")
    base, head = on_main(repo, with_script=False)
    code, out, ran = run_workflow(repo, tmp_path, branch, author, sender, APP, base, head)
    assert code == 1 and "deploy/harvest-paths.py is missing on main" in out
    assert ran[-1] == "Rules on main"


def test_with_the_script_on_main_a_pull_request_of_the_app_is_checked(repo: Path, tmp_path: Path) -> None:
    (repo / "docs/harvest/a.md").write_text("x\n")
    base, head = on_main(repo, with_script=True)
    code, out, ran = run_workflow(repo, tmp_path, BRANCH, APP, APP, APP, base, head)
    assert code == 0 and "Only data of a harvest run" in out, out
    assert ran[-1] == "Paths and licences"


def test_with_the_script_on_main_code_in_a_pull_request_of_the_app_is_refused(repo: Path, tmp_path: Path) -> None:
    (repo / "backend/app.py").write_text("changed\n")
    base, head = on_main(repo, with_script=True)
    code, out, _ = run_workflow(repo, tmp_path, BRANCH, APP, APP, APP, base, head)
    assert code == 1 and "backend/app.py: outside the data of a harvest run" in out


@pytest.mark.parametrize("branch", ["harvest/x", "claude/a", "main"])
@pytest.mark.parametrize("author,sender,app", [(APP, "otto", APP), ("otto", APP, APP), ("otto", "otto", APP),
                                               ("", "", ""), (APP, APP, ""), ("otto", "otto", "otto")])
def test_the_workflow_and_the_script_choose_the_same_pull_requests(tmp_path: Path, branch: str, author: str,
                                                                   sender: str, app: str) -> None:
    _, _, ran = run_workflow(tmp_path, tmp_path, branch, author, sender, app)
    strict_in_workflow = len(ran) > 1
    script = subprocess.run([sys.executable, str(CHECK), "--repo", str(tmp_path), "--base", "x", "--head", "y",
                             "--branch", branch, "--author", author, "--sender", sender, "--app-login", app],
                            capture_output=True, text=True, check=False)
    assert strict_in_workflow is ("nothing to check" not in script.stdout), script.stdout


# --- the environment of the check --------------------------------------------------------------------------------

def _steps() -> dict[str, dict]:
    flow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    [job] = flow["jobs"].values()
    return {step.get("name") or step["uses"].split("@")[0]: step for step in job["steps"]}


def test_the_check_runs_with_exactly_the_environment_the_script_needs(tmp_path: Path) -> None:
    # What the script imports beyond the standard library ...
    tree = ast.parse(CHECK.read_text(encoding="utf-8"))
    imported = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
                for alias in node.names}
    imported |= {node.module.split(".")[0] for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and node.module and node.level == 0}
    assert {name for name in imported if name not in sys.stdlib_module_names and name != "__future__"} == {"yaml"}
    # ... is exactly what the venv step installs: PyYAML from the lock file, pinned with hashes, nothing more.
    steps = _steps()
    install = steps[VENV_STEP]["run"]
    lock = tmp_path / "harvest-paths.lock"
    (tmp_path / "backend").mkdir()
    shutil.copy(REPO / "backend" / "requirements-dev.lock", tmp_path / "backend" / "requirements-dev.lock")
    subprocess.run(["bash", "-eo", "pipefail", "-c", install.split("\npython -m venv")[0]], cwd=tmp_path, check=True,
                   env={"PATH": "/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path)})
    requirements = [line for line in lock.read_text().splitlines() if re.match(r"^[A-Za-z0-9]", line)]
    assert len(requirements) == 1 and re.fullmatch(r"pyyaml==[0-9.]+ \\", requirements[0]), requirements
    assert lock.read_text().count("--hash=sha256:") >= 1
    assert 'python -m venv "$RUNNER_TEMP/harvest-paths"' in install
    pip = " ".join(install.split("\\\n"))
    assert f'"{VENV_PYTHON}" -m pip install' in pip
    for flag in ("--require-hashes", "--only-binary :all:", "--no-deps", '-r "$RUNNER_TEMP/harvest-paths.lock"'):
        assert flag in pip, flag
    assert "--index-url" not in pip and "--extra-index-url" not in pip and "http" not in pip  # the package index only
    # The script runs with that interpreter and with no other.
    check = steps["Paths and licences"]["run"]
    assert check.lstrip().startswith(f'"{VENV_PYTHON}" deploy/harvest-paths.py ')
    assert re.search(r"(^|\s)python3? ", check) is None
    # The Python of ci.yml, and every action by commit.
    ci = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert steps["actions/setup-python"]["with"]["python-version"] == ci["env"]["PYTHON_VERSION"]
    for line in WORKFLOW.read_text(encoding="utf-8").splitlines():
        if "uses:" in line:
            assert re.search(r"uses: [\w-]+/[\w-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$", line), line


def test_without_pyyaml_the_script_refuses(tmp_path: Path) -> None:
    # An interpreter without PyYAML (isolated, site-packages off) must not pass a pull request.
    result = subprocess.run([sys.executable, "-I", "-S", str(CHECK), "--base", "a", "--head", "b", "--branch", BRANCH,
                             "--author", APP, "--app-login", APP], capture_output=True, text=True, check=False,
                            cwd=tmp_path)
    if result.returncode == 0:
        pytest.fail(result.stdout)
    if "PyYAML is missing" not in result.stdout:
        pytest.skip("this interpreter has PyYAML outside site-packages")
    assert result.returncode == 2
