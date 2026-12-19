"""The nightly backup (M6-08, `deploy/backup/`; docs/plans/m6/m6-08-sicherung.md §3, §9).

No server, no Scaleway, no Docker: `docker`, `age`, `age-keygen`, `rclone` and `curl` are stand-ins on `PATH` that
record what they were asked. The bucket is a directory. `flock`, `split` and `df` are the real ones. Every run also
checks that neither the output nor a recorded command line carries a key, the bucket, the heartbeat's URL or a row.
"""

from __future__ import annotations

import json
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
    # docker: the running containers of the project (postgres c0ffee, api a11ce), the steps of pg-steps.sh in them,
    # and the throwaway container and network of a restore test, kept in a state file.
    "docker": r"""
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write("docker " + " ".join(a if len(a) < 200 else "<script>" for a in args) + "\n")
state_path = os.environ["FAKE_STATE"]
state = json.load(open(state_path)) if os.path.exists(state_path) else {"containers": [], "networks": []}
def save():
    json.dump(state, open(state_path, "w"))
fail = os.environ.get("FAKE_FAIL", "")
COUNTS = "count\tpgstac.items\t7\ncount\tpublic.earthx_listed\t5\n"
AUTH_COUNTS = "count\tpublic.realm\t2\ncount\tpublic.user_entity\t3\ncount\tpublic.user_session\t0\n"
cmd = args[0]
if cmd == "ps":
    text = " ".join(args)
    if "label=earthx.restore-test" in text:
        print("\n".join(state["containers"]))
    elif "service=postgres" in text:
        if not os.environ.get("FAKE_NO_POSTGRES"):
            print("c0ffee")
    elif "service=api" in text:
        if not os.environ.get("FAKE_NO_API"):
            print("a11ce")
    else:
        print("\n".join(["c0ffee"] + os.environ.get("FAKE_OTHERS", "").split()))
    sys.exit(0)
if cmd == "inspect":
    if "Env" in args[2]:
        print("POSTGRES_USER=earthx\nPOSTGRES_DB=earthx\nPOSTGRES_PASSWORD_FILE=/run/secrets/postgres-password\n")
    elif args[-1] == "a11ce":
        print("registry.invalid/earthx-search@sha256:" + "b" * 64)
    else:
        print("registry.invalid/earthx-postgres@sha256:" + "a" * 64)
    sys.exit(0)
if cmd == "info":
    print(os.environ["FAKE_DOCKER_ROOT"])
    sys.exit(0)
if cmd == "network":
    if args[1] == "create":
        assert "--internal" in args, "the network of the copy reaches nothing outside"
        state["networks"].append(args[-1])
    elif args[1] == "ls":
        print("\n".join(state["networks"]))
    elif args[1] == "rm":
        state["networks"] = [n for n in state["networks"] if n not in args[2:]]
    save()
    sys.exit(0)
if cmd == "rm":
    assert args[1:3] == ["-f", "-v"], "the volume of the copy goes with it"
    state["containers"] = [c for c in state["containers"] if c not in args[3:]]
    save()
    sys.exit(0)
if cmd == "run":
    if "-d" in args:
        name = args[args.index("--name") + 1]
        assert "--network" in args and "POSTGRES_INITDB_ARGS=--data-checksums" in args
        assert "dynamic_shared_memory_type=mmap" in args and not any(a.startswith("--shm-size") for a in args)
        assert "registry.invalid/earthx-postgres@sha256:" + "a" * 64 in args
        state["containers"].append(name)
        save()
        sys.exit(0)
    assert args[-3:] == ["python", "-m", "earthx.catalog.load"] and "PGHOST=" + state["containers"][-1] in args
    assert "registry.invalid/earthx-search@sha256:" + "b" * 64 in args
    print("time load: 1.0 s")
    sys.exit(int(os.environ.get("FAKE_LOAD_EXIT", "0")))
assert cmd == "exec", args
if "-i" not in args:
    sys.exit(1 if os.environ.get("FAKE_NOT_READY") else 0)
# The database of a step: the platform's, or Keycloak's with `-e PGDATABASE=keycloak` (M6-17a).
db = "platform"
if args[4] == "-e":
    assert args[5] == "PGDATABASE=keycloak", args
    db = "keycloak"
    args = args[:4] + args[6:]
target = args[4]
assert args[1:4] == ["-i", "-u", "postgres"] and args[5:7] == ["bash", "-c"] and args[8] == "pg-steps", args
step = args[9]
auth = db == "keycloak"
if step == fail and os.environ.get("FAKE_FAIL_DB", db) == db:
    sys.stderr.write("pg_dump: error: something broke\n")
    sys.exit(1)
if target != "c0ffee":
    assert target in state["containers"], "a step in a container that is not there"
if step == "exists":
    assert args[10:] == ["keycloak"], args
    print(os.environ.get("FAKE_AUTH_DB", "0"))
elif step == "size":
    print("65536" if auth else os.environ.get("FAKE_DB_BYTES", "1048576"))
elif step == "globals":
    sys.stdout.write("CREATE ROLE pgstac_read;\n")
elif step == "dump":
    probe = os.environ.get("FAKE_PROBE_LOCK")
    if probe:
        import subprocess
        held = subprocess.run(["flock", "-n", "-x", os.environ["EARTHX_LOCK"], "true"]).returncode != 0
        open(probe, "w").write("held" if held else "free")
    sys.stderr.write("manifest\tmeta\tsnapshot_time\t2026-12-01T01:15:00Z\n")
    sys.stderr.write("manifest\tmeta\tdatabase_bytes\t%s\n" % ("65536" if auth else "1048576"))
    sys.stderr.write("".join("manifest\t" + line + "\n" for line in (AUTH_COUNTS if auth else COUNTS).splitlines()))
    body = b"PGDMP" + (b"keycloak " if auth else b"") + ("%s\n" % os.environ["FAKE_ROW"]).encode()
    size = int(os.environ.get("FAKE_DUMP_BYTES", "3000"))
    sys.stdout.buffer.write((body * (size // len(body) + 1))[:size])
elif step == "toc":
    data = sys.stdin.buffer.read()
    if not data.startswith(b"PGDMP"):
        sys.stderr.write("pg_restore: error: input file does not appear to be a valid archive\n")
        sys.exit(1)
    print("toc\t%d" % (442 if os.environ.get("FAKE_TOC") is None else int(os.environ["FAKE_TOC"])))
elif step == "restore-globals":
    assert sys.stdin.read() == "CREATE ROLE pgstac_read;\n"
elif step == "restore":
    data = sys.stdin.buffer.read()
    assert data.startswith(b"PGDMPkeycloak " if auth else b"PGDMP") and (auth or b"keycloak" not in data)
    open(os.environ["FAKE_LOG"], "a").write("restored " + ("keycloak " if auth else "") + "into " + target + "\n")
elif step == "count":
    counts = os.environ.get("FAKE_AUTH_COUNTS", AUTH_COUNTS) if auth else os.environ.get("FAKE_COPY_COUNTS", COUNTS)
    sys.stdout.write(counts.replace("\\t", "\t").replace("\\n", "\n"))
elif step == "check":
    code = int(os.environ.get("FAKE_AUTH_CHECK_EXIT" if auth else "FAKE_CHECK_EXIT", "0"))
    print("amcheck\t" + ("ok" if code == 0 else "failed:%d" % code))
    print("checksums\ton")
    sys.exit(code)
elif step == "shm":
    print("shm: dynamic shared memory posix, /dev/shm 3072 MB, maintenance_work_mem 2048 MB")
    sys.exit(int(os.environ.get("FAKE_SHM_EXIT", "0")))
elif step == "reason":
    sys.stdout.write(sys.stdin.read())
elif step == "empty":
    print(os.environ.get("FAKE_AUTH_TABLES", "5") if auth else os.environ.get("FAKE_TABLES", "0"))
else:
    sys.exit(9)
""",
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
positional = [a for i, a in enumerate(args) if not a.startswith("-") and args[i - 1] not in ("-R", "-i", "-o")]
data = open(positional[0], "rb").read() if positional else sys.stdin.buffer.read()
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
root = os.environ["FAKE_BUCKETS"]
if words[0] == "lsf":
    assert "--recursive" in args and "--files-only" in args
    base = os.path.join(root, words[1][len("sicherung:"):])
    for folder, _, files in sorted(os.walk(base)):
        for name in sorted(files):
            print(os.path.relpath(os.path.join(folder, name), base))
    sys.exit(0)
