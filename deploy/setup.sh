#!/usr/bin/env bash
# Sets up and hardens the EarthX server (M6-05; docs/plans/m6/m6-05-server-einrichten.md §3, docs/betrieb.md).
#
#   bash deploy/setup.sh --admin <name> [--swap-gib 8] [--reboot-time 04:00|off]
#
# As root, from a checkout of the repo, on Ubuntu 24.04 LTS (26.04 LTS is accepted) installed with installimage and
# software RAID 1 (plan §2). Before the first run the admin user exists with a password (`adduser <name>`, plan §2.4).
#
# Idempotent: each step looks at what is there and changes only what differs, so a second run changes nothing and
# a run after a failure goes on where it stopped. One line per step. No secret, address or host name is written or
# printed. What this script does not do: values of secrets and settings (Otto, docs/betrieb.md; M6-06), images and the
# stack (M6-07), the proxy (M6-04).
set -euo pipefail

SERVICE_USER=earthx
SSH_GROUP=earthx-ssh
CHECKOUTS=/srv/earthx
SECRETS_DIR=/etc/earthx/secrets
# The settings of the server (M6-06): no secret in it, deploy/check-secrets.sh checks that.
SETTINGS=$SECRETS_DIR/compose.env
DATA_DIR=/var/lib/earthx
# The state of the releases (M6-07): current.env, previous.env, history, dumps before migrations.
RELEASE_DIR=$DATA_DIR/release
# The one command the deploy key of GitHub's workflow may run, as $SERVICE_USER (M6-07).
RELEASE_COMMAND=$CHECKOUTS/betrieb/deploy/release.sh
REPO_URL=https://github.com/oscipal/earthX.git
# Held shared by every harvest run (M6-10) and backup (M6-08) while it runs; a reboot waits for it (plan §4 J3).
LOCK=/run/lock/earthx.lock
# The signing key of Docker's apt repository (download.docker.com/linux/ubuntu/gpg, checked 30.11.2026).
DOCKER_KEY_FINGERPRINT=9DC858229FC7DD38854AE2D88D81803C0EBFCD88
# compose.prod.yaml needs !reset (Compose 2.24.4), the image mount of the proxy (Docker 28.1) and gw_priority, the only
# way out of postgres (M6-23, I16: Compose 2.33.0 with compose-go 2.4.8, Docker 28.0).
COMPOSE_MIN=2.33.0
DOCKER_MIN=28.1.0
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

ADMIN=""
SWAP_GIB=8
REBOOT_TIME=04:00

step() { printf '== %s\n' "$*"; }
note() { printf '   %s\n' "$*"; }
die() { printf 'setup: %s\n' "$*" >&2; exit 1; }

usage() { sed -n '4p' "$0" | sed 's/^# *//'; exit 2; }
while [ "$#" -gt 0 ]; do
  case $1 in
    --admin) ADMIN=${2:-}; shift 2 ;;
    --swap-gib) SWAP_GIB=${2:-}; shift 2 ;;
    --reboot-time) REBOOT_TIME=${2:-}; shift 2 ;;
    *) usage ;;
  esac
done
[ -n "$ADMIN" ] || usage
[[ $SWAP_GIB =~ ^[0-9]+$ ]] || die "--swap-gib wants a whole number of GiB"
[[ $REBOOT_TIME =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$|^off$ ]] || die "--reboot-time wants HH:MM or off"

# put DEST MODE [OWNER]: writes stdin to DEST if it differs. Exit 0 when the file changed, 1 when it was the same.
put() {
  local dest=$1 mode=$2 owner=${3:-root:root} tmp
  tmp=$(mktemp)
  cat >"$tmp"
  if [ -f "$dest" ] && cmp -s "$tmp" "$dest"; then
    rm -f "$tmp"
    return 1
  fi
  install -D -m "$mode" -o "${owner%%:*}" -g "${owner#*:}" "$tmp" "$dest"
  rm -f "$tmp"
  note "written: $dest"
}

# as_service CMD...: runs CMD as the service user with its own HOME (git reads its config there).
as_service() { runuser -u "$SERVICE_USER" -- env HOME="$service_home" "$@"; }

apt_install() {
  local missing=() pkg
  for pkg in "$@"; do
    dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -q 'install ok installed' || missing+=("$pkg")
  done
  [ "${#missing[@]}" -eq 0 ] && return 0
  note "installing: ${missing[*]}"
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends "${missing[@]}" >/dev/null
}

