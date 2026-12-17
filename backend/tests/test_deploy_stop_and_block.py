"""The immediate stop and the blocked networks on the server (M6-31; docs/plans/m6/m6-31-sofortstopp-sperre.md §2.1,
§2.3; docs/betrieb.md §16): ``earthx-harvest stop|resume|status``, the chain EARTHX-NETBLOCK of ``docker-user.sh`` in a
throwaway network namespace (``unshare -rn``), and ``earthx-block``. Networks here are the documentation networks of
RFC 5737; nothing touches the firewall of the machine that runs the tests.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
SETUP = DEPLOY / "setup.sh"
DOCKER_USER = DEPLOY / "firewall" / "docker-user.sh"
NETBLOCK = DEPLOY / "firewall" / "netblock.sh"
HARVEST_STOP = DEPLOY / "harvest-stop.sh"
DOCKERS_JUMP = "for t in iptables ip6tables; do $t -N DOCKER-USER; $t -A FORWARD -j DOCKER-USER; done; "
SYSTEM_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"


# --- earthx-harvest ---------------------------------------------------------------------------------------------------


class Stop:
    def __init__(self, tmp_path: Path) -> None:
        self.folder = tmp_path / "stopp"
        self.folder.mkdir()
        self.file = self.folder / "harvest"
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        # docker ps: the names of the containers, as the scenario file holds them; logger: nothing.
        self.names = tmp_path / "names"
        (bin_dir / "docker").write_text('#!/bin/sh\n[ -r "$NAMES" ] || exit 1\ncat "$NAMES"\n')
        (bin_dir / "logger").write_text("#!/bin/sh\nexit 0\n")
        for tool in bin_dir.iterdir():
            tool.chmod(0o755)
        self.env = {"PATH": f"{bin_dir}:{SYSTEM_PATH}", "EARTHX_HARVEST_STOP": str(self.file), "NAMES": str(self.names)}

    def __call__(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(HARVEST_STOP), *args], env=self.env, capture_output=True, text=True,
                              timeout=30)


@pytest.fixture
def stop(tmp_path: Path) -> Stop:
    return Stop(tmp_path)


def test_stop_sets_an_empty_file_and_resume_takes_it_away(stop: Stop) -> None:
    result = stop("stop")
    assert result.returncode == 0, result.stderr
    assert "Sofortstopp gesetzt" in result.stdout
    assert stop.file.is_file() and stop.file.read_bytes() == b""
    assert stop.file.stat().st_mode & 0o777 == 0o644
    again = stop("stop")
    assert again.returncode == 0 and "schon gesetzt" in again.stdout
    lifted = stop("resume")
    assert lifted.returncode == 0 and "geloest" in lifted.stdout
    assert not stop.file.exists()
    assert stop("resume").stdout == "Sofortstopp war nicht gesetzt.\n"


def test_status_names_the_time_and_counts_the_steps_of_a_harvest_run(stop: Stop) -> None:
    stop.names.write_text("earthx-harvest-linkcheck-run-0a1b2c\nearthx-harvest-run-3d4e5f\nearthx-api-run-6a7b8c\n")
    before = stop("status")
    assert before.returncode == 0
    assert before.stdout.splitlines() == ["Sofortstopp nicht gesetzt.", "Laufende Schritte eines Harvest-Laufs: 2"]
    stop("stop")
    after = stop("status").stdout.splitlines()
    assert re.fullmatch(r"Sofortstopp gesetzt seit \d{4}-\d\d-\d\d \d\d:\d\d UTC\.", after[0])
    stop.names.unlink()
    assert stop("status").stdout.splitlines()[-1] == "Laufende Schritte eines Harvest-Laufs: nicht lesbar (Docker)"


def test_a_dangling_link_counts_as_set_and_is_never_written_through(stop: Stop, tmp_path: Path) -> None:
    target = tmp_path / "elsewhere"
    stop.file.symlink_to(target)
    assert stop("status").stdout.startswith("Sofortstopp gesetzt seit ?.")
    refused = stop("stop")
    assert refused.returncode == 1 and "no plain file" in refused.stderr
    assert not target.exists()
    assert stop("resume").returncode == 0 and not stop.file.is_symlink()


def test_without_the_folder_stop_fails_and_says_how(stop: Stop) -> None:
    shutil.rmtree(stop.folder)
    result = stop("stop")
    assert result.returncode == 1 and "sudo earthx-harvest stop" in result.stderr


@pytest.mark.parametrize("args", [[], ["halt"], ["stop", "now"]])
def test_wrong_arguments_change_nothing(stop: Stop, args: list[str]) -> None:
    result = stop(*args)
    assert result.returncode == 2 and "earthx-harvest stop | resume | status" in result.stderr
    assert not stop.file.exists()


# --- EARTHX-NETBLOCK in docker-user.sh ----------------------------------------------------------------------------------


class Firewall:
    """docker-user.sh and earthx-block in a network namespace, with the list and the status files under tmp_path."""

    def __init__(self, tmp_path: Path) -> None:
        self.dir = tmp_path
        self.nets = tmp_path / "blocked-nets"
        self.status = tmp_path / "netblock"
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        (bin_dir / "logger").write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>"$JOURNAL"\n')
        # earthx-block calls the installed earthx-docker-user; here the script of the repository with the same files.
        (bin_dir / "earthx-docker-user").write_text(f'#!/bin/sh\nexec bash "{DOCKER_USER}" "$@"\n')
        for tool in bin_dir.iterdir():
            tool.chmod(0o755)
        self.journal = tmp_path / "journal"
        self.env = {
            "PATH": f"{bin_dir}:{SYSTEM_PATH}", "SCRIPT": str(DOCKER_USER), "BLOCK": str(NETBLOCK),
            "EARTHX_DOCKER_USER": str(bin_dir / "earthx-docker-user"), "EARTHX_BLOCKED_NETS": str(self.nets),
            "EARTHX_NETBLOCK_STATUS": str(self.status), "EARTHX_AUTH_SETTINGS": "/nonexistent",
            "EARTHX_AUTH_RESOLV": "/nonexistent", "EARTHX_AUTH_RESOLV_UPSTREAM": "/nonexistent",
            "EARTHX_AUTH_STATUS": str(tmp_path / "auth"), "JOURNAL": str(self.journal),
        }

    def run(self, script: str) -> subprocess.CompletedProcess[str]:
        if not shutil.which("unshare") or not shutil.which("iptables"):
            pytest.skip("unshare or iptables is not installed")
        probe = subprocess.run(["unshare", "-rn", "iptables", "-w", "-n", "-L", "FORWARD"], capture_output=True)
        if probe.returncode != 0:
            pytest.skip("no network namespace without root here")
        return subprocess.run(["unshare", "-rn", "bash", "-c", DOCKERS_JUMP + script], capture_output=True, text=True,
                              env=self.env, timeout=60)


@pytest.fixture
def firewall(tmp_path: Path) -> Firewall:
    return Firewall(tmp_path)


def _blocked(listing: str) -> list[str]:
    return sorted(re.findall(r"^-A EARTHX-NETBLOCK -d (\S+) -j EARTHX-NETBLOCK-REJECT$", listing, re.MULTILINE))


def test_the_chain_comes_first_for_every_container_and_for_ipv4_only(firewall: Firewall) -> None:
    run = firewall.run('bash "$SCRIPT" >/dev/null && iptables -S DOCKER-USER && echo == && ip6tables -S DOCKER-USER '
                       '&& echo == && iptables -S EARTHX-NETBLOCK-REJECT')
    assert run.returncode == 0, run.stderr
    v4, v6, reject = (part.strip().splitlines() for part in run.stdout.split("=="))
    assert v4[1:4] == [
        "-A DOCKER-USER -i docker0 -j EARTHX-NETBLOCK",
        "-A DOCKER-USER -i br-+ -j EARTHX-NETBLOCK",
        "-A DOCKER-USER -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN",
    ], "before the established connections, so a connection under way ends too"
    assert not any("NETBLOCK" in line for line in v6)
    assert reject[1:] == [
        '-A EARTHX-NETBLOCK-REJECT -m limit --limit 6/min -j LOG --log-prefix "earthx-netblock: "',
        "-A EARTHX-NETBLOCK-REJECT -j REJECT --reject-with icmp-admin-prohibited",
    ]
    assert firewall.status.read_text() == "nets=0\ninvalid=0\n"


def test_only_good_lines_of_the_list_are_applied_and_counted(firewall: Firewall) -> None:
    firewall.nets.write_text(
        "# blocked\n192.0.2.0/24  # a comment\r\n198.51.100.7/32\n192.0.2.0/24\n\n"
        "203.0.113.5/24\n2001:db8::/32\n10.0.0.0/8\n198.51.100.0/4\n0.0.0.0/0\n256.1.1.0/24\n198.051.100.0/24\nfoo\n"
    )
    run = firewall.run('bash "$SCRIPT" && iptables -S EARTHX-NETBLOCK')
    assert run.returncode == 0, run.stderr
    assert _blocked(run.stdout) == ["192.0.2.0/24", "198.51.100.7/32"]
    assert firewall.status.read_text() == "nets=2\ninvalid=8\n"
    assert "EARTHX-NETBLOCK blocks 2 networks; 8 lines of the file not applied" in run.stdout
    for net in ("192.0.2", "198.51.100", "203.0.113", "2001:db8"):
        assert net not in run.stderr


def test_a_second_run_gives_the_same_chain_and_a_missing_list_blocks_nothing(firewall: Firewall) -> None:
    firewall.nets.write_text("192.0.2.0/24\n")
    run = firewall.run('bash "$SCRIPT" >/dev/null && iptables -S && echo == && bash "$SCRIPT" >/dev/null && '
                       'iptables -S && echo == && rm "$EARTHX_BLOCKED_NETS" && bash "$SCRIPT" >/dev/null && '
                       'iptables -S EARTHX-NETBLOCK')
    assert run.returncode == 0, run.stderr
    first, second, after = (part.strip() for part in run.stdout.split("=="))
    assert first == second
    assert _blocked(after) == []


def test_at_most_256_networks_and_the_rest_are_counted(firewall: Firewall) -> None:
    firewall.nets.write_text("".join(f"198.51.{i // 256}.{i % 256}/32\n" for i in range(300)))
    run = firewall.run('bash "$SCRIPT" >/dev/null && iptables -S EARTHX-NETBLOCK | grep -c REJECT')
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "256"
    assert firewall.status.read_text() == "nets=256\ninvalid=44\n"


def test_nets_follows_the_list_new_ones_first_and_leaves_the_rest_alone(firewall: Firewall) -> None:
    firewall.nets.write_text("192.0.2.0/24\n198.51.100.0/24\n")
    script = (
        'bash "$SCRIPT" >/dev/null && iptables -S > "$EARTHX_NETBLOCK_STATUS.before" && '
        'printf "198.51.100.0/24\\n203.0.113.0/24\\n" > "$EARTHX_BLOCKED_NETS" && '
        'bash -x "$SCRIPT" --nets 2>&1 >/dev/null | grep -E "iptables -w -[ID] EARTHX-NETBLOCK"; '
        'echo == && iptables -S EARTHX-NETBLOCK && echo == && iptables -S | grep -v EARTHX-NETBLOCK'
    )
    run = firewall.run(script)
    order, chain, rest = run.stdout.split("==")
    assert [line.split()[3] for line in order.strip().splitlines()] == ["-I", "-D"], "the new block before the old goes"
    assert _blocked(chain) == ["198.51.100.0/24", "203.0.113.0/24"]
    before = [line for line in (firewall.dir / "netblock.before").read_text().splitlines() if "EARTHX-NETBLOCK" not in line]
    assert rest.strip().splitlines() == before
    assert firewall.status.read_text() == "nets=2\ninvalid=0\n"


def test_nets_needs_the_chain_docker_user_sets(firewall: Firewall) -> None:
    run = firewall.run('bash "$SCRIPT" --nets')
    assert run.returncode == 1 and "EARTHX-NETBLOCK is missing" in run.stderr


@pytest.mark.parametrize(
    ("net", "reason"),
    [
        ("192.0.2.0/24", ""),
        ("192.0.2.5/24", "host bits are set; the network is 192.0.2.0/24"),
        ("192.0.2.0/7", "the prefix lies outside /8 to /32 (for everything: earthx-harvest stop)"),
        ("192.0.2.0", "no IPv4 network in CIDR (a.b.c.d/n)"),
        ("2001:db8::/32", "no IPv4 network in CIDR (a.b.c.d/n)"),
        ("192.0.300.0/24", "a part of the address is above 255"),
        ("192.0.02.0/24", "write it as 192.0.2.0/24"),
        ("172.16.0.0/12", "a private or reserved network, blocked for every container anyway"),
        ("169.254.169.254/32", "a private or reserved network, blocked for every container anyway"),
        ("192.0.2.0/24;reboot", "no IPv4 network in CIDR (a.b.c.d/n)"),
    ],
)
def test_valid_says_why_a_network_may_not_stand_in_the_list(net: str, reason: str) -> None:
    run = subprocess.run(["bash", str(DOCKER_USER), "--valid", net], capture_output=True, text=True, timeout=30,
                         env={"PATH": SYSTEM_PATH})
    assert (run.returncode, run.stderr.strip()) == ((1, reason) if reason else (0, ""))


# --- earthx-block -------------------------------------------------------------------------------------------------------


def test_add_list_and_remove_change_the_list_and_the_chain_at_once(firewall: Firewall) -> None:
    script = (
        'bash "$SCRIPT" >/dev/null && bash "$BLOCK" add 192.0.2.0/24 && bash "$BLOCK" add 198.51.100.0/24 && '
        'bash "$BLOCK" add 192.0.2.0/24 && echo == && iptables -S EARTHX-NETBLOCK && echo == && bash "$BLOCK" list && '
        'echo == && bash "$BLOCK" remove 192.0.2.0/24 && iptables -S EARTHX-NETBLOCK'
    )
    run = firewall.run(script)
    assert run.returncode == 0, run.stderr
    added, chain, listing, removed = run.stdout.split("==")
    assert "192.0.2.0/24 steht schon in der Liste." in added
    assert _blocked(chain) == ["192.0.2.0/24", "198.51.100.0/24"]
    assert listing.strip().splitlines() == [
        "192.0.2.0/24", "198.51.100.0/24", "Kette: 2 gesperrt, 0 Zeilen nicht angewendet."
    ]
    assert _blocked(removed) == ["198.51.100.0/24"]
    lines = [line for line in firewall.nets.read_text().splitlines() if not line.startswith("#")]
    assert [line.split()[0] for line in lines] == ["198.51.100.0/24"]
    assert firewall.nets.stat().st_mode & 0o777 == 0o644
    journal = firewall.journal.read_text()
    assert "192.0.2" not in journal and "198.51.100" not in journal
    assert "network added; 2 in the file" in journal and "network removed; 1 in the file" in journal


def test_a_network_that_may_not_stand_in_the_list_is_refused_and_nothing_changes(firewall: Firewall) -> None:
    firewall.nets.write_text("198.51.100.0/24\n")
    run = firewall.run('bash "$SCRIPT" >/dev/null; bash "$BLOCK" add 192.0.2.5/24; echo "code=$?"')
    assert "code=1" in run.stdout
    assert "192.0.2.5/24: host bits are set; the network is 192.0.2.0/24" in run.stderr
    assert firewall.nets.read_text() == "198.51.100.0/24\n"


def test_remove_of_a_network_not_in_the_list_fails(firewall: Firewall) -> None:
    firewall.nets.write_text("198.51.100.0/24 # 2026-12-16\n")
    run = firewall.run('bash "$SCRIPT" >/dev/null; bash "$BLOCK" remove 192.0.2.0/24; echo "code=$?"')
    assert "code=1" in run.stdout and "steht nicht in der Liste" in run.stderr
    assert firewall.nets.read_text() == "198.51.100.0/24 # 2026-12-16\n"


def test_without_the_chain_add_keeps_the_line_and_says_the_chain_did_not_follow(firewall: Firewall) -> None:
    run = firewall.run('bash "$BLOCK" add 192.0.2.0/24; echo "code=$?"')
    assert "code=1" in run.stdout and "the chain not" in run.stderr
    assert "192.0.2.0/24 # " in firewall.nets.read_text()


def test_list_without_a_list_or_a_status(firewall: Firewall) -> None:
    run = subprocess.run(["bash", str(NETBLOCK), "list"], env=firewall.env, capture_output=True, text=True, timeout=30)
    assert run.returncode == 0
    assert run.stdout.splitlines() == ["Keine Netze in der Liste.", "Kette: kein Stand (earthx-docker-user lief noch nicht)."]


@pytest.mark.parametrize("kind", ["link", "directory"])
def test_a_list_that_is_no_plain_file_is_never_written(firewall: Firewall, tmp_path: Path, kind: str) -> None:
    target = tmp_path / "target"
    target.write_text("kept\n")
    if kind == "link":
        firewall.nets.symlink_to(target)
    else:
        firewall.nets.mkdir()
    run = subprocess.run(["bash", str(NETBLOCK), "add", "192.0.2.0/24"], env=firewall.env, capture_output=True,
                         text=True, timeout=30)
    assert run.returncode == 1 and "no plain file" in run.stderr
    assert target.read_text() == "kept\n"


@pytest.mark.parametrize("args", [[], ["add"], ["add", "192.0.2.0/24", "x"], ["flush"], ["list", "all"]])
def test_earthx_block_takes_only_its_three_commands(firewall: Firewall, args: list[str]) -> None:
    run = subprocess.run(["bash", str(NETBLOCK), *args], env=firewall.env, capture_output=True, text=True, timeout=30)
    assert run.returncode == 2 and "earthx-block add NETWORK | remove NETWORK | list" in run.stderr
    assert not firewall.nets.exists()


# --- installed by setup.sh --------------------------------------------------------------------------------------------


def test_setup_installs_both_commands_and_the_folder_of_the_stop() -> None:
    setup = SETUP.read_text(encoding="utf-8")
    assert 'put /usr/local/sbin/earthx-harvest 0755 <"$HERE/harvest-stop.sh"' in setup
    assert 'put /usr/local/sbin/earthx-block 0755 <"$HERE/firewall/netblock.sh"' in setup
    assert 'install -d -m 0755 -o root -g root "$DATA_DIR/stopp"' in setup
    assert os.access(HARVEST_STOP, os.X_OK) and os.access(NETBLOCK, os.X_OK)


def test_the_places_of_the_stop_and_the_list_are_the_same_everywhere() -> None:
    stop = "/var/lib/earthx/stopp/harvest"
    for path in (HARVEST_STOP, DEPLOY / "harvest-cycle.sh", DEPLOY / "monitoring" / "watch.sh"):
        assert stop in path.read_text(encoding="utf-8"), path.name
    for path in (DOCKER_USER, NETBLOCK, DEPLOY / "monitoring" / "watch.sh"):
        text = path.read_text(encoding="utf-8")
        assert "/etc/earthx/blocked-nets" in text and "/run/earthx-netblock" in text, path.name
