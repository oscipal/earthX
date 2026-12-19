"""The watcher and the heartbeat of M6-09 (`deploy/monitoring/`, docs/plans/m6/m6-09-ueberwachung.md §5, §9).

Both scripts run for real against stand-ins for `docker`, `curl`, `openssl`, `journalctl` and `df` on the PATH; the
stand-ins answer from files in a temporary directory and write down how they were called. Nothing reaches a network,
Docker or the journal of the machine that runs the tests. The shared lock is a real `flock` read from /proc/locks.
"""

from __future__ import annotations

import fcntl
import os
import re
import subprocess
import textwrap
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
DEPLOY = REPO / "deploy"
WATCH = DEPLOY / "monitoring" / "watch.sh"
HEARTBEAT = DEPLOY / "monitoring" / "heartbeat.sh"
SETUP = DEPLOY / "setup.sh"
PROD = REPO / "compose.prod.yaml"
MONITORING = DEPLOY / "monitoring" / "compose.yaml"

DOMAIN = "platform.test"
CRITICAL_URL = "https://ping.test/critical-0123456789abcdef"
WARNING_URL = "https://ping.test/warning-0123456789abcdef"
GIB = 1024**3

ALL_UP = "\n".join(
    f"{name}|running|Up 3 hours{' (healthy)' if name != 'harvester' else ''}"
    for name in ("postgres", "api", "tiler", "worker", "harvester", "proxy", "auth")
) + "\ncatalog-load|exited|Exited (0) 3 hours ago\n"
MDSTAT_OK = textwrap.dedent(
    """\
    Personalities : [raid1]
    md0 : active raid1 nvme1n1p1[1] nvme0n1p1[0]
          33520640 blocks super 1.2 [2/2] [UU]

    md2 : active raid1 nvme1n1p3[1] nvme0n1p3[0]
          466771968 blocks super 1.2 [2/2] [UU]
          bitmap: 2/4 pages [8KB], 65536KB chunk

    unused devices: <none>
    """
)

FAKES = {
    "docker": r"""
        printf '%s\n' "$*" >>"$FAKE/docker.calls"
        case "$1 $2" in
          "ps -a") case "$*" in *=earthx-monitoring*) cat "$FAKE/monitoring" ;; *) cat "$FAKE/containers" ;; esac ;;
          "ps -q") [ -e "$FAKE/pg_running" ] && echo pgcontainer ;;
          "exec "*)
            case "$*" in
              *earthx_schedule_run*) [ -e "$FAKE/schedule_age" ] || exit 1; echo 1; cat "$FAKE/schedule_age" ;;
              *pg_ls_archive_statusdir*) [ -e "$FAKE/wal_answer" ] || exit 1; echo 1; cat "$FAKE/wal_answer" ;;
              *) cat "$FAKE/postgres_answer" ;;
            esac ;;
          *) exit 1 ;;
        esac
    """,
    "curl": r"""
        case " $* " in
          *" -K - "*)
            config=$(cat)
            printf '%s|%s\n' "$config" "$*" >>"$FAKE/pings"
            for word in "$@"; do
              case $word in @*) printf '%s\n--- end of body\n' "$(cat "${word#@}")" >>"$FAKE/bodies" ;; esac
            done
            case $config in
              *ntfy.sh*) [ ! -e "$FAKE/ntfy_down" ] ;;
              *) [ ! -e "$FAKE/service_down" ] ;;
            esac ;;
          *) printf '%s\n' "$*" >>"$FAKE/curl.calls"; cat "$FAKE/health_code" ;;
        esac
    """,
    "openssl": r"""
        case $1 in
          s_client) echo certificate ;;
          x509) cat >/dev/null; [ -e "$FAKE/cert_end" ] && echo "notAfter=$(cat "$FAKE/cert_end")" ;;
        esac
    """,
    "journalctl": r"""
        printf '%s\n' "$*" >>"$FAKE/journalctl.calls"
        [ -e "$FAKE/journal_broken" ] && exit 1
        [ -e "$FAKE/journal" ] && cat "$FAKE/journal"
        echo "-- cursor: s=cursor$(date +%s%N)"
    """,
    "systemctl": r"""
        printf '%s\n' "$*" >>"$FAKE/systemctl.calls"
        [ -e "$FAKE/systemctl_broken" ] && exit 1
        [ -e "$FAKE/failed_units" ] && cat "$FAKE/failed_units"
        exit 0
    """,
    "df": r"""
        echo 'Type 1B-blocks Avail Use% IUse% Mounted on'
        case " $* " in
          *" -- "*) cat "$FAKE/df_extra" ;;
          *) cat "$FAKE/df" ;;
        esac
    """,
}


def df_row(target: str, size_gib: float, used_pct: int, inode_pct: int | str = 2, fstype: str = "ext4") -> str:
    size = int(size_gib * GIB)
    avail = int(size * (100 - used_pct) / 100)
    inodes = f"{inode_pct}%" if isinstance(inode_pct, int) else inode_pct
    return f"{fstype} {size} {avail} {used_pct}% {inodes} {target}"


DF_OK = "\n".join(
    [
        df_row("/", 460, 20),
        df_row("/boot", 1, 30),
        "tmpfs 16000000000 15990000000 1% 1% /dev/shm",
        "vfat 536870912 530000000 2% - /boot/efi",
        "overlay 494000000000 300000000000 40% 3% /var/lib/docker/overlay2/abc/merged",
    ]
)


@dataclass
class Server:
    root: Path
    fake: Path
    secrets: Path
    state: Path
    release: Path
    lock: Path
    env: dict[str, str]

    def put(self, name: str, content: str) -> None:
        (self.fake / name).write_text(content, encoding="utf-8")

    def drop(self, name: str) -> None:
        (self.fake / name).unlink(missing_ok=True)

    def history(self, *lines: str) -> None:
        (self.release / "history.log").write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")

    def run(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(WATCH), *args], env={**self.env, **(env or {})}, capture_output=True, text=True, check=False
        )

    def pings(self) -> list[str]:
        """The signals sent, in order: `<url>` for ok, `<url>/<signal>` otherwise."""
        path = self.fake / "pings"
        if not path.exists():
            return []
        return [re.search(r'url = "([^"]*)"', line).group(1) for line in path.read_text().splitlines() if "url =" in line]

    def bodies(self) -> list[str]:
        path = self.fake / "bodies"
        return path.read_text().split("--- end of body\n")[:-1] if path.exists() else []

    def calls(self, tool: str) -> str:
        path = self.fake / f"{tool}.calls"
        return path.read_text() if path.exists() else ""

    def reset_calls(self) -> None:
        for name in ("pings", "bodies", "docker.calls", "curl.calls", "journalctl.calls"):
            self.drop(name)