# --- 1. Preconditions -------------------------------------------------------------------------------------------
step "1/12 preconditions"
[ "$(id -u)" -eq 0 ] || die "run as root (sudo bash deploy/setup.sh ...)"
# shellcheck source=/dev/null
. /etc/os-release
[ "${ID:-}" = ubuntu ] || die "Ubuntu expected, found ${ID:-unknown}"
case ${VERSION_ID:-} in
  24.04 | 26.04) note "Ubuntu $VERSION_ID" ;;
  *) die "Ubuntu 24.04 or 26.04 LTS expected, found ${VERSION_ID:-unknown}" ;;
esac
id "$ADMIN" >/dev/null 2>&1 || die "user $ADMIN does not exist; first: adduser $ADMIN (plan §2.4)"
[ "$(passwd -S "$ADMIN" | awk '{ print $2 }')" = P ] || die "user $ADMIN has no password (needed for sudo and the console): passwd $ADMIN"
arrays=$(grep -c '^md' /proc/mdstat 2>/dev/null || true)
if [ "${arrays:-0}" -gt 0 ]; then note "software RAID: $arrays arrays"; else note "WARNING: no software RAID in /proc/mdstat"; fi

# --- 2. Packages ------------------------------------------------------------------------------------------------
step "2/12 packages"
# age: the emergency package of the secrets (M6-06, docs/betrieb.md §9.4) and the backups (M6-08). rclone: the upload
# of the backups; Ubuntu's 1.60.1 sends Content-MD5 with every single PUT, as a bucket with Object Lock wants (M6-08 §6).
DEBIAN_FRONTEND=noninteractive apt-get update -q >/dev/null
apt_install ca-certificates curl gnupg git jq nftables iptables unattended-upgrades smartmontools mdadm bind9-dnsutils age \
  rclone

# --- 3. Users and groups ----------------------------------------------------------------------------------------
step "3/12 users: $ADMIN (sudo, SSH), $SERVICE_USER (owner of the checkouts, SSH only for release.sh)"
getent group "$SSH_GROUP" >/dev/null || groupadd "$SSH_GROUP"
usermod -aG sudo,"$SSH_GROUP" "$ADMIN"
admin_home=$(getent passwd "$ADMIN" | cut -d: -f6)
keys="$admin_home/.ssh/authorized_keys"
if [ ! -s "$keys" ] && [ -s /root/.ssh/authorized_keys ]; then
  install -d -m 0700 -o "$ADMIN" -g "$ADMIN" "$admin_home/.ssh"
  install -m 0600 -o "$ADMIN" -g "$ADMIN" /root/.ssh/authorized_keys "$keys"
  note "keys of root copied to $ADMIN"
fi
[ -s "$keys" ] || die "$keys is empty; root login stays on until $ADMIN has a key"
id "$SERVICE_USER" >/dev/null 2>&1 || useradd --create-home --user-group --shell /bin/bash "$SERVICE_USER"
# M6-07: the deploy key logs in as $SERVICE_USER; the drop-in of step 4 forces release.sh for every key of it.
usermod -aG "$SSH_GROUP" "$SERVICE_USER"
service_home=$(getent passwd "$SERVICE_USER" | cut -d: -f6)
passwd -l root >/dev/null

# --- 4. SSH -----------------------------------------------------------------------------------------------------
step "4/12 ssh: keys only, no root, group $SSH_GROUP, tunnels only to the server itself"
grep -qiE '^\s*Include\s+/etc/ssh/sshd_config\.d/\*\.conf' /etc/ssh/sshd_config || die "sshd_config does not include sshd_config.d"
# 00- comes first, and for sshd the first value of a setting wins.
if put /etc/ssh/sshd_config.d/00-earthx.conf 0644 <<EOF; then
# EarthX (M6-05, deploy/setup.sh). Login with a key only, never as root, only members of $SSH_GROUP.
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AuthenticationMethods publickey
AllowGroups $SSH_GROUP
MaxAuthTries 3
LoginGraceTime 30
X11Forwarding no
AllowAgentForwarding no
AllowTcpForwarding local
PermitOpen 127.0.0.1:*
PermitTunnel no
GatewayPorts no

# M6-07: $SERVICE_USER runs release.sh and nothing else, whatever key or command comes (authorized_keys has
# command= and restrict as well). Keep this block last: a Match block runs to the end of the file.
Match User $SERVICE_USER
	ForceCommand $RELEASE_COMMAND
	PermitTTY no
	AllowTcpForwarding no
	AllowAgentForwarding no
	X11Forwarding no
	PermitTunnel no