if words[0] != "copyto":
    sys.exit(9)
source, target = words[1], words[2]
if source.startswith("sicherung:"):
    fail = os.environ.get("FAKE_DOWNLOAD_FAIL")
    if fail and fail in source:
        sys.exit(1)
    shutil.copyfile(os.path.join(root, source[len("sicherung:"):]), target)
    sys.exit(0)
assert target.startswith("sicherung:"), target
fail = os.environ.get("FAKE_UPLOAD_FAIL")
if fail and fail in target:
    sys.exit(1)
path = os.path.join(root, target[len("sicherung:"):])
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
        "FAKE_STATE": str(tmp_path / "docker.json"),
        "FAKE_DOCKER_ROOT": str(tmp_path),
    }
    srv.secrets_dir.mkdir(mode=0o700)
    srv.write("backup/s3_access_key", access)
    srv.write("backup/s3_secret_key", secret_key)
    srv.write("backup/age_recipient", recipient)
    srv.write("backup/age_identity", f"# created: 2026-12-01T00:00:00Z\n# public key: {recipient}\n{identity}")
    srv.write("monitoring/backup_heartbeat_url", url)
    srv.write("monitoring/restore_test_heartbeat_url", url + "-restore")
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


@pytest.mark.parametrize(
    "args", [[], ["backup", "now"], ["--help"], ["restore-test", "now"], ["restore", "yesterday"], ["restore", "a", "b"]]
)
def test_wrong_arguments_do_nothing(server: Server, args: list[str]) -> None:
    result = server.run(*args)
    assert result.returncode == 2 and server.log == ""


def test_no_command_that_deletes_or_changes_the_bucket(server: Server) -> None:
    assert server.run("backup").returncode == 0
    source = BACKUP.read_text(encoding="utf-8")
    for word in ("delete", "deletefile", "purge", "rmdir", "rmdirs", "sync", "move", "moveto", "cleanup", "backend"):
        assert not re.search(rf"\bs3 {word}\b", source), word
    assert "--s3-object-lock" not in source and "retention" not in source.lower()


# --- the restore test and the restore after a total loss ----------------------------------------------------------

def _stamp(days_ago: float) -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(time.time() - days_ago * 86400))


@pytest.fixture
def backed_up(server: Server) -> Server:
    """A bucket with complete sets of the last days, made by real runs of `backup` and copied to earlier stamps."""
    assert server.run("backup").returncode == 0
    [first] = server.sets()
    for days in (1, 2, 3):
        shutil.copytree(first, first.parent / _stamp(days))
    newest = first.parent / _stamp(-0.0001)
    first.rename(newest)
    Path(server.env["FAKE_LOG"]).unlink()
    Path(server.env["FAKE_HEARTBEATS"]).unlink()
    return server


def _state(server: Server) -> dict[str, list[str]]:
    return json.loads(Path(server.env["FAKE_STATE"]).read_text(encoding="utf-8"))