@pytest.fixture
def server(tmp_path: Path) -> Iterator[Server]:
    fake = tmp_path / "fake"
    bin_dir = tmp_path / "bin"
    secrets = tmp_path / "secrets"
    for path in (fake, bin_dir, secrets / "monitoring", tmp_path / "state", tmp_path / "release"):
        path.mkdir(parents=True)
    for name, body in FAKES.items():
        tool = bin_dir / name
        tool.write_text("#!/usr/bin/env bash\n" + textwrap.dedent(body), encoding="utf-8")
        tool.chmod(0o755)
    (secrets / "compose.env").write_text(f"EARTHX_DOMAIN={DOMAIN}\nPOSTGRES_USER=earthx\n", encoding="utf-8")
    (secrets / "monitoring" / "watch_critical_heartbeat_url").write_text(CRITICAL_URL + "\n", encoding="utf-8")
    (secrets / "monitoring" / "watch_warning_heartbeat_url").write_text(WARNING_URL + "\n", encoding="utf-8")
    lock = tmp_path / "earthx.lock"
    lock.touch()
    mdstat = tmp_path / "mdstat"
    mdstat.write_text(MDSTAT_OK, encoding="utf-8")
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "FAKE": str(fake),
        "EARTHX_WATCH_SECRETS": str(secrets),
        "EARTHX_WATCH_STATE": str(tmp_path / "state"),
        "EARTHX_WATCH_RELEASE": str(tmp_path / "release"),
        "EARTHX_WATCH_LOCK": str(lock),
        "EARTHX_WATCH_MDSTAT": str(mdstat),
        "EARTHX_WATCH_REBOOT_FLAG": str(tmp_path / "reboot-required"),
        "EARTHX_WATCH_HEARTBEAT": str(HEARTBEAT),
        "EARTHX_HEARTBEAT_SECRETS": str(secrets),
        "EARTHX_WATCH_AUTH_EGRESS": str(tmp_path / "auth-egress"),
        "EARTHX_WATCH_HARVEST_STOP": str(tmp_path / "stopp" / "harvest"),
        "EARTHX_WATCH_BLOCKED_NETS": str(tmp_path / "blocked-nets"),
        "EARTHX_WATCH_NETBLOCK": str(tmp_path / "netblock"),
    }
    srv = Server(tmp_path, fake, secrets, tmp_path / "state", tmp_path / "release", lock, env)
    srv.put("containers", ALL_UP)
    srv.put("pg_running", "")
    srv.put("postgres_answer", "0\non\n")
    srv.put("schedule_age", str(3 * 3600))
    srv.put("wal_answer", "off|-1|0\n")
    srv.put("health_code", "200")
    srv.put("cert_end", _in_days(40))
    srv.put("df", DF_OK)
    srv.history("2026-11-20T10:00:00Z deploy aaaa ok x", "2026-11-28T10:00:00Z probe-red bbbb back-on-current x")
    yield srv


def _in_days(days: float) -> str:
    return time.strftime("%b %d %H:%M:%S %Y GMT", time.gmtime(time.time() + days * 86400))


def _age(path: Path, days: float) -> None:
    then = time.time() - days * 86400
    os.utime(path, (then, then))


def assert_clean_output(result: subprocess.CompletedProcess[str]) -> None:
    out = result.stdout + result.stderr
    assert DOMAIN not in out
    assert "ping.test" not in out and "0123456789abcdef" not in out


# --- everything fine ------------------------------------------------------------------------------------------------


def test_all_fine_sends_ok_on_both_heartbeats_critical_first(server: Server) -> None:
    result = server.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert server.pings() == [CRITICAL_URL, WARNING_URL]
    assert server.bodies() == []
    assert "earthx-watch: 0 critical, 0 warning" in result.stdout
    assert_clean_output(result)


def test_no_url_and_no_domain_on_a_command_line_of_curl(server: Server) -> None:
    server.run()
    for line in (server.fake / "pings").read_text().splitlines():
        if "|" in line:
            assert "ping.test" not in line.split("|", 1)[1]


# --- critical findings ----------------------------------------------------------------------------------------------

CRITICAL_CASES = {
    "service exited": ("containers", ALL_UP.replace("worker|running|Up 3 hours (healthy)", "worker|exited|Exited (1)"),
                       "service worker: exited"),
    "service unhealthy": ("containers", ALL_UP.replace("tiler|running|Up 3 hours (healthy)", "tiler|running|Up (unhealthy)"),
                          "service tiler: unhealthy"),
    "service restarting": ("containers", ALL_UP.replace("api|running|Up 3 hours (healthy)", "api|restarting|Restarting (1)"),
                           "service api: restarting"),
    "service missing": ("containers", ALL_UP.replace("proxy|running|Up 3 hours (healthy)\n", ""),
                        "service proxy: no container"),
    "keycloak unhealthy": ("containers", ALL_UP.replace("auth|running|Up 3 hours (healthy)", "auth|running|Up (unhealthy)"),
                           "service auth: unhealthy"),
    "health through the proxy": ("health_code", "502", "health through the proxy: HTTP 502"),
    "disk 80 %": ("df", DF_OK.replace(df_row("/", 460, 20), df_row("/", 460, 80)), "disk /: 80 % used"),
    "disk below 40 GiB free": ("df", DF_OK.replace(df_row("/", 460, 20), df_row("/", 150, 75)), "disk /: 37 GiB free"),
    "inodes 90 %": ("df", DF_OK.replace(df_row("/", 460, 20), df_row("/", 460, 20, 90)), "inodes /: 90 % used"),
    "checksum failures": ("postgres_answer", "1\non\n", "postgres: 1 checksum failures"),
    "no checksums": ("postgres_answer", "-1\noff\n", "postgres: data checksums are off"),
    "checksums off": ("postgres_answer", "0\noff\n", "postgres: data checksums are off"),
    "cert 9 days": ("cert_end", _in_days(9.5), "cert: 9 days left"),
}


