"""The server setup of M6-05 (`deploy/`, docs/plans/m6/m6-05-server-einrichten.md): firewall rules and required steps.

The files are read as text and, where the session's tools allow it, checked by the tools themselves: `bash -n`,
`shellcheck`, `nft -c` and the DOCKER-USER script in a throwaway network namespace (`unshare -rn`). Nothing here
touches the network of the machine that runs the tests.
"""

from __future__ import annotations

import ipaddress
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
SETUP = DEPLOY / "setup.sh"
HOST_NFT = DEPLOY / "firewall" / "host.nft"
DOCKER_USER = DEPLOY / "firewall" / "docker-user.sh"
HW_EVENT = DEPLOY / "monitoring" / "hw-event.sh"
REBOOT = DEPLOY / "maintenance" / "reboot-if-needed.sh"
REBOOT_TIMER = DEPLOY / "systemd" / "earthx-reboot.timer.in"
FIREWALL_UNIT = DEPLOY / "systemd" / "earthx-firewall.service"
DOCKER_USER_UNIT = DEPLOY / "systemd" / "earthx-docker-user.service"
AUTH_EGRESS_UNIT = DEPLOY / "systemd" / "earthx-auth-egress.service"
AUTH_EGRESS_TIMER = DEPLOY / "systemd" / "earthx-auth-egress.timer"
CHECK_SECRETS = DEPLOY / "check-secrets.sh"
RELEASE = DEPLOY / "release.sh"
SHIP = DEPLOY / "ship.sh"
BACKUP = DEPLOY / "backup" / "earthx-backup.sh"
PG_STEPS = DEPLOY / "backup" / "pg-steps.sh"
PROBE = DEPLOY / "backup" / "probe-bucket.sh"
WATCH = DEPLOY / "monitoring" / "watch.sh"
HEARTBEAT = DEPLOY / "monitoring" / "heartbeat.sh"
HARVEST = DEPLOY / "harvest-cycle.sh"
HARVEST_STOP = DEPLOY / "harvest-stop.sh"
NETBLOCK = DEPLOY / "firewall" / "netblock.sh"
AUTH_START = DEPLOY / "auth" / "start.sh"
AUTH_DB = DEPLOY / "auth" / "db.sh"
AUTH_RESET_FLOW = DEPLOY / "auth" / "reset-flow.sh"
IDENTITY_DB = DEPLOY / "identity" / "db.sh"
PRUNE = DEPLOY / "harvest-prune.sh"
DUMP_PRUNE = DEPLOY / "dump-prune.sh"
WAL = DEPLOY / "backup" / "earthx-wal.sh"
WAL_START = DEPLOY / "pgbackrest" / "start.sh"
SCRIPTS = [
    SETUP, DOCKER_USER, HW_EVENT, REBOOT, CHECK_SECRETS, RELEASE, SHIP, BACKUP, PG_STEPS, PROBE, WATCH, HEARTBEAT, HARVEST, PRUNE,
    DUMP_PRUNE, AUTH_START, AUTH_DB, AUTH_RESET_FLOW, IDENTITY_DB, HARVEST_STOP, NETBLOCK, WAL, WAL_START,
]  # fmt: skip


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def code_lines(path: Path) -> list[str]:
    """The lines of a shell or nft file without comments and blank lines."""
    lines = (line.split("#", 1)[0].strip() for line in text(path).splitlines())
    return [line for line in lines if line]


def bash_array(name: str, source: str) -> list[str]:
    match = re.search(rf"^{name}=\((.*?)\)", source, re.S | re.M)
    assert match, name
    return match.group(1).split()


# --- the scripts as a whole ------------------------------------------------------------------------------------

@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_every_script_parses_and_stops_on_errors(path: Path) -> None:
    subprocess.run(["bash", "-n", str(path)], check=True)
    assert text(path).startswith("#!/usr/bin/env bash\n")
    if path is not HW_EVENT:  # called by mdadm and smartd; it must log even when a variable is missing
        assert "set -euo pipefail" in text(path)


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck is not installed")
def test_shellcheck_finds_nothing() -> None:
    # Findings differ between versions (0.11 in the session did not report SC2015 that the runner's did, M6-07), so
    # a red run names the version and shows every finding.
    version = subprocess.run(["shellcheck", "--version"], capture_output=True, text=True, check=False).stdout
    result = subprocess.run(
        ["shellcheck", "-x", *map(str, SCRIPTS)], capture_output=True, text=True, check=False, cwd=DEPLOY
    )
    assert result.returncode == 0, f"{version.strip()}\n\n{result.stdout}{result.stderr}"


def test_every_file_setup_installs_is_in_the_repo() -> None:
    for rel in re.findall(r'"\$HERE/([^"]+)"', text(SETUP)):
        assert (DEPLOY / rel).is_file(), rel


# Hosts of others that deploy/ may name, without a port: where setup.sh fetches from, and for the check of the proxy
# (M6-04) and Beszel's hub (M6-09) the container itself, Let's Encrypt's staging directory and the public endpoint of the object store (M6-03 §2.5).
PUBLIC_HOSTS = {
    "github.com",
    # The API of GitHub for the Git path of the harvest run (M6-10 PR 2); its token is a secret on the server.
    "api.github.com",
    "download.docker.com",
    "localhost",
    "acme-staging-v02.api.letsencrypt.org",
    "fsn1.your-objectstorage.com",
    # The S3 endpoint of the backup at Scaleway, from the region in the settings (M6-08).
    "s3.$REGION.scw.cloud",
    # The way back of the watcher's critical findings (M6-09, P11 = 1); the topic is a secret on the server.
    "ntfy.sh",
    # The namespace of the SVG logo in Keycloak's theme (M6-17a); never requested.
    "www.w3.org",
    # In the comment of Keycloak's inline script for Firefox (keycloak.v2 template.ftl, Keycloak 26.8.3), a workaround
    # for a bug of Firefox; the copy keeps the script byte for byte, its hash H3 stands in the CSP of /auth/ (M6-34).
    "bugzilla.mozilla.org",
    # The stack probe on Otto's computer (M6-35): its name under .localhost (RFC 6761, never resolved outside the
    # computer), the service name of Keycloak in its own network and the object store it names without one.
    "earthx.localhost",
    "auth",
    "objectstore.probe.invalid",
    # The service name of the mail catcher in the network of the probe of Keycloak, where check.sh reads the mails (M6-37).
    "mailpit",
    # The synthetic provider of the probe with the overlay keys (M5-45 plan §13): under .invalid, never resolved.
    "www.probe.invalid",
    "catalogue.probe.invalid",
    "data.probe.invalid",
    # Its object store since M5-48 (docs/plans/m5/m5-48-jobs-mit-key.md §3): a second Silo in the network of the probe.
    "store.probe.invalid",
}
# Data of others, checked by its hash (backend/tests/test_deploy_auth.py): the list of common passwords (M6-17a K7).
NOT_OURS = {DEPLOY / "auth" / "blacklist" / name for name in ("10k-most-common.txt", "xato-net-1000000-min12.txt")}


