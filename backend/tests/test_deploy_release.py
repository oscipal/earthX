"""The release on the server (M6-07, `deploy/release.sh`; docs/plans/m6/m6-07-deployment.md §3.3, §3.8).

No server, no Docker, no network. Each test builds in `tmp_path`:

* an `origin` repository with commits on `main` (one brings a migration, one another pypgstac) and one beside it, and
  the checkout of the operation cloned from it, with the real `check-secrets.sh` in every commit;
* a valid secrets directory (the fixture of `test_deploy_check_secrets.py`), with the user of the test as owner and,
  as on the server, without the images in `compose.env`;
* stand-ins for `docker`, `curl` and `logger` in front of `PATH`. The one for `docker` writes each call to a log and
  answers after a scenario: a service that does not become healthy for a given app image, data checksums off, a dump
  or a migration that fails, a pull that fails, or a stop at one step until the test lets it go on.

`git` and `flock` are the real ones.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import textwrap
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from tests.test_deploy_check_secrets import Secrets, box  # noqa: F401 (box is a fixture)

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "deploy" / "release.sh"
CHECK_SECRETS = REPO / "deploy" / "check-secrets.sh"
PROD = REPO / "compose.prod.yaml"
IMAGES = ("postgres", "app", "worker", "search", "frontend")
DOMAIN = "platform.invalid"
#: The shortest part of a value that must not appear in the output.
WHOLE_PART = 16
GITHUB = "https://github.com/Owner/earthX"

# The services of compose.prod.yaml in the checkouts of the tests, in its layout: release.sh swaps those it finds.
PROD_SERVICES = "services:\n" + "".join(
    f"  {name}:\n    restart: unless-stopped\n"
    for name in ("postgres", "api", "tiler", "worker", "harvester", "proxy", "auth")
)

DOCKER_STUB = r'''#!PYTHON
"""Stand-in for docker: logs the call, answers after the scenario."""
import json, os, pathlib, sys, time

args = sys.argv[1:]
scenario = json.loads(pathlib.Path(os.environ["FAKE_SCENARIO"]).read_text())
entry = {
    "args": args,
    "app": os.environ.get("EARTHX_IMAGE_APP"),
    "postgres": os.environ.get("EARTHX_IMAGE_POSTGRES"),
    "commit": os.environ.get("EARTHX_RELEASE_COMMIT"),
}

def step():
    if args[:1] == ["pull"]:
        return "pull"
    if args[:2] == ["image", "rm"]:
        return "image-rm"
    rest = args[1:]
    while rest and rest[0] in ("--project-directory", "-f", "--env-file"):
        rest = rest[2:]
    command = rest[0]
    if command == "up":
        return "up-long" if "api" in rest else "up-postgres"
    if command == "exec":
        if rest[-2:] == ["bash", "-s"]:
            return "identity-db" if "identity db" in sys.stdin.read() else "auth-db"
        script = " ".join(rest)
        if "pg_dump" in script:
            return "dump-keycloak" if script.endswith(" keycloak") else "dump"
        if "datname" in script:
            return "auth-exists"
        return "checksums" if "data_checksums" in script else "size"
    if command == "run":
        return "run-" + rest[-1]
    return command

name = step()
entry["step"] = name
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(entry) + "\n")

blocks = scenario.get("block", [])
if name in blocks:
    here = pathlib.Path(os.environ["FAKE_DIR"])
    (here / f"blocked-{name}").touch()
    for _ in range(400):
        if (here / f"go-{name}").exists():
            break
        time.sleep(0.05)

if name == "pull" and args[-1] in scenario.get("pull_fail", []):
    sys.exit(1)
if name == "up-long" and entry["app"] in scenario.get("unhealthy", []):
    sys.exit(1)
if name == "up-postgres" and entry["postgres"] in scenario.get("unhealthy_postgres", []):
    sys.exit(1)
if name == "checksums":
    print(scenario.get("checksums", "on"))
if name == "size":
    print(scenario.get("size", 1000))
if name == "dump":
    sys.stdout.write("PGDMP dump of the test")
    sys.exit(1 if scenario.get("dump_fail") else 0)
if name == "dump-keycloak":
    sys.stdout.write("PGDMP dump of keycloak")
    sys.exit(1 if scenario.get("auth_dump_fail") else 0)
if name == "auth-exists":
    print(scenario.get("keycloak_db", 1))
if name in scenario.get("script_fail", []):
    sys.exit(1)
if name.startswith("run-") and name[4:] in scenario.get("run_fail", []):
    sys.exit(1)
'''

CURL_STUB = r"""#!PYTHON
import json, os, pathlib, sys
scenario = json.loads(pathlib.Path(os.environ["FAKE_SCENARIO"]).read_text())
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps({"step": "curl", "args": sys.argv[1:], "app": os.environ.get("EARTHX_IMAGE_APP")}) + "\n")
sys.exit(7 if os.environ.get("EARTHX_IMAGE_APP") in scenario.get("unreachable", []) else 0)
"""


def ref(name: str, tag: str, owner: str = "owner") -> str:
    return f"ghcr.io/{owner}/earthx-{name}@sha256:{hashlib.sha256(f'{tag}/{name}'.encode()).hexdigest()}"


def refs(tag: str) -> list[str]:
    return [ref(name, tag) for name in IMAGES]


@dataclass
class Release:
    tmp: Path
    box: Secrets
    origin: Path
    checkout: Path
    state: Path
    lock: Path
    commits: dict[str, str]

    @property
    def log(self) -> Path:
        return self.tmp / "docker.log"

    def scenario(self, **values: object) -> None:
        (self.tmp / "scenario.json").write_text(json.dumps(values), encoding="utf-8")

    def env(self, **extra: str) -> dict[str, str]:
        return {
            "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}",
            "LANG": "C.UTF-8",
            "HOME": str(self.tmp),
            "EARTHX_RELEASE_CHECKOUT": str(self.checkout),
            "EARTHX_RELEASE_STATE": str(self.state),
            "EARTHX_RELEASE_SECRETS": str(self.box.root),
            "EARTHX_RELEASE_SHARED_LOCK": str(self.lock),
            "EARTHX_RELEASE_OWNER": os.environ.get("USER") or _me(),
            "EARTHX_RELEASE_LOCK_WAIT": "1",
            "EARTHX_RELEASE_HEALTH_WAIT": "0",
            "EARTHX_RELEASE_AUTH_FIREWALL": str(self.tmp / "auth-egress"),
            "FAKE_SCENARIO": str(self.tmp / "scenario.json"),
            "FAKE_LOG": str(self.log),
            "FAKE_DIR": str(self.tmp),
            **extra,
        }

    def popen(self, *words: str, ssh: bool = False) -> subprocess.Popen[str]:
        extra = {"SSH_ORIGINAL_COMMAND": " ".join(words)} if ssh else {}
        return subprocess.Popen(
            ["bash", str(SCRIPT), *([] if ssh else words)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=self.env(**extra),
        )

    def run(self, *words: str, ssh: bool = False) -> subprocess.CompletedProcess[str]:
        process = self.popen(*words, ssh=ssh)
        output, _ = process.communicate(timeout=60)
        assert DOMAIN not in output, "the domain in the output"
        assert "release.sh: line" not in output, output
        _assert_no_whole_value_in(output, self.box.values.values())
        return subprocess.CompletedProcess(process.args, process.returncode, output, "")

    def deploy(self, commit: str, tag: str, ssh: bool = False) -> subprocess.CompletedProcess[str]:
        return self.run("deploy", self.commits[commit], *refs(tag), ssh=ssh)

    def calls(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def steps(self) -> list[str]:
        return [call["step"] for call in self.calls()]

    def forget_calls(self) -> None:
        self.log.unlink(missing_ok=True)

    def head(self) -> str:
        return _git(self.checkout, "rev-parse", "HEAD")

    def state_of(self, which: str) -> dict[str, str]:
        path = self.state / f"{which}.env"
        if not path.exists():
            return {}
        return dict(
            line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines() if not line.startswith("#")
        )

    def dumps(self) -> list[Path]:
        """The dumps before migrations; Keycloak's are in their own folder below (keycloak_dumps)."""
        return sorted(path for path in (self.state / "dumps").glob("*") if not path.is_dir())

    def keycloak_dumps(self) -> list[Path]:
        return sorted((self.state / "dumps" / "keycloak").glob("*"))