@pytest.mark.parametrize("case", CRITICAL_CASES, ids=list(CRITICAL_CASES))
def test_a_critical_finding_fails_the_critical_heartbeat_only(server: Server, case: str) -> None:
    name, content, line = CRITICAL_CASES[case]
    server.put(name, content)
    result = server.run()
    assert result.returncode == 1, result.stdout
    assert server.pings() == [CRITICAL_URL + "/fail", WARNING_URL]
    (body,) = server.bodies()
    assert line in body, body
    assert_clean_output(result)


def test_the_disk_below_40_gib_counts_only_from_100_gib(server: Server) -> None:
    server.put("df", DF_OK.replace(df_row("/boot", 1, 30), df_row("/boot", 50, 30)))
    assert server.run().returncode == 0


def test_an_unreadable_certificate_is_critical(server: Server) -> None:
    server.drop("cert_end")
    assert server.run().returncode == 1
    assert "cert: not readable" in server.bodies()[0]


def test_a_postgres_that_does_not_answer_is_critical(server: Server) -> None:
    script = server.root / "bin" / "docker"
    script.write_text(script.read_text().replace('*) cat "$FAKE/postgres_answer" ;;', "*) exit 2 ;;"))
    assert server.run().returncode == 1
    assert "postgres: the check query failed" in server.bodies()[0]


@pytest.mark.parametrize(
    "result_word", ["failed-rolled-back", "failed-before-swap", "failed-no-way-back", "failed-way-back-broken"]
)
def test_a_red_deploy_stays_critical_until_the_next_ok(server: Server, result_word: str) -> None:
    server.history("2026-11-20T10:00:00Z deploy aaaa ok x", f"2026-11-30T10:00:00Z deploy cccc {result_word} x")
    server.run()
    assert f"deploy: last deploy ended {result_word}" in server.bodies()[0]
    server.reset_calls()
    server.history(
        "2026-11-20T10:00:00Z deploy aaaa ok x",
        f"2026-11-30T10:00:00Z deploy cccc {result_word} x",
        "2026-12-01T10:00:00Z deploy dddd ok x",
    )
    assert server.run().returncode == 0


def test_a_failed_rollback_is_critical_and_the_red_probe_is_not(server: Server) -> None:
    server.history("2026-11-20T10:00:00Z deploy aaaa ok x", "2026-11-21T10:00:00Z rollback aaaa failed-back-on-current")
    server.run()
    assert "deploy: last rollback ended failed-back-on-current" in server.bodies()[0]


@pytest.mark.parametrize(
    ("mdstat", "line"),
    [
        (MDSTAT_OK.replace("[2/2] [UU]\n\nmd2", "[2/1] [U_]\n\nmd2"), "raid md0: degraded [U_]"),
        (MDSTAT_OK.replace("nvme0n1p3[0]", "nvme0n1p3[0](F)"), "raid md2: failed member"),
    ],
    ids=["degraded", "failed member"],
)
def test_a_broken_mirror_is_critical(server: Server, mdstat: str, line: str) -> None:
    Path(server.env["EARTHX_WATCH_MDSTAT"]).write_text(mdstat)
    assert server.run().returncode == 1
    assert line in server.bodies()[0]


def test_a_resync_is_no_finding(server: Server) -> None:
    Path(server.env["EARTHX_WATCH_MDSTAT"]).write_text(
        MDSTAT_OK.replace("bitmap: 2/4 pages", "[====>....]  resync = 23.1% (1/4) finish=10min\n      bitmap: 2/4 pages")
    )
    assert server.run().returncode == 0


def test_without_an_array_it_warns(server: Server) -> None:
    Path(server.env["EARTHX_WATCH_MDSTAT"]).write_text("Personalities :\nunused devices: <none>\n")
    assert server.run().returncode == 3
    assert "raid: no array" in server.bodies()[0]


# --- events of mdadm and smartd -------------------------------------------------------------------------------------


def test_a_hardware_event_stays_critical_until_acknowledged(server: Server) -> None:
    server.put("journal", "disk /dev/nvme1 FailedHealthCheck: Device: /dev/nvme1, serial S4EWNX0R123456, FAILED\n")
    first = server.run()
    assert first.returncode == 1
    body = server.bodies()[0]
    assert "hw: 1 event(s) since the last ack: disk /dev/nvme1 FailedHealthCheck" in body
    assert "S4EWNX0R123456" not in body + first.stdout
    assert "--since=-24h" in server.calls("journalctl")

    server.drop("journal")
    server.reset_calls()
    assert server.run().returncode == 1, "an event is a moment: it must not vanish on the next run"
    assert "--after-cursor=s=cursor" in server.calls("journalctl")

    ack = server.run("ack", "hw")
    assert ack.returncode == 0 and "acknowledged" in ack.stdout
    server.reset_calls()
    assert server.run().returncode == 0
    assert server.pings() == [CRITICAL_URL, WARNING_URL]


def test_a_journal_that_cannot_be_read_warns(server: Server) -> None:
    server.put("journal_broken", "")
    assert server.run().returncode == 3


# --- warnings -------------------------------------------------------------------------------------------------------


def test_a_reboot_pending_for_seven_days_warns_and_six_days_do_not(server: Server) -> None:
    flag = Path(server.env["EARTHX_WATCH_REBOOT_FLAG"])
    flag.touch()
    _age(flag, 6.5)
    assert server.run().returncode == 0
    _age(flag, 7.5)
    server.reset_calls()
    result = server.run()
    assert result.returncode == 3
    assert server.pings() == [CRITICAL_URL, WARNING_URL + "/fail"]
    assert "reboot: pending for 7 days" in server.bodies()[0]


# --- mail of Keycloak (M6-17a) -------------------------------------------------------------------------------------


def _with_relay(server: Server, status: str | None, minutes_old: float = 1) -> Path:
    (server.secrets / "compose.env").write_text(
        f"EARTHX_DOMAIN={DOMAIN}\nPOSTGRES_USER=earthx\nEARTHX_SMTP_HOST=relay.example.test\n", encoding="utf-8"
    )
    path = Path(server.env["EARTHX_WATCH_AUTH_EGRESS"])
    if status is not None:
        path.write_text(status, encoding="utf-8")
        _age(path, minutes_old / 1440)
    return path


