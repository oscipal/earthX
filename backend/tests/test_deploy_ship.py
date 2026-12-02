"""The SSH call of the workflow (M6-07, `deploy/ship.sh`; docs/plans/m6/m6-07-deployment.md §3.2).

A stand-in for `ssh` in front of `PATH` writes its arguments, the mode of the key file and both files' contents to a
log and ends with the exit code the test asks for. No network, no server.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "deploy" / "ship.sh"
IMAGES = ("postgres", "app", "worker", "search", "frontend")
HOST = "deploy-target.invalid"  # .invalid never resolves (RFC 2606)
KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAA-of-the-test\n-----END OPENSSH PRIVATE KEY-----"
KNOWN = "earthx-prod ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOfTheTestOnly0123456789abcdefABCDEF"

SSH_STUB = r"""#!PYTHON
import json, os, sys
args = sys.argv[1:]
key = args[args.index("-i") + 1]
known = next(a.split("=", 1)[1] for a in args if a.startswith("UserKnownHostsFile="))
entry = {
    "args": args,
    "key_mode": oct(os.stat(key).st_mode & 0o777),
    "dir_mode": oct(os.stat(os.path.dirname(key)).st_mode & 0o777),
    "key": open(key).read(),
    "known": open(known).read(),
}
with open(os.environ["FAKE_LOG"], "w") as log:
    json.dump(entry, log)
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
"""


def ref(name: str) -> str:
    return f"ghcr.io/owner/earthx-{name}@sha256:{hashlib.sha256(name.encode()).hexdigest()}"


@pytest.fixture
def stub(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    ssh = bin_dir / "ssh"
    ssh.write_text(SSH_STUB.replace("#!PYTHON", f"#!{sys.executable}"), encoding="utf-8")
    ssh.chmod(0o755)
    return tmp_path


def values() -> dict[str, str]:
    return {
        "DEPLOY_SSH_KEY": KEY,
        "DEPLOY_HOST": HOST,
        "DEPLOY_KNOWN_HOST": KNOWN,
        "RELEASE_COMMIT": "c" * 40,
        **{f"IMAGE_{name.upper()}": ref(name) for name in IMAGES},
    }


def ship(tmp: Path, exit_code: int = 0, **changes: str | None) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": f"{tmp / 'bin'}:{os.environ['PATH']}",
        "LANG": "C.UTF-8",
        "TMPDIR": str(tmp),
        "FAKE_LOG": str(tmp / "ssh.json"),
        "FAKE_EXIT": str(exit_code),
    }
    for name, value in {**values(), **changes}.items():
        if value is not None:
            env[name] = value
    result = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=env, check=False)
    output = result.stdout + result.stderr
    assert HOST not in output and "of-the-test" not in output and "OfTheTestOnly" not in output, output
    return result


def call(tmp: Path) -> dict:
    return json.loads((tmp / "ssh.json").read_text(encoding="utf-8"))


def test_ssh_gets_the_options_and_exactly_the_words_of_release_sh(stub: Path) -> None:
    result = ship(stub)
    assert result.returncode == 0
    args = call(stub)["args"]
    destination = args.index(f"earthx@{HOST}")
    assert args[destination + 1 :] == ["deploy", "c" * 40, *(ref(name) for name in IMAGES)]
    options = [args[i + 1] for i, arg in enumerate(args[:destination]) if arg == "-o"]
    for option in (
        "IdentitiesOnly=yes",
        "BatchMode=yes",
        "StrictHostKeyChecking=yes",
        "GlobalKnownHostsFile=/dev/null",
        "HostKeyAlias=earthx-prod",
        "LogLevel=ERROR",
    ):
        assert option in options
    assert args[args.index("-F") + 1] == "/dev/null"
    assert "-n" in args[:destination], "ssh must not pass the runner's stdin on"
    assert "-v" not in args


def test_key_and_host_key_lie_in_a_private_directory_that_is_gone_afterwards(stub: Path) -> None:
    ship(stub)
    entry = call(stub)
    assert entry["key_mode"] == "0o600" and entry["dir_mode"] == "0o700"
    assert entry["key"] == KEY + "\n" and entry["known"] == KNOWN + "\n"
    assert not [p for p in stub.iterdir() if p.name.startswith("tmp")]


@pytest.mark.parametrize("code", [1, 2, 3, 4, 64, 255])
def test_the_exit_code_of_release_sh_comes_through(stub: Path, code: int) -> None:
    result = ship(stub, exit_code=code)
    assert result.returncode == code
    assert result.stdout.startswith("ship: ")


@pytest.mark.parametrize(
    "changes",
    [
        {"DEPLOY_SSH_KEY": None},
        {"DEPLOY_HOST": ""},
        {"DEPLOY_KNOWN_HOST": None},
        {"RELEASE_COMMIT": "main"},
        {"RELEASE_COMMIT": "c" * 39},
        {"IMAGE_APP": "ghcr.io/owner/earthx-app:latest"},
        {"IMAGE_SEARCH": ref("app")},
        {"IMAGE_WORKER": None},
        {"IMAGE_WORKER": ref("app")},
        {"IMAGE_FRONTEND": ref("frontend") + " status"},
        {"DEPLOY_HOST": "server; id"},
        {"DEPLOY_HOST": "-oProxyCommand=id"},
        {"DEPLOY_KNOWN_HOST": f"{HOST} ssh-ed25519 AAAA"},
        {"DEPLOY_KNOWN_HOST": KNOWN + "\nearthx-prod ssh-ed25519 BBBB"},
    ],
)
def test_wrong_values_stop_before_ssh(stub: Path, changes: dict[str, str | None]) -> None:
    result = ship(stub, **changes)
    assert result.returncode == 64
    assert not (stub / "ssh.json").exists()
    name = next(iter(changes))
    assert name in result.stderr