def _me() -> str:
    import pwd

    return pwd.getpwuid(os.getuid()).pw_name


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=_git_env()
    ).stdout.strip()


def _git_env() -> dict[str, str]:
    return {
        "PATH": os.environ["PATH"],
        "GIT_AUTHOR_NAME": "test",
        "GIT_AUTHOR_EMAIL": "test@invalid",
        "GIT_COMMITTER_NAME": "test",
        "GIT_COMMITTER_EMAIL": "test@invalid",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
    }


def _assert_no_whole_value_in(output: str, values: object) -> None:
    """No value of a secret in the output, nor a part of one between `:` or spaces (pgpass, basic auth).

    Not the windows of 6 characters of `test_deploy_check_secrets.py`: release.sh prints commits and digests in hex,
    and the hex password shared such a window with one of them by chance, about once in a few hundred runs (M6-09).
    Every value of the fixture `box` is at least 20 characters long, so each is checked whole; shorter parts (`postgres`,
    `5432`, the user) are names, not secrets.
    """
    assert "$2a$" not in output and "$2b$" not in output and "$2y$" not in output, "a bcrypt hash in the output"
    for value in values:  # type: ignore[attr-defined]
        for part in re.split(r"[\s:]+", value):
            if len(part) >= WHOLE_PART:
                assert part not in output, "a value of a secret in the output"


def test_the_check_of_the_output_finds_a_value_and_ignores_shared_hex() -> None:
    # The run that failed: six characters of the password were part of the commit by chance.
    password = "e347e6" + "0" * 58
    _assert_no_whole_value_in("release: deploy de347e649b641342bbeccfe82d8c5a3987b0f975", [password])
    with pytest.raises(AssertionError):
        _assert_no_whole_value_in(f"leaked {password}", [password])
    with pytest.raises(AssertionError):
        _assert_no_whole_value_in("pgpass postgres:5432:earthx:earthx:" + password, [f"postgres:5432:x:y:{password}"])