def address_or_none(literal: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The address a dotted quad names, or None for digits that are none (`614.025.219.03` in the path of an SVG icon, M6-34)."""
    try:
        return ipaddress.ip_address(literal)
    except ValueError:
        return None


@pytest.mark.parametrize(
    ("literal", "expected"),
    [("614.025.219.03", None), ("1.2.3.256", None), ("10.0.0.1", "10.0.0.1"), ("127.0.0.1", "127.0.0.1")],
)
def test_digits_that_are_no_address_are_skipped_and_an_address_is_kept(literal: str, expected: str | None) -> None:
    address = address_or_none(literal)
    assert (None if address is None else str(address)) == expected


@pytest.mark.parametrize("path", sorted(set(DEPLOY.rglob("*.*")) - NOT_OURS), ids=lambda p: p.name)
def test_no_address_host_name_or_secret_of_ours(path: Path) -> None:
    body = text(path)
    # A shell variable (`https://$domain/health` in release.sh, M6-07), a value of a template (`{{ $domain | html }}`
    # on the page of M6-11) or a placeholder of Caddy (`{$EARTHX_DOMAIN}`, the probe of M6-35) names no host in the file;
    # a port is no part of the host (Beszel's hub, M6-09).
    hosts = {
        host.split(":")[0]
        for host in re.findall(r"https?://([^/\s\"']+)", body)
        if not host.startswith(("$", "{{", "{$"))
    }
    assert hosts <= PUBLIC_HOSTS, hosts
    for literal in re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", body):
        address = address_or_none(literal)
        if address is None:
            continue
        assert not address.is_global or address.is_multicast, f"{path.name}: {literal}"
    # A file of the secrets dir named in a message (`postgres/password: empty`, check-secrets.sh) is no value.
    assert not re.search(r"(?i)(?<!/)(password|token|secret)\s*[=:]\s*\S", body.replace("SECRETS_DIR", ""))


# --- host firewall -----------------------------------------------------------------------------------------------

def test_the_host_accepts_only_ssh_http_and_https() -> None:
    lines = code_lines(HOST_NFT)
    assert "type filter hook input priority filter; policy drop;" in lines
    accepted = [line for line in lines if line.endswith(" accept") and "dport" in line]
    assert accepted == ["tcp dport 22 accept", "tcp dport { 80, 443 } accept", "udp dport 443 accept"]


def test_ssh_is_limited_per_address_before_it_is_accepted() -> None:
    lines = code_lines(HOST_NFT)
    accept = lines.index("tcp dport 22 accept")
    for family in ("ip saddr", "ip6 saddr"):
        limit = next(i for i, line in enumerate(lines) if "tcp dport 22" in line and family + " limit rate over" in line)
        assert limit < accept and lines[limit].endswith(" drop")


def test_the_host_table_leaves_dockers_rules_and_forwarding_alone() -> None:
    lines = code_lines(HOST_NFT)
    # A reload replaces only this table, atomically; `flush ruleset` would also drop Docker's iptables-nft rules.
    assert lines[:2] == ["table inet earthx", "delete table inet earthx"]
    assert not any("flush ruleset" in line for line in lines)
    assert [line for line in lines if "hook" in line] == ["type filter hook input priority filter; policy drop;"]


def test_nft_accepts_the_host_table() -> None:
    nft = shutil.which("nft") or "/usr/sbin/nft"
    if not Path(nft).exists():
        pytest.skip("nft is not installed")
    check = subprocess.run([nft, "-c", "-f", str(HOST_NFT)], capture_output=True, text=True)
    if "Operation not permitted" in check.stderr:
        pytest.skip("nft -c needs netlink here")
    assert check.returncode == 0, check.stderr


def test_the_firewall_unit_loads_before_the_network_and_never_flushes() -> None:
    unit = text(FIREWALL_UNIT)
    assert "Before=network-pre.target" in unit and "WantedBy=sysinit.target" in unit
    assert "ExecStart=/usr/sbin/nft -f /etc/earthx/firewall.nft" in unit
    assert not re.search(r"^ExecStop", unit, re.M)


# --- containers: DOCKER-USER -------------------------------------------------------------------------------------

REQUIRED_V4 = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16", "127.0.0.0/8"]
REQUIRED_V6 = ["fc00::/7", "fe80::/10", "::ffff:0:0/96", "::/96", "64:ff9b::/96", "64:ff9b:1::/48", "2002::/16"]
# Count as global but reach no public host of ours (M6-04 L2): behind a NAT64 its prefix reaches any IPv4 address,
# private ones included; the old site-local prefix is deprecated and never assigned (RFC 3879).
GLOBAL_BUT_BLOCKED = [ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("fec0::/10")]


def test_containers_reach_no_private_shared_link_local_or_metadata_address() -> None:
    source = text(DOCKER_USER)
    v4 = [ipaddress.ip_network(n) for n in bash_array("BLOCKED_V4", source)]
    v6 = [ipaddress.ip_network(n) for n in bash_array("BLOCKED_V6", source)]
    for net in REQUIRED_V4:
        assert ipaddress.ip_network(net) in v4, net
    for net in REQUIRED_V6:
        assert ipaddress.ip_network(net) in v6, net
    metadata = [ipaddress.ip_address("169.254.169.254"), ipaddress.ip_address("fd00:ec2::254")]
    assert any(metadata[0] in n for n in v4) and any(metadata[1] in n for n in v6)
    # Nothing public is blocked: the harvest and the tiles go to public hosts.
    public = [n for n in v4 + v6 if n.network_address.is_global and not n.is_multicast]
    assert public == GLOBAL_BUT_BLOCKED


def _v6_forms(address: ipaddress.IPv4Address) -> list[ipaddress.IPv6Address]:
    """The ways an IPv4 address can be written as an IPv6 destination: compatible, mapped, NAT64 and 6to4."""
    n = int(address)
    return [
        ipaddress.IPv6Address(n),
        ipaddress.IPv6Address(0xFFFF << 32 | n),
        ipaddress.IPv6Address(0x64FF9B << 96 | n),
        ipaddress.IPv6Address(0x2002 << 112 | n << 80),
    ]


def test_every_blocked_ipv4_network_is_blocked_in_its_ipv6_forms_too() -> None:
    """M6-04 L2: a container on the proxy's IPv6 network must not reach 10.0.0.1 as ::ffff:a00:1 or 64:ff9b::a00:1."""
    source = text(DOCKER_USER)
    v4 = [ipaddress.ip_network(n) for n in bash_array("BLOCKED_V4", source)]
    v6 = [ipaddress.ip_network(n) for n in bash_array("BLOCKED_V6", source)]
    for net in v4:
        for address in (net.network_address, net.broadcast_address):
            for form in _v6_forms(address):
                assert any(form in blocked for blocked in v6), f"{address} as {form}"


def test_the_ipv6_list_matches_the_ipv4_list_in_kind() -> None:
    """Loopback, unspecified, benchmarking, IETF protocol assignments, Teredo, discard, site-local."""
    v6 = [ipaddress.ip_network(n) for n in bash_array("BLOCKED_V6", text(DOCKER_USER))]
    for literal in ("::", "::1", "2001:2::1", "2001::1", "2001:0:4136:e378::1", "100::1", "fec0::1", "fd00:ec2::254"):
        assert any(ipaddress.ip_address(literal) in n for n in v6), literal


def test_from_outside_only_the_proxy_ports_reach_a_container() -> None:
    assert bash_array("INBOUND", text(DOCKER_USER)) == ["tcp:80", "tcp:443", "udp:443"]
    assert bash_array("BRIDGES", text(DOCKER_USER)) == ["docker0", "br-+"]


def test_the_rules_go_into_docker_user_for_both_families_and_fail_without_dockers_jump() -> None:
    source = text(DOCKER_USER)
    assert 'rules iptables icmp-admin-prohibited "${BLOCKED_V4[@]}"' in source
    assert 'rules ip6tables icmp6-adm-prohibited "${BLOCKED_V6[@]}"' in source
    assert '-C FORWARD -j DOCKER-USER' in source


def test_the_docker_user_unit_follows_every_start_of_docker() -> None:
    unit = text(DOCKER_USER_UNIT)
    for line in ("After=docker.service", "PartOf=docker.service", "WantedBy=docker.service",
                 "ExecStart=/usr/local/sbin/earthx-docker-user"):
        assert line in unit, line


def _in_namespace(script: str, **env: str) -> subprocess.CompletedProcess[str]:
    if not shutil.which("unshare") or not shutil.which("iptables"):
        pytest.skip("unshare or iptables is not installed")
    probe = subprocess.run(["unshare", "-rn", "iptables", "-w", "-n", "-L", "FORWARD"], capture_output=True)
    if probe.returncode != 0:
        pytest.skip("no network namespace without root here")
    # unshare -rn shares the file system: the status file goes to a directory of its own, never to a system path.
    with tempfile.TemporaryDirectory() as status_dir:
        return subprocess.run(["unshare", "-rn", "bash", "-c", script], capture_output=True, text=True,
                              env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "SCRIPT": str(DOCKER_USER),
                                   "EARTHX_AUTH_SETTINGS": "/nonexistent", "EARTHX_AUTH_RESOLV": "/nonexistent",
                                   "EARTHX_AUTH_RESOLV_UPSTREAM": "/nonexistent",
                                   "EARTHX_AUTH_STATUS": f"{status_dir}/status",
                                   "EARTHX_BLOCKED_NETS": "/nonexistent",
                                   "EARTHX_NETBLOCK_STATUS": f"{status_dir}/netblock", **env})