EOF
  if ! sshd -t; then
    rm -f /etc/ssh/sshd_config.d/00-earthx.conf
    die "sshd rejects the drop-in; removed it, nothing reloaded"
  fi
  systemctl try-reload-or-restart ssh.service
fi
effective=$(sshd -T 2>/dev/null)
for want in 'permitrootlogin no' 'passwordauthentication no' 'kbdinteractiveauthentication no'; do
  grep -qx "$want" <<<"$effective" || die "sshd does not apply: $want"
done
# M6-07: for the service user sshd forces release.sh (read back for a connection as that user).
grep -qx "forcecommand $RELEASE_COMMAND" <<<"$(sshd -T -C "user=$SERVICE_USER,host=localhost,addr=127.0.0.1" 2>/dev/null)" \
  || die "sshd does not force release.sh for $SERVICE_USER"

# --- 5. Host firewall -------------------------------------------------------------------------------------------
step "5/12 firewall of the host: table inet earthx (22 limited, 80, 443); outbound IPv4 first"
nft -c -f "$HERE/firewall/host.nft"
changed=0
put /etc/earthx/firewall.nft 0644 <"$HERE/firewall/host.nft" && changed=1
put /etc/systemd/system/earthx-firewall.service 0644 <"$HERE/systemd/earthx-firewall.service" && changed=1
# nftables.service would load /etc/nftables.conf, whose `flush ruleset` also drops Docker's rules; ufw does not see
# Docker's forwarded traffic at all. Neither is used here.
systemctl -q is-enabled nftables.service 2>/dev/null && systemctl disable -q nftables.service
systemctl mask -q nftables.service
if command -v ufw >/dev/null && ufw status | grep -q 'Status: active'; then ufw disable >/dev/null; note "ufw disabled"; fi
systemctl daemon-reload
systemctl enable -q earthx-firewall.service
if [ "$changed" -eq 1 ] || ! systemctl -q is-active earthx-firewall.service; then systemctl restart earthx-firewall.service; fi
nft list chain inet earthx input >/dev/null
# M6-11 (Q7 = 1): programs of the host with glibc (git, apt, curl) take IPv4 first where a name has both; GitHub has
# IPv4 only, and the containers that read sources have IPv4 only (docs/betrieb.md, "Ausgehende Anfragen"). Written
# whole: once one precedence line exists, glibc uses only the table of the file (gai.conf(5)).
put /etc/gai.conf 0644 <<'EOF' || true
# EarthX (M6-11, deploy/setup.sh): IPv4 before IPv6. glibc's default table (RFC 3484) but for ::ffff:0:0/96.
precedence ::1/128       50
precedence ::/0          40
precedence 2002::/16     30
precedence ::/96         20
precedence ::ffff:0:0/96 100
EOF

# --- 6. Time ----------------------------------------------------------------------------------------------------
step "6/12 time: UTC, synchronised"
case $(timedatectl show -p Timezone --value) in UTC | Etc/UTC) ;; *) timedatectl set-timezone UTC ;; esac
timedatectl set-ntp true
systemctl -q is-active chrony.service 2>/dev/null || systemctl -q is-active systemd-timesyncd.service \
  || die "neither chrony nor systemd-timesyncd runs"

# --- 7. Swap ----------------------------------------------------------------------------------------------------
step "7/12 swap"
if [ -n "$(swapon --noheadings --show=NAME)" ]; then
  note "active: $(swapon --noheadings --show=NAME,SIZE | tr -s ' ' | paste -sd, -)"
elif [ "$SWAP_GIB" -gt 0 ]; then
  [ -f /swapfile ] || { fallocate -l "${SWAP_GIB}G" /swapfile; chmod 0600 /swapfile; mkswap -q /swapfile; }
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab
  swapon /swapfile
  note "/swapfile with $SWAP_GIB GiB"
fi
if put /etc/sysctl.d/60-earthx.conf 0644 <<'EOF'; then
# EarthX (M6-05): swap only under pressure; Postgres keeps its pages in memory.
vm.swappiness = 10
EOF
  sysctl -q -p /etc/sysctl.d/60-earthx.conf
fi