def test_without_a_relay_the_mail_is_not_checked(server: Server) -> None:
    result = server.run()
    assert result.returncode == 0
    assert "mail:" not in result.stdout


def test_a_relay_the_firewall_allows_is_fine(server: Server) -> None:
    _with_relay(server, "relay=set\nallowed=2\nresolvers=1\n")
    result = server.run()
    assert result.returncode == 0, result.stdout
    assert "ok        mail: the firewall allows 2 address(es) of the relay and 1 resolver(s)" in result.stdout
    assert "relay.example.test" not in result.stdout + "".join(server.bodies())


@pytest.mark.parametrize(
    ("status", "minutes_old", "line"),
    [
        ("relay=set\nallowed=0\nresolvers=0\n", 1,
         "mail: the firewall allows no address of the relay; neither Keycloak nor identity sends mail"),
        ("relay=set\nallowed=2\nresolvers=0\n", 1,
         "mail: the firewall allows no resolver of the server; Keycloak cannot look up the relay"),
        (None, 1, "mail: no status of the relay's allows (earthx-auth-egress.timer)"),
        ("relay=set\nallowed=many\nresolvers=1\n", 1, "mail: no status of the relay's allows (earthx-auth-egress.timer)"),
        ("relay=set\nallowed=2\n", 1, "mail: no status of the relay's allows (earthx-auth-egress.timer)"),
        ("relay=set\nallowed=2\nresolvers=1\n", 61, "mail: the status of the relay's allows is older than 60 min"),
    ],
    ids=["no-allow", "no-resolver", "no-status", "malformed", "before-f4", "stale"],
)
def test_a_relay_keycloak_cannot_reach_warns_and_is_not_critical(
    server: Server, status: str | None, minutes_old: float, line: str
) -> None:
    _with_relay(server, status, minutes_old)
    result = server.run()
    assert result.returncode == 3, result.stdout
    assert server.pings() == [CRITICAL_URL, WARNING_URL + "/fail"]
    assert line in server.bodies()[0]
    assert_clean_output(result)


# --- immediate stop and blocked networks (M6-31) ---------------------------------------------------------------------


def test_a_set_immediate_stop_warns_with_its_day_and_is_not_critical(server: Server) -> None:
    stop = Path(server.env["EARTHX_WATCH_HARVEST_STOP"])
    stop.parent.mkdir()
    stop.write_text("", encoding="utf-8")
    _age(stop, 2)
    result = server.run()
    assert result.returncode == 3, result.stdout
    assert server.pings() == [CRITICAL_URL, WARNING_URL + "/fail"]
    day = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 2 * 86400))
    assert f"harvest: immediate stop set since {day} (earthx-harvest resume)" in server.bodies()[0]


def test_a_lifted_stop_and_no_list_are_no_finding(server: Server) -> None:
    Path(server.env["EARTHX_WATCH_HARVEST_STOP"]).parent.mkdir()
    result = server.run()
    assert result.returncode == 0, result.stdout
    assert "harvest:" not in result.stdout and "netblock:" not in result.stdout


def _with_nets(server: Server, listed: str | None, status: str | None) -> None:
    if listed is not None:
        Path(server.env["EARTHX_WATCH_BLOCKED_NETS"]).write_text(listed, encoding="utf-8")
    if status is not None:
        Path(server.env["EARTHX_WATCH_NETBLOCK"]).write_text(status, encoding="utf-8")


def test_blocked_networks_are_counted_and_never_named(server: Server) -> None:
    _with_nets(server, "# list\n192.0.2.0/24 # 2026-12-16\n198.51.100.0/24\n", "nets=2\ninvalid=0\n")
    result = server.run()
    assert result.returncode == 0, result.stdout
    assert "ok        netblock: 2 network(s) blocked" in result.stdout
    assert "192.0.2" not in result.stdout and "198.51.100" not in result.stdout


@pytest.mark.parametrize(
    ("listed", "status", "line"),
    [
        ("192.0.2.0/24\n192.0.2.5/24\n", "nets=1\ninvalid=1\n", "netblock: 1 line(s) of the list not applied (earthx-block list)"),
        ("192.0.2.0/24\n", None, "netblock: no status of the chain; 1 network(s) listed (earthx-docker-user)"),
        ("192.0.2.0/24\n", "nets=one\n", "netblock: no status of the chain; 1 network(s) listed (earthx-docker-user)"),
    ],
    ids=["invalid-line", "no-status", "malformed-status"],
)
def test_a_list_the_chain_does_not_hold_warns_and_is_not_critical(
    server: Server, listed: str, status: str | None, line: str
) -> None:
    _with_nets(server, listed, status)
    result = server.run()
    assert result.returncode == 3, result.stdout
    assert server.pings() == [CRITICAL_URL, WARNING_URL + "/fail"]
    assert line in server.bodies()[0]
    assert "192.0.2" not in result.stdout + "".join(server.bodies())


def test_no_status_and_an_empty_list_are_no_finding(server: Server) -> None:
    _with_nets(server, "# only a comment\n\n", None)
    result = server.run()
    assert result.returncode == 0, result.stdout
    assert "netblock:" not in result.stdout


def test_a_schedule_without_a_health_run_for_26_hours_warns(server: Server) -> None:
    server.put("schedule_age", str(27 * 3600))
    assert server.run().returncode == 3
    assert "schedule: last health run 27 h ago" in server.bodies()[0]


def test_no_schedule_row_is_fine_before_the_first_deploy_is_a_day_old(server: Server) -> None:
    server.drop("schedule_age")
    recent = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
    server.history(f"{recent} deploy aaaa ok x")
    assert server.run().returncode == 0
    server.history("2026-11-20T10:00:00Z deploy aaaa ok x")
    assert server.run().returncode == 3


# --- the WAL archive (M6-23 §8, W11 = 1) -----------------------------------------------------------------------------

GIB = 1024**3


def _wal_on(server: Server) -> None:
    with (server.secrets / "compose.env").open("a", encoding="utf-8") as env:
        env.write("EARTHX_WAL_ARCHIVE=on\n")