def test_a_restore_test_measures_restores_counts_checks_loads_and_removes_the_copy(backed_up: Server) -> None:
    result = backed_up.run("restore-test")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert re.search(r"^rpo: newest set 0 h old, largest gap in 31 days 2[34] h$", out, re.M), out
    assert re.search(r"^sets: 4 complete, 4 in all, oldest 3 days old$", out, re.M), out
    for line in ("image: the postgres of the backup", "count 2 tables, 12 rows in the dump, 12 rows in the copy",
                 "differences 0 (rows 0, missing 0, extra 0)", "amcheck ok checksums on"):
        assert line in out, line
    assert re.search(r"^catalog-load: ok, \d+ s$", out, re.M) and re.search(r"^rto: \d+ s from the download", out, re.M)
    assert "the throwaway container and its network are removed" in out
    assert _state(backed_up) == {"containers": [], "networks": []}
    assert backed_up.heartbeats.count("url = ") == 1 and "-restore" in backed_up.heartbeats
    assert list(backed_up.work.iterdir()) == []
    newest = backed_up.sets()[-1].name
    assert f"restored into earthx-restore-{newest}" in backed_up.log


def test_the_restore_test_runs_the_part_with_pgbackrest_before_the_one_heartbeat(backed_up: Server) -> None:
    """M6-23 plan §7.1: earthx-wal restore-test after the dump's part; with the archive off it says so and passes."""
    result = backed_up.run("restore-test")
    assert result.returncode == 0, result.stderr
    assert "WAL archive off (EARTHX_WAL_ARCHIVE in compose.env); nothing to do" in result.stdout
    assert result.stdout.index("WAL archive off") > result.stdout.index("the throwaway container and its network")


@pytest.mark.parametrize(("code", "beats"), [(0, 1), (1, 0), (4, 0)])
def test_a_failed_part_with_pgbackrest_sends_no_heartbeat(backed_up: Server, tmp_path: Path, code: int, beats: int) -> None:
    wal = tmp_path / "earthx-wal"
    wal.write_text(f"echo \"earthx-wal $*\"\nexit {code}\n", encoding="utf-8")
    result = backed_up.run("restore-test", EARTHX_BACKUP_WAL=str(wal))
    assert "earthx-wal restore-test" in result.stdout
    assert result.returncode == (0 if code == 0 else 1)
    assert backed_up.heartbeats.count("url = ") == beats
    if code:
        assert "restore-test with pgBackRest: FAILED; no heartbeat" in result.stderr
    assert _state(backed_up) == {"containers": [], "networks": []}


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"FAKE_COPY_COUNTS": "count\\tpgstac.items\\t6\\ncount\\tpublic.earthx_listed\\t5\\n"}, "differences 1 (rows 1"),
        ({"FAKE_COPY_COUNTS": "count\\tpgstac.items\\t7\\n"}, "differences 1 (rows 0, missing 1, extra 0)"),
        ({"FAKE_CHECK_EXIT": "2"}, "amcheck failed:2"),
        ({"FAKE_LOAD_EXIT": "1"}, "catalog-load: FAILED"),
    ],
    ids=["a-row-short", "a-table-missing", "amcheck", "catalog-load"],
)
def test_a_failed_restore_test_still_removes_the_copy_and_sends_no_heartbeat(
    backed_up: Server, env: dict[str, str], message: str
) -> None:
    result = backed_up.run("restore-test", **env)
    assert result.returncode == 1
    assert message in result.stdout and "FAILED" in result.stderr
    assert _state(backed_up) == {"containers": [], "networks": []}
    assert backed_up.heartbeats == ""
    assert list(backed_up.work.iterdir()) == []


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"FAKE_NOT_READY": "1"}, "the throwaway postgres did not start"),
        ({"FAKE_FAIL": "restore"}, "restore: the database failed"),
        ({"FAKE_FAIL": "restore-globals"}, "restore: the roles failed"),
        ({"FAKE_DOWNLOAD_FAIL": "db.dump.age"}, "download of db.dump.age.000 failed"),
    ],
    ids=["not-ready", "restore", "roles", "download"],
)
def test_a_restore_test_that_breaks_off_leaves_nothing_behind(
    backed_up: Server, env: dict[str, str], message: str
) -> None:
    result = backed_up.run("restore-test", EARTHX_BACKUP_READY_WAIT="2", **env)
    assert result.returncode == 1 and message in result.stderr
    assert _state(backed_up) == {"containers": [], "networks": []}
    assert list(backed_up.work.iterdir()) == []


def test_the_restore_test_skips_a_set_without_manifest_and_warns_of_an_old_one(backed_up: Server) -> None:
    sets = backed_up.sets()
    incomplete = sets[0].parent / _stamp(-0.001)
    incomplete.mkdir()
    shutil.copy(sets[0] / "globals.sql.age", incomplete / "globals.sql.age")
    shutil.copytree(sets[0], sets[0].parent / _stamp(40))
    result = backed_up.run("restore-test")
    assert result.returncode == 0, result.stderr
    assert f"restore-test {sets[-1].name}" in result.stdout
    assert re.search(r"^sets: 5 complete, 6 in all, oldest 40 days old$", result.stdout, re.M)
    assert "WARNING: a set older than 33 days is still listed" in result.stdout


def test_the_restore_test_removes_a_copy_left_by_an_earlier_run(backed_up: Server) -> None:
    Path(backed_up.env["FAKE_STATE"]).write_text(
        json.dumps({"containers": ["earthx-restore-old"], "networks": ["earthx-restore-old"]}), encoding="utf-8"
    )
    assert backed_up.run("restore-test").returncode == 0
    assert "docker rm -f -v earthx-restore-old" in backed_up.log
    assert _state(backed_up) == {"containers": [], "networks": []}


def test_the_restore_test_needs_the_api_for_the_image_of_catalog_load(backed_up: Server) -> None:
    result = backed_up.run("restore-test", FAKE_NO_API="1")
    assert result.returncode == 1 and "the api container does not run" in result.stderr
    assert " run " not in backed_up.log


