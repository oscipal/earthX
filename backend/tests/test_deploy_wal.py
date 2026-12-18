"""The WAL archive with pgBackRest (M6-23, docs/plans/m6/m6-23-sicherung-wal.md §3 to §8).

deploy/backup/earthx-wal.sh runs against a fake docker and curl; deploy/pgbackrest/start.sh writes into a temporary
directory and hands over to a fake entrypoint. The last test runs the real image of the platform's postgres (CI builds
it as earthx-postgres:ci): pgBackRest from the image, with start.sh and pgbackrest.conf, archives into repo1 and
restores to a point in time. repo2 at Scaleway is Otto's local check (plan §9), never a test here.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
WAL = REPO / "deploy" / "backup" / "earthx-wal.sh"
START = REPO / "deploy" / "pgbackrest" / "start.sh"
CONF = REPO / "deploy" / "pgbackrest" / "pgbackrest.conf"
SYSTEMD = REPO / "deploy" / "systemd"
SETUP = REPO / "deploy" / "setup.sh"

BUCKET = "wal-bucket-canary"
HEARTBEAT_URL = "https://hc.example.test/ping/0123456789abcdef"
KEY = "SCWKEYCANARY0123456789"
SECRET_KEY = "secret-key-canary-0123456789abcdef"
PASS = "cipherpasscanary" + "A" * 48

DOCKER = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE/docker.calls"
case $1 in
  ps)
    [ -e "$FAKE/no_postgres" ] || echo pgcontainer
    [ ! -e "$FAKE/two_postgres" ] || echo pgother
    exit 0 ;;
  exec)
    case "$*" in
      *"SHOW archive_mode"*) cat "$FAKE/archive_mode"; exit 0 ;;
      *" bash -s "*) cat >/dev/null; [ -e "$FAKE/subkeys" ] || exit 1; cat "$FAKE/subkeys"; exit 0 ;;
      *pgbackrest*)
        cmd='' repo=''
        for word in "$@"; do
          case $word in
            --repo=*) repo=${word#--repo=} ;;
            backup | check | info | stanza-create) cmd=$word ;;
          esac
        done
        echo "pgbackrest $cmd ${repo:-all}: bucket $BUCKET_SEEN"
        [ ! -e "$FAKE/fail_$cmd$repo" ] || exit 1
        exit 0 ;;
    esac ;;
esac
exit 1
"""

CURL = r"""#!/usr/bin/env bash
printf '%s|%s\n' "$*" "$(cat)" >>"$FAKE/curl.calls"
[ ! -e "$FAKE/curl_down" ]
"""


@dataclass
class Box:
    root: Path
    fake: Path
    secrets: Path
    env: dict[str, str]

    def settings(self, text: str) -> None:
        (self.secrets / "compose.env").write_text(text, encoding="utf-8")

    def touch(self, name: str, content: str = "") -> None:
        (self.fake / name).write_text(content, encoding="utf-8")

    def run(self, *args: str, weekday: int = 3) -> subprocess.CompletedProcess[str]:
        env = {**self.env, "EARTHX_WAL_WEEKDAY": str(weekday)}
        return subprocess.run(["bash", str(WAL), *args], capture_output=True, text=True, env=env, timeout=60, check=False)

    def calls(self, name: str = "docker.calls") -> list[str]:
        path = self.fake / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def pgbackrest(self) -> list[str]:
        """The pgBackRest commands, in order: `<command> <repo or all>`."""
        found = []
        for line in self.calls():
            if " pgbackrest --stanza=earthx " not in line:
                continue
            words = line.split()
            repo = next((w.split("=", 1)[1] for w in words if w.startswith("--repo=")), "all")
            kind = next((w.split("=", 1)[1] for w in words if w.startswith("--type=")), "")
            found.append(" ".join(filter(None, [words[-1], kind, repo])))
        return found