# --- 8. Automatic security updates ------------------------------------------------------------------------------
step "8/12 security updates: daily; reboot at ${REBOOT_TIME} UTC when needed and no run holds $LOCK; backup and harvest units"
put /etc/apt/apt.conf.d/20auto-upgrades 0644 <<'EOF' || true
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF
put /etc/apt/apt.conf.d/52earthx-unattended-upgrades 0644 <<'EOF' || true
// EarthX (M6-05, deploy/setup.sh). Ubuntu's security origin only (the package default); Docker's repository is not
// an allowed origin, Docker is updated by hand (docs/betrieb.md, "Update"). No reboot here: earthx-reboot.timer
// reboots only while no harvest run or backup holds the shared lock (plan §4 J3).
Unattended-Upgrade::Automatic-Reboot "false";
Unattended-Upgrade::Remove-Unused-Kernel-Packages "true";
Unattended-Upgrade::Remove-Unused-Dependencies "true";
EOF
# The shared lock of harvest runs (M6-10) and backups (M6-08); /run is empty after a boot, tmpfiles creates it anew.
if put /etc/tmpfiles.d/earthx.conf 0644 <<EOF; then
f $LOCK 0644 root root -
EOF
  systemd-tmpfiles --create /etc/tmpfiles.d/earthx.conf
fi
put /usr/local/sbin/earthx-reboot-if-needed 0755 <"$HERE/maintenance/reboot-if-needed.sh" || true
put /etc/systemd/system/earthx-reboot.service 0644 <"$HERE/systemd/earthx-reboot.service" || true
sed "s/@REBOOT_TIME@/${REBOOT_TIME/off/04:00}/" "$HERE/systemd/earthx-reboot.timer.in" \
  | put /etc/systemd/system/earthx-reboot.timer 0644 || true
systemctl daemon-reload
if [ "$REBOOT_TIME" = off ]; then
  systemctl disable -q --now earthx-reboot.timer
else
  systemctl enable -q earthx-reboot.timer
  systemctl restart earthx-reboot.timer
fi
# The nightly backup (M6-08), which holds the same lock shared. It needs the secrets of docs/betrieb.md §10.3; until
# they are there, each run fails with a line in the journal (`journalctl -u earthx-backup`), nothing else.
put /usr/local/sbin/earthx-backup 0755 <"$HERE/backup/earthx-backup.sh" || true
put /usr/local/lib/earthx/backup-pg-steps.sh 0644 <"$HERE/backup/pg-steps.sh" || true
put /etc/systemd/system/earthx-backup.service 0644 <"$HERE/systemd/earthx-backup.service" || true
put /etc/systemd/system/earthx-backup.timer 0644 <"$HERE/systemd/earthx-backup.timer" || true
put /etc/systemd/system/earthx-restore-test.service 0644 <"$HERE/systemd/earthx-restore-test.service" || true
put /etc/systemd/system/earthx-restore-test.timer 0644 <"$HERE/systemd/earthx-restore-test.timer" || true
# M6-23: the backups with pgBackRest, the same lock shared; with EARTHX_WAL_ARCHIVE off each run ends at once.
put /usr/local/sbin/earthx-wal 0755 <"$HERE/backup/earthx-wal.sh" || true
put /etc/systemd/system/earthx-wal.service 0644 <"$HERE/systemd/earthx-wal.service" || true
put /etc/systemd/system/earthx-wal.timer 0644 <"$HERE/systemd/earthx-wal.timer" || true
systemctl daemon-reload
systemctl enable -q --now earthx-backup.timer earthx-restore-test.timer earthx-wal.timer
# The nightly harvest run (M6-10), which holds the same lock shared. Its script stays in the checkout of the
# operation. On from here on (R6): until the GitHub App is set up (docs/betrieb.md §10.5), a run stops at its checks
# before any step.
put /etc/systemd/system/earthx-harvest.service 0644 <"$HERE/systemd/earthx-harvest.service" || true
put /etc/systemd/system/earthx-harvest.timer 0644 <"$HERE/systemd/earthx-harvest.timer" || true
# M6-31: the immediate stop of all fetches from sources (earthx-harvest stop|resume|status, docs/betrieb.md §16).
put /usr/local/sbin/earthx-harvest 0755 <"$HERE/harvest-stop.sh" || true
systemctl daemon-reload
systemctl enable -q --now earthx-harvest.timer
# The retention of the outputs of those runs (M6-22): its script too stays in the checkout of the operation.
put /etc/systemd/system/earthx-harvest-prune.service 0644 <"$HERE/systemd/earthx-harvest-prune.service" || true
put /etc/systemd/system/earthx-harvest-prune.timer 0644 <"$HERE/systemd/earthx-harvest-prune.timer" || true
systemctl daemon-reload
systemctl enable -q --now earthx-harvest-prune.timer