def test_the_restore_test_holds_the_lock_shared(backed_up: Server) -> None:
    with _holder(backed_up, "-x"):
        result = backed_up.run("restore-test")
    assert result.returncode == 4 and _state_or_empty(backed_up) == {"containers": [], "networks": []}


def test_a_restore_goes_into_the_postgres_of_the_platform_only_when_it_runs_alone_and_empty(backed_up: Server) -> None:
    result = backed_up.run("restore", FAKE_OTHERS="a11ce")
    assert result.returncode == 1 and "1 other container(s) of project earthx run" in result.stderr
    result = backed_up.run("restore", FAKE_TABLES="31")
    assert result.returncode == 1 and "the database holds 31 table(s); nothing changed" in result.stderr
    assert "restored into" not in backed_up.log
    result = backed_up.run("restore")
    assert result.returncode == 0, result.stderr
    assert "restored into c0ffee" in backed_up.log and "differences 0" in result.stdout
    assert "next the deploy of M6-07" in result.stdout


def test_a_restore_stops_before_anything_when_dev_shm_is_too_small(backed_up: Server) -> None:
    result = backed_up.run("restore", FAKE_SHM_EXIT="1")
    assert result.returncode == 1 and "/dev/shm too small for the index build; nothing changed" in result.stderr
    assert "restored into" not in backed_up.log and "restore-globals" not in backed_up.log


def test_a_restore_of_a_named_set_and_of_one_that_is_not_there(backed_up: Server) -> None:
    older = backed_up.sets()[0].name
    result = backed_up.run("restore", older)
    assert result.returncode == 0 and f"restore {older} into" in result.stdout
    result = backed_up.run("restore", "20200101T000000Z")
    assert result.returncode == 1 and "no complete set 20200101T000000Z" in result.stderr


def test_a_restore_holds_the_lock_alone(backed_up: Server) -> None:
    with _holder(backed_up, "-s"):
        result = backed_up.run("restore")
    assert result.returncode == 4 and "restored into" not in backed_up.log


# --- the database of Keycloak (M6-17a) ------------------------------------------------------------------------------


def test_without_the_database_of_keycloak_the_set_has_no_second_dump(server: Server) -> None:
    assert server.run("backup").returncode == 0
    [backup_set] = server.sets()
    assert not list(backup_set.glob("keycloak.*"))
    manifest = _manifest(server, backup_set)
    assert not [line for line in manifest if line[0].startswith("keycloak:") or line[1].startswith("auth_")]


def test_with_the_database_of_keycloak_its_dump_goes_into_the_same_set_before_the_manifest(server: Server) -> None:
    result = server.run("backup", FAKE_AUTH_DB="1")
    assert result.returncode == 0, result.stderr
    [backup_set] = server.sets()
    assert sorted(p.name for p in backup_set.iterdir()) == [
        "db.dump.age.000", "globals.sql.age", "keycloak.dump.age.000", "manifest.age",
    ]
    assert server.decrypt(backup_set / "keycloak.dump.age.000").startswith(b"PGDMPkeycloak ")
    assert b"keycloak" not in server.decrypt(backup_set / "db.dump.age.000")
    calls = [line for line in server.log.splitlines() if line.startswith("rclone ")]
    targets = [re.search(r"sicherung:\S+/(\S+)", line).group(1) for line in calls]  # type: ignore[union-attr]
    assert targets == ["globals.sql.age", "db.dump.age.000", "keycloak.dump.age.000", "manifest.age"]
    manifest = _manifest(server, backup_set)
    assert ["meta", "auth_parts", "1"] in manifest and ["meta", "auth_toc_entries", "442"] in manifest
    assert ["keycloak:count", "public.user_entity", "3"] in manifest
    assert ["keycloak:meta", "database_bytes", "65536"] in manifest
    assert ["count", "pgstac.items", "7"] in manifest and ["count", "public.realm", "2"] not in manifest
    out = result.stdout
    assert "dump keycloak: " in out and "3 tables, 5 rows" in out and "check keycloak: 442 entries" in out
    assert "upload: 4 objects" in out


def test_a_database_of_keycloak_without_a_table_is_left_out(server: Server) -> None:
    """auth-db created it, but Keycloak never started on it (a release stopped after the step)."""
    result = server.run("backup", FAKE_AUTH_DB="1", FAKE_AUTH_TABLES="0")
    assert result.returncode == 0, result.stderr
    assert "keycloak: no table yet; not in this set" in result.stdout
    [backup_set] = server.sets()
    assert not list(backup_set.glob("keycloak.*"))
    assert not [line for line in _manifest(server, backup_set) if line[0].startswith("keycloak:")]


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"FAKE_FAIL": "dump", "FAKE_FAIL_DB": "keycloak"}, "dump keycloak: pg_dump or age failed"),
        ({"FAKE_FAIL": "toc", "FAKE_FAIL_DB": "keycloak"}, "check keycloak: the dump does not decrypt"),
        ({"FAKE_FAIL": "size", "FAKE_FAIL_DB": "keycloak"}, "size of the database keycloak unknown"),
        ({"FAKE_UPLOAD_FAIL": "keycloak.dump"}, "upload of keycloak.dump.age.000 failed"),
    ],
    ids=["dump", "toc", "size", "upload"],
)
def test_a_failure_of_the_second_dump_leaves_no_complete_set(server: Server, env: dict[str, str], message: str) -> None:
    result = server.run("backup", FAKE_AUTH_DB="1", **env)
    assert result.returncode == 1 and message in result.stderr
    assert not list(server.bucket.rglob("manifest.age"))
    assert server.heartbeats == ""


@pytest.fixture
def backed_up_with_keycloak(server: Server) -> Server:
    """One set with the dump of Keycloak, the newest, after an older one from before M6-17a."""
    assert server.run("backup").returncode == 0
    [old] = server.sets()
    old.rename(old.parent / _stamp(1))
    time.sleep(1.1)
    assert server.run("backup", FAKE_AUTH_DB="1").returncode == 0
    Path(server.env["FAKE_LOG"]).unlink()
    Path(server.env["FAKE_HEARTBEATS"]).unlink()
    return server