@pytest.fixture
def box(tmp_path: Path) -> Box:
    fake = tmp_path / "fake"
    bin_dir = tmp_path / "bin"
    secrets = tmp_path / "secrets"
    for path in (fake, bin_dir, secrets / "monitoring"):
        path.mkdir(parents=True)
    for name, script in (("docker", DOCKER), ("curl", CURL)):
        (bin_dir / name).write_text(script, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    (secrets / "monitoring" / "wal_heartbeat_url").write_text(HEARTBEAT_URL + "\n", encoding="utf-8")
    lock = tmp_path / "earthx.lock"
    lock.touch()
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "FAKE": str(fake),
        "BUCKET_SEEN": BUCKET,
        "EARTHX_SECRETS_DIR": str(secrets),
        "EARTHX_LOCK": str(lock),
        "EARTHX_WAL_LOCK_WAIT": "1",
    }
    result = Box(tmp_path, fake, secrets, env)
    result.settings(f"EARTHX_WAL_ARCHIVE=on\nEARTHX_WAL_BUCKET={BUCKET}\nEARTHX_BACKUP_REGION=fr-par\n")
    result.touch("archive_mode", "on\n")
    result.touch("subkeys", "2 0\n")
    return result


def assert_clean(result: subprocess.CompletedProcess[str]) -> None:
    out = result.stdout + result.stderr
    for value in (BUCKET, HEARTBEAT_URL, "hc.example.test", KEY, SECRET_KEY, PASS):
        assert value not in out, value


# --- earthx-wal backup -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("weekday", "kind"), [(7, "full"), (1, "diff"), (6, "diff")])
def test_backup_on_sundays_full_else_differential_into_both_repositories_then_check(
        box: Box, weekday: int, kind: str) -> None:
    result = box.run("backup", weekday=weekday)
    assert result.returncode == 0, result.stdout + result.stderr
    assert box.pgbackrest() == [f"backup {kind} 1", f"backup {kind} 2", "check all"]
    assert "backup: done in both repositories" in result.stdout
    assert "heartbeat: sent" in result.stdout
    (call,) = box.calls("curl.calls")
    args, config = call.split("|", 1)
    assert HEARTBEAT_URL not in args and HEARTBEAT_URL in config
    assert "<bucket>" in result.stdout
    assert_clean(result)


def test_pgbackrest_runs_as_postgres_in_the_container_of_the_project(box: Box) -> None:
    box.run("backup")
    calls = box.calls()
    assert "label=com.docker.compose.project=earthx" in calls[0]
    assert "label=com.docker.compose.service=postgres" in calls[0]
    for line in calls[1:]:
        assert line.startswith("exec ") and " -u postgres pgcontainer " in line, line


@pytest.mark.parametrize("failing", ["1", "2"])
def test_a_failed_repository_does_not_stop_the_other_and_sends_no_heartbeat(box: Box, failing: str) -> None:
    box.touch(f"fail_backup{failing}")
    result = box.run("backup")
    assert result.returncode == 1
    assert box.pgbackrest() == ["backup diff 1", "backup diff 2"]
    assert f"backup failed in repo{failing}; no heartbeat" in result.stderr
    assert box.calls("curl.calls") == []
    assert_clean(result)


def test_a_failed_check_sends_no_heartbeat(box: Box) -> None:
    box.touch("fail_check")
    result = box.run("backup")
    assert result.returncode == 1
    assert "WAL does not reach both repositories; no heartbeat" in result.stderr
    assert box.calls("curl.calls") == []


@pytest.mark.parametrize("content", [None, "", "  \n"])
def test_an_empty_or_missing_heartbeat_is_off(box: Box, content: str | None) -> None:
    path = box.secrets / "monitoring" / "wal_heartbeat_url"
    if content is None:
        path.unlink()
    else:
        path.write_text(content, encoding="utf-8")
    result = box.run("backup")
    assert result.returncode == 0, result.stderr
    assert "heartbeat: off" in result.stdout
    assert box.calls("curl.calls") == []


def test_a_heartbeat_that_does_not_arrive_leaves_the_backup_done(box: Box) -> None:
    box.touch("curl_down")
    result = box.run("backup")
    assert result.returncode == 0
    assert "heartbeat: FAILED" in result.stdout
    assert_clean(result)