@pytest.mark.parametrize(("minutes", "code", "line"), [(16, 1, "wal: not archived for 16 min"), (14, 0, "wal: archived")])
def test_wal_not_archived_for_15_minutes_is_critical(server: Server, minutes: int, code: int, line: str) -> None:
    _wal_on(server)
    server.put("wal_answer", f"on|{minutes * 60 + 5}|{GIB}\n")
    result = server.run()
    assert result.returncode == code, result.stdout
    assert line in result.stdout
    if code:
        assert server.pings() == [CRITICAL_URL + "/fail", WARNING_URL]
        assert line in server.bodies()[0]


def test_nothing_waiting_is_fine(server: Server) -> None:
    _wal_on(server)
    server.put("wal_answer", f"on|-1|{GIB}\n")
    result = server.run()
    assert result.returncode == 0, result.stdout
    assert "wal: archived" in result.stdout


def test_a_pg_wal_of_8_gib_warns_and_is_not_critical(server: Server) -> None:
    _wal_on(server)
    server.put("wal_answer", f"on|30|{9 * GIB}\n")
    result = server.run()
    assert result.returncode == 3, result.stdout
    assert server.pings() == [CRITICAL_URL, WARNING_URL + "/fail"]
    assert "wal: pg_wal holds 9 GiB" in server.bodies()[0]
    server.put("wal_answer", f"on|30|{8 * GIB - 1}\n")
    assert server.run().returncode == 0


def test_with_the_archive_off_nothing_is_checked(server: Server) -> None:
    server.put("wal_answer", f"off|{3600 * 24}|{20 * GIB}\n")
    result = server.run()
    assert result.returncode == 0, result.stdout
    assert "wal:" not in result.stdout


def test_the_switch_on_and_archive_mode_off_is_critical(server: Server) -> None:
    _wal_on(server)
    result = server.run()
    assert result.returncode == 1, result.stdout
    assert "wal: EARTHX_WAL_ARCHIVE=on, but archive_mode is off" in server.bodies()[0]


@pytest.mark.parametrize("answer", ["", "on|x|1\n", "on|5\n", "on|5|-1\n"])
def test_a_wal_query_that_fails_or_answers_garbage_is_critical(server: Server, answer: str) -> None:
    if answer:
        server.put("wal_answer", answer)
    else:
        server.drop("wal_answer")
    result = server.run()
    assert result.returncode == 1, result.stdout
    assert "wal: the archive query failed" in server.bodies()[0]


def test_the_wal_query_only_reads(server: Server) -> None:
    server.run()
    calls = (server.fake / "docker.calls").read_text()
    call = calls[calls.index("current_setting('archive_mode')"):]
    call = call[: call.index("pg_ls_waldir") + len("pg_ls_waldir")]
    assert "pg_ls_archive_statusdir" in call
    for word in ("pg_switch_wal", "pgbackrest", "INSERT", "UPDATE", "DELETE"):
        assert word not in call


def test_inodes_from_80_percent_warn(server: Server) -> None:
    server.put("df", DF_OK.replace(df_row("/", 460, 20), df_row("/", 460, 20, 85)))
    assert server.run().returncode == 3


# --- a critical finding never hides behind a warning ----------------------------------------------------------------


def test_a_critical_finding_reaches_its_own_heartbeat_while_a_warning_is_open(server: Server) -> None:
    flag = Path(server.env["EARTHX_WATCH_REBOOT_FLAG"])
    flag.touch()
    _age(flag, 8)
    server.run()
    assert server.pings() == [CRITICAL_URL, WARNING_URL + "/fail"]

    server.reset_calls()
    server.put("containers", ALL_UP.replace("worker|running|Up 3 hours (healthy)", "worker|exited|Exited (137)"))
    result = server.run()
    assert result.returncode == 1
    assert server.pings() == [CRITICAL_URL + "/fail", WARNING_URL + "/fail"]
    critical_body, warning_body = server.bodies()
    assert "service worker: exited" in critical_body and "reboot" not in critical_body
    assert "service worker" not in warning_body and "reboot: pending" in warning_body


def test_the_critical_heartbeat_is_sent_even_when_the_warning_one_is_off(server: Server) -> None:
    (server.secrets / "monitoring" / "watch_warning_heartbeat_url").write_text("")
    server.put("health_code", "000")
    result = server.run()
    assert server.pings() == [CRITICAL_URL + "/fail"]
    assert "heartbeat watch_warning: off" in result.stdout


# --- the shared lock ------------------------------------------------------------------------------------------------


@contextmanager
def _hold_lock(server: Server, mode: int) -> Iterator[None]:
    """flock(2) as a deploy (exclusive) or a backup (shared) takes it; it shows in /proc/locks like theirs."""
    with server.lock.open("rb") as handle:
        fcntl.flock(handle, mode)
        assert f":{server.lock.stat().st_ino} " in Path("/proc/locks").read_text()
        yield


def test_while_a_deploy_holds_the_lock_services_are_not_checked(server: Server) -> None:
    server.put("containers", ALL_UP.replace("api|running|Up 3 hours (healthy)", "api|exited|Exited (0)"))
    with _hold_lock(server, fcntl.LOCK_EX):
        result = server.run()
        assert result.returncode == 0, result.stdout
        assert "ps -a" not in server.calls("docker")
        assert "lock: deploy or reboot running" in result.stdout
        (server.state / "lock-since").write_text(str(int(time.time()) - 61 * 60))
        server.reset_calls()
        result = server.run()
        assert result.returncode == 3
        assert "lock: held exclusively for 61 min" in server.bodies()[0]
    server.reset_calls()
    assert server.run().returncode == 1, "after the lock the exited api is seen again"
    assert not (server.state / "lock-since").exists()


def test_a_shared_holder_does_not_stop_the_checks(server: Server) -> None:
    server.put("containers", ALL_UP.replace("api|running|Up 3 hours (healthy)", "api|exited|Exited (0)"))
    with _hold_lock(server, fcntl.LOCK_SH):
        assert server.run().returncode == 1


def test_the_watcher_never_takes_the_lock() -> None:
    assert "flock" not in WATCH.read_text().split("set -euo pipefail", 1)[1]


# --- by hand --------------------------------------------------------------------------------------------------------