DOCKERS_JUMP = "for t in iptables ip6tables; do $t -N DOCKER-USER; $t -A FORWARD -j DOCKER-USER; done; "


def test_docker_user_in_a_namespace_gives_the_same_chain_twice() -> None:
    run = _in_namespace(DOCKERS_JUMP + 'bash "$SCRIPT" >/dev/null && iptables -S DOCKER-USER && echo == && '
                        'bash "$SCRIPT" >/dev/null && iptables -S DOCKER-USER && echo == && ip6tables -S EARTHX-EGRESS')
    assert run.returncode == 0, run.stderr
    first, second, egress_v6 = (part.strip().splitlines() for part in run.stdout.split("=="))
    assert first == second
    assert first[1:3] == ["-A DOCKER-USER -i docker0 -j EARTHX-NETBLOCK", "-A DOCKER-USER -i br-+ -j EARTHX-NETBLOCK"]
    assert first[3] == "-A DOCKER-USER -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN"
    assert first[4] == "-A DOCKER-USER -i br-earthx-kc -j EARTHX-AUTH", "Keycloak's network before the general rules"
    assert first[5] == "-A DOCKER-USER -i br-earthx-bk -j EARTHX-BACKUP", "the way out of postgres before them too"
    assert first[-1] == "-A DOCKER-USER -j DROP"
    assert "-A DOCKER-USER -i br-+ -j EARTHX-EGRESS" in first
    assert "-A DOCKER-USER -p tcp -m conntrack --ctorigdstport 443 -j RETURN" in first
    assert egress_v6[1:3] == ["-A EARTHX-EGRESS -o docker0 -j RETURN", "-A EARTHX-EGRESS -o br-+ -j RETURN"]
    assert "-A EARTHX-EGRESS -d fc00::/7 -j EARTHX-BLOCKED" in egress_v6


def test_docker_user_fails_when_docker_does_not_jump_to_the_chain() -> None:
    run = _in_namespace('bash "$SCRIPT"')
    assert run.returncode != 0
    assert "does not jump to DOCKER-USER" in run.stderr


# --- Keycloak's way out: only the SMTP relay (M6-17a, KLAERUNGEN B8 I13) -----------------------------------------

class Relay:
    """docker-user.sh in a namespace with compose.env, a stand-in for getent, the status file and the server's resolver
    files (resolv.conf and that of systemd-resolved; no nameserver until a test writes one) under tmp_path."""

    def __init__(self, tmp_path: Path) -> None:
        self.dir = tmp_path
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        getent = bin_dir / "getent"
        getent.write_text('#!/bin/sh\n[ "$1" = ahostsv4 ] || exit 2\ncase $2 in\n  relay.example.test) cat "$ANSWER" ;;\n'
                          '  s3.fr-par.scw.cloud) cat "$ANSWER.backup" ;;\n  *) exit 2 ;;\nesac\n')
        getent.chmod(0o755)
        self.settings = tmp_path / "compose.env"
        self.answer = tmp_path / "answer"
        self.status = tmp_path / "status"
        self.resolv = tmp_path / "resolv.conf"
        self.upstream = tmp_path / "resolved.conf"
        self.resolv.write_text("search example.test\n")
        self.settings.write_text('EARTHX_DOMAIN=example.test\nEARTHX_SMTP_HOST="relay.example.test"\n')
        self.answer.write_text("")

    def run(self, script: str) -> subprocess.CompletedProcess[str]:
        return _in_namespace(DOCKERS_JUMP + script, PATH=f"{self.dir / 'bin'}:/usr/sbin:/usr/bin:/sbin:/bin",
                             EARTHX_AUTH_SETTINGS=str(self.settings), EARTHX_AUTH_STATUS=str(self.status),
                             EARTHX_AUTH_RESOLV=str(self.resolv), EARTHX_AUTH_RESOLV_UPSTREAM=str(self.upstream),
                             ANSWER=str(self.answer))

    def resolves(self, *addresses: str) -> str:
        """The script line that makes getent answer with these addresses, as getent ahostsv4 prints them."""
        lines = "".join(f"{a} STREAM relay.example.test\\n{a} DGRAM\\n" for a in addresses)
        return f'printf "{lines}" > "$ANSWER"; '


@pytest.fixture
def relay(tmp_path: Path) -> Relay:
    return Relay(tmp_path)


def _allows(listing: str) -> list[str]:
    return [line for line in listing.splitlines() if line.startswith("-A EARTHX-AUTH ")]