# --- the switch, the container, the lock -----------------------------------------------------------------------------


@pytest.mark.parametrize("settings", ["EARTHX_WAL_ARCHIVE=off\n", "EARTHX_WAL_ARCHIVE=\n", "EARTHX_DOMAIN=x.test\n"])
@pytest.mark.parametrize("command", ["backup", "check", "info", "stanza-create"])
def test_with_the_archive_off_nothing_runs_and_nothing_is_sent(box: Box, settings: str, command: str) -> None:
    box.settings(settings)
    result = box.run(command)
    assert result.returncode == 0
    assert "WAL archive off" in result.stdout
    assert box.calls() == [] and box.calls("curl.calls") == []


def test_a_switch_of_another_word_stops_it(box: Box) -> None:
    box.settings("EARTHX_WAL_ARCHIVE=yes\n")
    result = box.run("backup")
    assert result.returncode == 1
    assert "EARTHX_WAL_ARCHIVE: want on or off" in result.stderr
    assert box.calls() == []


def test_the_switch_set_but_not_deployed_stops_it(box: Box) -> None:
    box.touch("archive_mode", "off\n")
    result = box.run("backup")
    assert result.returncode == 1
    assert "archive_mode is off in the running postgres" in result.stderr
    assert box.pgbackrest() == []


@pytest.mark.parametrize("marker", ["no_postgres", "two_postgres"])
def test_without_exactly_one_postgres_it_stops(box: Box, marker: str) -> None:
    box.touch(marker)
    result = box.run("backup")
    assert result.returncode == 1
    assert "the postgres container of project earthx does not run" in result.stderr
    assert box.pgbackrest() == []


def test_a_missing_lock_file_stops_it(box: Box) -> None:
    Path(box.env["EARTHX_LOCK"]).unlink()
    result = box.run("backup")
    assert result.returncode == 1
    assert "the shared lock" in result.stderr


def test_a_deploy_holding_the_lock_exclusively_makes_it_wait_and_give_up_with_4(box: Box) -> None:
    holder = subprocess.Popen(["flock", "-x", box.env["EARTHX_LOCK"], "sleep", "30"])
    try:
        time.sleep(0.3)
        result = box.run("backup")
    finally:
        holder.kill()
        holder.wait()
    assert result.returncode == 4
    assert "busy" in result.stderr
    assert box.pgbackrest() == []


def test_a_harvest_holding_the_lock_shared_does_not_stop_it(box: Box) -> None:
    holder = subprocess.Popen(["flock", "-s", box.env["EARTHX_LOCK"], "sleep", "30"])
    try:
        time.sleep(0.3)
        result = box.run("backup")
    finally:
        holder.kill()
        holder.wait()
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("args", [[], ["restore"], ["backup", "check"], ["--repo=2"]])
def test_wrong_arguments_stop_before_anything(box: Box, args: list[str]) -> None:
    result = box.run(*args)
    assert result.returncode == 2
    assert "earthx-wal backup | check | info | stanza-create" in result.stderr
    assert box.calls() == []


# --- check, info, stanza-create --------------------------------------------------------------------------------------


def test_check_runs_the_check_alone(box: Box) -> None:
    result = box.run("check")
    assert result.returncode == 0
    assert box.pgbackrest() == ["check all"]
    assert box.calls("curl.calls") == []


@pytest.mark.parametrize(("answer", "code", "line"), [
    ("2 0\n", 0, "subkeys repo2: ok"),
    ("2 1\n", 1, "subkeys repo2: 1 weak"),
    ("1 0\n", 1, "subkeys repo2: 1 of 2 found"),
    ("0 0\n", 1, "subkeys repo2: 0 of 2 found"),
    (None, 1, "subkeys repo2: not readable"),
])
def test_info_counts_the_weak_subkeys_of_repo2(box: Box, answer: str | None, code: int, line: str) -> None:
    if answer is None:
        (box.fake / "subkeys").unlink()
    else:
        box.touch("subkeys", answer)
    result = box.run("info")
    assert result.returncode == code
    assert line in result.stdout
    assert box.pgbackrest() == ["info all"]