def test_an_extra_disk_full_to_95_percent_is_critical(server: Server, tmp_path: Path) -> None:
    server.put("df_extra", df_row("/mnt/earthx-fill", 0.0625, 95, fstype="tmpfs"))
    result = server.run("--extra-disk", str(tmp_path))
    assert result.returncode == 1
    assert "disk /mnt/earthx-fill: 95 % used" in server.bodies()[0]


def test_dry_run_sends_nothing(server: Server) -> None:
    server.put("health_code", "502")
    assert server.run("--dry-run").returncode == 1
    assert server.pings() == []


def test_empty_heartbeat_files_mean_off(server: Server) -> None:
    for name in ("watch_critical", "watch_warning"):
        (server.secrets / "monitoring" / f"{name}_heartbeat_url").write_text("")
    result = server.run()
    assert result.returncode == 0 and server.pings() == []
    assert "heartbeat watch_critical: off" in result.stdout


def test_a_service_that_does_not_answer_changes_nothing_but_the_journal(server: Server) -> None:
    server.put("service_down", "")
    result = server.run()
    assert result.returncode == 0
    assert "heartbeat watch_critical: not sent" in result.stdout
    assert_clean_output(result)


@pytest.mark.parametrize(
    "args", [["--extra-disk"], ["--extra-disk", "/does/not/exist"], ["--verbose"], ["ack"], ["ack", "all"]]
)
def test_wrong_arguments_stop_before_any_check(server: Server, args: list[str]) -> None:
    result = server.run(*args)
    assert result.returncode == 2
    assert server.calls("docker") == "" and server.pings() == []


def test_a_missing_state_dir_stops_it(server: Server) -> None:
    result = server.run(env={"EARTHX_WATCH_STATE": str(server.root / "nowhere")})
    assert result.returncode == 2


# --- Beszel (PR 2) ---------------------------------------------------------------------------------------------------

BESZEL_UP = "hub|running|Up 2 days (healthy)\nagent|running|Up 2 days (healthy)\n"


def _set_up_beszel(server: Server) -> None:
    (server.secrets / "monitoring" / "beszel_hub_key").write_text("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIpublic\n")
    server.put("monitoring", BESZEL_UP)


def test_beszel_is_not_checked_before_it_is_set_up(server: Server) -> None:
    assert server.run().returncode == 0
    assert "earthx-monitoring" not in server.calls("docker")


def test_a_running_beszel_is_fine(server: Server) -> None:
    _set_up_beszel(server)
    result = server.run()
    assert result.returncode == 0
    assert "ok        monitoring hub" in result.stdout and "ok        monitoring agent" in result.stdout


@pytest.mark.parametrize(
    ("monitoring", "line"),
    [
        (BESZEL_UP.replace("hub|running|Up 2 days (healthy)", "hub|exited|Exited (2)"), "monitoring hub: exited"),
        (BESZEL_UP.replace("agent|running|Up 2 days (healthy)", "agent|restarting|Restarting (1)"),
         "monitoring agent: restarting"),
        ("hub|running|Up 2 days (healthy)\n", "monitoring agent: no container"),
    ],
    ids=["hub exited", "agent restarting", "agent missing"],
)
def test_a_stopped_beszel_warns_and_is_not_critical(server: Server, monitoring: str, line: str) -> None:
    _set_up_beszel(server)
    server.put("monitoring", monitoring)
    assert server.run().returncode == 3
    assert server.pings() == [CRITICAL_URL, WARNING_URL + "/fail"]
    assert line in server.bodies()[0]


def _monitoring() -> dict:
    return yaml.safe_load(MONITORING.read_text(encoding="utf-8"))


def test_beszel_is_a_project_of_its_own_and_the_watcher_knows_its_services() -> None:
    compose = _monitoring()
    assert compose["name"] == "earthx-monitoring"
    watch = WATCH.read_text(encoding="utf-8")
    assert re.search(r"^MONITORING_PROJECT=earthx-monitoring$", watch, re.M)
    match = re.search(r"^MONITORING=\((.*)\)$", watch, re.M)
    assert match and sorted(match.group(1).split()) == sorted(compose["services"])
    for service in compose["services"].values():
        assert service["restart"] == "unless-stopped"
        assert service["logging"]["driver"] == "journald"
        assert service["deploy"]["resources"]["limits"]["memory"]
    assert set(yaml.load(PROD.read_text(encoding="utf-8"), Loader=_ComposeLoader)["services"]).isdisjoint(  # noqa: S506
        compose["services"]
    ), "release.sh must never start or swap Beszel"


def test_beszel_images_are_pinned_by_digest() -> None:
    for service in _monitoring()["services"].values():
        assert re.fullmatch(r"henrygd/beszel(-agent)?:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}", service["image"])


def test_no_port_of_beszel_is_open_to_the_outside() -> None:
    hub, agent = _monitoring()["services"]["hub"], _monitoring()["services"]["agent"]
    assert hub["ports"] == ["127.0.0.1:8090:8090"]
    assert "ports" not in agent
    # The hub reaches the agent over a socket in a shared volume, not over a port of the host network.
    socket_dir = agent["environment"]["LISTEN"].rsplit("/", 1)[0]
    assert agent["environment"]["LISTEN"].endswith(".sock")
    assert f"socket:{socket_dir}" in agent["volumes"] and f"socket:{socket_dir}" in hub["volumes"]


def test_the_agent_gets_no_devices_and_no_extra_rights() -> None:
    agent = _monitoring()["services"]["agent"]
    for key in ("privileged", "cap_add", "devices", "pid", "security_opt", "user"):
        assert key not in agent, key
    assert "/var/run/docker.sock:/var/run/docker.sock:ro" in agent["volumes"]
    assert agent["environment"]["KEY_FILE"] == "/run/secrets/beszel-hub-key"
    assert "KEY" not in agent["environment"] and "TOKEN" not in agent["environment"]


# --- the way back to ntfy.sh (P11 = 1) ------------------------------------------------------------------------------

TOPIC = "Zq7-kP2_xW9mR4tY8vB3nL6cH1jF5dS0"


def _ntfy(server: Server, topic: str = TOPIC) -> None:
    (server.secrets / "monitoring" / "ntfy_topic").write_text(topic + "\n")


def _ntfy_pings(server: Server) -> list[str]:
    return [url for url in server.pings() if "ntfy.sh" in url]