def _commit(repo: Path, message: str, files: dict[str, str]) -> str:
    for rel, body in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        if rel.endswith(".sh"):
            path.chmod(0o755)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def release(tmp_path: Path, box: Secrets) -> Iterator[Release]:  # noqa: F811 (the fixture of the import)
    # The server's compose.env holds no image (M3 = 1); release.sh passes them in the environment.
    for kind in (name.upper() for name in IMAGES):
        box.settings.pop(f"EARTHX_IMAGE_{kind}")
    box.settings["EARTHX_DOMAIN"] = DOMAIN
    box.write_settings()

    origin = tmp_path / "origin"
    origin.mkdir()
    _git(origin, "init", "-q", "-b", "main")
    base = {
        "deploy/check-secrets.sh": CHECK_SECRETS.read_text(encoding="utf-8"),
        "docker-compose.yml": "services: {}\n",
        "compose.prod.yaml": PROD_SERVICES,
        "deploy/auth/db.sh": "exit 0\n",
        ".gitignore": ".env\n",
        "backend/requirements.txt": "pypgstac[psycopg]==0.9.12\n",
        "backend/earthx/catalog/migrations/001_first.sql": "SELECT 1;\n",
    }
    commits = {"c1": _commit(origin, "first", base)}
    commits["c2"] = _commit(origin, "no migration", {"README.md": "two\n"})
    commits["c3"] = _commit(
        origin,
        "a migration",
        {
            "backend/earthx/catalog/migrations/002_second.sql": "SELECT 2;\n",
            "backend/earthx/catalog/migrations/down/002_second.sql": "SELECT -2;\n",
        },
    )
    commits["c4"] = _commit(origin, "another pgstac", {"backend/requirements.txt": "pypgstac[psycopg]==0.9.13\n"})
    commits["c5"] = _commit(origin, "only a down script", {"backend/earthx/catalog/migrations/down/x.sql": "-- x\n"})
    commits["c6"] = _commit(
        origin, "a third migration", {"backend/earthx/catalog/migrations/003_third.sql": "SELECT 3;\n"}
    )
    # A pull request merged with a merge commit: its own commit is on main, but does not contain c6.
    _git(origin, "checkout", "-q", "-b", "feature", commits["c2"])
    commits["branch"] = _commit(origin, "on a merged branch", {"FEATURE.md": "feature\n"})
    _git(origin, "checkout", "-q", "main")
    _git(origin, "merge", "-q", "--no-ff", "-m", "merge the branch", "feature")
    commits["merge"] = _git(origin, "rev-parse", "HEAD")
    _git(origin, "checkout", "-q", "-b", "side", commits["c1"])
    commits["side"] = _commit(origin, "beside main", {"README.md": "side\n"})
    _git(origin, "checkout", "-q", "main")

    (tmp_path / "auth-egress").write_text("relay=unset\nallowed=0\n")  # setup.sh has set the chain EARTHX-AUTH
    checkout = tmp_path / "betrieb"
    subprocess.run(["git", "clone", "-q", str(origin), str(checkout)], check=True, env=_git_env())
    _git(checkout, "checkout", "-q", "--detach", commits["c1"])
    # As on the server, origin is the repository on GitHub (its owner is the GHCR account of the images); fetches go to
    # the local one.
    _git(checkout, "remote", "set-url", "origin", GITHUB)
    _git(checkout, "config", f"url.{origin}.insteadOf", GITHUB)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("docker", DOCKER_STUB), ("curl", CURL_STUB)):
        (bin_dir / name).write_text(body.replace("#!PYTHON", f"#!{sys.executable}"), encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    (bin_dir / "logger").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (bin_dir / "logger").chmod(0o755)

    lock = tmp_path / "earthx.lock"
    lock.touch()
    state = tmp_path / "state"
    rel = Release(tmp_path, box, origin, checkout, state, lock, commits)
    rel.scenario()
    yield rel


# --- the happy path -------------------------------------------------------------------------------------------------


def test_a_first_release_runs_every_step_in_order(release: Release) -> None:
    result = release.deploy("c2", "one", ssh=True)
    assert result.returncode == 0, result.stdout
    assert release.steps() == [
        *["pull"] * (len(IMAGES) + 1),  # the images, then the proxy with Keycloak
        "up-postgres",
        "checksums",
        "auth-db",
        "run-pgstac-migrate",
        "run-catalog-load",
        "up-long",
        "curl",
    ]
    calls = release.calls()
    n = len(IMAGES)
    assert [c["args"] for c in calls[:n]] == [["pull", "--quiet", r] for r in refs("one")]
    assert calls[n]["args"][-4:] == ["pull", "--quiet", "proxy", "auth"]
    assert calls[n + 1]["args"][-6:] == ["up", "-d", "--wait", "--wait-timeout", "300", "--no-deps", "postgres"][-6:]
    assert calls[n + 3]["args"][-5:] == ["exec", "-T", "postgres", "bash", "-s"]
    assert calls[n + 4]["args"][-3:] == ["run", "--rm", "pgstac-migrate"]
    assert calls[n + 5]["args"][-4:] == ["run", "--rm", "--no-deps", "catalog-load"]
    up = calls[n + 6]["args"]
    assert up[up.index("--no-deps") + 1 :] == ["postgres", "api", "tiler", "worker", "harvester", "proxy", "auth"]
    assert all(c["app"] == ref("app", "one") for c in calls if c["step"] != "pull")
    assert release.head() == release.commits["c2"]
    assert release.state_of("current") == {
        "EARTHX_RELEASE_COMMIT": release.commits["c2"],
        **{f"EARTHX_IMAGE_{name.upper()}": r for name, r in zip(IMAGES, refs("one"), strict=True)},
    }
    assert release.state_of("previous") == {}
    assert "data_checksums: on" in result.stdout
    assert "deploy " + release.commits["c2"] + " ok" in (release.state / "history.log").read_text()
    log = (release.state / "last.log").read_text()
    assert all(line in log for line in result.stdout.splitlines())


def test_the_compose_commands_use_the_overlay_and_the_settings(release: Release) -> None:
    release.deploy("c2", "one")
    up = next(c["args"] for c in release.calls() if c["step"] == "up-long")
    assert up[:9] == [
        "compose",
        "--project-directory",
        str(release.checkout),
        "-f",
        f"{release.checkout}/docker-compose.yml",
        "-f",
        f"{release.checkout}/compose.prod.yaml",
        "--env-file",
        f"{release.box.root}/compose.env",
    ]


def test_the_health_check_goes_through_the_proxy_with_the_domain(release: Release) -> None:
    release.deploy("c2", "one")
    curl = next(c["args"] for c in release.calls() if c["step"] == "curl")
    assert f"https://{DOMAIN}/health" in curl
    assert f"{DOMAIN}:443:127.0.0.1" in curl
    # The staging CA of the fixture: no client trusts its certificates.
    assert "--insecure" in curl


def test_with_the_production_ca_the_certificate_is_checked(release: Release) -> None:
    release.box.settings["EARTHX_ACME_CA"] = "https://acme-v02.api.letsencrypt.org/directory"
    release.box.write_settings()
    assert release.deploy("c2", "one").returncode == 0
    curl = next(c["args"] for c in release.calls() if c["step"] == "curl")
    assert "--insecure" not in curl


def test_a_second_release_keeps_the_first_as_previous(release: Release) -> None:
    assert release.deploy("c1", "one").returncode == 0
    assert release.deploy("c2", "two").returncode == 0
    assert release.state_of("current")["EARTHX_IMAGE_APP"] == ref("app", "two")
    assert release.state_of("previous")["EARTHX_RELEASE_COMMIT"] == release.commits["c1"]
    assert release.state_of("previous")["EARTHX_IMAGE_APP"] == ref("app", "one")


def test_a_third_release_removes_the_images_of_the_first(release: Release) -> None:
    for commit, tag in (("c1", "one"), ("c2", "two")):
        assert release.deploy(commit, tag).returncode == 0
    release.forget_calls()
    assert release.deploy("c2", "three").returncode == 0
    removed = [c["args"][-1] for c in release.calls() if c["step"] == "image-rm"]
    assert sorted(removed) == sorted(refs("one"))


# --- the red release ------------------------------------------------------------------------------------------------


def test_a_red_release_falls_back_to_the_release_before(release: Release) -> None:
    """Acceptance 9.1 point 3 without a server: a release whose app never becomes healthy."""
    assert release.deploy("c1", "good").returncode == 0
    release.scenario(unhealthy=[ref("app", "red")])
    release.forget_calls()
    result = release.deploy("c2", "red", ssh=True)
    assert result.returncode == 2, result.stdout
    ups = [c for c in release.calls() if c["step"] == "up-long"]
    assert [c["app"] for c in ups] == [ref("app", "red"), ref("app", "good")]
    assert release.head() == release.commits["c1"]
    assert release.state_of("current")["EARTHX_IMAGE_APP"] == ref("app", "good")
    assert release.state_of("previous") == {}
    assert "back on " + release.commits["c1"] in result.stdout
    assert "failed-rolled-back" in (release.state / "history.log").read_text()


def test_a_release_the_proxy_does_not_reach_falls_back_too(release: Release) -> None:
    assert release.deploy("c1", "good").returncode == 0
    release.scenario(unreachable=[ref("app", "red")])
    result = release.deploy("c2", "red")
    assert result.returncode == 2
    assert "health via proxy: failed" in result.stdout


def test_when_the_way_back_fails_too_the_exit_says_so(release: Release) -> None:
    assert release.deploy("c1", "good").returncode == 0
    release.scenario(unhealthy=[ref("app", "red"), ref("app", "good")])
    result = release.deploy("c2", "red")
    assert result.returncode == 3
    assert "docs/betrieb.md §4" in result.stdout


def test_a_red_first_release_has_no_way_back(release: Release) -> None:
    release.scenario(unhealthy=[ref("app", "red")])
    result = release.deploy("c2", "red")
    assert result.returncode == 3
    assert release.steps().count("up-long") == 1
    assert not (release.state / "current.env").exists()


def test_a_red_release_after_a_migration_names_the_dump(release: Release) -> None:
    assert release.deploy("c2", "good").returncode == 0
    release.scenario(unhealthy=[ref("app", "red")])
    result = release.deploy("c3", "red")
    assert result.returncode == 2
    assert "schema newer than the previous release" in result.stdout


# --- stops before the swap ------------------------------------------------------------------------------------------


def test_data_checksums_off_stops_before_any_migration(release: Release) -> None:
    release.scenario(checksums="off")
    result = release.deploy("c2", "one")
    assert result.returncode == 1
    assert "empty the volume" in result.stdout
    assert release.steps()[-1] == "checksums"
    assert not (release.state / "current.env").exists()
    assert release.head() == release.commits["c1"]


def test_data_checksums_are_checked_on_every_release(release: Release) -> None:
    assert release.deploy("c1", "one").returncode == 0
    release.scenario(checksums="off")
    assert release.deploy("c2", "two").returncode == 1


@pytest.mark.parametrize("step", ["pgstac-migrate", "catalog-load"])
def test_a_failed_one_shot_step_stops_before_the_swap(release: Release, step: str) -> None:
    assert release.deploy("c1", "one").returncode == 0
    release.scenario(run_fail=[step])
    release.forget_calls()
    result = release.deploy("c2", "two")
    assert result.returncode == 1
    assert "up-long" not in release.steps()
    assert release.head() == release.commits["c1"]
    assert release.state_of("current")["EARTHX_IMAGE_APP"] == ref("app", "one")


def test_red_secrets_stop_before_any_pull(release: Release) -> None:
    (release.box.root / "s3-api" / "secret_key").chmod(0o644)
    result = release.deploy("c2", "one")
    assert result.returncode == 1
    assert "check-secrets.sh failed" in result.stdout
    assert release.steps() == []
    assert release.head() == release.commits["c1"]


def test_a_failed_pull_stops_before_postgres(release: Release) -> None:
    release.scenario(pull_fail=[ref("search", "one")])
    result = release.deploy("c2", "one")
    assert result.returncode == 1
    assert "up-postgres" not in release.steps()


def test_a_new_postgres_goes_back_when_a_later_step_fails(release: Release) -> None:
    assert release.deploy("c1", "one").returncode == 0
    release.scenario(run_fail=["pgstac-migrate"])
    release.forget_calls()
    assert release.deploy("c2", "two").returncode == 1
    postgres = [c["postgres"] for c in release.calls() if c["step"] == "up-postgres"]
    assert postgres == [ref("postgres", "two"), ref("postgres", "one")]


def test_a_commit_beside_main_is_refused(release: Release) -> None:
    result = release.deploy("side", "one")
    assert result.returncode == 1
    assert "not on main" in result.stdout
    assert release.steps() == []
    assert release.head() == release.commits["c1"]


def test_local_changes_in_the_checkout_stop_the_release(release: Release) -> None:
    (release.checkout / "docker-compose.yml").write_text("services: {changed: {}}\n", encoding="utf-8")
    result = release.deploy("c2", "one")
    assert result.returncode == 1
    assert "local changes" in result.stdout


def test_an_older_commit_than_the_running_one_is_refused(release: Release) -> None:
    """A re-run of an older CI run on main would start a release of an older commit; back goes only `rollback`."""
    assert release.deploy("c2", "two").returncode == 0
    release.forget_calls()
    result = release.deploy("c1", "one")
    assert result.returncode == 1
    assert "does not contain the running release" in result.stdout
    assert release.steps() == []
    assert release.head() == release.commits["c2"]


def test_a_commit_of_a_merged_branch_without_the_running_release_is_refused(release: Release) -> None:
    """On main through a merge commit, but neither older nor newer than the running release."""
    assert release.deploy("c6", "six").returncode == 0
    result = release.deploy("branch", "branch")
    assert result.returncode == 1
    assert "does not contain the running release" in result.stdout
    assert release.deploy("merge", "merge").returncode == 0


def test_the_running_commit_may_come_again_with_new_images(release: Release) -> None:
    assert release.deploy("c2", "one").returncode == 0
    assert release.deploy("c2", "two").returncode == 0


# --- the dump before a migration (M5 = 2) ---------------------------------------------------------------------------


def test_a_new_migration_gets_a_dump_before_pgstac_migrate(release: Release) -> None:
    assert release.deploy("c2", "one").returncode == 0
    release.forget_calls()
    assert release.deploy("c3", "two").returncode == 0
    steps = release.steps()
    assert steps.index("size") < steps.index("dump") < steps.index("run-pgstac-migrate")
    (dump,) = release.dumps()
    assert dump.name.endswith(f"_{release.commits['c3']}.dump")
    assert dump.stat().st_mode & 0o777 == 0o600
    assert dump.read_text() == "PGDMP dump of the test"


def test_another_pgstac_gets_a_dump_too(release: Release) -> None:
    assert release.deploy("c3", "one").returncode == 0
    assert release.deploy("c4", "two").returncode == 0
    assert len(release.dumps()) == 1


@pytest.mark.parametrize("commit", ["c2", "c5"])
def test_no_migration_no_dump(release: Release, commit: str) -> None:
    """c2 changes nothing under migrations/, c5 only a down script, which the runner never reads."""
    start = "c1" if commit == "c2" else "c4"
    assert release.deploy(start, "one").returncode == 0
    assert release.deploy(commit, "two").returncode == 0
    assert "dump" not in release.steps()
    assert release.dumps() == []


def test_the_first_release_has_nothing_to_dump(release: Release) -> None:
    assert release.deploy("c3", "one").returncode == 0
    assert "dump" not in release.steps()


def test_two_dumps_are_kept(release: Release) -> None:
    assert release.deploy("c2", "a").returncode == 0
    for commit, tag in (("c3", "b"), ("c4", "c"), ("c6", "d")):
        assert release.deploy(commit, tag).returncode == 0
        time.sleep(1.1)  # the name of a dump carries the second
    names = [path.name.split("_")[1] for path in release.dumps()]
    assert names == [release.commits["c4"] + ".dump", release.commits["c6"] + ".dump"]


def test_a_failed_dump_stops_the_release_and_leaves_nothing(release: Release) -> None:
    assert release.deploy("c2", "one").returncode == 0
    release.scenario(dump_fail=True)
    release.forget_calls()
    result = release.deploy("c3", "two")
    assert result.returncode == 1
    assert "no dump, no release" in result.stdout
    assert "run-pgstac-migrate" not in release.steps()
    assert release.dumps() == []
    assert release.state_of("current")["EARTHX_RELEASE_COMMIT"] == release.commits["c2"]


def test_without_room_for_the_dump_there_is_no_release(release: Release) -> None:
    assert release.deploy("c2", "one").returncode == 0
    release.scenario(size=10**18)
    result = release.deploy("c3", "two")
    assert result.returncode == 1
    assert "not enough space" in result.stdout
    assert "dump" not in release.steps()


# --- locks (J3; M4 = 1 with Otto's addition) ------------------------------------------------------------------------


def test_a_held_shared_lock_makes_the_release_busy(release: Release) -> None:
    with subprocess.Popen(["flock", "-s", str(release.lock), "sleep", "30"]) as holder:
        try:
            time.sleep(0.2)
            result = release.deploy("c2", "one")
        finally:
            holder.kill()
    assert result.returncode == 4
    assert "busy" in result.stdout
    assert release.steps() == []
    assert release.head() == release.commits["c1"]


def test_a_second_release_at_the_same_time_is_busy_and_leaves_the_log_alone(release: Release) -> None:
    release.state.mkdir()
    (release.state / "last.log").write_text("the log of the running release\n")
    with subprocess.Popen(["flock", str(release.state / "lock"), "sleep", "30"]) as holder:
        try:
            time.sleep(0.2)
            deploy = release.deploy("c2", "one")
            rollback = release.run("rollback")
        finally:
            holder.kill()
    assert deploy.returncode == 4 and rollback.returncode == 4
    assert (release.state / "last.log").read_text() == "the log of the running release\n"


def _try_lock(path: Path, mode: str) -> int:
    return subprocess.run(["flock", "-n", mode, str(path), "true"], check=False).returncode


@pytest.mark.parametrize("step", ["pull", "dump", "up-long"])
def test_harvest_backup_and_reboot_cannot_start_during_a_release(release: Release, step: str) -> None:
    """While release.sh runs, `flock -s` (harvest run, backup) and `flock -x` (earthx-reboot) fail."""
    assert release.deploy("c2", "one").returncode == 0
    release.scenario(block=[step])
    process = release.popen("deploy", release.commits["c3"], *refs("two"))
    try:
        blocked = release.tmp / f"blocked-{step}"
        for _ in range(200):
            if blocked.exists():
                break
            time.sleep(0.05)
        assert blocked.exists(), "release.sh never reached the step"
        assert _try_lock(release.lock, "-s") != 0
        assert _try_lock(release.lock, "-x") != 0
        (release.tmp / f"go-{step}").touch()
        process.communicate(timeout=60)
    finally:
        process.kill()
    assert process.returncode == 0
    assert _try_lock(release.lock, "-x") == 0


def test_the_lock_is_held_on_the_way_back_too(release: Release) -> None:
    assert release.deploy("c1", "good").returncode == 0
    # Stop at the second start of the long-running services, the one of the way back.
    stub = release.tmp / "bin" / "docker"
    stub.write_text(
        stub.read_text().replace(
            'blocks = scenario.get("block", [])',
            'blocks = ["up-long"] if entry["app"] == scenario.get("back") else []',
        )
    )
    release.scenario(unhealthy=[ref("app", "red")], back=ref("app", "good"))
    process = release.popen("deploy", release.commits["c2"], *refs("red"))
    try:
        blocked = release.tmp / "blocked-up-long"
        for _ in range(200):
            if blocked.exists():
                break
            time.sleep(0.05)
        assert blocked.exists()
        assert _try_lock(release.lock, "-s") != 0
        (release.tmp / "go-up-long").touch()
        process.communicate(timeout=60)
    finally:
        process.kill()
    assert process.returncode == 2


# --- the words ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "words",
    [
        "",
        "bash",
        "deploy",
        "status now",
        "rollback please",
        "deploy {c} {p} {a} {s}",
        "deploy {c} {p} {a} {s} {f} extra",
        "deploy {c} {p} {a} {s} {f};id",
        "deploy {c} {p} {a} {s} $(id)",
        "deploy {c}0 {p} {a} {s} {f}",
        "deploy {c_short} {p} {a} {s} {f}",
        "deploy {c_upper} {p} {a} {s} {f}",
        "deploy {c} ghcr.io/owner/earthx-postgres:latest {a} {s} {f}",
        "deploy {c} docker.io/owner/earthx-postgres@sha256:{d} {a} {s} {f}",
        "deploy {c} {a} {p} {s} {f}",
        "deploy {c} {p} ghcr.io/other/earthx-app@sha256:{d} {s} {f}",
        "deploy {c} {op} {oa} {os} {of}",
        "deploy {c} {p}$(id) {a} {s} {f}",
        "deploy {c} {p} {a} {s} {f}\nstatus",
        "deploy {c} {p} {a}\t{s} {f}",
    ],
)
def test_wrong_words_change_nothing(release: Release, words: str) -> None:
    good = refs("one")
    text = words.format(
        c=release.commits["c2"],
        c_short=release.commits["c2"][:39],
        c_upper=release.commits["c2"].upper(),
        p=good[0],
        a=good[1],
        s=good[2],
        f=good[3],
        d="0" * 64,
        **{f"o{name[0]}": ref(name, "one", owner="other") for name in IMAGES},
    )
    process = subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        env=release.env(SSH_ORIGINAL_COMMAND=text),
        check=False,
    )
    assert process.returncode == 64, (words, process.stdout, process.stderr)
    assert release.steps() == []
    assert release.head() == release.commits["c1"]
    assert not release.state.exists()