def test_a_restore_test_loads_counts_and_checks_the_database_of_keycloak_too(backed_up_with_keycloak: Server) -> None:
    server = backed_up_with_keycloak
    newest = server.sets()[-1].name
    result = server.run("restore-test")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "keycloak: count 3 tables, 5 rows in the dump, 5 rows in the copy" in out
    assert "keycloak: differences 0 (rows 0, missing 0, extra 0)" in out
    assert "keycloak: amcheck ok checksums on" in out
    assert f"restored into earthx-restore-{newest}" in server.log
    assert f"restored keycloak into earthx-restore-{newest}" in server.log
    assert _state(server) == {"containers": [], "networks": []}


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"FAKE_AUTH_COUNTS": "count\\tpublic.realm\\t2\\ncount\\tpublic.user_entity\\t2\\n"
                              "count\\tpublic.user_session\\t0\\n"}, "keycloak: differences 1 (rows 1"),
        ({"FAKE_AUTH_CHECK_EXIT": "2"}, "keycloak: amcheck failed:2"),
    ],
    ids=["counts", "amcheck"],
)
def test_a_restore_test_fails_on_the_database_of_keycloak_alone(
    backed_up_with_keycloak: Server, env: dict[str, str], message: str
) -> None:
    result = backed_up_with_keycloak.run("restore-test", **env)
    assert result.returncode == 1 and message in result.stdout and "FAILED" in result.stderr
    assert backed_up_with_keycloak.heartbeats == ""
    assert _state(backed_up_with_keycloak) == {"containers": [], "networks": []}


def test_a_set_from_before_keycloak_still_passes_the_restore_test(backed_up_with_keycloak: Server) -> None:
    server = backed_up_with_keycloak
    shutil.rmtree(server.sets()[-1])
    result = server.run("restore-test")
    assert result.returncode == 0, result.stderr
    assert "keycloak: not in this set (before M6-17a)" in result.stdout
    assert "restored keycloak" not in server.log


def test_a_set_whose_manifest_names_a_dump_of_keycloak_it_lacks_is_incomplete(backed_up_with_keycloak: Server) -> None:
    server = backed_up_with_keycloak
    newest = server.sets()[-1]
    (newest / "keycloak.dump.age.000").unlink()
    result = server.run("restore-test")
    assert result.returncode == 1 and f"set {newest.name} is incomplete: the dump of keycloak" in result.stderr
    assert "restored" not in server.log


def test_a_restore_brings_back_both_databases_only_into_a_cluster_without_keycloak(
    backed_up_with_keycloak: Server,
) -> None:
    server = backed_up_with_keycloak
    for tables in ("92", "0"):
        result = server.run("restore", FAKE_AUTH_DB="1", FAKE_AUTH_TABLES=tables)
        assert result.returncode == 1 and "the database keycloak exists already" in result.stderr
        assert "nothing changed" in result.stderr and "restored" not in server.log
    result = server.run("restore")
    assert result.returncode == 0, result.stderr
    assert "restored into c0ffee" in server.log and "restored keycloak into c0ffee" in server.log
    assert "keycloak: differences 0" in result.stdout and "auth-db" in result.stdout
    result = server.run("restore", FAKE_AUTH_COUNTS="count\\tpublic.realm\\t1\\n")
    assert result.returncode == 1 and "the counts of keycloak differ from the manifest" in result.stderr


def _state_or_empty(server: Server) -> dict[str, list[str]]:
    path = Path(server.env["FAKE_STATE"])
    return _state(server) if path.exists() else {"containers": [], "networks": []}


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


def test_the_name_of_the_database_goes_to_psql_as_a_variable_never_into_the_sql(tmp_path: Path) -> None:
    bin_dir = tmp_path / "xbin"
    bin_dir.mkdir()
    (bin_dir / "psql").write_text(
        f"#!{sys.executable}\nimport json, sys\nprint(json.dumps([sys.argv[1:], sys.stdin.read()]))\n", encoding="utf-8"
    )
    (bin_dir / "psql").chmod(0o755)
    env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "POSTGRES_USER": "earthx", "POSTGRES_DB": "earthx"}
    result = subprocess.run(["bash", str(PG_STEPS), "exists", "x'; DROP"], capture_output=True, text=True, env=env)
    argv, sql = json.loads(result.stdout)
    assert "name=x'; DROP" in argv and "-c" not in argv
    assert sql.strip() == "SELECT count(*) FROM pg_database WHERE datname = :'name';"
    missing = subprocess.run(["bash", str(PG_STEPS), "exists"], capture_output=True, text=True, env=env)
    assert missing.returncode != 0 and "exists NAME" in missing.stderr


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


def _steps(container: dict[str, str], tmp_path: Path, step: str, stdin: str, **fakes: str) -> subprocess.CompletedProcess[str]:
    """Runs a step of pg-steps.sh with stand-ins that write what they get into files of the test."""
    bin_dir = tmp_path / "cbin"
    for name, body in fakes.items():
        (bin_dir / name).write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    return subprocess.run(["bash", str(PG_STEPS), step], input=stdin, capture_output=True, text=True,
                          env={**container, "OUT": str(tmp_path)}, timeout=30, check=False)