def test_keycloak_reaches_only_port_587_of_the_relays_public_addresses(relay: Relay) -> None:
    relay.answer.write_text("203.0.113.5 STREAM relay.example.test\n203.0.113.5 DGRAM\n10.0.0.1 STREAM\n"
                            "169.254.169.254 STREAM\n203.0.113.9 STREAM\n")
    run = relay.run('bash "$SCRIPT" && iptables -S EARTHX-AUTH && echo == && ip6tables -S EARTHX-AUTH '
                    '&& echo == && iptables -S EARTHX-AUTH-BLOCKED')
    assert run.returncode == 0, run.stderr
    v4, v6, blocked = run.stdout.split("==")
    assert _allows(v4) == [
        "-A EARTHX-AUTH -d 203.0.113.9/32 -p tcp -m tcp --dport 587 -j RETURN",
        "-A EARTHX-AUTH -d 203.0.113.5/32 -p tcp -m tcp --dport 587 -j RETURN",
        "-A EARTHX-AUTH -j EARTHX-AUTH-BLOCKED",
    ]
    assert _allows(v6) == ["-A EARTHX-AUTH -j EARTHX-AUTH-BLOCKED"], "auth-out has no IPv6: everything is rejected"
    assert '--log-prefix "earthx-auth-blocked: "' in blocked and "-j REJECT" in blocked
    assert "blocked address" in run.stderr
    assert relay.status.read_text() == "relay=set\nallowed=2\nresolvers=0\n"
    assert relay.status.stat().st_mode & 0o777 == 0o644
    for secret in ("relay.example.test", "203.0.113", "10.0.0.1"):
        assert secret not in run.stdout.split("-N EARTHX-AUTH")[0] + run.stderr, secret


def test_the_refresh_adds_new_addresses_before_it_drops_old_ones(relay: Relay) -> None:
    run = relay.run(relay.resolves("203.0.113.5", "203.0.113.9") + 'bash "$SCRIPT" >/dev/null && '
                    + relay.resolves("203.0.113.9", "203.0.113.7")
                    + 'bash -x "$SCRIPT" --relay 2>"$ANSWER.trace" >/dev/null && iptables -S EARTHX-AUTH '
                    '&& echo == && grep -E "iptables -w -[ID] EARTHX-AUTH" "$ANSWER.trace"')
    assert run.returncode == 0, run.stderr
    chain, trace = run.stdout.split("==")
    assert _allows(chain) == [
        "-A EARTHX-AUTH -d 203.0.113.7/32 -p tcp -m tcp --dport 587 -j RETURN",
        "-A EARTHX-AUTH -d 203.0.113.9/32 -p tcp -m tcp --dport 587 -j RETURN",
        "-A EARTHX-AUTH -j EARTHX-AUTH-BLOCKED",
    ]
    steps = trace.strip().splitlines()
    assert len(steps) == 2 and "-I EARTHX-AUTH 1 -d 203.0.113.7" in steps[0] and "-D EARTHX-AUTH -d 203.0.113.5" in steps[1]


def test_a_refresh_without_an_answer_keeps_the_allows_a_changed_setting_drops_them(relay: Relay) -> None:
    keep = relay.run(relay.resolves("203.0.113.5") + 'bash "$SCRIPT" >/dev/null && : > "$ANSWER" && '
                     'bash "$SCRIPT" --relay >/dev/null && iptables -S EARTHX-AUTH')
    assert keep.returncode == 0, keep.stderr
    assert "did not resolve" in keep.stderr and "203.0.113" not in keep.stderr
    assert _allows(keep.stdout)[0] == "-A EARTHX-AUTH -d 203.0.113.5/32 -p tcp -m tcp --dport 587 -j RETURN"
    assert relay.status.read_text() == "relay=set\nallowed=1\nresolvers=0\n"
    drop = relay.run(relay.resolves("203.0.113.5") + 'bash "$SCRIPT" >/dev/null && '
                     f'echo EARTHX_SMTP_HOST= > {relay.settings} && bash "$SCRIPT" --relay >/dev/null && iptables -S EARTHX-AUTH')
    assert drop.returncode == 0, drop.stderr
    assert _allows(drop.stdout) == ["-A EARTHX-AUTH -j EARTHX-AUTH-BLOCKED"]


def _dns(address: str) -> list[str]:
    return [f"-A EARTHX-AUTH -d {address}/32 -p {proto} -m {proto} --dport 53 -j RETURN" for proto in ("tcp", "udp")]


def test_with_a_relay_keycloak_reaches_only_port_53_of_the_servers_public_resolvers(relay: Relay) -> None:
    relay.resolv.write_text("# nameserver 198.51.100.99\nsearch example.test\nnameserver 198.51.100.53\n"
                            "nameserver 192.168.1.1\nnameserver 127.0.0.1\nnameserver 2001:db8::53\n"
                            "  nameserver\t198.51.100.54\noptions edns0\n")
    run = relay.run(relay.resolves("203.0.113.5") + 'bash "$SCRIPT" && iptables -S EARTHX-AUTH')
    assert run.returncode == 0, run.stderr
    allows = _allows(run.stdout)
    assert sorted(allows[:-1]) == sorted(
        [*_dns("198.51.100.53"), *_dns("198.51.100.54"),
         "-A EARTHX-AUTH -d 203.0.113.5/32 -p tcp -m tcp --dport 587 -j RETURN"]
    ), "no other port, no private, loopback or IPv6 resolver, no commented line"
    assert allows[-1] == "-A EARTHX-AUTH -j EARTHX-AUTH-BLOCKED"
    assert run.stderr.count("a resolver of the server has a blocked address") == 2
    assert relay.status.read_text() == "relay=set\nallowed=1\nresolvers=2\n"
    for secret in ("198.51.100", "192.168", "127.0.0.1", "203.0.113"):
        assert secret not in run.stdout.split("-N EARTHX-AUTH")[0] + run.stderr, secret


@pytest.mark.parametrize(("upstream", "allowed"), [("nameserver 198.51.100.53\n", ["198.51.100.53"]), (None, [])],
                         ids=["upstream", "no-upstream"])
def test_behind_the_stub_of_systemd_resolved_its_own_resolvers_count(
    relay: Relay, upstream: str | None, allowed: list[str]
) -> None:
    relay.resolv.write_text("nameserver 127.0.0.53\noptions edns0 trust-ad\n")
    if upstream is not None:
        relay.upstream.write_text(upstream)
    run = relay.run(relay.resolves("203.0.113.5") + 'bash "$SCRIPT" >/dev/null && iptables -S EARTHX-AUTH')
    assert run.returncode == 0, run.stderr
    assert sorted(_allows(run.stdout)[:-2]) == sorted(rule for address in allowed for rule in _dns(address))
    assert relay.status.read_text() == f"relay=set\nallowed=1\nresolvers={len(allowed)}\n"