# --- the red release of the acceptance (M9 = 1) ---------------------------------------------------------------------


def test_probe_red_rolls_the_running_release_out_again_and_back(release: Release) -> None:
    for commit, tag in (("c2", "one"), ("c3", "two")):
        assert release.deploy(commit, tag).returncode == 0
    before = {which: release.state_of(which) for which in ("current", "previous")}
    dumps = release.dumps()
    release.forget_calls()
    result = release.run("deploy", release.commits["c3"], *refs("two"), "--probe-red")
    assert result.returncode == 2, result.stdout
    ups = [c for c in release.calls() if c["step"] == "up-long"]
    # The swap and the way back, both real: the services are recreated with the running images.
    assert [c["app"] for c in ups] == [ref("app", "two")] * 2
    assert all("--force-recreate" in c["args"] for c in ups)
    steps = release.steps()
    assert "dump" not in steps and "image-rm" not in steps
    assert steps.index("run-catalog-load") < steps.index("up-long")
    assert release.head() == release.commits["c3"]
    assert {which: release.state_of(which) for which in ("current", "previous")} == before
    assert release.dumps() == dumps
    assert "probe-red " + release.commits["c3"] + " back-on-current" in (release.state / "history.log").read_text()


def test_a_normal_deploy_does_not_recreate(release: Release) -> None:
    assert release.deploy("c2", "one").returncode == 0
    up = next(c for c in release.calls() if c["step"] == "up-long")
    assert "--force-recreate" not in up["args"]