def test_the_roles_go_in_without_the_superuser_of_the_image_and_without_granted_by(
    container: dict[str, str], tmp_path: Path
) -> None:
    globals_sql = (
        "CREATE ROLE earthx;\nALTER ROLE earthx WITH SUPERUSER;\nCREATE ROLE pgstac_read;\n"
        "CREATE ROLE \"earthx\";\nGRANT pgstac_admin TO earthx WITH INHERIT TRUE GRANTED BY postgres;\n"
    )
    result = _steps(container, tmp_path, "restore-globals", globals_sql, psql='echo "$*" > "$OUT/args"; cat > "$OUT/sql"\n')
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "sql").read_text(encoding="utf-8").splitlines() == [
        "ALTER ROLE earthx WITH SUPERUSER;", "CREATE ROLE pgstac_read;",
        "GRANT pgstac_admin TO earthx WITH INHERIT TRUE;",
    ]
    args = (tmp_path / "args").read_text(encoding="utf-8")
    assert "ON_ERROR_STOP=1" in args and "VERBOSITY=sqlstate" in args and "-d postgres" in args


SCRIPT_OF_A_DUMP = """SET statement_timeout = 0;
SELECT pg_catalog.set_config('search_path', '', false);
DROP DATABASE IF EXISTS earthx;
CREATE DATABASE earthx WITH TEMPLATE = template0;
\\connect earthx
SELECT pg_catalog.set_config('search_path', '', false);
CREATE TABLE pgstac.collections (geometry public.geometry GENERATED ALWAYS AS (pgstac.collection_geom(content)) STORED);
COPY public.notes (v) FROM stdin;
SELECT pg_catalog.set_config('search_path', '', false);
\\.
"""


def test_the_restore_sets_the_search_path_of_pgstac_before_the_data_and_never_in_it(
    container: dict[str, str], tmp_path: Path
) -> None:
    pg_restore = f'echo "$*" > "$OUT/restore-args"; cat > /dev/null; cat <<\'EOF\'\n{SCRIPT_OF_A_DUMP}EOF\n'
    result = _steps(container, tmp_path, "restore", "PGDMP", pg_restore=pg_restore, psql='cat > "$OUT/sql"\n')
    assert result.returncode == 0, result.stderr
    lines = (tmp_path / "sql").read_text(encoding="utf-8").splitlines()
    pgstac = "SELECT pg_catalog.set_config('search_path', 'pgstac, public', false);"
    assert [i for i, line in enumerate(lines) if line == pgstac] == [1, 5]
    assert lines[8] == "SELECT pg_catalog.set_config('search_path', '', false);", "a row of data stays as it is"
    assert (tmp_path / "restore-args").read_text(encoding="utf-8").split() == [
        "-f", "-", "--clean", "--if-exists", "--create"]


def test_a_restore_without_the_line_to_set_fails(container: dict[str, str], tmp_path: Path) -> None:
    pg_restore = "cat > /dev/null; echo 'CREATE TABLE x (a int);'\n"
    result = _steps(container, tmp_path, "restore", "PGDMP", pg_restore=pg_restore, psql='cat > /dev/null\n')
    assert result.returncode != 0


@pytest.mark.parametrize(
    ("line", "state", "words", "object_"),
    [
        (7, "42883", "undefined function", "Name: collections; Type: TABLE; Schema: pgstac"),
        (9, "53100", "insufficient resources: disk full", "Data for Name: notes; Type: TABLE DATA; Schema: public"),
        (2, "58P01", "system error: undefined file (an extension not in the image?)", "before the first object"),
    ],
)
def test_a_failing_restore_names_sqlstate_class_and_object_but_no_value(
    container: dict[str, str], tmp_path: Path, line: int, state: str, words: str, object_: str
) -> None:
    script = SCRIPT_OF_A_DUMP.replace(
        "CREATE TABLE pgstac.collections", "-- Name: collections; Type: TABLE; Schema: pgstac; Owner: earthx\nCREATE TABLE pgstac.collections"
    ).replace("COPY public.notes", "-- Data for Name: notes; Type: TABLE DATA; Schema: public; Owner: earthx\nCOPY public.notes")
    pg_restore = f"cat > /dev/null; cat <<'EOF'\n{script}EOF\n"
    psql = f'cat > /dev/null; echo "psql:<stdin>:{line}: ERROR:  {state}" >&2; exit 3\n'
    result = _steps(container, tmp_path, "restore", "PGDMP", pg_restore=pg_restore, psql=psql)
    assert result.returncode == 3
    lines = result.stdout.splitlines()
    assert f"restore: database failed with SQLSTATE {state} ({words}), line {line} of the script" in lines
    assert f"restore: object {object_}" in lines
    assert "earthx" not in result.stdout, "no owner"


def test_a_restore_that_loses_its_server_says_where_it_was(container: dict[str, str], tmp_path: Path) -> None:
    pg_restore = f"cat > /dev/null; cat <<'EOF'\n{SCRIPT_OF_A_DUMP}EOF\n"
    psql = 'cat > /dev/null; echo "psql:<stdin>:6: server closed the connection unexpectedly" >&2; exit 2\n'
    result = _steps(container, tmp_path, "restore", "PGDMP", pg_restore=pg_restore, psql=psql)
    assert result.returncode == 2
    assert "restore: database failed (exit 2) without SQLSTATE: psql:<stdin>:6: server closed" in result.stdout


def test_failing_roles_name_their_sqlstate(container: dict[str, str], tmp_path: Path) -> None:
    psql = 'cat > /dev/null; echo "psql:<stdin>:3: ERROR:  42501" >&2; exit 3\n'
    result = _steps(container, tmp_path, "restore-globals", "CREATE ROLE x;\n", psql=psql)
    assert result.returncode == 3
    assert "restore: roles failed with SQLSTATE 42501 (insufficient privilege), line 3 of the script" in result.stdout


def test_the_comparison_reports_numbers_only(tmp_path: Path) -> None:
    want, got = tmp_path / "want", tmp_path / "got"
    want.write_text("a.secret_table\t5\nb.t\t3\nc.t\t1\n", encoding="utf-8")
    got.write_text("a.secret_table\t5\nb.t\t2\nd.t\t9\n", encoding="utf-8")
    result = subprocess.run(["bash", str(PG_STEPS), "compare", str(want), str(got)], capture_output=True, text=True,
                            env={"PATH": os.environ["PATH"], "PGUSER": "-", "PGDATABASE": "-"}, check=False)
    assert result.returncode == 1
    assert result.stdout.splitlines() == [
        "count\t3 tables, 9 rows in the dump, 16 rows in the copy",
        "differences\t3 (rows 1, missing 1, extra 1)",
    ]
    assert "secret_table" not in result.stdout + result.stderr