def test_the_refresh_follows_the_resolvers_new_ones_first_and_drops_them_with_the_relay(relay: Relay) -> None:
    relay.resolv.write_text("nameserver 198.51.100.53\n")
    run = relay.run(relay.resolves("203.0.113.5") + 'bash "$SCRIPT" >/dev/null && '
                    f'echo nameserver 198.51.100.54 > {relay.resolv} && '
                    'bash -x "$SCRIPT" --relay 2>"$ANSWER.trace" >/dev/null && iptables -S EARTHX-AUTH && echo == && '
                    'grep -E "iptables -w -[ID] EARTHX-AUTH" "$ANSWER.trace" && echo == && '
                    f'echo EARTHX_SMTP_HOST= > {relay.settings} && bash "$SCRIPT" --relay >/dev/null && '
                    'iptables -S EARTHX-AUTH')
    assert run.returncode == 0, run.stderr
    chain, trace, dropped = run.stdout.split("==")
    assert sorted(_allows(chain)[:-2]) == sorted(_dns("198.51.100.54"))
    steps = trace.strip().splitlines()
    assert len(steps) == 4 and all("-I EARTHX-AUTH 1 -d 198.51.100.54" in step for step in steps[:2])
    assert all("-D EARTHX-AUTH -d 198.51.100.53" in step for step in steps[2:])
    assert _allows(dropped) == ["-A EARTHX-AUTH -j EARTHX-AUTH-BLOCKED"]
    assert relay.status.read_text() == "relay=unset\nallowed=0\nresolvers=0\n"


def test_the_refresh_leaves_the_rest_of_the_firewall_alone(relay: Relay) -> None:
    run = relay.run(relay.resolves("203.0.113.5") + 'bash "$SCRIPT" >/dev/null && iptables -S DOCKER-USER > "$ANSWER.before" '
                    '&& iptables -S EARTHX-EGRESS >> "$ANSWER.before" && bash "$SCRIPT" --relay >/dev/null '
                    '&& iptables -S DOCKER-USER > "$ANSWER.after" && iptables -S EARTHX-EGRESS >> "$ANSWER.after" '
                    '&& cmp "$ANSWER.before" "$ANSWER.after"')
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.parametrize("settings", ["", "EARTHX_SMTP_HOST=\n", "EARTHX_SMTP_HOST=relay.example.test;reboot\n",
                                      "EARTHX_SMTP_HOST=unknown.example.test\n"],
                         ids=["no-setting", "empty", "no-host-name", "unknown"])
def test_without_a_resolvable_relay_keycloak_reaches_nothing(relay: Relay, settings: str) -> None:
    relay.settings.write_text(settings)
    relay.resolv.write_text("nameserver 198.51.100.53\n")
    run = relay.run(relay.resolves("203.0.113.5") + 'bash "$SCRIPT" >/dev/null && iptables -S EARTHX-AUTH')
    assert run.returncode == 0, run.stderr
    assert _allows(run.stdout) == ["-A EARTHX-AUTH -j EARTHX-AUTH-BLOCKED"]
    assert relay.status.read_text().endswith("allowed=0\nresolvers=0\n"), "no relay, no name to look up"


def test_the_relay_setting_is_read_as_text_never_run(relay: Relay) -> None:
    marker = relay.dir / "ran"
    relay.settings.write_text(f"EARTHX_SMTP_HOST=$(touch {marker})\ntouch {marker}\n")
    run = relay.run('bash "$SCRIPT" >/dev/null')
    assert run.returncode == 0, run.stderr
    assert not marker.exists()


@pytest.mark.parametrize("kind", ["directory", "link"])
def test_the_status_file_never_replaces_anything_but_a_regular_file(relay: Relay, kind: str) -> None:
    target = relay.dir / "target"
    target.write_text("kept\n")
    if kind == "directory":
        relay.status.mkdir()
    else:
        relay.status.symlink_to(target)
    run = relay.run('bash "$SCRIPT"')
    assert run.returncode == 1 and "no regular file" in run.stderr
    assert target.read_text() == "kept\n"
    assert relay.status.is_dir() if kind == "directory" else relay.status.is_symlink()


def test_the_refresh_needs_the_chains_and_takes_no_other_argument(relay: Relay) -> None:
    missing = relay.run('bash "$SCRIPT" --relay')
    assert missing.returncode == 1 and "EARTHX-AUTH is missing" in missing.stderr
    only_auth = relay.run('bash "$SCRIPT" >/dev/null && iptables -F DOCKER-USER && iptables -F EARTHX-SMTP && '
                          'iptables -X EARTHX-SMTP && bash "$SCRIPT" --relay')
    assert only_auth.returncode == 1 and "EARTHX-SMTP is missing" in only_auth.stderr
    no_backup = relay.run('bash "$SCRIPT" >/dev/null && iptables -F DOCKER-USER && iptables -F EARTHX-BACKUP && '
                          'iptables -X EARTHX-BACKUP && bash "$SCRIPT" --relay')
    assert no_backup.returncode == 1 and "EARTHX-BACKUP is missing" in no_backup.stderr
    wrong = relay.run('bash "$SCRIPT" --all')
    assert wrong.returncode == 2 and "usage" in wrong.stderr


# --- The way out of postgres: only the S3 endpoint of the WAL archive (M6-23, KLAERUNGEN B8 I16) -------------------

WAL_ON = "EARTHX_WAL_ARCHIVE=on\nEARTHX_BACKUP_REGION=fr-par\n"


def _backup(listing: str) -> list[str]:
    return [line for line in listing.splitlines() if line.startswith("-A EARTHX-BACKUP ")]


def _to_endpoint(*addresses: str) -> list[str]:
    return [f"-A EARTHX-BACKUP -d {address}/32 -p tcp -m tcp --dport 443 -j RETURN" for address in addresses]


def _endpoint(*addresses: str) -> str:
    lines = "".join(f"{a} STREAM s3.fr-par.scw.cloud\\n{a} DGRAM\\n" for a in addresses)
    return f'printf "{lines}" > "$ANSWER.backup"; '


def test_postgres_reaches_only_port_443_of_the_backup_endpoint_and_the_resolvers(relay: Relay) -> None:
    relay.settings.write_text(WAL_ON)
    relay.resolv.write_text("nameserver 198.51.100.53\nnameserver 10.0.0.53\n")
    (relay.dir / "answer.backup").write_text("203.0.113.20 STREAM s3.fr-par.scw.cloud\n10.0.0.1 STREAM\n"
                                              "203.0.113.21 STREAM\n")
    run = relay.run('bash "$SCRIPT" && iptables -S EARTHX-BACKUP && echo == && ip6tables -S EARTHX-BACKUP && echo == '
                    '&& iptables -S EARTHX-BACKUP-BLOCKED')
    assert run.returncode == 0, run.stderr
    v4, v6, blocked = run.stdout.split("==")
    allows = _backup(v4)
    assert sorted(allows[:-1]) == sorted([*_to_endpoint("203.0.113.20", "203.0.113.21"),
                                          *(rule.replace("EARTHX-AUTH", "EARTHX-BACKUP") for rule in _dns("198.51.100.53"))])
    assert allows[-1] == "-A EARTHX-BACKUP -j EARTHX-BACKUP-BLOCKED"
    assert _backup(v6) == ["-A EARTHX-BACKUP -j EARTHX-BACKUP-BLOCKED"], "backup-out has no IPv6: everything is rejected"
    assert '--log-prefix "earthx-backup-blocked: "' in blocked and "-j REJECT" in blocked
    assert "the backup endpoint resolves to a blocked address" in run.stderr
    for secret in ("203.0.113", "10.0.0.1", "198.51.100", "scw.cloud"):
        assert secret not in run.stdout.split("-N EARTHX-BACKUP")[0] + run.stderr, secret