@pytest.mark.parametrize(
    ("commit", "tag"),
    [("c3", "other"), ("c2", "two")],
    ids=["other-images", "other-commit"],
)
def test_probe_red_only_with_the_running_release(release: Release, commit: str, tag: str) -> None:
    for c, g in (("c2", "one"), ("c3", "two")):
        assert release.deploy(c, g).returncode == 0
    release.forget_calls()
    result = release.run("deploy", release.commits[commit], *refs(tag), "--probe-red")
    assert result.returncode == 1
    assert "only with the commit and the images of the running release" in result.stdout
    assert "up-long" not in release.steps()


def test_probe_red_without_a_running_release_changes_nothing(release: Release) -> None:
    result = release.run("deploy", release.commits["c2"], *refs("one"), "--probe-red")
    assert result.returncode == 1
    assert release.steps() == []


def test_probe_red_is_refused_over_ssh(release: Release) -> None:
    assert release.deploy("c2", "one").returncode == 0
    release.forget_calls()
    result = release.run("deploy", release.commits["c2"], *refs("one"), "--probe-red", ssh=True)
    assert result.returncode == 64
    assert release.steps() == []


@pytest.mark.parametrize("place", ["first", "middle", "misspelt"])
def test_probe_red_only_as_the_last_word(release: Release, place: str) -> None:
    assert release.deploy("c2", "one").returncode == 0
    commit, images = release.commits["c2"], refs("one")
    words = {
        "first": ["deploy", "--probe-red", commit, *images],
        "middle": ["deploy", commit, "--probe-red", *images],
        "misspelt": ["deploy", commit, *images, "--probe-green"],
    }[place]
    assert release.run(*words).returncode == 64