def test_a_failure_of_dynamic_shared_memory_names_dev_shm_not_the_disk(container: dict[str, str]) -> None:
    line = ('restore: server: 2026-12-02 11:34:55.581 UTC [48] ERROR:  could not resize shared memory segment '
            '"/PostgreSQL.688202644" to 533762240 bytes: No space left on device\n')
    result = subprocess.run(["bash", str(PG_STEPS), "reason"], input=line, capture_output=True, text=True,
                            env={**container, "PGDATA": "/"}, check=False)
    lines = result.stdout.splitlines()
    assert lines[0] == line.strip()
    assert re.fullmatch(r"restore: /dev/shm holds \d+ MB; a dynamic shared memory segment of 509 MB did not fit", lines[1])
    assert not any("free where the cluster lies" in x for x in lines)


def test_a_full_disk_names_the_free_space_of_the_cluster(container: dict[str, str]) -> None:
    line = 'restore: server: … PANIC:  could not write to file "pg_wal/xlogtemp.122": No space left on device\n'
    result = subprocess.run(["bash", str(PG_STEPS), "reason"], input=line, capture_output=True, text=True,
                            env={**container, "PGDATA": "/"}, check=False)
    assert re.fullmatch(r"restore: \d+ MB free where the cluster lies", result.stdout.splitlines()[1])


def test_both_copies_take_their_settings_from_one_place() -> None:
    options = subprocess.run(["bash", str(PG_STEPS), "copy-options"], capture_output=True, text=True, check=True,
                             env={"PATH": os.environ["PATH"], "PGUSER": "-", "PGDATABASE": "-"}).stdout.split()
    assert "dynamic_shared_memory_type=mmap" in options and "maintenance_work_mem=1GB" in options
    backup = BACKUP.read_text(encoding="utf-8")
    assert 'bash "$PG_STEPS" copy-options' in backup and '"${copy_options[@]}"' in backup
    assert not re.search(r"^[^#]*--shm-size", backup, re.M)
    assert '-o "-c listen_addresses=\'\' -k $sock $COPY_OPTIONS"' in PG_STEPS.read_text(encoding="utf-8")


# A parallel build of an HNSW index takes one segment of dynamic shared memory of about maintenance_work_mem, which
# Docker's /dev/shm of 64 MB does not hold [M, plan §4c]. The real build, in the image of the platform's postgres
# (CI builds it as earthx-postgres:ci), so this fails here and not first with real data.
POSTGRES_IMAGE = os.environ.get("EARTHX_TEST_POSTGRES_IMAGE", "earthx-postgres:ci")
INDEX_BUILD = r"""
set -eu
d=/tmp/copy
mkdir -p "$d" && chown postgres "$d"
gosu postgres initdb -D "$d/data" -U t >/dev/null 2>&1
gosu postgres pg_ctl -D "$d/data" -l "$d/log" -w start -o "-c listen_addresses='' -k $d $1" >/dev/null
gosu postgres psql -X -q -h "$d" -U t -d postgres -v ON_ERROR_STOP=1 -v VERBOSITY=terse \
  -c "CREATE EXTENSION vector" -c "CREATE TABLE v (e vector(64))" \
  -c "INSERT INTO v SELECT (SELECT array_agg(random())::vector FROM generate_series(1, 64) WHERE g > 0) FROM generate_series(1, 20000) g" \
  -c "SET maintenance_work_mem = '256MB'" -c "SET max_parallel_maintenance_workers = 2" \
  -c "SET min_parallel_table_scan_size = 0" -c "CREATE INDEX ON v USING hnsw (e vector_cosine_ops)"
"""


def _postgres_image() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "image", "inspect", POSTGRES_IMAGE], capture_output=True, check=False).returncode == 0


def _build_index(options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "run", "--rm", "--shm-size", "64m", "--network", "none", "--entrypoint", "bash", POSTGRES_IMAGE,
         "-c", INDEX_BUILD, "build", options],
        capture_output=True, text=True, timeout=300, check=False,
    )


@pytest.mark.skipif(not _postgres_image(), reason=f"needs docker and the image {POSTGRES_IMAGE}")
def test_the_copy_builds_an_index_whose_segment_is_bigger_than_dev_shm() -> None:
    options = subprocess.run(["bash", str(PG_STEPS), "copy-options"], capture_output=True, text=True, check=True,
                             env={"PATH": os.environ["PATH"], "PGUSER": "-", "PGDATABASE": "-"}).stdout.strip()
    with_mmap = _build_index(options)
    assert with_mmap.returncode == 0, with_mmap.stderr
    # The control: without mmap the same build hits the 64 MB of /dev/shm, so the case above is a real one.
    posix = _build_index(options.replace("-c dynamic_shared_memory_type=mmap", ""))
    assert posix.returncode != 0
    assert "could not resize shared memory segment" in posix.stderr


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



# --- commands of the operations manual that use the restore -------------------------------------------------------

MANUAL = REPO / "docs" / "betrieb.md"


def _code_blocks(text: str) -> list[str]:
    return re.findall(r"```bash\n(.*?)```", text, re.S)