def test_a_critical_finding_that_does_not_reach_the_service_goes_to_ntfy_once_an_hour(server: Server) -> None:
    _ntfy(server)
    server.put("service_down", "")
    server.put("health_code", "502")
    result = server.run()
    assert result.returncode == 1
    assert _ntfy_pings(server) == [f"https://ntfy.sh/{TOPIC}"]
    assert "health through the proxy: HTTP 502" in server.bodies()[-1]
    assert "ntfy: critical sent" in result.stdout
    assert TOPIC not in result.stdout + result.stderr
    for line in (server.fake / "pings").read_text().splitlines():
        if "|" in line:
            assert TOPIC not in line.split("|", 1)[1], "the topic on a command line"

    server.reset_calls()
    assert "ntfy: sent within the last hour" in server.run().stdout
    assert _ntfy_pings(server) == []

    (server.state / "ntfy-last").write_text(str(int(time.time()) - 3601))
    server.reset_calls()
    server.run()
    assert len(_ntfy_pings(server)) == 1


def test_ntfy_stays_silent_when_the_service_answers_or_nothing_is_critical(server: Server) -> None:
    _ntfy(server)
    server.put("health_code", "502")
    server.run()
    assert _ntfy_pings(server) == []
    server.reset_calls()
    server.put("health_code", "200")
    server.put("service_down", "")
    flag = Path(server.env["EARTHX_WATCH_REBOOT_FLAG"])
    flag.touch()
    _age(flag, 8)
    assert server.run().returncode == 3
    assert _ntfy_pings(server) == [], "a warning never goes to ntfy"


@pytest.mark.parametrize("topic", ["short", TOPIC + "/x", "Zq7 kP2 xW9mR4tY8vB3nL6cH1jF5dS0", "x" * 65])
def test_a_malformed_topic_is_not_used(server: Server, topic: str) -> None:
    _ntfy(server, topic)
    server.put("service_down", "")
    server.put("health_code", "502")
    result = server.run()
    assert _ntfy_pings(server) == []
    assert "ntfy: not sent, monitoring/ntfy_topic is not" in result.stdout


def test_without_a_topic_ntfy_is_off_and_a_failed_send_is_retried_next_run(server: Server) -> None:
    server.put("service_down", "")
    server.put("health_code", "502")
    assert "ntfy: off" in server.run().stdout
    _ntfy(server)
    server.put("ntfy_down", "")
    server.reset_calls()
    assert "ntfy: not sent, ntfy.sh did not answer" in server.run().stdout
    assert not (server.state / "ntfy-last").exists()
    server.drop("ntfy_down")
    server.reset_calls()
    assert "ntfy: critical sent" in server.run().stdout


# --- no identifier, address or domain in a body (M6-16 E9, P21) ----------------------------------------------------

# Canaries: a path with a scene, an IPv4 and an IPv6 address and the domain, which comes from EARTHX_DOMAIN only.
SCENE = "S2B_MSIL2A_20261201T101329_N0511_R022_T32UNE_20261201T120000"
IPV4 = "198.51.100.23"
IPV6 = "2001:db8:4f2a::17"
CANARY_DOMAIN = "karte.fangwert.test"
CANARIES = (SCENE, IPV4, IPV6, CANARY_DOMAIN, "4f2a")


def test_no_canary_from_a_mount_an_extra_disk_or_a_hardware_event_reaches_a_body_or_ntfy(
    server: Server, tmp_path: Path
) -> None:
    (server.secrets / "compose.env").write_text(f"EARTHX_DOMAIN={CANARY_DOMAIN}\n", encoding="utf-8")
    rows = [
        DF_OK,
        df_row(f"/srv/fangwert/{SCENE}", 460, 85),
        df_row(f"/mnt/{IPV6}", 460, 20, 85),
        df_row(f"/mnt/{CANARY_DOMAIN.upper()}", 460, 85),
    ]
    server.put("df", "\n".join(rows))
    extra = tmp_path / "items" / SCENE
    extra.mkdir(parents=True)
    server.put("df_extra", "")
    server.put("journal", f"raid Fail /dev/md0 {IPV4} {CANARY_DOMAIN} /data/items/{SCENE}\n")
    _ntfy(server)
    server.put("service_down", "")
    result = server.run("--extra-disk", str(extra))
    assert result.returncode == 1, result.stdout + result.stderr
    critical, by_ntfy, warning = server.bodies()
    assert critical == by_ntfy
    for text in (critical, warning, result.stdout + result.stderr):
        for canary in CANARIES:
            assert canary.lower() not in text.lower(), (canary, text)
    # The finding stays readable: which mount, how full, which event.
    assert "disk /srv/fangwert/<id>: 85 % used" in critical
    assert "inodes /mnt/<ip>: 85 % used" in warning
    assert "disk /mnt/<domain>: 85 % used" in critical
    assert "/items/<id>: df failed" in critical
    assert "raid Fail /dev/md0 <ip> <domain> /data/items/<id>" in critical


def test_a_word_of_smartd_without_a_digit_and_a_short_name_stay(server: Server) -> None:
    server.put("journal", "disk /dev/nvme1n1 OfflineUncorrectableSector: Device: /dev/nvme1n1, 8 sectors\n")
    server.put("df", DF_OK.replace(df_row("/", 460, 20), df_row("/", 460, 85)))
    server.run()
    (body,) = server.bodies()
    assert "disk /dev/nvme1n1 OfflineUncorrectableSector" in body and "disk /: 85 % used" in body


# --- failed units (M6-25) -------------------------------------------------------------------------------------------


def _failed(*units: str) -> str:
    return "".join(f"{unit} loaded failed failed Description of {unit}\n" for unit in units)


def test_no_failed_unit_is_fine(server: Server) -> None:
    server.put("failed_units", "")
    result = server.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ok        units: no earthx unit failed" in result.stdout
    assert "list-units --state=failed" in server.calls("systemctl")


def test_a_failed_unit_warns_with_its_name_and_is_not_critical(server: Server) -> None:
    server.put("failed_units", _failed("earthx-harvest-prune.service"))
    result = server.run()
    assert result.returncode == 3, result.stdout + result.stderr
    assert server.pings() == [CRITICAL_URL, WARNING_URL + "/fail"]
    assert server.bodies() == ["unit earthx-harvest-prune.service: failed\n"]
    assert "Description" not in result.stdout