def test_the_subkeys_stay_in_the_container(box: Box) -> None:
    source = WAL.read_text(encoding="utf-8")
    script = source[source.index("<<'EOF'"):source.index("\nEOF\n")]
    assert "--repo=2 repo-get" in script
    assert 'echo "$keys $weak"' in script
    assert script.count("echo") == 1, "only the counts leave the container"


def test_stanza_create_checks_and_looks_at_the_subkeys(box: Box) -> None:
    result = box.run("stanza-create")
    assert result.returncode == 0, result.stderr
    assert box.pgbackrest() == ["stanza-create all", "check all"]
    assert "subkeys repo2: ok" in result.stdout


def test_a_weak_subkey_fails_stanza_create(box: Box) -> None:
    box.touch("subkeys", "2 2\n")
    result = box.run("stanza-create")
    assert result.returncode == 1
    assert "create the stanza in a new repository" in result.stdout


# --- start.sh ----------------------------------------------------------------------------------------------------------


@dataclass
class Start:
    root: Path
    conf: Path
    wal: Path
    env: dict[str, str]

    def run(self, **extra: str) -> subprocess.CompletedProcess[str]:
        env = {**self.env, **extra}
        return subprocess.run(["bash", str(START), "postgres", "-c", "archive_timeout=60"], capture_output=True,
                              text=True, env=env, timeout=30, check=False)

    def secrets(self, key: str = KEY, secret_key: str = SECRET_KEY, cipher: str = PASS) -> None:
        self.wal.mkdir(exist_ok=True)
        for name, value in (("s3_access_key", key), ("s3_secret_key", secret_key), ("cipher_pass", cipher)):
            (self.wal / name).write_text(value + "\n", encoding="utf-8")

    def written(self) -> str:
        return (self.conf / "earthx.conf").read_text(encoding="utf-8")


@pytest.fixture
def start(tmp_path: Path) -> Start:
    entry = tmp_path / "entrypoint"
    entry.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$*" >"$OUT/args"\nenv >"$OUT/env"\n', encoding="utf-8")
    entry.chmod(0o755)
    out = tmp_path / "out"
    out.mkdir()
    env = {
        "PATH": os.environ["PATH"],
        "OUT": str(out),
        "POSTGRES_USER": "earthx",
        "EARTHX_WAL_SECRETS": str(tmp_path / "wal"),
        "EARTHX_WAL_CONF_DIR": str(tmp_path / "conf"),
        "EARTHX_WAL_DATA_DIRS": f"{tmp_path / 'repo'} {tmp_path / 'spool'}",
        "EARTHX_WAL_ENTRYPOINT": str(entry),
        "EARTHX_WAL_OWNER": f"{os.getuid()}:{os.getgid()}",
        "EARTHX_WAL_BUCKET": BUCKET,
        "EARTHX_BACKUP_REGION": "fr-par",
    }
    return Start(tmp_path, tmp_path / "conf", tmp_path / "wal", env)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.mark.parametrize("switch", [None, "off"])
def test_start_off_writes_only_the_role_and_hands_over(start: Start, switch: str | None) -> None:
    extra = {} if switch is None else {"EARTHX_WAL_ARCHIVE": switch}
    result = start.run(**extra)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "postgres start: WAL archive off\n"
    assert start.written() == "[earthx]\npg1-user=earthx\n"
    assert (start.root / "out" / "args").read_text(encoding="utf-8") == "postgres -c archive_timeout=60\n"
    assert _mode(start.conf) == 0o700 and _mode(start.conf / "earthx.conf") == 0o600
    for name in ("repo", "spool"):
        assert _mode(start.root / name) == 0o750