# --- 9. Docker from Docker's apt repository ---------------------------------------------------------------------
step "9/12 docker from download.docker.com"
for pkg in docker.io docker-compose docker-compose-v2 docker-doc docker-buildx podman-docker containerd runc; do
  if dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -q 'install ok installed'; then
    DEBIAN_FRONTEND=noninteractive apt-get remove -y -q "$pkg" >/dev/null
    note "removed $pkg (conflicts with Docker's packages)"
  fi
done
key=$(mktemp)
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o "$key"
fingerprint=$(gpg --show-keys --with-colons "$key" 2>/dev/null | awk -F: '/^fpr/ { print $10; exit }')
[ "$fingerprint" = "$DOCKER_KEY_FINGERPRINT" ] || { rm -f "$key"; die "Docker's key has an unexpected fingerprint: $fingerprint"; }
put /etc/apt/keyrings/docker.asc 0644 <"$key" || true
rm -f "$key"
if put /etc/apt/sources.list.d/docker.sources 0644 <<EOF; then
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: ${UBUNTU_CODENAME:-$VERSION_CODENAME}
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
  apt-get update -q >/dev/null
fi
apt_install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
# live-restore: containers keep running while the daemon restarts (an update of Docker). Logs into the journal, as
# compose.prod.yaml sets for its services (M6-09, 14 days, step 11). ip6tables (the default since Docker 27, set so it stays): the IPv6
# network of the proxy (M6-04) and DOCKER-USER for IPv6 need it; docker-user.sh fails without it.
if put /etc/docker/daemon.json 0644 <<'EOF'; then
{
  "live-restore": true,
  "ip6tables": true,
  "log-driver": "journald",
  "log-opts": {"tag": "{{.Name}}"}
}
EOF
  systemctl restart docker.service