@pytest.mark.parametrize("settings", ["", "EARTHX_WAL_ARCHIVE=off\nEARTHX_BACKUP_REGION=fr-par\n",
                                      "EARTHX_BACKUP_REGION=fr-par\n", "EARTHX_WAL_ARCHIVE=on\nEARTHX_BACKUP_REGION=us-east-1\n",
                                      "EARTHX_WAL_ARCHIVE=on\nEARTHX_BACKUP_REGION=fr-par;reboot\n"],
                         ids=["no-settings", "off", "no-switch", "other-region", "no-region-name"])
def test_without_the_archive_on_postgres_reaches_nothing_outside(relay: Relay, settings: str) -> None:
    relay.settings.write_text(settings)
    relay.resolv.write_text("nameserver 198.51.100.53\n")
    run = relay.run(_endpoint("203.0.113.20") + 'bash "$SCRIPT" >/dev/null && iptables -S EARTHX-BACKUP')
    assert run.returncode == 0, run.stderr
    assert _backup(run.stdout) == ["-A EARTHX-BACKUP -j EARTHX-BACKUP-BLOCKED"], "no port 443, no resolver"


def test_the_refresh_follows_the_endpoint_keeps_it_without_an_answer_and_drops_it_when_switched_off(relay: Relay) -> None:
    relay.settings.write_text(WAL_ON)
    run = relay.run(_endpoint("203.0.113.20", "203.0.113.21") + 'bash "$SCRIPT" >/dev/null && '
                    + _endpoint("203.0.113.21", "203.0.113.22")
                    + 'bash -x "$SCRIPT" --relay 2>"$ANSWER.trace" >/dev/null && iptables -S EARTHX-BACKUP && echo == && '
                    'grep -E "iptables -w -[ID] EARTHX-BACKUP" "$ANSWER.trace" && echo == && : > "$ANSWER.backup" && '
                    'bash "$SCRIPT" --relay >/dev/null 2>"$ANSWER.err" && iptables -S EARTHX-BACKUP && echo == && '
                    f'echo EARTHX_WAL_ARCHIVE=off > {relay.settings} && bash "$SCRIPT" --relay >/dev/null && '
                    'iptables -S EARTHX-BACKUP')
    assert run.returncode == 0, run.stderr
    chain, trace, kept, dropped = run.stdout.split("==")
    assert _backup(chain) == [*_to_endpoint("203.0.113.22", "203.0.113.21"), "-A EARTHX-BACKUP -j EARTHX-BACKUP-BLOCKED"]
    steps = trace.strip().splitlines()
    assert len(steps) == 2 and "-I EARTHX-BACKUP 1 -d 203.0.113.22" in steps[0] and "-D EARTHX-BACKUP -d 203.0.113.20" in steps[1]
    assert _backup(kept) == _backup(chain), "a name that does not resolve for a moment keeps the allows"
    assert _backup(dropped) == ["-A EARTHX-BACKUP -j EARTHX-BACKUP-BLOCKED"]


# --- Port 587 of the other containers: only the same relay (M6-17b §4.4a, KLAERUNGEN B8 I15) ----------------------

def _smtp(listing: str) -> list[str]:
    return [line for line in listing.splitlines() if line.startswith("-A EARTHX-SMTP ")]


def _to_relay(*addresses: str) -> list[str]:
    return [f"-A EARTHX-SMTP -d {address}/32 -p tcp -m tcp --dport 587 -j RETURN" for address in addresses]


def test_port_587_from_a_container_goes_only_to_the_relay_before_the_general_rules(relay: Relay) -> None:
    relay.resolv.write_text("nameserver 198.51.100.53\n")
    relay.answer.write_text("203.0.113.5 STREAM relay.example.test\n10.0.0.1 STREAM\n203.0.113.9 STREAM\n")
    run = relay.run('bash "$SCRIPT" && iptables -S DOCKER-USER && echo == && iptables -S EARTHX-SMTP && echo == '
                    '&& ip6tables -S EARTHX-SMTP && echo == && iptables -S EARTHX-SMTP-BLOCKED && echo == '
                    '&& ip6tables -S DOCKER-USER')
    assert run.returncode == 0, run.stderr
    docker_user, v4, v6, blocked, docker_user_v6 = (part.strip().splitlines() for part in run.stdout.split("=="))
    for chain in (docker_user, docker_user_v6):
        smtp = [chain.index(f"-A DOCKER-USER -i {bridge} -p tcp -m tcp --dport 587 -j EARTHX-SMTP")
                for bridge in ("docker0", "br-+")]
        assert chain.index("-A DOCKER-USER -i br-earthx-kc -j EARTHX-AUTH") < min(smtp)
        assert max(smtp) < chain.index("-A DOCKER-USER -i docker0 -j EARTHX-EGRESS"), "before any RETURN of a bridge"
    assert sorted(_smtp("\n".join(v4))[:-1]) == sorted(_to_relay("203.0.113.5", "203.0.113.9")), "no port 53, no 10/8"
    assert _smtp("\n".join(v4))[-1] == "-A EARTHX-SMTP -j EARTHX-SMTP-BLOCKED"
    assert _smtp("\n".join(v6)) == ["-A EARTHX-SMTP -j EARTHX-SMTP-BLOCKED"], "the relay's allows are IPv4 only"
    assert '--log-prefix "earthx-smtp-blocked: "' in "\n".join(blocked) and "-j REJECT" in "\n".join(blocked)
    assert relay.status.read_text() == "relay=set\nallowed=2\nresolvers=1\n"
    for secret in ("relay.example.test", "203.0.113", "10.0.0.1", "198.51.100"):
        assert secret not in run.stdout.split("-N DOCKER-USER")[0] + run.stderr, secret


def test_the_refresh_follows_the_relay_on_port_587_new_addresses_first(relay: Relay) -> None:
    run = relay.run(relay.resolves("203.0.113.5", "203.0.113.9") + 'bash "$SCRIPT" >/dev/null && '
                    + relay.resolves("203.0.113.9", "203.0.113.7")
                    + 'bash -x "$SCRIPT" --relay 2>"$ANSWER.trace" >/dev/null && iptables -S EARTHX-SMTP '
                    '&& echo == && grep -E "iptables -w -[ID] EARTHX-SMTP" "$ANSWER.trace" && echo == && '
                    f'echo EARTHX_SMTP_HOST= > {relay.settings} && bash "$SCRIPT" --relay >/dev/null && '
                    'iptables -S EARTHX-SMTP')
    assert run.returncode == 0, run.stderr
    chain, trace, dropped = run.stdout.split("==")
    assert _smtp(chain) == [*_to_relay("203.0.113.7", "203.0.113.9"), "-A EARTHX-SMTP -j EARTHX-SMTP-BLOCKED"]
    steps = trace.strip().splitlines()
    assert len(steps) == 2 and "-I EARTHX-SMTP 1 -d 203.0.113.7" in steps[0] and "-D EARTHX-SMTP -d 203.0.113.5" in steps[1]
    assert _smtp(dropped) == ["-A EARTHX-SMTP -j EARTHX-SMTP-BLOCKED"], "an emptied setting leaves no way to port 587"