def test_words_on_the_command_line_are_checked_as_well(release: Release) -> None:
    result = release.run("deploy", release.commits["c2"], *refs("one")[:-1], "ghcr.io/owner/earthx-frontend:1")
    assert result.returncode == 64


def test_only_the_service_user_may_run_it(release: Release) -> None:
    process = subprocess.run(
        ["bash", str(SCRIPT), "status"],
        capture_output=True,
        text=True,
        env=release.env(EARTHX_RELEASE_OWNER="earthx-somebody-else"),
        check=False,
    )
    assert process.returncode == 64


# --- status and rollback by hand ------------------------------------------------------------------------------------


def test_status_before_and_after_releases(release: Release) -> None:
    assert "no release yet" in release.run("status", ssh=True).stdout
    for commit, tag in (("c1", "one"), ("c2", "two")):
        release.deploy(commit, tag)
    out = release.run("status").stdout
    assert re.search(rf"^current +{release.commits['c2']}$", out, re.M)
    assert re.search(rf"^previous +{release.commits['c1']}$", out, re.M)
    assert ref("app", "two") in out and ref("app", "one") in out


def test_rollback_swaps_current_and_previous(release: Release) -> None:
    for commit, tag in (("c1", "one"), ("c2", "two")):
        release.deploy(commit, tag)
    release.forget_calls()
    result = release.run("rollback", ssh=True)
    assert result.returncode == 0, result.stdout
    assert [c["app"] for c in release.calls() if c["step"] == "up-long"] == [ref("app", "one")]
    assert release.head() == release.commits["c1"]
    assert release.state_of("current")["EARTHX_RELEASE_COMMIT"] == release.commits["c1"]
    assert release.state_of("previous")["EARTHX_RELEASE_COMMIT"] == release.commits["c2"]


def test_rollback_checks_the_secrets_first(release: Release) -> None:
    for commit, tag in (("c1", "one"), ("c2", "two")):
        release.deploy(commit, tag)
    (release.box.root / "proxy" / "basic_auth").chmod(0o644)
    release.forget_calls()
    result = release.run("rollback")
    assert result.returncode == 1
    assert release.steps() == []
    assert release.head() == release.commits["c2"]


def test_the_images_of_a_red_release_are_removed(release: Release) -> None:
    assert release.deploy("c1", "good").returncode == 0
    release.scenario(unhealthy=[ref("app", "red")])
    release.forget_calls()
    assert release.deploy("c2", "red").returncode == 2
    removed = [c["args"][-1] for c in release.calls() if c["step"] == "image-rm"]
    assert sorted(removed) == sorted(refs("red"))


def test_history_names_the_images(release: Release) -> None:
    release.deploy("c2", "one")
    line = (release.state / "history.log").read_text().splitlines()[-1]
    assert line.split()[1:] == ["deploy", release.commits["c2"], "ok", *refs("one")]


def test_rollback_without_a_previous_release_changes_nothing(release: Release) -> None:
    release.deploy("c1", "one")
    release.forget_calls()
    assert release.run("rollback").returncode == 3
    assert release.steps() == []


def test_a_failed_rollback_returns_to_the_current_release(release: Release) -> None:
    for commit, tag in (("c1", "one"), ("c2", "two")):
        release.deploy(commit, tag)
    release.scenario(unhealthy=[ref("app", "one")])
    assert release.run("rollback").returncode == 2
    assert release.head() == release.commits["c2"]
    assert release.state_of("current")["EARTHX_RELEASE_COMMIT"] == release.commits["c2"]


@pytest.mark.parametrize("which", ["current", "previous"])
def test_a_tampered_state_file_stops_before_anything_changes(release: Release, which: str) -> None:
    for commit, tag in (("c1", "one"), ("c2", "two")):
        assert release.deploy(commit, tag).returncode == 0
    path = release.state / f"{which}.env"
    path.write_text(path.read_text().replace("ghcr.io/owner", "ghcr.io/other"))
    release.forget_calls()
    assert release.deploy("c3", "three").returncode == 3
    assert release.steps() == []
    assert release.head() == release.commits["c2"]


def test_status_refuses_a_tampered_state_file(release: Release) -> None:
    release.deploy("c1", "one")
    current = release.state / "current.env"
    current.write_text(current.read_text().replace("EARTHX_RELEASE_COMMIT=", "EARTHX_RELEASE_COMMIT=x"))
    assert release.run("status").returncode == 3


def test_without_a_github_origin_nothing_runs(release: Release) -> None:
    _git(release.checkout, "remote", "set-url", "origin", str(release.origin))
    assert release.deploy("c2", "one").returncode == 3
    assert release.steps() == []


def test_the_owner_of_the_images_is_the_owner_of_the_repository_in_lower_case(release: Release) -> None:
    assert release.deploy("c2", "one").returncode == 0
    assert release.state_of("current")["EARTHX_IMAGE_APP"].startswith("ghcr.io/owner/")