fi
systemctl enable -q --now docker.service
compose=$(docker compose version --short)
[ "$(printf '%s\n%s\n' "$COMPOSE_MIN" "${compose#v}" | sort -V | head -n1)" = "$COMPOSE_MIN" ] \
  || die "Docker Compose $compose is older than $COMPOSE_MIN (compose.prod.yaml needs !reset and gw_priority)"
engine=$(docker version --format '{{.Server.Version}}')
[ "$(printf '%s\n%s\n' "$DOCKER_MIN" "$engine" | sort -V | head -n1)" = "$DOCKER_MIN" ] \
  || die "Docker $engine is older than $DOCKER_MIN (image mount of the proxy, gw_priority of postgres)"
usermod -aG docker "$SERVICE_USER"
note "Docker $engine, Compose $compose"

# --- 10. Egress and ingress of containers: DOCKER-USER ----------------------------------------------------------
step "10/12 containers: no private networks, blocked networks, inbound only 80 and 443, Keycloak out only to the relay, postgres only to the backup (DOCKER-USER)"
put /usr/local/sbin/earthx-docker-user 0755 <"$HERE/firewall/docker-user.sh" || true
# M6-31: blocked networks of /etc/earthx/blocked-nets (earthx-block add|remove|list, docs/betrieb.md §16).
put /usr/local/sbin/earthx-block 0755 <"$HERE/firewall/netblock.sh" || true
put /etc/systemd/system/earthx-docker-user.service 0644 <"$HERE/systemd/earthx-docker-user.service" || true
# M6-17a (I13): the relay's allows for Keycloak follow its addresses every 15 minutes; since M6-23 (I16) those of the
# backup's S3 endpoint for postgres too.
put /etc/systemd/system/earthx-auth-egress.service 0644 <"$HERE/systemd/earthx-auth-egress.service" || true
put /etc/systemd/system/earthx-auth-egress.timer 0644 <"$HERE/systemd/earthx-auth-egress.timer" || true
systemctl daemon-reload
systemctl enable -q earthx-docker-user.service
systemctl restart earthx-docker-user.service || die "DOCKER-USER not set: journalctl -u earthx-docker-user"
systemctl enable -q --now earthx-auth-egress.timer

# --- 11. RAID and disks -----------------------------------------------------------------------------------------
step "11/12 monitoring: RAID and SMART events (tag earthx-hw), monthly RAID check, journal 14 days, watcher"
put /usr/local/sbin/earthx-hw-event 0755 <"$HERE/monitoring/hw-event.sh" || true
conf=/etc/mdadm/mdadm.conf
if [ -f "$conf" ]; then
  # No mail transport on the server: mdadm reports through PROGRAM; earthx-watch (M6-09) raises the alarm.
  if ! grep -qx 'PROGRAM /usr/local/sbin/earthx-hw-event' "$conf"; then
    sed -i -e 's/^MAILADDR/#MAILADDR/' -e '/^PROGRAM /d' "$conf"
    echo 'PROGRAM /usr/local/sbin/earthx-hw-event' >>"$conf"
    note "mdadm.conf: PROGRAM set"
    systemctl restart mdmonitor.service 2>/dev/null || note "mdmonitor.service not running (no array?)"
  fi
fi
for timer in mdcheck_start.timer mdcheck_continue.timer; do
  if systemctl cat "$timer" >/dev/null 2>&1; then systemctl enable -q --now "$timer"; fi
done
if put /etc/smartd.conf 0644 <<'EOF'; then
# EarthX (M6-05, deploy/setup.sh): every disk, all checks (-a: health, attributes, error log); events to the journal.
DEVICESCAN -a -n standby -m <nomailer> -M exec /usr/local/sbin/earthx-hw-event
EOF
  systemctl restart smartmontools.service
fi
systemctl enable -q smartmontools.service
# M6-09: the journal keeps 14 days and at most 4 GiB, container logs included.
if put /etc/systemd/journald.conf.d/50-earthx.conf 0644 <"$HERE/monitoring/journald.conf"; then
  systemctl restart systemd-journald.service
fi
# The watcher reports to the external service every 5 minutes (docs/betrieb.md §12); without the files of its
# heartbeats it only writes to the journal.
put /usr/local/sbin/earthx-heartbeat 0755 <"$HERE/monitoring/heartbeat.sh" || true
put /usr/local/sbin/earthx-watch 0755 <"$HERE/monitoring/watch.sh" || true
put /etc/systemd/system/earthx-watch.service 0644 <"$HERE/systemd/earthx-watch.service" || true
put /etc/systemd/system/earthx-watch.timer 0644 <"$HERE/systemd/earthx-watch.timer" || true
install -d -m 0750 -o "$SERVICE_USER" -g "$SERVICE_USER" "$DATA_DIR/watch"
systemctl daemon-reload
systemctl enable -q --now earthx-watch.timer

# --- 12. Directories and checkouts ------------------------------------------------------------------------------
step "12/12 directories: $CHECKOUTS/{betrieb,harvest} with .env, $SECRETS_DIR, $DATA_DIR/{ausgaben,release,stopp}"
install -d -m 0755 -o root -g root "$CHECKOUTS" /etc/earthx "$DATA_DIR"
# M6-31: the folder of the immediate stop; only root sets it, the harvest steps and the harvester see it read-only.
install -d -m 0755 -o root -g root "$DATA_DIR/stopp"
install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_USER" "$SECRETS_DIR"
install -d -m 0750 -o "$SERVICE_USER" -g "$SERVICE_USER" "$DATA_DIR/ausgaben" "$RELEASE_DIR"
for clone in betrieb harvest; do
  dir="$CHECKOUTS/$clone"
  if [ -d "$dir/.git" ]; then
    origin=$(as_service git -C "$dir" remote get-url origin)
    [ "$origin" = "$REPO_URL" ] || die "$dir has another origin: $origin"
    note "$dir exists, left as it is"
  else
    [ ! -e "$dir" ] || die "$dir exists but is no git checkout"
    install -d -m 0755 -o "$SERVICE_USER" -g "$SERVICE_USER" "$dir"
    as_service git clone -q "$REPO_URL" "$dir"
    note "$dir cloned"
  fi
  # M6-06 (K2 = 1): Compose reads the settings of the server through .env; the file itself lies with the secrets and
  # is written by Otto (docs/betrieb.md). Git must ignore the link, or a commit of the harvest run could take it along.
  as_service git -C "$dir" check-ignore -q .env || die "$dir does not ignore .env"
  if [ -L "$dir/.env" ] && [ "$(readlink "$dir/.env")" = "$SETTINGS" ]; then
    :
  elif [ -e "$dir/.env" ] || [ -L "$dir/.env" ]; then
    die "$dir/.env exists and is not the link to $SETTINGS"
  else
    as_service ln -s "$SETTINGS" "$dir/.env"
    note "$dir/.env -> $SETTINGS"
  fi
done

step "done. Next: the checks of plan §5 (RAID, firewall from inside and outside, Docker)"