def test_several_failed_units_are_one_line_each(server: Server) -> None:
    server.put("failed_units", _failed("earthx-backup.service", "earthx-harvest-prune.service", "earthx-backup.service"))
    result = server.run()
    assert result.returncode == 3
    assert server.bodies() == ["unit earthx-backup.service: failed\nunit earthx-harvest-prune.service: failed\n"]
    assert "0 critical, 2 warning" in result.stdout


def test_a_failed_unit_of_another_name_is_ignored(server: Server) -> None:
    server.put("failed_units", _failed("apt-daily.service", "myearthx-job.service", "docker-earthx-x.service"))
    result = server.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert server.pings() == [CRITICAL_URL, WARNING_URL]


def test_only_the_earthx_unit_among_other_failed_ones_is_reported(server: Server) -> None:
    server.put("failed_units", _failed("apt-daily.service", "earthx-restore-test.service"))
    server.run()
    assert server.bodies() == ["unit earthx-restore-test.service: failed\n"]


def test_the_warning_is_gone_once_the_unit_is_no_longer_failed(server: Server) -> None:
    server.put("failed_units", _failed("earthx-backup.service"))
    assert server.run().returncode == 3
    server.drop("failed_units")
    server.reset_calls()
    assert server.run().returncode == 0
    assert server.pings() == [CRITICAL_URL, WARNING_URL]


def test_a_unit_name_passes_through_the_filter(server: Server) -> None:
    server.put("failed_units", _failed(f"earthx-{SCENE}.service", f"earthx-{IPV4}.service"))
    result = server.run()
    (body,) = server.bodies()
    for text in (body, result.stdout):
        assert SCENE not in text and IPV4 not in text
    assert body == "unit earthx-<ip>.service: failed\nunit <id>.service: failed\n"


def test_a_systemctl_that_does_not_answer_warns(server: Server) -> None:
    server.put("systemctl_broken", "")
    result = server.run()
    assert result.returncode == 3
    assert server.bodies() == ["units: systemctl not reachable\n"]


# --- the heartbeat --------------------------------------------------------------------------------------------------


def _heartbeat(server: Server, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(HEARTBEAT), *args], env=server.env, capture_output=True, text=True, check=False)


@pytest.mark.parametrize("content", ["http://ping.test/x", "https://ping.test/a b", 'https://ping.test/"x', "ping.test"])
def test_the_heartbeat_refuses_an_address_that_is_not_one_https_line(server: Server, content: str) -> None:
    (server.secrets / "monitoring" / "harvest_heartbeat_url").write_text(content + "\n")
    result = _heartbeat(server, "harvest", "fail")
    assert result.returncode == 1
    assert server.pings() == []
    assert "ping.test" not in result.stdout + result.stderr


def test_the_heartbeat_of_the_harvest_run_is_a_hook_for_m6_10(server: Server) -> None:
    (server.secrets / "monitoring" / "harvest_heartbeat_url").write_text("https://ping.test/harvest\n")
    assert _heartbeat(server, "harvest", "start").returncode == 0
    body = server.root / "body.txt"
    body.write_text("x" * 20000)
    assert _heartbeat(server, "harvest", "fail", "--body", str(body)).returncode == 0
    assert server.pings() == ["https://ping.test/harvest/start", "https://ping.test/harvest/fail"]
    assert len(server.bodies()[0].rstrip("\n")) == 10000


def test_a_missing_heartbeat_file_is_off(server: Server) -> None:
    result = _heartbeat(server, "harvest")
    assert result.returncode == 0 and "off" in result.stdout


@pytest.mark.parametrize("args", [[], ["Harvest"], ["harvest", "stop"], ["harvest", "--body"], ["../x"]])
def test_the_heartbeat_rejects_wrong_arguments(server: Server, args: list[str]) -> None:
    assert _heartbeat(server, *args).returncode == 2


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


def test_the_watched_services_are_those_that_restart_in_the_overlay() -> None:
    services = yaml.load(PROD.read_text(encoding="utf-8"), Loader=_ComposeLoader)["services"]  # noqa: S506
    restarting = sorted(
        name for name, svc in services.items() if isinstance(svc, dict) and svc.get("restart") == "unless-stopped"
    )
    match = re.search(r"^SERVICES=\((.*)\)$", WATCH.read_text(encoding="utf-8"), re.M)
    assert match and sorted(match.group(1).split()) == restarting


def test_setup_installs_the_watcher_its_timer_and_the_journal_limits() -> None:
    setup = SETUP.read_text(encoding="utf-8")
    for needle in (
        '/usr/local/sbin/earthx-watch 0755 <"$HERE/monitoring/watch.sh"',
        '/usr/local/sbin/earthx-heartbeat 0755 <"$HERE/monitoring/heartbeat.sh"',
        '/etc/systemd/system/earthx-watch.timer 0644 <"$HERE/systemd/earthx-watch.timer"',
        '/etc/systemd/journald.conf.d/50-earthx.conf 0644 <"$HERE/monitoring/journald.conf"',
        "systemctl enable -q --now earthx-watch.timer",
        '"log-driver": "journald"',
    ):
        assert needle in setup, needle
    journald = (DEPLOY / "monitoring" / "journald.conf").read_text(encoding="utf-8")
    for line in ("MaxRetentionSec=14day", "SystemMaxUse=4G", "SystemKeepFree=20G"):
        assert re.search(rf"^{line}$", journald, re.M), line


def test_the_unit_runs_as_earthx_and_findings_do_not_fail_it() -> None:
    unit = (DEPLOY / "systemd" / "earthx-watch.service").read_text(encoding="utf-8")
    for line in ("User=earthx", "SupplementaryGroups=systemd-journal", "SuccessExitStatus=1 3",
                 "ExecStart=/usr/local/sbin/earthx-watch"):
        assert re.search(rf"^{re.escape(line)}$", unit, re.M), line
    timer = (DEPLOY / "systemd" / "earthx-watch.timer").read_text(encoding="utf-8")
    assert re.search(r"^OnCalendar=\*:2/5$", timer, re.M), "every 5 minutes, off the full hour of the reboot"