def test_the_output_of_docker_stays_on_the_server(release: Release) -> None:
    """Compose's output goes to last.log, not over SSH into the public log of the workflow."""
    stub = release.tmp / "bin" / "docker"
    stub.write_text(
        stub.read_text()
        + '\nif name not in ("checksums", "size", "dump"):\n'
        + '    print("output-of-docker")\n    print("errors-of-docker", file=sys.stderr)\n'
    )
    result = release.deploy("c2", "one", ssh=True)
    assert result.returncode == 0
    assert "of-docker" not in result.stdout
    log = (release.state / "last.log").read_text()
    assert "output-of-docker" in log and "errors-of-docker" in log


# --- agreement with the repository ----------------------------------------------------------------------------------


class _ComposeLoader(yaml.SafeLoader):
    """Reads Compose's merge tags (`!reset`, `!override`) as their plain value."""


_ComposeLoader.add_multi_constructor(
    "!",
    lambda loader, _suffix, node: (
        loader.construct_scalar(node)
        if isinstance(node, yaml.ScalarNode)
        else loader.construct_mapping(node)
        if isinstance(node, yaml.MappingNode)
        else loader.construct_sequence(node)
    ),
)


def test_the_long_running_services_are_those_that_restart_in_the_overlay() -> None:
    services = yaml.load(PROD.read_text(encoding="utf-8"), Loader=_ComposeLoader)["services"]  # noqa: S506
    restarting = [
        name
        for name, service in services.items()
        if isinstance(service, dict) and service.get("restart") == "unless-stopped"
    ]
    match = re.search(r"^LONG_RUNNING=\((.*)\)$", SCRIPT.read_text(encoding="utf-8"), re.M)
    assert match
    assert sorted(match.group(1).split()) == sorted(restarting)


def test_the_script_is_executable_and_documented() -> None:
    assert os.access(SCRIPT, os.X_OK)
    head = textwrap.dedent(SCRIPT.read_text(encoding="utf-8").split("set -euo pipefail")[0])
    for code in ("0 rolled out", "1 failed before the swap", "2 failed", "3 failed", "4 busy", "64 wrong words"):
        assert code in head.replace("\n# ", " ")


def test_the_form_of_four_images_from_before_the_worker_image_is_refused(release: Release) -> None:
    """A4: the worker has its own image; a call without it changes nothing."""
    four = [r for name, r in zip(IMAGES, refs("one"), strict=True) if name != "worker"]
    assert release.run("deploy", release.commits["c2"], *four).returncode == 64
    assert release.steps() == []


# --- the release's commit in the User-Agent (M6-11 Q8) -------------------------------------------------------------


def _commits_of_the_swaps(release: Release) -> list[str | None]:
    return [c["commit"] for c in release.calls() if c["step"] == "up-long"]


def test_the_long_running_services_get_the_commit_of_their_release(release: Release) -> None:
    """compose.prod.yaml puts EARTHX_RELEASE_COMMIT into the User-Agent; without it the services would send `dev`."""
    assert release.deploy("c1", "one").returncode == 0
    assert _commits_of_the_swaps(release) == [release.commits["c1"]]


def test_the_way_back_swaps_with_the_commit_it_goes_back_to(release: Release) -> None:
    assert release.deploy("c1", "good").returncode == 0
    release.scenario(unhealthy=[ref("app", "red")])
    release.forget_calls()
    assert release.deploy("c2", "red").returncode == 2
    assert _commits_of_the_swaps(release) == [release.commits["c2"], release.commits["c1"]]


def test_a_rollback_swaps_with_the_previous_commit(release: Release) -> None:
    for commit, tag in (("c1", "one"), ("c2", "two")):
        release.deploy(commit, tag)
    release.forget_calls()
    assert release.run("rollback", ssh=True).returncode == 0
    assert _commits_of_the_swaps(release) == [release.commits["c1"]]


# --- Keycloak (M6-17a) -----------------------------------------------------------------------------------------------


def _long_running_of_the_swap(call: dict) -> list[str]:
    return call["args"][call["args"].index("--no-deps") + 1 :]


def test_a_release_before_keycloak_neither_pulls_nor_prepares_nor_starts_it(release: Release) -> None:
    """The way back to a release from before M6-17a: what its checkout does not define is left out."""
    before = PROD_SERVICES.replace("  auth:\n    restart: unless-stopped\n", "")
    release.commits["before"] = _commit(release.origin, "before keycloak", {"compose.prod.yaml": before})
    _git(release.origin, "rm", "-q", "deploy/auth/db.sh")
    _git(release.origin, "commit", "-q", "-m", "without the script of keycloak")
    release.commits["before"] = _git(release.origin, "rev-parse", "HEAD")
    release.commits["after"] = _commit(
        release.origin, "with keycloak", {"compose.prod.yaml": PROD_SERVICES, "deploy/auth/db.sh": "exit 0\n"}
    )

    assert release.deploy("before", "one").returncode == 0
    assert "auth-db" not in release.steps()
    pulls = [c["args"] for c in release.calls() if c["step"] == "pull"]
    assert pulls[-1][-3:] == ["pull", "--quiet", "proxy"]
    up = next(c for c in release.calls() if c["step"] == "up-long")
    assert "auth" not in _long_running_of_the_swap(up)

    assert release.deploy("after", "two").returncode == 0
    release.forget_calls()
    assert release.run("rollback", ssh=True).returncode == 0
    swaps = [c for c in release.calls() if c["step"] == "up-long"]
    assert [_long_running_of_the_swap(c) for c in swaps] == [["postgres", "api", "tiler", "worker", "harvester", "proxy"]]


# --- identity (M6-17b) -----------------------------------------------------------------------------------------------

IDENTITY_DB = {"deploy/identity/db.sh": "# identity db\nexit 0\n"}


def test_identity_gets_its_login_after_keycloak_and_before_the_migrations(release: Release) -> None:
    release.commits["with"] = _commit(release.origin, "with identity", IDENTITY_DB)
    result = release.deploy("with", "one")
    assert result.returncode == 0, result.stdout
    steps = release.steps()
    assert steps.index("auth-db") < steps.index("identity-db") < steps.index("run-pgstac-migrate")
    assert steps.count("identity-db") == 1
    call = next(c for c in release.calls() if c["step"] == "identity-db")
    assert call["args"][-5:] == ["exec", "-T", "postgres", "bash", "-s"]


def test_a_failed_login_of_identity_stops_the_release_before_the_swap(release: Release) -> None:
    release.commits["with"] = _commit(release.origin, "with identity", IDENTITY_DB)
    release.scenario(script_fail=["identity-db"])
    result = release.deploy("with", "one")
    assert result.returncode == 1
    assert "the role of identity failed (last.log)" in result.stdout
    assert "run-pgstac-migrate" not in release.steps() and "up-long" not in release.steps()


def test_a_release_before_identity_leaves_its_role_alone(release: Release) -> None:
    assert release.deploy("c1", "one").returncode == 0
    assert "identity-db" not in release.steps()