def test_start_on_writes_repo2_into_the_tmpfs_and_nothing_else_sees_a_value(start: Start) -> None:
    start.secrets()
    result = start.run(EARTHX_WAL_ARCHIVE="on")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "postgres start: WAL archive on, repo1 and repo2\n"
    written = start.written()
    lines = written.splitlines()
    assert lines[:3] == ["[earthx]", "pg1-user=earthx", "[global]"]
    settings = dict(line.split("=", 1) for line in lines[3:])
    assert settings == {
        "repo2-type": "s3", "repo2-path": "/earthx", "repo2-s3-bucket": BUCKET, "repo2-s3-region": "fr-par",
        "repo2-s3-endpoint": "s3.fr-par.scw.cloud", "repo2-s3-key": KEY, "repo2-s3-key-secret": SECRET_KEY,
        "repo2-cipher-type": "aes-256-cbc", "repo2-cipher-pass": PASS, "repo2-retention-full": "4",
        "repo2-retention-history": "30", "repo2-bundle": "y", "repo2-block": "y",
    }
    assert _mode(start.conf / "earthx.conf") == 0o600
    handed = (start.root / "out" / "env").read_text(encoding="utf-8")
    for value in (KEY, SECRET_KEY, PASS):
        assert value not in result.stdout + result.stderr
        assert value not in handed, "no value in the environment of postgres"


def test_the_shared_configuration_holds_no_repo2_and_no_value() -> None:
    """Any repo2-* option makes pgBackRest expect repo2; it lives only in what start.sh writes with the switch on."""
    text = CONF.read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line and not line.startswith("#")]
    assert not [line for line in lines if "repo2" in line]
    settings = dict(line.split("=", 1) for line in lines if "=" in line)
    assert settings["repo1-path"] == "/var/lib/pgbackrest"
    assert settings["repo1-retention-full"] == "2"
    assert settings["archive-async"] == "y" and settings["spool-path"] == "/var/spool/pgbackrest"
    assert settings["archive-push-queue-max"] == "32GiB"
    assert settings["compress-type"] == "zst"
    assert settings["pg1-path"] == "/var/lib/postgresql/data"
    assert "[global:backup]" in text and settings["checksum-page-error"] == "y"


START_FAILURES = {
    "bad switch": ({"EARTHX_WAL_ARCHIVE": "yes"}, None, "EARTHX_WAL_ARCHIVE: want on or off"),
    "bad role": ({"POSTGRES_USER": "earthx;x"}, None, "POSTGRES_USER: want a role name"),
    "no region": ({"EARTHX_WAL_ARCHIVE": "on", "EARTHX_BACKUP_REGION": ""}, {}, "EARTHX_BACKUP_REGION: want"),
    "other region": ({"EARTHX_WAL_ARCHIVE": "on", "EARTHX_BACKUP_REGION": "eu-west-1"}, {}, "EARTHX_BACKUP_REGION"),
    "no bucket": ({"EARTHX_WAL_ARCHIVE": "on", "EARTHX_WAL_BUCKET": ""}, {}, "EARTHX_WAL_BUCKET: want a bucket name"),
    "bucket with a line": ({"EARTHX_WAL_ARCHIVE": "on", "EARTHX_WAL_BUCKET": "a\nrepo1-path=/x"}, {},
                           "EARTHX_WAL_BUCKET"),
    "no key file": ({"EARTHX_WAL_ARCHIVE": "on"}, None, "wal/s3_access_key: missing"),
    "short key": ({"EARTHX_WAL_ARCHIVE": "on"}, {"key": "short"}, "wal/s3_access_key: want"),
    "key with a second line": ({"EARTHX_WAL_ARCHIVE": "on"}, {"key": KEY + "\nrepo1-path=/tmp/x"},
                               "wal/s3_access_key: want"),
    "secret key with a space": ({"EARTHX_WAL_ARCHIVE": "on"}, {"secret_key": SECRET_KEY + " x"},
                                "wal/s3_secret_key: want"),
    "empty passphrase": ({"EARTHX_WAL_ARCHIVE": "on"}, {"cipher": ""}, "wal/cipher_pass: want"),
    "short passphrase": ({"EARTHX_WAL_ARCHIVE": "on"}, {"cipher": "A" * 63}, "wal/cipher_pass: want"),
    "passphrase with a hyphen": ({"EARTHX_WAL_ARCHIVE": "on"}, {"cipher": "-" + "A" * 64}, "wal/cipher_pass: want"),
}