@pytest.mark.parametrize("settings", ["", "EARTHX_SMTP_HOST=\n", "EARTHX_SMTP_HOST=unknown.example.test\n"],
                         ids=["no-setting", "empty", "unknown"])
def test_without_a_resolvable_relay_no_container_reaches_port_587(relay: Relay, settings: str) -> None:
    relay.settings.write_text(settings)
    run = relay.run(relay.resolves("203.0.113.5") + 'bash "$SCRIPT" >/dev/null && iptables -S EARTHX-SMTP')
    assert run.returncode == 0, run.stderr
    assert _smtp(run.stdout) == ["-A EARTHX-SMTP -j EARTHX-SMTP-BLOCKED"]


def test_the_refresh_runs_every_15_minutes_after_the_docker_user_rules() -> None:
    unit, timer = text(AUTH_EGRESS_UNIT), text(AUTH_EGRESS_TIMER)
    assert "ExecStart=/usr/local/sbin/earthx-docker-user --relay" in unit
    assert "Requisite=earthx-docker-user.service" in unit and "After=earthx-docker-user.service" in unit
    assert "OnUnitActiveSec=15min" in timer and "WantedBy=timers.target" in timer


# --- the required steps of setup.sh ------------------------------------------------------------------------------

def test_the_steps_are_numbered_without_a_gap() -> None:
    steps = re.findall(r'^step "(\d+)/(\d+) ', text(SETUP), re.M)
    total = int(steps[0][1])
    assert [int(n) for n, _ in steps] == list(range(1, total + 1))
    assert all(int(t) == total for _, t in steps)


def test_ssh_takes_keys_only_and_no_root() -> None:
    source = text(SETUP)
    for line in ("PermitRootLogin no", "PasswordAuthentication no", "KbdInteractiveAuthentication no",
                 "AuthenticationMethods publickey", "AllowGroups $SSH_GROUP", "PermitOpen 127.0.0.1:*"):
        assert f"\n{line}\n" in source, line
    # The drop-in is checked before sshd reloads, and the effective values are read back.
    assert source.index("sshd -t") < source.index("try-reload-or-restart ssh.service") < source.index("sshd -T")
    # Root login goes off only once the admin has a key and a password.
    assert source.index('die "$keys is empty') < source.index("00-earthx.conf")
    assert source.index("has no password") < source.index("00-earthx.conf")


def _dropin(source: str) -> str:
    """The SSH drop-in of step 4 as setup.sh writes it, with the variables of the script filled in."""
    body = source.split("00-earthx.conf 0644 <<EOF; then\n", 1)[1].split("\nEOF\n", 1)[0]
    for name in ("SSH_GROUP", "SERVICE_USER", "RELEASE_COMMAND"):
        value = re.search(rf"^{name}=(.*)$", source, re.M).group(1)  # type: ignore[union-attr]
        body = body.replace(f"${name}", value)
    return body.replace("$CHECKOUTS", re.search(r"^CHECKOUTS=(.*)$", source, re.M).group(1))  # type: ignore[union-attr]


def test_the_service_user_runs_only_release_sh_over_ssh() -> None:
    """M6-07: the deploy key logs in as earthx; the drop-in forces release.sh for any key of it, at its end."""
    source = text(SETUP)
    dropin = _dropin(source)
    match_block = dropin.split("\nMatch User earthx\n", 1)
    assert len(match_block) == 2, "no Match block for earthx"
    assert not re.search(r"^Match ", match_block[0], re.M), "the Match block is not the last part"
    settings = [line.split() for line in match_block[1].splitlines() if line.strip() and not line.startswith("#")]
    assert ["ForceCommand", "/srv/earthx/betrieb/deploy/release.sh"] in settings
    for setting in (["PermitTTY", "no"], ["AllowTcpForwarding", "no"], ["X11Forwarding", "no"], ["PermitTunnel", "no"]):
        assert setting in settings
    assert 'usermod -aG "$SSH_GROUP" "$SERVICE_USER"' in source
    # setup.sh reads the effect back from sshd and stops when release.sh is not forced.
    assert 'grep -qx "forcecommand $RELEASE_COMMAND"' in source
    assert 'sshd -T -C "user=$SERVICE_USER' in source
    assert re.search(r'"\$DATA_DIR/ausgaben" "\$RELEASE_DIR"', source)
    assert re.search(r"^RELEASE_DIR=\$DATA_DIR/release$", source, re.M)


@pytest.mark.skipif(not Path("/usr/sbin/sshd").exists(), reason="sshd is not installed")
def test_sshd_accepts_the_dropin_and_forces_release_sh_for_earthx(tmp_path: Path) -> None:
    """The drop-in through sshd itself: syntax, and the effective values for earthx and for another user."""
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / "host")], check=True)
    dropin = tmp_path / "00-earthx.conf"
    dropin.write_text(_dropin(text(SETUP)) + "\n", encoding="utf-8")
    config = tmp_path / "sshd_config"
    config.write_text(f"HostKey {tmp_path / 'host'}\nInclude {dropin}\n", encoding="utf-8")
    subprocess.run(["/usr/sbin/sshd", "-t", "-f", str(config)], check=True)

    def effective(user: str) -> str:
        spec = f"user={user},host=runner,addr=192.0.2.1"
        return subprocess.run(
            ["/usr/sbin/sshd", "-T", "-f", str(config), "-C", spec], check=True, capture_output=True, text=True
        ).stdout

    deploy = effective("earthx")
    assert "forcecommand /srv/earthx/betrieb/deploy/release.sh" in deploy
    assert "permittty no" in deploy and "allowtcpforwarding no" in deploy
    other = effective("admin")
    assert "forcecommand" not in other or "forcecommand none" in other
    assert "allowtcpforwarding local" in other


def test_docker_comes_from_dockers_repository_with_a_checked_key() -> None:
    source = text(SETUP)
    assert "https://download.docker.com/linux/ubuntu/gpg" in source
    assert re.search(r"^DOCKER_KEY_FINGERPRINT=9DC858229FC7DD38854AE2D88D81803C0EBFCD88$", source, re.M)
    assert "Signed-By: /etc/apt/keyrings/docker.asc" in source
    assert "get.docker.com" not in source
    assert "docker-compose-plugin" in source and "COMPOSE_MIN=2.33.0" in source
    # gw_priority makes backup-out the only way out of postgres (M6-23, I16): Compose 2.33.0; the proxy's image mount
    # needs Docker 28.1.
    assert re.search(r"^DOCKER_MIN=28\.1\.0$", source, re.M)
    assert '"$DOCKER_MIN" "$engine"' in source


def test_neither_nftables_service_nor_ufw_manages_the_firewall() -> None:
    source = text(SETUP)
    assert "systemctl mask -q nftables.service" in source
    assert "ufw disable" in source