def test_keycloak_waits_for_its_firewall(release: Release) -> None:
    """Without the chain EARTHX-AUTH (setup.sh not run since M6-17a) Keycloak would reach every public address."""
    (release.tmp / "auth-egress").unlink()
    result = release.deploy("c1", "one")
    assert result.returncode == 1
    assert "the firewall of Keycloak is not set: run deploy/setup.sh first" in result.stdout
    assert "auth-db" not in release.steps() and "up-long" not in release.steps()
    assert not [c for c in release.calls() if c["step"] == "pull"]


def test_a_network_named_like_a_service_does_not_make_a_service(release: Release) -> None:
    before = PROD_SERVICES.replace("  auth:\n    restart: unless-stopped\n", "") + "networks:\n  auth:\n    internal: true\n"
    release.commits["net"] = _commit(release.origin, "network only", {"compose.prod.yaml": before})
    (release.tmp / "auth-egress").unlink()
    assert release.deploy("net", "one").returncode == 0
    assert "auth-db" not in release.steps()
    up = next(c for c in release.calls() if c["step"] == "up-long")
    assert "auth" not in _long_running_of_the_swap(up)


# --- a new image of Keycloak (M6-17a F5) ----------------------------------------------------------------------------

def _keycloak(digit: str) -> str:
    return PROD_SERVICES.replace(
        "  auth:\n", f"  auth:\n    image: quay.io/keycloak/keycloak:26.8.{digit}@sha256:{digit * 64}\n"
    )


@pytest.fixture
def keycloak_update(release: Release) -> Release:
    """k1 runs Keycloak 26.8.1; k3 after it changes only another file; k2 after both brings 26.8.2."""
    release.commits["k1"] = _commit(release.origin, "keycloak one", {"compose.prod.yaml": _keycloak("1")})
    release.commits["k3"] = _commit(release.origin, "no keycloak change", {"README.md": "three\n"})
    release.commits["k2"] = _commit(release.origin, "keycloak two", {"compose.prod.yaml": _keycloak("2")})
    assert release.deploy("k1", "one").returncode == 0
    release.forget_calls()
    return release


def _keycloak_dumps(release: Release) -> list[str]:
    return [path.name for path in release.keycloak_dumps()]


def test_a_new_image_of_keycloak_is_dumped_before_its_database_is_touched(keycloak_update: Release) -> None:
    release = keycloak_update
    result = release.deploy("k2", "two")
    assert result.returncode == 0, result.stdout
    steps = release.steps()
    assert steps.index("auth-exists") < steps.index("dump-keycloak") < steps.index("auth-db") < steps.index("up-long")
    assert "dump of keycloak before the change of its image" in result.stdout
    [name] = _keycloak_dumps(release)
    # The names of deploy/dump-prune.sh (M6-16 L8), which expires the folder dumps/keycloak/ like dumps/.
    assert re.fullmatch(rf"\d{{8}}T\d{{6}}Z_{release.commits['k2']}\.dump", name)
    assert re.fullmatch(r"[0-9a-f]{7,40}", release.commits["k2"])
    assert (release.state / "dumps" / "keycloak" / name).read_bytes() == b"PGDMP dump of keycloak"
    assert (release.state / "dumps" / "keycloak" / name).stat().st_mode & 0o777 == 0o600
    assert "dump" not in steps and release.dumps() == [], "no migration: no dump of the platform"


def test_the_same_image_of_keycloak_or_none_yet_needs_no_dump(keycloak_update: Release) -> None:
    release = keycloak_update
    assert release.deploy("k3", "two").returncode == 0
    assert "dump-keycloak" not in release.steps() and "auth-exists" not in release.steps()
    release.scenario(keycloak_db=0)
    assert release.deploy("k2", "three").returncode == 0
    assert "dump-keycloak" not in release.steps() and _keycloak_dumps(release) == []


def test_a_failed_dump_of_keycloak_stops_the_release_before_its_database_is_touched(keycloak_update: Release) -> None:
    release = keycloak_update
    release.scenario(auth_dump_fail=True)
    result = release.deploy("k2", "two")
    assert result.returncode == 1 and "no dump of keycloak, no new image of Keycloak" in result.stdout
    assert "auth-db" not in release.steps() and "up-long" not in release.steps()
    assert release.dumps() == []
    assert release.state_of("current")["EARTHX_RELEASE_COMMIT"] == release.commits["k1"]


def test_the_way_back_leaves_keycloak_on_its_new_image(keycloak_update: Release) -> None:
    release = keycloak_update
    release.scenario(unhealthy=[ref("app", "red")])
    result = release.deploy("k2", "red")
    assert result.returncode == 2, result.stdout
    swaps = [_long_running_of_the_swap(c) for c in release.calls() if c["step"] == "up-long"]
    assert swaps[0][-1] == "auth" and "auth" not in swaps[1]
    assert "auth stays on its image" in result.stdout


def test_a_rollback_over_a_new_image_of_keycloak_leaves_it(keycloak_update: Release) -> None:
    release = keycloak_update
    assert release.deploy("k2", "two").returncode == 0
    release.forget_calls()
    result = release.run("rollback")
    assert result.returncode == 0, result.stdout
    [swap] = [_long_running_of_the_swap(c) for c in release.calls() if c["step"] == "up-long"]
    assert "auth" not in swap and "api" in swap
    assert "auth stays on its image" in result.stdout


def test_dumps_of_keycloak_last_14_days_and_two_at_most_beside_those_of_the_platform(keycloak_update: Release) -> None:
    release = keycloak_update
    dumps = release.state / "dumps"
    now = datetime.datetime.now(datetime.timezone.utc)
    def stamp(days: float) -> str:
        return (now - datetime.timedelta(days=days)).strftime("%Y%m%dT%H%M%SZ")
    old, recent, newer = (dumps / "keycloak" / f"{stamp(d)}_abcdef1.dump" for d in (15, 3, 1))
    platform_old = dumps / f"{stamp(30)}_abcdef2.dump"
    for path in (old, recent, newer, platform_old):
        path.write_bytes(b"PGDMP")
    assert release.deploy("k3", "two").returncode == 0
    assert not old.exists() and recent.exists() and newer.exists(), "older than 14 days, even without a new dump"
    assert platform_old.exists(), "the platform's dumps keep their own rule (M6-16 L8)"
    assert release.deploy("k2", "three").returncode == 0
    assert not recent.exists() and newer.exists() and len(_keycloak_dumps(release)) == 2
    assert platform_old.exists()


def test_a_checkout_without_any_long_running_service_is_no_release(release: Release) -> None:
    release.commits["empty"] = _commit(release.origin, "no services", {"compose.prod.yaml": "services: {}\n"})
    assert release.deploy("empty", "one").returncode == 3  # a first release: nothing to return to
    assert "defines none of the long-running services" in (release.state / "last.log").read_text()
    assert "up-long" not in release.steps()