@pytest.mark.parametrize("case", START_FAILURES, ids=list(START_FAILURES))
def test_start_stops_before_postgres_on_a_wrong_setting_or_secret(start: Start, case: str) -> None:
    extra, secrets, message = START_FAILURES[case]
    if secrets is not None:
        start.secrets(**secrets)
    result = start.run(**extra)
    assert result.returncode == 1
    assert message in result.stderr
    assert not (start.root / "out" / "args").exists(), "postgres does not start"
    assert not (start.conf / "earthx.conf").exists()
    for value in (KEY, SECRET_KEY, PASS, "repo1-path=/tmp/x"):
        assert value not in result.stdout + result.stderr


def test_a_failed_start_after_a_good_one_keeps_no_stale_repo2(start: Start) -> None:
    """A switch turned off writes the file anew: no repo2 from the run before."""
    start.secrets()
    assert start.run(EARTHX_WAL_ARCHIVE="on").returncode == 0
    assert start.run(EARTHX_WAL_ARCHIVE="off").returncode == 0
    assert "repo2" not in start.written()


# --- installation ----------------------------------------------------------------------------------------------------


def test_the_units_run_it_as_earthx_after_the_dump_and_catch_up() -> None:
    service = (SYSTEMD / "earthx-wal.service").read_text(encoding="utf-8").splitlines()
    timer = (SYSTEMD / "earthx-wal.timer").read_text(encoding="utf-8").splitlines()
    for line in ("User=earthx", "Type=oneshot", "ExecStart=/usr/local/sbin/earthx-wal backup", "NoNewPrivileges=yes"):
        assert line in service, line
    assert "OnCalendar=*-*-* 02:15:00 UTC" in timer and "Persistent=true" in timer
    dump = (SYSTEMD / "earthx-backup.timer").read_text(encoding="utf-8")
    assert "01:15:00 UTC" in dump, "the dump starts an hour before"
    setup = SETUP.read_text(encoding="utf-8")
    assert setup.index("put /usr/local/sbin/earthx-wal") < setup.index("earthx-wal.timer")


# --- the real image ---------------------------------------------------------------------------------------------------

POSTGRES_IMAGE = os.environ.get("EARTHX_TEST_POSTGRES_IMAGE", "earthx-postgres:ci")
PITR = r"""
set -euo pipefail
pgbr() { pgbackrest --stanza=earthx "$@"; }
q() { psql -X -A -t -q -v ON_ERROR_STOP=1 -U t -d t -c "$1"; }
pgbackrest version
pgbr stanza-create >/dev/null
pgbr check >/dev/null
pgbr --repo=1 --type=full backup >/dev/null
q "CREATE TABLE marker (word text)"
q "INSERT INTO marker VALUES ('before')"
sleep 1
target=$(q "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS.US') || '+00'")
sleep 1
q "INSERT INTO marker VALUES ('after')"
pgbr check >/dev/null
echo "compression $(q 'SHOW wal_compression')"
pgbr --repo=1 --type=time "--target=$target" --target-action=promote --pg1-path=/tmp/pitr restore >/dev/null
pg_ctl -D /tmp/pitr -l /tmp/pitr.log -w start \
  -o "-c port=5499 -c listen_addresses='' -k /tmp -c archive_mode=off" >/dev/null
for _ in $(seq 1 60); do
  [ "$(psql -X -A -t -h /tmp -p 5499 -U t -d t -c 'SELECT pg_is_in_recovery()')" = f ] && break
  sleep 1
done
echo "recovery $(psql -X -A -t -h /tmp -p 5499 -U t -d t -c 'SELECT pg_is_in_recovery()')"
echo "markers $(psql -X -A -t -h /tmp -p 5499 -U t -d t -c "SELECT string_agg(word, ',' ORDER BY word) FROM marker")"
"""