@pytest.mark.parametrize("needle", [
    "unattended-upgrades",
    'Unattended-Upgrade::Automatic-Reboot "false";',
    'APT::Periodic::Unattended-Upgrade "1";',
    "timedatectl set-ntp true",
    "mkswap -q /swapfile",
    "vm.swappiness = 10",
    "PROGRAM /usr/local/sbin/earthx-hw-event",
    "-M exec /usr/local/sbin/earthx-hw-event",
    "mdcheck_start.timer",
    '"live-restore": true',
    '"ip6tables": true',
    "systemctl enable -q earthx-firewall.service",
    "systemctl enable -q earthx-docker-user.service",
    "systemctl enable -q --now earthx-auth-egress.timer",
    'usermod -aG docker "$SERVICE_USER"',
    "passwd -l root",
    "mdadm bind9-dnsutils age",
    "rclone",
    'put /usr/local/sbin/earthx-backup 0755 <"$HERE/backup/earthx-backup.sh"',
    'put /usr/local/sbin/earthx-wal 0755 <"$HERE/backup/earthx-wal.sh"',
    "systemctl enable -q --now earthx-backup.timer earthx-restore-test.timer earthx-wal.timer",
    'put /usr/local/lib/earthx/backup-pg-steps.sh 0644 <"$HERE/backup/pg-steps.sh"',
    "systemctl enable -q --now earthx-backup.timer earthx-restore-test.timer",
])
def test_a_required_step_is_there(needle: str) -> None:
    assert needle in text(SETUP)


def test_the_admin_is_not_in_the_docker_group() -> None:
    # Membership of `docker` is root without a password; the admin uses sudo.
    assert not re.search(r'usermod[^\n]*docker[^\n]*"\$ADMIN"', text(SETUP))


def test_secrets_and_outputs_lie_outside_the_checkouts() -> None:
    source = text(SETUP)
    assert "SECRETS_DIR=/etc/earthx/secrets" in source and "CHECKOUTS=/srv/earthx" in source
    assert 'install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_USER" "$SECRETS_DIR"' in source
    assert 'install -d -m 0750 -o "$SERVICE_USER" -g "$SERVICE_USER" "$DATA_DIR/ausgaben"' in source
    assert "for clone in betrieb harvest; do" in source
    assert "git clone -q \"$REPO_URL\"" in source and "REPO_URL=https://github.com/oscipal/earthX.git" in source


def test_it_refuses_wrong_input_before_it_changes_anything() -> None:
    source = text(SETUP)
    first_change = source.index('step "2/')
    for guard in ('id -u)" -eq 0 ]', "24.04 | 26.04)", 'id "$ADMIN"', "--swap-gib wants", "--reboot-time wants"):
        assert source.index(guard) < first_change, guard


@pytest.mark.parametrize("args", [[], ["--admin"], ["--admin", "x", "--swap-gib", "8G"],
                                  ["--admin", "x", "--reboot-time", "4 Uhr"], ["--admin", "x", "--color"]])
def test_bad_arguments_stop_it_before_any_step(args: list[str]) -> None:
    run = subprocess.run(["bash", str(SETUP), *args], capture_output=True, text=True)
    assert run.returncode != 0
    assert "== " not in run.stdout


def test_a_run_without_root_stops_at_the_first_check() -> None:
    if subprocess.run(["id", "-u"], capture_output=True, text=True).stdout.strip() == "0":
        pytest.skip("runs as root here")
    run = subprocess.run(["bash", str(SETUP), "--admin", "x"], capture_output=True, text=True)
    assert run.returncode == 1 and "run as root" in run.stderr
    assert run.stdout.splitlines() == ["== 1/12 preconditions"]


# --- reboot after updates: only while no harvest run or backup holds the lock (plan §4 J3) ---------------------

LOCK = "/run/lock/earthx.lock"


def test_one_lock_path_for_setup_the_reboot_and_the_plan() -> None:
    assert f"LOCK={LOCK}" in text(SETUP)
    assert "f $LOCK 0644 root root -" in text(SETUP)
    assert "LOCK=${EARTHX_LOCK:-" + LOCK + "}" in text(REBOOT)
    plan = (DEPLOY.parent / "docs" / "plans" / "m6" / "m6-05-server-einrichten.md").read_text(encoding="utf-8")
    assert f"flock -s {LOCK}" in plan


def test_the_timer_does_not_make_up_a_missed_time() -> None:
    timer = text(REBOOT_TIMER)
    assert "OnCalendar=*-*-* @REBOOT_TIME@:00 UTC" in timer and "Persistent=false" in timer
    assert 'sed "s/@REBOOT_TIME@/${REBOOT_TIME/off/04:00}/"' in text(SETUP)


def _reboot(tmp_path: Path, holder: str = "") -> str:
    env = {"PATH": "/usr/bin:/bin", "EARTHX_LOCK": str(tmp_path / "lock"), "EARTHX_REBOOT_FLAG": str(tmp_path / "flag"),
           "EARTHX_REBOOT_COMMAND": "echo REBOOT"}
    script = f'{holder} bash "{REBOOT}"'
    run = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env)
    assert run.returncode == 0, run.stderr
    return run.stdout


@pytest.mark.skipif(shutil.which("flock") is None, reason="flock is not installed")
def test_no_reboot_without_the_flag(tmp_path: Path) -> None:
    assert _reboot(tmp_path) == "reboot: not needed\n"


@pytest.mark.skipif(shutil.which("flock") is None, reason="flock is not installed")
def test_reboot_when_needed_and_nothing_runs(tmp_path: Path) -> None:
    (tmp_path / "flag").touch()
    assert _reboot(tmp_path).splitlines() == ["reboot: now", "REBOOT"]


@pytest.mark.skipif(shutil.which("flock") is None, reason="flock is not installed")
@pytest.mark.parametrize("mode", ["-s", "-x"])
def test_no_reboot_while_a_run_holds_the_lock(tmp_path: Path, mode: str) -> None:
    (tmp_path / "flag").touch()
    (tmp_path / "lock").touch()
    holder = f'exec 8<"{tmp_path / "lock"}"; flock {mode} 8;'
    assert _reboot(tmp_path, holder) == "reboot: postponed, lock held\n"


def test_the_host_takes_ipv4_first() -> None:
    """M6-11 Q7 = 1: git, apt and curl of the host go out over IPv4 where a name has both (GitHub has IPv4 only)."""
    setup = SETUP.read_text(encoding="utf-8")
    match = re.search(r"^put /etc/gai\.conf 0644 <<'EOF' \|\| true\n(.*?)^EOF$", setup, re.S | re.M)
    assert match
    rules = {prefix: int(value) for prefix, value in re.findall(r"^precedence\s+(\S+)\s+(\d+)$", match[1], re.M)}
    mapped = rules.pop("::ffff:0:0/96")
    assert mapped > max(rules.values())
    assert set(rules) == {"::1/128", "::/0", "2002::/16", "::/96"}, "the whole table: one line replaces glibc's default"