def test_the_rollback_from_a_dump_of_a_release_restores_through_pg_steps() -> None:
    """docs/betrieb.md §4.1, step 3 of the rollback (M6-07): the dump release.sh wrote goes in through pg-steps.sh
    restore, whose search path does not hang on postgis_topology (plan §3a), under the exclusive lock."""
    manual = MANUAL.read_text(encoding="utf-8")
    step = manual[manual.index("3. letzter Rückweg: der Dump von vor der Migration"):]
    block = _code_blocks(step)[0]
    installed = re.search(r"put (/usr/local/lib/earthx/\S+) 0644 <\"\$HERE/backup/pg-steps.sh\"", SETUP.read_text(encoding="utf-8"))
    assert installed, "setup.sh installs pg-steps.sh"
    assert f'bash -c "$(cat {installed.group(1)})" pg-steps restore < /var/lib/earthx/release/dumps/<datei>.dump' in block
    assert "dc exec -T -u postgres postgres" in block and "dc stop api tiler worker harvester" in block
    assert block.splitlines()[1].strip() == "flock -x /run/lock/earthx.lock bash -c '"
    inner = re.search(r"bash -c '\n(.*?)'\n", block, re.S).group(1)  # type: ignore[union-attr]
    syntax = subprocess.run(["bash", "-n", "-c", inner.replace("<datei>", "datei")], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr


def test_no_command_of_the_manual_restores_with_pg_restore_alone() -> None:
    # pg_restore alone empties the search path and only gets through pgstac by a side effect of postgis_topology.
    for block in _code_blocks(MANUAL.read_text(encoding="utf-8")):
        for line in block.splitlines():
            assert not re.search(r"\bpg_restore\b(?!.*-f -)", line), line


# --- the probes of the bucket (docs/betrieb.md §10.3) ----------------------------------------------------------------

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
    rules = [{"NoncurrentVersionExpiration": {}}, {"Expiration": {"ExpiredObjectDeleteMarker": True}}]
    if os.environ.get("FAKE_ABORT_RULE"):
        rules.append({"AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}})
    print(json.dumps({"Rules": rules}))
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
    if opt("--version-id") is None and os.path.exists(os.path.join(store, key.replace("/", "_") + ".marker")):
        sys.stderr.write("An error occurred (NoSuchKey) when calling the GetObject operation\n")
        sys.exit(254)
    open(args[-1], "wb").write(open(os.path.join(store, key.replace("/", "_")), "rb").read())
elif who == "app" and op == "delete-object" and opt("--version-id") is not None:
    if not os.environ.get("FAKE_VERSION_DELETE"):
        denied()
elif who == "app" and op == "delete-object" and "delete-object" in may:
    if not os.environ.get("FAKE_DELETE_REMOVES"):
        open(os.path.join(store, opt("--key").replace("/", "_") + ".marker"), "w").write("")
elif who == "app" and op == "create-multipart-upload" and op in may:
    print("upload-1")
elif who == "app" and op == "upload-part" and op in may:
    if opt("--content-md5") is None:
        denied()
    print(json.dumps('"etag-1"'))
elif who == "app" and op == "complete-multipart-upload" and op in may:
    assert '"PartNumber": 1' in open(opt("--multipart-upload")[len("file://"):]).read()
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


def _probe(tmp_path: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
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
        ["bash", str(PROBE), *args],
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


WAL_MAY = "delete-object,create-multipart-upload,upload-part,complete-multipart-upload,list-object-versions"


def test_the_wal_probes_pass_when_the_key_also_deletes_without_a_version(tmp_path: Path) -> None:
    """M6-23 §4.2: expire deletes without a version, which under the lock only sets a delete marker."""
    result = _probe(tmp_path, "--wal", FAKE_APP_MAY=WAL_MAY, FAKE_ABORT_RULE="1")
    assert result.returncode == 0, result.stdout
    lines = result.stdout.splitlines()
    assert not [line for line in lines if line.startswith("FAIL")]
    for want in ("ok    lifecycle: old versions, orphaned delete markers, incomplete uploads",
                 "ok    upload in parts with Content-MD5 by earthx-wal",
                 "ok    DELETE without a version by earthx-wal sets a delete marker; the old version is readable",
                 "ok    LIST of versions by earthx-wal", "ok    DELETE of the version: refused for earthx-wal",
                 "ok    O-S1: no bypass in COMPLIANCE"):
        assert want in lines, want
    assert not [line for line in lines if "DELETE (delete marker)" in line]


@pytest.mark.parametrize(
    ("env", "failure"),
    [
        ({"FAKE_ABORT_RULE": ""}, "FAIL  lifecycle: old versions, orphaned delete markers, incomplete uploads"),
        ({"FAKE_APP_MAY": WAL_MAY.replace("delete-object,", "")}, "FAIL  DELETE without a version by earthx-wal"),
        ({"FAKE_DELETE_REMOVES": "1"}, "FAIL  DELETE without a version: the object is still current"),
        ({"FAKE_APP_MAY": WAL_MAY.replace(",upload-part", "")}, "FAIL  upload in parts with Content-MD5 by earthx-wal"),
        ({"FAKE_APP_MAY": WAL_MAY.replace(",list-object-versions", "")}, "FAIL  LIST of versions by earthx-wal"),
        ({"FAKE_VERSION_DELETE": "1"}, "FAIL  DELETE of the version: allowed for earthx-wal"),
    ],
    ids=["no-abort-rule", "no-delete", "delete-removes", "no-parts", "no-versions", "version-delete"],
)
def test_a_wal_probe_that_does_not_hold_fails(tmp_path: Path, env: dict[str, str], failure: str) -> None:
    env = {"FAKE_APP_MAY": WAL_MAY, "FAKE_ABORT_RULE": "1", **env}
    if not env["FAKE_ABORT_RULE"]:
        del env["FAKE_ABORT_RULE"]
    result = _probe(tmp_path, "--wal", **env)
    assert result.returncode == 1
    assert failure in result.stdout.splitlines()


def test_the_probe_refuses_another_argument(tmp_path: Path) -> None:
    result = _probe(tmp_path, "--wall")
    assert result.returncode == 2 and "usage: bash probe-bucket.sh [--wal]" in result.stderr