def _image() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "image", "inspect", POSTGRES_IMAGE], capture_output=True, check=False).returncode == 0


@pytest.fixture
def container() -> Iterator[str]:
    name = f"earthx-wal-test-{uuid.uuid4().hex[:8]}"
    yield name
    subprocess.run(["docker", "rm", "-f", "-v", name], capture_output=True, check=False)


@pytest.mark.skipif(not _image(), reason=f"needs docker and the image {POSTGRES_IMAGE}")
def test_the_image_archives_with_start_sh_and_restores_to_a_point_in_time(container: str) -> None:
    """repo1 only, with the switch off for start.sh and archive_mode on by hand: the path of every WAL file, the
    backup and the restore are those of the server, without Scaleway."""
    run = subprocess.run(
        ["docker", "run", "-d", "--name", container, "--init", "--network", "none",
         "-e", "POSTGRES_USER=t", "-e", "POSTGRES_PASSWORD=t", "-e", "POSTGRES_DB=t",
         "-e", "POSTGRES_INITDB_ARGS=--data-checksums",
         "-v", f"{START}:/earthx/pgbackrest-start.sh:ro", "-v", f"{CONF}:/etc/pgbackrest/pgbackrest.conf:ro",
         "--tmpfs", "/etc/pgbackrest/conf.d:mode=0700",
         "--entrypoint", "bash", POSTGRES_IMAGE, "/earthx/pgbackrest-start.sh",
         "postgres", "-c", "archive_mode=on", "-c", "archive_command=pgbackrest --stanza=earthx archive-push %p",
         "-c", "archive_timeout=60", "-c", "wal_compression=zstd"],
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert run.returncode == 0, run.stderr
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        logs = subprocess.run(["docker", "logs", container], capture_output=True, text=True, check=False)
        if "PostgreSQL init process complete" in logs.stdout + logs.stderr and subprocess.run(
                ["docker", "exec", container, "pg_isready", "-U", "t", "-d", "t"], capture_output=True,
                check=False).returncode == 0:
            break
        time.sleep(1)
    else:
        pytest.fail("postgres did not start:\n" + logs.stdout + logs.stderr)
    assert "postgres start: WAL archive off" in logs.stdout
    result = subprocess.run(["docker", "exec", "-u", "postgres", container, "bash", "-c", PITR],
                            capture_output=True, text=True, timeout=600, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    version = re.search(r"pgBackRest (\d+)\.(\d+)(?:\.(\d+))?", result.stdout)
    assert version, result.stdout
    assert tuple(int(part or 0) for part in version.groups()) >= (2, 59, 3), "the notice of 04.10.2026"
    assert "compression zstd" in result.stdout
    assert "recovery f" in result.stdout
    assert "markers before\n" in result.stdout, result.stdout

    # A target that fails: archive-async leaves an orphan that ends with an error. Under Docker's init (compose
    # `init: true`) nothing happens to Postgres; reaped by the postmaster as PID 1, it restarted every process.
    subprocess.run(["docker", "exec", container, "chmod", "000", "/var/lib/pgbackrest/archive"], check=True)
    subprocess.run(["docker", "exec", "-u", "postgres", container, "psql", "-X", "-q", "-U", "t", "-d", "t", "-c",
                    "INSERT INTO marker VALUES ('later'); SELECT pg_switch_wal()"], capture_output=True, check=True)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        logs = subprocess.run(["docker", "logs", container], capture_output=True, text=True, check=False)
        if (logs.stdout + logs.stderr).count("archive command failed") >= 3:
            break
        time.sleep(1)
    else:
        pytest.fail("the archive did not fail")
    time.sleep(2)
    logs = subprocess.run(["docker", "logs", container], capture_output=True, text=True, check=False)
    assert "terminating any other active server processes" not in logs.stdout + logs.stderr
