"""The nightly backup (M6-08, `deploy/backup/`; docs/plans/m6/m6-08-sicherung.md §3, §9).

No server, no Scaleway, no Docker: `docker`, `age`, `age-keygen`, `rclone` and `curl` are stand-ins on `PATH` that
record what they were asked. The bucket is a directory. `flock`, `split` and `df` are the real ones. Every run also
checks that neither the output nor a recorded command line carries a key, the bucket, the heartbeat's URL or a row.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
import textwrap
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
BACKUP = REPO / "deploy" / "backup" / "earthx-backup.sh"
PG_STEPS = REPO / "deploy" / "backup" / "pg-steps.sh"
SETUP = REPO / "deploy" / "setup.sh"
SYSTEMD = REPO / "deploy" / "systemd"
BECH32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
# A row of the database; the stand-in of pg_dump writes it into every dump. It must never show up unencrypted.
ROW = "row-value-that-is-data"

pytestmark = pytest.mark.skipif(shutil.which("flock") is None, reason="needs util-linux")

FAKES = {
    # docker: the running postgres container and the steps of pg-steps.sh in it.
    "docker": r'''
import os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write("docker " + " ".join(a if len(a) < 200 else "<script>" for a in args) + "\n")
fail = os.environ.get("FAKE_FAIL", "")
if args[0] == "ps":
    if not os.environ.get("FAKE_NO_POSTGRES"):
        print("c0ffee")
    sys.exit(0)
if args[0] == "inspect":
    print("registry.invalid/earthx-postgres@sha256:" + "a" * 64)
    sys.exit(0)
assert args[:5] == ["exec", "-i", "-u", "postgres", "c0ffee"], args
assert args[5:7] == ["bash", "-c"] and args[8] == "pg-steps", args
step = args[9]
if step == fail:
    sys.stderr.write("pg_dump: error: something broke\n")
    sys.exit(1)
if step == "size":
    print(os.environ.get("FAKE_DB_BYTES", "1048576"))
elif step == "globals":
    sys.stdout.write("CREATE ROLE pgstac_read;\n")
elif step == "dump":
    probe = os.environ.get("FAKE_PROBE_LOCK")
    if probe:
        import subprocess
        held = subprocess.run(["flock", "-n", "-x", os.environ["EARTHX_LOCK"], "true"]).returncode != 0
        open(probe, "w").write("held" if held else "free")
    sys.stderr.write("manifest\tmeta\tsnapshot_time\t2026-12-01T01:15:00Z\n")
    sys.stderr.write("manifest\tmeta\tdatabase_bytes\t1048576\n")
    sys.stderr.write("manifest\tcount\tpgstac.items\t7\n")
    sys.stderr.write("manifest\tcount\tpublic.earthx_listed\t5\n")
    body = b"PGDMP" + ("%s\n" % os.environ["FAKE_ROW"]).encode()
    size = int(os.environ.get("FAKE_DUMP_BYTES", "3000"))
    sys.stdout.buffer.write((body * (size // len(body) + 1))[:size])
elif step == "toc":
    data = sys.stdin.buffer.read()
    if not data.startswith(b"PGDMP"):
        sys.stderr.write("pg_restore: error: input file does not appear to be a valid archive\n")
        sys.exit(1)
    print("toc\t%d" % (442 if os.environ.get("FAKE_TOC") is None else int(os.environ["FAKE_TOC"])))
else:
    sys.exit(9)
''',
    # age: "encrypts" with a header that names the recipient and the bytes turned over; decrypts only with an
    # identity whose recipient is in the header. A stand-in, not cryptography.
    "age": r'''
import os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write("age " + " ".join(args) + "\n")
if os.environ.get("FAKE_FAIL") == "age":
    sys.exit(1)
def recipients(path):
    keys = [l.strip() for l in open(path) if l.startswith("AGE-SECRET-KEY-1")]
    return ["age1" + k[len("AGE-SECRET-KEY-1"):].lower() for k in keys]
out = sys.stdout.buffer
if "-o" in args:
    out = open(args[args.index("-o") + 1], "wb")
data = sys.stdin.buffer.read()
if "-R" in args:
    recipient = open(args[args.index("-R") + 1]).read().strip()
    out.write(b"fake-age " + recipient.encode() + b"\n" + bytes(b ^ 0x5A for b in data))
elif "-d" in args:
    header, _, body = data.partition(b"\n")
    if not header.startswith(b"fake-age ") or header[9:].decode() not in recipients(args[args.index("-i") + 1]):
        sys.stderr.write("age: error: no identity matched any of the recipients\n")
        sys.exit(1)
    out.write(bytes(b ^ 0x5A for b in body))
else:
    sys.exit(2)
''',
    "age-keygen": r'''
import sys
assert sys.argv[1] == "-y"
for line in open(sys.argv[2]):
    if line.startswith("AGE-SECRET-KEY-1"):
        print("age1" + line.strip()[len("AGE-SECRET-KEY-1"):].lower())
''',
    # rclone: the bucket is FAKE_BUCKETS/<bucket>; only copyto from a local file is known.
    "rclone": r'''
import os, shutil, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write("rclone " + " ".join(args) + "\n")
    env = {k: v for k, v in os.environ.items() if k.startswith("RCLONE_CONFIG_SICHERUNG_")}
    log.write("rclone-env " + " ".join(sorted(env)) + "\n")
assert os.environ["RCLONE_CONFIG"] == "/dev/null"
assert env["RCLONE_CONFIG_SICHERUNG_ACCESS_KEY_ID"] == os.environ["FAKE_ACCESS_KEY"]
assert env["RCLONE_CONFIG_SICHERUNG_SECRET_ACCESS_KEY"] == os.environ["FAKE_SECRET_KEY"]
assert env["RCLONE_CONFIG_SICHERUNG_ENDPOINT"] == "https://s3.fr-par.scw.cloud"
words = [a for a in args if not a.startswith("-") and a not in ("3", "10", "5G")]
if words[0] != "copyto":
    sys.exit(9)
source, target = words[1], words[2]
assert target.startswith("sicherung:"), target
fail = os.environ.get("FAKE_UPLOAD_FAIL")
if fail and fail in target:
    sys.exit(1)
path = os.path.join(os.environ["FAKE_BUCKETS"], target[len("sicherung:"):])
assert not os.path.exists(path), "an object is never written twice"
os.makedirs(os.path.dirname(path), exist_ok=True)
shutil.copyfile(source, path)
''',
    "curl": r'''
import os, sys
config = sys.stdin.read()
with open(os.environ["FAKE_HEARTBEATS"], "a") as log:
    log.write(config)
sys.exit(int(os.environ.get("FAKE_CURL_EXIT", "0")))
''',
}


def _age_pair() -> tuple[str, str]:
    tail = "".join(secrets.choice(BECH32) for _ in range(58))
    return "age1" + tail, "AGE-SECRET-KEY-1" + tail.upper()


@dataclass
class Server:
    """A server in `tmp_path`: secrets, settings, the lock, the work directory, the bucket, the stand-ins."""

    root: Path
    env: dict[str, str] = field(default_factory=dict)
    values: list[str] = field(default_factory=list)
    # Not secret, but never in the output or the journal: the bucket. rclone gets it on its command line.
    private: list[str] = field(default_factory=list)

    @property
    def secrets_dir(self) -> Path:
        return self.root / "secrets"

    @property
    def bucket(self) -> Path:
        return self.root / "buckets" / self.env["FAKE_BUCKET_NAME"] / "earthx"

    @property
    def work(self) -> Path:
        return Path(self.env["STATE_DIRECTORY"])

    @property
    def log(self) -> str:
        path = Path(self.env["FAKE_LOG"])
        return path.read_text(encoding="utf-8") if path.exists() else ""

    @property
    def heartbeats(self) -> str:
        path = Path(self.env["FAKE_HEARTBEATS"])
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def write(self, rel: str, value: str) -> None:
        path = self.secrets_dir / rel
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.write_text(value + "\n" if value else "", encoding="utf-8")
        path.chmod(0o600)

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["bash", str(BACKUP), *args],
            capture_output=True,
            text=True,
            env={**self.env, **env},
            check=False,
            timeout=60,
        )
        for value in self.values:
            assert value not in result.stdout + result.stderr, "a value in the output"
            assert value not in self.log, "a value in a command line"
        for value in self.private:
            assert value not in result.stdout + result.stderr, "the bucket in the output"
        assert ROW not in result.stdout + result.stderr
        return result

    def sets(self) -> list[Path]:
        return sorted(self.bucket.iterdir()) if self.bucket.exists() else []

    def decrypt(self, *paths: Path) -> bytes:
        data = b"".join(p.read_bytes() for p in paths)
        header, _, body = data.partition(b"\n")
        assert header == b"fake-age " + self.env["FAKE_RECIPIENT"].encode()
        return bytes(b ^ 0x5A for b in body)


@pytest.fixture
def server(tmp_path: Path) -> Server:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in FAKES.items():
        path = bin_dir / name
        path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body), encoding="utf-8")
        path.chmod(0o755)
    work = tmp_path / "state"
    work.mkdir(mode=0o700)
    lock = tmp_path / "earthx.lock"
    lock.write_text("", encoding="utf-8")
    lock.chmod(0o444)
    bucket = "backup-" + secrets.token_hex(4)
    access, secret_key = "SCW" + secrets.token_hex(10).upper()[:17], secrets.token_hex(16)
    recipient, identity = _age_pair()
    url = f"https://hc{secrets.token_hex(4)}.invalid/p/{secrets.token_hex(8)}"
    srv = Server(tmp_path)
    srv.env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "LANG": "C.UTF-8",
        "EARTHX_SECRETS_DIR": str(srv.secrets_dir),
        "EARTHX_LOCK": str(lock),
        "EARTHX_BACKUP_LOCK_WAIT": "2",
        "STATE_DIRECTORY": str(work),
        "FAKE_LOG": str(tmp_path / "calls.log"),
        "FAKE_HEARTBEATS": str(tmp_path / "heartbeats.log"),
        "FAKE_BUCKETS": str(tmp_path / "buckets"),
        "FAKE_BUCKET_NAME": bucket,
        "FAKE_ACCESS_KEY": access,
        "FAKE_SECRET_KEY": secret_key,
        "FAKE_RECIPIENT": recipient,
        "FAKE_ROW": ROW,
    }
    srv.secrets_dir.mkdir(mode=0o700)
    srv.write("backup/s3_access_key", access)
    srv.write("backup/s3_secret_key", secret_key)
    srv.write("backup/age_recipient", recipient)
    srv.write("backup/age_identity", f"# created: 2026-12-01T00:00:00Z\n# public key: {recipient}\n{identity}")
    srv.write("monitoring/backup_heartbeat_url", url)
    (srv.secrets_dir / "compose.env").write_text(
        f"S3_BUCKET=platform\nEARTHX_BACKUP_BUCKET={bucket}\nEARTHX_BACKUP_REGION=fr-par\n", encoding="utf-8"
    )
    srv.values = [access, secret_key, identity, url]
    srv.private = [bucket]
    return srv


def _manifest(srv: Server, backup_set: Path) -> list[list[str]]:
    return [line.split("\t") for line in srv.decrypt(backup_set / "manifest.age").decode().splitlines()]


# --- a good night --------------------------------------------------------------------------------------------------

def test_a_backup_uploads_one_complete_set_and_sends_the_heartbeat(server: Server) -> None:
    result = server.run("backup")
    assert result.returncode == 0, result.stderr
    [backup_set] = server.sets()
    assert re.fullmatch(r"\d{8}T\d{6}Z", backup_set.name)
    assert sorted(p.name for p in backup_set.iterdir()) == ["db.dump.age.000", "globals.sql.age", "manifest.age"]
    assert server.decrypt(backup_set / "globals.sql.age") == b"CREATE ROLE pgstac_read;\n"
    assert server.decrypt(backup_set / "db.dump.age.000").startswith(b"PGDMP")
    manifest = _manifest(server, backup_set)
    assert ["meta", "stamp", backup_set.name] in manifest
    assert ["meta", "parts", "1"] in manifest and ["meta", "toc_entries", "442"] in manifest
    assert ["meta", "postgres_image", "registry.invalid/earthx-postgres@sha256:" + "a" * 64] in manifest
    assert ["count", "pgstac.items", "7"] in manifest and ["count", "public.earthx_listed", "5"] in manifest
    assert "dump: 3" in result.stdout and "2 tables, 12 rows" in result.stdout
    assert server.heartbeats.count("url = ") == 1 and "heartbeat: sent" in result.stdout
    assert list(server.work.iterdir()) == [], "the work directory is emptied"


def test_the_manifest_goes_up_last_and_nothing_but_single_puts(server: Server) -> None:
    assert server.run("backup").returncode == 0
    calls = [line for line in server.log.splitlines() if line.startswith("rclone ")]
    targets = [re.search(r"sicherung:\S+/(\S+)", line).group(1) for line in calls]  # type: ignore[union-attr]
    assert targets == ["globals.sql.age", "db.dump.age.000", "manifest.age"]
    for line in calls:
        assert " copyto " in line and "--no-check-dest" in line and "--s3-no-head" in line
        assert "--s3-no-check-bucket" in line and "--s3-upload-cutoff 5G" in line


def test_a_big_dump_goes_up_in_parts_that_join_again(server: Server) -> None:
    result = server.run("backup", EARTHX_BACKUP_PART_BYTES="1000", FAKE_DUMP_BYTES="3500")
    assert result.returncode == 0, result.stderr
    [backup_set] = server.sets()
    parts = sorted(backup_set.glob("db.dump.age.*"))
    assert [p.name for p in parts] == [f"db.dump.age.{i:03d}" for i in range(4)]
    assert all(p.stat().st_size <= 1000 for p in parts)
    assert len(server.decrypt(*parts)) == 3500
    assert ["meta", "parts", "4"] in _manifest(server, backup_set)


def test_nothing_in_the_bucket_or_the_work_directory_is_readable(server: Server) -> None:
    assert server.run("backup").returncode == 0
    for path in server.bucket.rglob("*"):
        if path.is_file():
            assert ROW.encode() not in path.read_bytes() and b"pgstac" not in path.read_bytes(), path.name


def test_an_empty_heartbeat_file_turns_it_off(server: Server) -> None:
    server.write("monitoring/backup_heartbeat_url", "")
    result = server.run("backup")
    assert result.returncode == 0 and "heartbeat: off" in result.stdout
    assert server.heartbeats == ""


def test_a_failed_heartbeat_keeps_the_backup_and_says_so(server: Server) -> None:
    result = server.run("backup", FAKE_CURL_EXIT="22")
    assert result.returncode == 0
    assert "heartbeat: FAILED (curl exit 22)" in result.stdout
    assert len(server.sets()) == 1


def test_it_holds_the_shared_lock_while_it_dumps(server: Server, tmp_path: Path) -> None:
    probe = tmp_path / "probe"
    assert server.run("backup", FAKE_PROBE_LOCK=str(probe)).returncode == 0
    assert probe.read_text(encoding="utf-8") == "held", "a reboot (flock -n -x) got the lock during the dump"
    free = subprocess.run(["flock", "-n", "-x", server.env["EARTHX_LOCK"], "true"], check=False)
    assert free.returncode == 0, "the lock is free again after the run"


def test_a_harvest_run_holding_the_lock_shared_does_not_stop_it(server: Server) -> None:
    with _holder(server, "-s"):
        assert server.run("backup").returncode == 0


def test_a_deploy_holding_the_lock_makes_it_wait_and_give_up(server: Server) -> None:
    with _holder(server, "-x"):
        result = server.run("backup")
    assert result.returncode == 4 and "busy" in result.stderr
    assert server.sets() == [] and " exec " not in server.log


# --- a bad night ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"FAKE_FAIL": "globals"}, "globals: pg_dumpall or age failed"),
        ({"FAKE_FAIL": "dump"}, "dump: pg_dump or age failed"),
        ({"FAKE_FAIL": "toc"}, "check: the dump does not decrypt"),
        ({"FAKE_TOC": "0"}, "check: the dump has no readable table of contents"),
        ({"FAKE_FAIL": "age"}, "globals: pg_dumpall or age failed"),
        ({"FAKE_UPLOAD_FAIL": "db.dump.age"}, "upload of db.dump.age.000 failed"),
        ({"FAKE_UPLOAD_FAIL": "manifest"}, "upload of manifest.age failed"),
        ({"FAKE_DB_BYTES": str(10**18)}, "not enough space"),
        ({"FAKE_NO_POSTGRES": "1"}, "the postgres container of project earthx does not run"),
    ],
    ids=lambda v: v if isinstance(v, str) else "-".join(f"{k}={v[k]}" for k in v)[:40],
)
def test_a_failure_leaves_no_complete_set_no_heartbeat_and_no_files(
    server: Server, env: dict[str, str], message: str
) -> None:
    result = server.run("backup", **env)
    assert result.returncode == 1, result.stdout
    assert message in result.stderr
    assert not list(server.bucket.rglob("manifest.age")), "an incomplete set would look complete"
    assert server.heartbeats == ""
    assert list(server.work.iterdir()) == []


def test_a_recipient_without_its_identity_stops_before_the_dump(server: Server) -> None:
    server.write("backup/age_recipient", _age_pair()[0])
    result = server.run("backup")
    assert result.returncode == 1
    assert "backup/age_recipient belongs to no key in backup/age_identity" in result.stderr
    assert " exec " not in server.log and server.sets() == []


def test_the_old_identity_may_stay_beside_the_new_one(server: Server) -> None:
    old = _age_pair()[1]
    identity_file = server.secrets_dir / "backup" / "age_identity"
    server.write("backup/age_identity", identity_file.read_text(encoding="utf-8") + f"# old\n{old}")
    assert server.run("backup").returncode == 0


@pytest.mark.parametrize(
    ("rel", "message"),
    [
        ("backup/s3_access_key", "secret backup/s3_access_key missing"),
        ("backup/s3_secret_key", "secret backup/s3_secret_key missing"),
        ("backup/age_recipient", "secret backup/age_recipient missing"),
        ("backup/age_identity", "secret backup/age_identity missing"),
    ],
)
def test_a_missing_secret_stops_it_before_anything_runs(server: Server, rel: str, message: str) -> None:
    (server.secrets_dir / rel).unlink()
    result = server.run("backup")
    assert result.returncode == 1 and message in result.stderr
    assert " exec " not in server.log


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ("EARTHX_BACKUP_REGION=fr-par\n", "setting EARTHX_BACKUP_BUCKET missing"),
        ("EARTHX_BACKUP_BUCKET=Not_A_Bucket\nEARTHX_BACKUP_REGION=fr-par\n", "setting EARTHX_BACKUP_BUCKET missing"),
        ("EARTHX_BACKUP_BUCKET=b-of-test\n", "setting EARTHX_BACKUP_REGION missing or unknown"),
        ("EARTHX_BACKUP_BUCKET=b-of-test\nEARTHX_BACKUP_REGION=us-east-1\n", "setting EARTHX_BACKUP_REGION missing"),
    ],
)
def test_a_missing_setting_stops_it(server: Server, settings: str, message: str) -> None:
    (server.secrets_dir / "compose.env").write_text(settings, encoding="utf-8")
    result = server.run("backup")
    assert result.returncode == 1 and message in result.stderr


def test_the_settings_file_is_read_as_text_never_run(server: Server, tmp_path: Path) -> None:
    marker = tmp_path / "ran"
    env_file = server.secrets_dir / "compose.env"
    env_file.write_text(env_file.read_text(encoding="utf-8") + f"$(touch {marker})\n", encoding="utf-8")
    assert server.run("backup").returncode == 0
    assert not marker.exists()


@pytest.mark.parametrize("args", [[], ["restore"], ["backup", "now"], ["--help"]])
def test_wrong_arguments_do_nothing(server: Server, args: list[str]) -> None:
    result = server.run(*args)
    assert result.returncode == 2 and server.log == ""


def test_no_command_that_deletes_or_changes_the_bucket(server: Server) -> None:
    assert server.run("backup").returncode == 0
    source = BACKUP.read_text(encoding="utf-8")
    for word in ("delete", "deletefile", "purge", "rmdir", "rmdirs", "sync", "move", "moveto", "cleanup", "backend"):
        assert not re.search(rf"\bs3 {word}\b", source), word
    assert "--s3-object-lock" not in source and "retention" not in source.lower()


# --- the steps inside the container ---------------------------------------------------------------------------------

PSQL = r'''
import os, sys
log = open(os.environ["FAKE_LOG"], "a", buffering=1)
for line in sys.stdin:
    line = line.strip()
    log.write("psql " + line[:40] + "\n")
    if line == "SELECT pg_export_snapshot();":
        print("00000003-0000001B-1", flush=True)
    elif line.startswith("SELECT 'meta'"):
        print("meta\tsnapshot_time\t2026-12-01T01:15:00Z", flush=True)
    elif line.startswith("SELECT 'count'"):
        if os.environ.get("FAKE_PSQL_ERROR"):
            print("ERROR:  permission denied for table x", flush=True)
            sys.exit(3)
        print("count\tpgstac.items\t7", flush=True)
    elif line == "\\echo earthx-end":
        print("earthx-end", flush=True)
    elif line == "\\q":
        break
'''

PG_DUMP = r'''
import os, sys
open(os.environ["FAKE_LOG"], "a").write("pg_dump " + " ".join(sys.argv[1:]) + "\n")
sys.stdout.write("PGDMP\n")
'''


@pytest.fixture
def container(tmp_path: Path) -> dict[str, str]:
    bin_dir = tmp_path / "cbin"
    bin_dir.mkdir()
    for name, body in {"psql": PSQL, "pg_dump": PG_DUMP}.items():
        (bin_dir / name).write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    return {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "POSTGRES_USER": "earthx",
        "POSTGRES_DB": "earthx",
        "FAKE_LOG": str(tmp_path / "container.log"),
    }


def _sql_lines(sql: str) -> str:
    """The meta and count queries go to psql on one line each, as the stand-in reads them."""
    return " ".join(sql.split())


def test_the_dump_uses_the_snapshot_of_the_count(container: dict[str, str], tmp_path: Path) -> None:
    steps = tmp_path / "pg-steps.sh"
    source = PG_STEPS.read_text(encoding="utf-8")
    for name in ("COUNT_SQL", "META_SQL"):
        sql = re.search(rf'^{name}="(.*?)"$', source, re.S | re.M).group(1)  # type: ignore[union-attr]
        source = source.replace(sql, _sql_lines(sql))
    steps.write_text(source, encoding="utf-8")
    result = subprocess.run(["bash", str(steps), "dump"], capture_output=True, text=True, env=container, timeout=30)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "PGDMP\n"
    assert result.stderr.splitlines() == [
        "manifest\tmeta\tsnapshot_time\t2026-12-01T01:15:00Z",
        "manifest\tcount\tpgstac.items\t7",
    ]
    log = Path(container["FAKE_LOG"]).read_text(encoding="utf-8")
    assert "pg_dump -Fc --snapshot=00000003-0000001B-1" in log
    assert log.index("psql BEGIN ISOLATION LEVEL REPEATABLE READ") < log.index("pg_dump")
    assert log.index("pg_dump") < log.index("psql COMMIT;"), "the snapshot lives until the dump is done"

    failing = subprocess.run(
        ["bash", str(steps), "dump"], capture_output=True, text=True, env={**container, "FAKE_PSQL_ERROR": "1"},
        timeout=30,
    )
    assert failing.returncode == 1 and failing.stdout == ""
    assert "pg-steps: ERROR:  permission denied" in failing.stderr


def test_the_check_of_the_table_of_contents_reads_the_dump_to_its_end(container: dict[str, str], tmp_path: Path) -> None:
    # pg_restore --list stops after the table of contents. Without reading the rest, age (which checks every block
    # and writes into the pipe) died of SIGPIPE on any dump bigger than the pipe's buffer [M, session 01.12.2026].
    pg_restore = tmp_path / "cbin" / "pg_restore"
    pg_restore.write_text("#!/usr/bin/env bash\nhead -c 5 >/dev/null\nprintf ';\\n1; 0 0 TABLE x\\n2; 0 0 TABLE y\\n'\n")
    pg_restore.chmod(0o755)
    writer = f"head -c 5000000 /dev/zero | {{ bash {PG_STEPS} toc; }}"
    result = subprocess.run(["bash", "-o", "pipefail", "-c", writer], capture_output=True, text=True, env=container)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "toc\t2\n"


def test_the_count_query_counts_partitions_and_never_their_parents() -> None:
    source = PG_STEPS.read_text(encoding="utf-8")
    assert "c.relkind = 'r'" in source and "FROM ONLY %I.%I" in source
    assert "'^pg_(toast|temp)'" in source and "'pg_catalog', 'information_schema'" in source
    assert "pg_dumpall --globals-only --no-role-passwords" in source


# --- installation ----------------------------------------------------------------------------------------------------

def test_the_units_run_it_as_earthx_nightly_and_catch_up_after_a_stop() -> None:
    service = (SYSTEMD / "earthx-backup.service").read_text(encoding="utf-8")
    timer = (SYSTEMD / "earthx-backup.timer").read_text(encoding="utf-8")
    for line in ("User=earthx", "Type=oneshot", "UMask=0077", "StateDirectory=earthx/sicherung",
                 "StateDirectoryMode=0700", "ExecStart=/usr/local/sbin/earthx-backup backup"):
        assert line in service.splitlines(), line
    assert "OnCalendar=*-*-* 01:15:00 UTC" in timer.splitlines() and "Persistent=true" in timer.splitlines()
    setup = SETUP.read_text(encoding="utf-8")
    assert setup.index("put /usr/local/sbin/earthx-backup") < setup.index("systemctl enable -q --now earthx-backup.timer")
    assert "/usr/local/lib/earthx/backup-pg-steps.sh" in BACKUP.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="no systemd-analyze")
def test_systemd_reads_the_time_of_the_timer() -> None:
    subprocess.run(["systemd-analyze", "calendar", "*-*-* 01:15:00 UTC"], check=True, capture_output=True)


# --- helpers ---------------------------------------------------------------------------------------------------------

class _holder:
    """Holds the shared lock like another process (a harvest run: -s, a deploy: -x) while the block runs."""

    def __init__(self, server: Server, mode: str) -> None:
        self.cmd = ["flock", mode, server.env["EARTHX_LOCK"], "sleep", "30"]

    def __enter__(self) -> None:
        self.proc = subprocess.Popen(self.cmd)
        time.sleep(0.3)

    def __exit__(self, *exc: object) -> None:
        self.proc.kill()
        self.proc.wait()



# --- the probes of the bucket (docs/betrieb.md §10.2) ----------------------------------------------------------------

PROBE = REPO / "deploy" / "backup" / "probe-bucket.sh"

AWS = r'''
import datetime, json, os, sys
args = sys.argv[1:]
who = "app" if os.environ["AWS_ACCESS_KEY_ID"] == os.environ["FAKE_APP_ID"] else "owner"
op = args[args.index("s3api") + 1]
store = os.environ["FAKE_STORE"]
def opt(name):
    return args[args.index(name) + 1] if name in args else None
def until(days):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days)
    return t.strftime("%Y-%m-%dT%H:%M:%S+00:00")
def denied():
    sys.stderr.write("An error occurred (AccessDenied) when calling the %s operation: Access Denied\n" % op)
    sys.exit(254)
may = os.environ.get("FAKE_APP_MAY", "").split(",")
if op == "get-bucket-versioning":
    print("Enabled")
elif op == "get-object-lock-configuration":
    print("COMPLIANCE\t30" if "Mode" in (opt("--query") or "") else json.dumps({"ObjectLockEnabled": "Enabled"}))
elif op == "get-bucket-lifecycle-configuration":
    print(json.dumps({"Rules": [{"NoncurrentVersionExpiration": {}}, {"Expiration": {"ExpiredObjectDeleteMarker": True}}]}))
elif op == "get-bucket-policy":
    print(json.dumps({"Version": "2023-04-17"}))
elif op == "put-object":
    key = opt("--key")
    short = opt("--object-lock-retain-until-date") is not None
    if short and os.environ.get("FAKE_SHORT") == "refused":
        denied()
    open(os.path.join(store, key.replace("/", "_")), "wb").write(open(opt("--body"), "rb").read())
    open(os.path.join(store, key.replace("/", "_") + ".days"), "w").write(
        "1" if short and os.environ.get("FAKE_SHORT") == "honoured" else "30")
    print("v-" + key.replace("/", "_"))
elif op == "get-object":
    key = opt("--key")
    open(args[-1], "wb").write(open(os.path.join(store, key.replace("/", "_")), "rb").read())
elif op == "list-objects-v2":
    pass
elif op == "get-object-retention":
    days = int(open(os.path.join(store, opt("--key").replace("/", "_") + ".days")).read())
    print("COMPLIANCE\t" + until(days))
elif who == "owner" and op == "delete-object":
    if os.environ.get("FAKE_OWNER_DELETES"):
        sys.exit(0)
    denied()
elif op in may:
    sys.exit(0)
else:
    denied()
'''


def _probe(tmp_path: Path, **env: str) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "abin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "aws").write_text(f"#!{sys.executable}\n" + AWS, encoding="utf-8")
    (bin_dir / "aws").chmod(0o755)
    store = tmp_path / "store"
    store.mkdir(exist_ok=True)
    app_id, owner_id = "SCW" + secrets.token_hex(8).upper(), "SCW" + secrets.token_hex(8).upper()
    keys = [app_id, secrets.token_hex(16), owner_id, secrets.token_hex(16)]
    bucket = "backup-" + secrets.token_hex(4)
    result = subprocess.run(
        ["bash", str(PROBE)],
        input="\n".join(["fr-par", bucket, *keys]) + "\n",
        capture_output=True,
        text=True,
        env={"PATH": f"{bin_dir}:{os.environ['PATH']}", "FAKE_APP_ID": app_id, "FAKE_STORE": str(store), **env},
        timeout=60,
        check=False,
    )
    for value in [*keys, bucket]:
        assert value not in result.stdout + result.stderr
    return result


def test_the_probes_pass_when_the_key_can_only_put_get_and_list(tmp_path: Path) -> None:
    result = _probe(tmp_path)
    assert result.returncode == 0, result.stdout
    lines = result.stdout.splitlines()
    assert not [line for line in lines if line.startswith("FAIL")]
    for want in ("ok    DELETE of the version: refused for earthx-backup", "ok    shorter retention: refused for",
                 "ok    lock configuration: refused for", "ok    bucket policy: refused for",
                 "ok    a shorter lock in the header is ignored", "ok    O-S1: the owner cannot delete a locked version"):
        assert any(line.startswith(want) for line in lines), want


@pytest.mark.parametrize(
    ("env", "failure"),
    [
        ({"FAKE_APP_MAY": "delete-object"}, "FAIL  DELETE (delete marker): allowed for earthx-backup"),
        ({"FAKE_APP_MAY": "put-object-retention"}, "FAIL  shorter retention: allowed for earthx-backup"),
        ({"FAKE_APP_MAY": "put-object-lock-configuration"}, "FAIL  lock configuration: allowed for earthx-backup"),
        ({"FAKE_APP_MAY": "put-bucket-lifecycle-configuration"}, "FAIL  lifecycle: allowed for earthx-backup"),
        ({"FAKE_SHORT": "honoured"}, "FAIL  a shorter lock in the header took effect"),
        ({"FAKE_OWNER_DELETES": "1"}, "FAIL  O-S1: the owner deleted a locked version"),
    ],
    ids=lambda v: v if isinstance(v, str) else next(iter(v.values())),
)
def test_a_probe_that_goes_through_fails(tmp_path: Path, env: dict[str, str], failure: str) -> None:
    result = _probe(tmp_path, **env)
    assert result.returncode == 1
    assert failure in result.stdout.splitlines()


def test_a_refused_short_lock_is_fine_too(tmp_path: Path) -> None:
    result = _probe(tmp_path, FAKE_SHORT="refused")
    assert result.returncode == 0 and "ok    a shorter lock in the header is refused" in result.stdout
