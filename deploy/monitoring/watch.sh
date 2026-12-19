#!/usr/bin/env bash
# The watcher of the server (M6-09; docs/plans/m6/m6-09-ueberwachung.md §5; docs/betrieb.md §13).
#
#   earthx-watch [--dry-run] [--extra-disk <path>]... | ack hw
#
# Checks the platform and the host and reports on two heartbeats of the external service: `watch_critical` (services,
# disk, data checksums, WAL archive, RAID and SMART, certificate, deploy) and `watch_warning` (pending reboot, schedule,
# inodes, size of pg_wal, a lock held long, a failed earthx-* unit, a set immediate stop, a line of the blocked
# networks not applied). Each gets its own signal on every run, the critical one first: `ok` when its class has no
# finding, `fail` with one line per finding otherwise, so a critical finding never waits behind an open warning.
# When the critical `fail` does not reach the service, the lines go straight to ntfy.sh, at most once an hour (P11).
# Run by earthx-watch.timer every 5 minutes as earthx; by hand: sudo -u earthx earthx-watch.
#
# --dry-run checks and prints, without a signal. --extra-disk checks one more file system whatever its type (the
# acceptance test with a small tmpfs, docs/betrieb.md §10.4). `ack hw` clears the events of mdadm and smartd that
# stay reported until then.
#
# The output and the bodies name services, mount points, arrays, devices and counts: no value of a secret, no
# domain, no address, no identifier (scrub, M6-16 E9). Exit 0: nothing found; 1: a critical finding; 3: warnings
# only; 2: wrong arguments.
set -euo pipefail
export LC_ALL=C

# The places on the server (setup.sh, release.sh); a test points them elsewhere.
SECRETS=${EARTHX_WATCH_SECRETS:-/etc/earthx/secrets}
STATE=${EARTHX_WATCH_STATE:-${STATE_DIRECTORY:-/var/lib/earthx/watch}}
RELEASE_STATE=${EARTHX_WATCH_RELEASE:-/var/lib/earthx/release}
LOCK=${EARTHX_WATCH_LOCK:-/run/lock/earthx.lock}
PROC_LOCKS=${EARTHX_WATCH_PROC_LOCKS:-/proc/locks}
MDSTAT=${EARTHX_WATCH_MDSTAT:-/proc/mdstat}
REBOOT_FLAG=${EARTHX_WATCH_REBOOT_FLAG:-/run/reboot-required}
HEARTBEAT=${EARTHX_WATCH_HEARTBEAT:-/usr/local/sbin/earthx-heartbeat}
AUTH_EGRESS=${EARTHX_WATCH_AUTH_EGRESS:-/run/earthx-auth-egress}
HARVEST_STOP=${EARTHX_WATCH_HARVEST_STOP:-/var/lib/earthx/stopp/harvest}
BLOCKED_NETS=${EARTHX_WATCH_BLOCKED_NETS:-/etc/earthx/blocked-nets}
NETBLOCK=${EARTHX_WATCH_NETBLOCK:-/run/earthx-netblock}
PROJECT=earthx

# The services with `restart: unless-stopped` in compose.prod.yaml; backend/tests/test_deploy_watch.py keeps both the
# same, as for release.sh.
SERVICES=(postgres api tiler worker harvester proxy auth)
# Beszel, deploy/monitoring/compose.yaml; the same test keeps the list and the file the same.
MONITORING_PROJECT=earthx-monitoring
MONITORING=(hub agent)
# Thresholds (plan §11a, P6 = 1). A change goes through a PR.
DISK_PCT=80
DISK_FREE_GIB=40
DISK_FREE_FROM_GIB=100
INODE_WARN_PCT=80
INODE_CRIT_PCT=90
CERT_DAYS=10
REBOOT_DAYS=7
SCHEDULE_HOURS=26
LOCK_MINUTES=60
# The WAL archive (M6-23 §8, W11 = 1): the oldest WAL file not archived, and the size of pg_wal.
WAL_ARCHIVE_MINUTES=15
WAL_DIR_WARN_GIB=8
# earthx-auth-egress.timer writes its status every 15 min; older than this, the refresh has stopped.
AUTH_EGRESS_MINUTES=60
FS_TYPES=' ext4 xfs btrfs '
HW_KEEP=20
# The way back to ntfy.sh sends at most once in this many seconds (P11 = 1).
NTFY_EVERY=3600

usage() { sed -n '4p' "$0" | sed 's/^# *//' >&2; exit 2; }

dry_run=0
extra_disks=()
if [ "${1-}" = ack ]; then
  if [ "$#" -ne 2 ] || [ "$2" != hw ]; then usage; fi
  : >"$STATE/hw-pending"
  echo 'hw events acknowledged'
  exit 0
fi
while [ "$#" -gt 0 ]; do
  case $1 in
    --dry-run) dry_run=1; shift ;;
    --extra-disk)
      if [ "$#" -lt 2 ] || [ ! -d "$2" ]; then usage; fi
      extra_disks+=("$2")
      shift 2
      ;;
    *) usage ;;
  esac
done
if [ ! -d "$STATE" ] || [ ! -w "$STATE" ]; then
  echo "earthx-watch: state dir missing or not writable" >&2
  exit 2
fi

# An IPv6 address, written out (8 groups) or shortened with ::, as in redact of harvest-cycle.sh.
IPV6='([0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}|([0-9A-Fa-f]{1,4}:)+:([0-9A-Fa-f]{1,4}(:[0-9A-Fa-f]{1,4})*)?|::[0-9A-Fa-f]{1,4}(:[0-9A-Fa-f]{1,4})*'
# scrub LINE: a line as it goes to the journal and the bodies, without an address, the domain or an identifier
# (M6-16 E9): IPv4 and IPv6 become <ip>, the domain <domain>, long hex <hex>, and a word of 20 or more of
# A-Z a-z 0-9 _ - with a digit in it <id> (a scene, a job); a word of smartd like OfflineUncorrectableSector stays.
scrub() {
  local rules=(-e 's/\b[0-9]{1,3}(\.[0-9]{1,3}){3}\b/<ip>/g' -e "s/$IPV6/<ip>/g")
  [ -z "$domain_re" ] || rules+=(-e "s/$domain_re/<domain>/gI")
  rules+=(-e 's/[0-9A-Fa-f]{16,}/<hex>/g' -e 's/[A-Za-z0-9_-]{20,}/<<&>>/g' -e 's/<<([A-Za-z_-]*)>>/\1/g'
    -e 's/<<[A-Za-z0-9_-]*>>/<id>/g')
  sed -E "${rules[@]}" <<<"$*"
}
critical=()
warning=()
domain_re=""
crit() { local line; line=$(scrub "$*"); critical+=("$line"); printf 'CRITICAL  %s\n' "$line"; }
warn() { local line; line=$(scrub "$*"); warning+=("$line"); printf 'WARNING   %s\n' "$line"; }
ok() { printf 'ok        %s\n' "$(scrub "$*")"; }
now=$(date +%s)

# setting NAME: a value of compose.env (M6-06), read in bash; no secret lives there.
declare -A settings=()
if [ -r "$SECRETS/compose.env" ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}
    if [[ $line =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
      key=${BASH_REMATCH[1]}
      value=${BASH_REMATCH[2]}
      if [[ $value =~ ^\"(.*)\"$ || $value =~ ^\'(.*)\'$ ]]; then value=${BASH_REMATCH[1]}; fi
      settings[$key]=$value
    fi
  done <"$SECRETS/compose.env"
fi
domain=${settings[EARTHX_DOMAIN]-}
# Only a name of letters, digits, dots and hyphens becomes a rule of scrub; another one reaches no line either.
if [[ $domain =~ ^[A-Za-z0-9.-]+$ ]]; then domain_re=${domain//./\\.}; fi

# --- the shared lock: a deploy or a reboot holds it exclusively ----------------------------------------------------
# Read from /proc/locks, never taken: a watcher holding it for a moment would postpone the reboot by a day.
exclusive_held() {
  local dev ino key
  if [ ! -e "$LOCK" ] || [ ! -r "$PROC_LOCKS" ]; then return 1; fi
  dev=$(stat -c %d -- "$LOCK")
  ino=$(stat -c %i -- "$LOCK")
  key=$(printf '%02x:%02x:%s' $(((dev >> 8) & 0xfff)) $(((dev & 0xff) | ((dev >> 12) & 0xfff00))) "$ino")
  awk -v key="$key" '$2 == "FLOCK" && $4 == "WRITE" && $6 == key { found = 1 } END { exit !found }' "$PROC_LOCKS"
}
busy=0
if exclusive_held; then
  busy=1
  [ -s "$STATE/lock-since" ] || echo "$now" >"$STATE/lock-since"
  minutes=$(((now - $(<"$STATE/lock-since")) / 60))
  if [ "$minutes" -ge "$LOCK_MINUTES" ]; then
    warn "lock: held exclusively for $minutes min (deploy or reboot)"
  else
    ok "lock: deploy or reboot running, services not checked"
  fi
else
  rm -f "$STATE/lock-since"
fi

# --- services ------------------------------------------------------------------------------------------------------
# check_services PROJECT REPORT LABEL SERVICE...: each service has a running container that is not unhealthy; a
# finding goes to REPORT (crit or warn) as `LABEL <service>: …`.
check_services() {
  local project=$1 report=$2 label=$3 containers service states running
  shift 3
  if ! containers=$(docker ps -a --filter "label=com.docker.compose.project=$project" \
    --format '{{.Label "com.docker.compose.service"}}|{{.State}}|{{.Status}}' 2>/dev/null); then
    "$report" "docker: not reachable"
    return 0
  fi
  for service in "$@"; do
    states=$(awk -F'|' -v s="$service" '$1 == s { print $2 "|" $3 }' <<<"$containers")
    if [ -z "$states" ]; then
      "$report" "$label $service: no container"
    elif ! running=$(grep '^running|' <<<"$states"); then
      "$report" "$label $service: ${states%%|*}"
    elif grep -q '(unhealthy)' <<<"$running"; then
      "$report" "$label $service: unhealthy"
    else
      ok "$label $service"
    fi
  done
}
if [ "$busy" -eq 0 ]; then
  check_services "$PROJECT" crit service "${SERVICES[@]}"
  # Beszel (PR 2, docs/betrieb.md §13.1), once it is set up: the hub's key is there. A warning, not critical.
  if [ -s "$SECRETS/monitoring/beszel_hub_key" ]; then
    check_services "$MONITORING_PROJECT" warn monitoring "${MONITORING[@]}"
  fi

  # Proxy, TLS and api through the public name, on this machine.
  if [ -z "$domain" ]; then
    crit "settings: EARTHX_DOMAIN not readable"
  else
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$domain:443:127.0.0.1" \
      "https://$domain/health" 2>/dev/null) || true
    if [ "$code" = 200 ]; then ok "health through the proxy"; else crit "health through the proxy: HTTP ${code:-none}"; fi

    end=$(timeout 15 openssl s_client -connect 127.0.0.1:443 -servername "$domain" </dev/null 2>/dev/null \
      | openssl x509 -noout -enddate 2>/dev/null) || true
    if [[ $end == notAfter=* ]] && expires=$(date -d "${end#notAfter=}" +%s 2>/dev/null); then
      days=$(((expires - now) / 86400))
      if [ "$days" -lt "$CERT_DAYS" ]; then crit "cert: $days days left"; else ok "cert: $days days left"; fi
    else
      crit "cert: not readable"
    fi
  fi
fi

# --- disk ----------------------------------------------------------------------------------------------------------
gib=$((1024 * 1024 * 1024))
declare -A seen=()
check_disk() {
  local fstype=$1 size=$2 avail=$3 pcent=$4 ipcent=$5 target=$6 free
  [ -z "${seen[$target]+set}" ] || return 0
  seen[$target]=1
  pcent=${pcent%\%}
  [[ $pcent =~ ^[0-9]+$ && $size =~ ^[0-9]+$ && $avail =~ ^[0-9]+$ ]] || return 0
  free=$((avail / gib))
  if [ "$pcent" -ge "$DISK_PCT" ]; then
    crit "disk $target: $pcent % used, $free GiB free"
  elif [ "$size" -ge $((DISK_FREE_FROM_GIB * gib)) ] && [ "$free" -lt "$DISK_FREE_GIB" ]; then
    crit "disk $target: $free GiB free"
  else
    ok "disk $target: $pcent % used, $free GiB free"
  fi
  if [[ $ipcent =~ ^([0-9]+)%$ ]]; then
    ipcent=${BASH_REMATCH[1]}
    if [ "$ipcent" -ge "$INODE_CRIT_PCT" ]; then
      crit "inodes $target: $ipcent % used"
    elif [ "$ipcent" -ge "$INODE_WARN_PCT" ]; then
      warn "inodes $target: $ipcent % used"
    fi
  fi
}
DF=(df -B1 "--output=fstype,size,avail,pcent,ipcent,target")
# df exits 1 when one mount cannot be read, and still lists the others.
table=$("${DF[@]}" 2>/dev/null | tail -n +2) || true
checked=0
while read -r fstype size avail pcent ipcent target; do
  if [[ $FS_TYPES == *" $fstype "* ]]; then
    check_disk "$fstype" "$size" "$avail" "$pcent" "$ipcent" "$target"
    checked=1
  fi
done <<<"$table"
[ "$checked" -eq 1 ] || crit "disk: no file system found"
for path in "${extra_disks[@]}"; do
  row=$("${DF[@]}" -- "$path" 2>/dev/null | tail -n +2) || true
  if [ -n "$row" ]; then
    read -r fstype size avail pcent ipcent target <<<"$row"
    check_disk "$fstype" "$size" "$avail" "$pcent" "$ipcent" "$target"
  else
    crit "disk $path: df failed"
  fi
done

# --- Postgres: data checksums (adr/0042 §5.3, G4 = 1) and the schedule (P5 = 1) -------------------------------------
psql_in_postgres() {
  docker exec "$pg" sh -c 'psql -X -A -t -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1" -c "$2"' \
    sh "$@" 2>/dev/null
}
pg=""
if [ "$busy" -eq 0 ]; then
  pg=$(docker ps -q --filter "label=com.docker.compose.project=$PROJECT" \
    --filter "label=com.docker.compose.service=postgres" --filter status=running 2>/dev/null | head -n 1) || pg=""
fi
if [ -n "$pg" ]; then
  if answer=$(psql_in_postgres 'SELECT coalesce(sum(checksum_failures), -1) FROM pg_stat_database' 'SHOW data_checksums'); then
    failures=$(sed -n 1p <<<"$answer")
    checksums=$(sed -n 2p <<<"$answer")
    if [ "$failures" = -1 ] || [ "$checksums" != on ]; then
      crit "postgres: data checksums are off"
    elif [ "$failures" -gt 0 ]; then
      crit "postgres: $failures checksum failures"
    else
      ok "postgres: data checksums on, no failures"
    fi
  else
    crit "postgres: the check query failed"
  fi

  # The table exists after the first catalog-load; before it, or before the first run, there is no row.
  age=$(psql_in_postgres 'SELECT 1' \
    "SELECT extract(epoch FROM now() - coalesce(finished_at, started_at))::bigint FROM earthx_schedule_run WHERE task = 'health'" \
    | sed -n 2p) || age=""
  first_deploy=$(awk '$2 == "deploy" && $4 == "ok" { print $1; exit }' "$RELEASE_STATE/history.log" 2>/dev/null) || true
  if [ -n "$age" ]; then
    hours=$((age / 3600))
    if [ "$hours" -ge "$SCHEDULE_HOURS" ]; then warn "schedule: last health run $hours h ago"; else ok "schedule: last health run $hours h ago"; fi
  elif [ -n "$first_deploy" ] && [ $((now - $(date -d "$first_deploy" +%s))) -ge $((SCHEDULE_HOURS * 3600)) ]; then
    warn "schedule: no health run since the first deploy"
  else
    ok "schedule: no health run yet, not due"
  fi

  # The WAL archive (M6-23 §8): only while archive_mode is on. An archive that fails keeps each WAL file as .ready in
  # pg_wal, so the oldest one says how long it has failed; pg_wal grows meanwhile. No pgbackrest check here: it forces
  # a switch of the WAL file, every 5 min a new one.
  wal=$(psql_in_postgres 'SELECT 1' "SELECT current_setting('archive_mode'),
      coalesce((SELECT extract(epoch FROM now() - min(modification))::bigint FROM pg_ls_archive_statusdir()
        WHERE name LIKE '%.ready'), -1),
      (SELECT coalesce(sum(size), 0) FROM pg_ls_waldir())" | sed -n 2p) || wal=""
  IFS='|' read -r wal_mode wal_age wal_bytes <<<"$wal"
  if [ -z "$wal" ] || ! [[ ${wal_age-} =~ ^-?[0-9]+$ && ${wal_bytes-} =~ ^[0-9]+$ ]]; then
    crit "wal: the archive query failed"
  elif [ "$wal_mode" != on ]; then
    if [ "${settings[EARTHX_WAL_ARCHIVE]-}" = on ]; then crit "wal: EARTHX_WAL_ARCHIVE=on, but archive_mode is $wal_mode"; fi
  else
    wal_gib=$((wal_bytes / 1024 / 1024 / 1024))
    if [ "$wal_age" -ge $((WAL_ARCHIVE_MINUTES * 60)) ]; then
      crit "wal: not archived for $((wal_age / 60)) min"
    else
      ok "wal: archived"
    fi
    if [ "$wal_gib" -ge "$WAL_DIR_WARN_GIB" ]; then warn "wal: pg_wal holds $wal_gib GiB"; fi
  fi
fi

# --- deploy (M6-07): the last deploy or rollback --------------------------------------------------------------------
if [ -r "$RELEASE_STATE/history.log" ]; then
  last=$(awk '$2 == "deploy" || $2 == "rollback" { line = $2 " " $4 } END { print line }' "$RELEASE_STATE/history.log")
  if [ -z "$last" ] || [ "${last#* }" = ok ]; then ok "deploy: ${last:-none yet}"; else crit "deploy: last ${last% *} ended ${last#* }"; fi
else
  ok "deploy: none yet"
fi

# --- mail of Keycloak (M6-17a): the firewall lets it reach the relay -------------------------------------------------
# The watcher cannot read the chain EARTHX-AUTH; the status file of docker-user.sh --relay says what it holds. Without
# an allow of the relay, or of a resolver to find it by (F4), Keycloak sends no mail: no confirmation, no reset; nor
# does identity, whose chain EARTHX-SMTP holds the same addresses (M6-17b §4.4a). A warning; the service itself is in
# SERVICES.
if [ -n "${settings[EARTHX_SMTP_HOST]-}" ]; then
  allowed='' resolvers=''
  if [ -r "$AUTH_EGRESS" ]; then
    allowed=$(sed -n 's/^allowed=\([0-9][0-9]*\)$/\1/p' "$AUTH_EGRESS")
    resolvers=$(sed -n 's/^resolvers=\([0-9][0-9]*\)$/\1/p' "$AUTH_EGRESS")
  fi
  if [ -z "$allowed" ] || [ -z "$resolvers" ]; then
    warn "mail: no status of the relay's allows (earthx-auth-egress.timer)"
  elif [ $(((now - $(stat -c %Y -- "$AUTH_EGRESS")) / 60)) -ge "$AUTH_EGRESS_MINUTES" ]; then
    warn "mail: the status of the relay's allows is older than $AUTH_EGRESS_MINUTES min"
  elif [ "$allowed" -eq 0 ]; then
    warn "mail: the firewall allows no address of the relay; neither Keycloak nor identity sends mail"
  elif [ "$resolvers" -eq 0 ]; then
    warn "mail: the firewall allows no resolver of the server; Keycloak cannot look up the relay"
  else
    ok "mail: the firewall allows $allowed address(es) of the relay and $resolvers resolver(s)"
  fi
fi

# --- immediate stop and blocked networks (M6-31, docs/betrieb.md §16) ------------------------------------------------
# A set stop is a warning as long as it stands: no harvest run, no fetch of the harvester. The chain EARTHX-NETBLOCK
# is read through the status of docker-user.sh, like the mail above; the lines name counts, never a network.
if [ -e "$HARVEST_STOP" ] || [ -L "$HARVEST_STOP" ]; then
  warn "harvest: immediate stop set since $(date -u -r "$HARVEST_STOP" +%F 2>/dev/null || echo '?') (earthx-harvest resume)"
fi
listed=0
if [ -r "$BLOCKED_NETS" ]; then
  listed=$(sed -e 's/#.*//' -e 's/[[:space:]]//g' -e '/^$/d' "$BLOCKED_NETS" | wc -l)
fi
nets='' invalid=''
if [ -r "$NETBLOCK" ]; then
  nets=$(sed -n 's/^nets=\([0-9][0-9]*\)$/\1/p' "$NETBLOCK")
  invalid=$(sed -n 's/^invalid=\([0-9][0-9]*\)$/\1/p' "$NETBLOCK")
fi
if [ -z "$nets" ] || [ -z "$invalid" ]; then
  if [ "$listed" -gt 0 ]; then warn "netblock: no status of the chain; $listed network(s) listed (earthx-docker-user)"; fi
elif [ "$invalid" -gt 0 ]; then
  warn "netblock: $invalid line(s) of the list not applied (earthx-block list)"
elif [ "$nets" -gt 0 ]; then
  ok "netblock: $nets network(s) blocked"
fi

# --- failed units (M6-25): a timer of earthx that ended in failure ----------------------------------------------------
# A prune, a backup or a harvest run that failed leaves its unit `failed` until it runs well again or someone resets
# it (`systemctl reset-failed <unit>`, docs/betrieb.md §13). A warning, one line with the name of the unit only.
if units=$(systemctl list-units --state=failed --plain --no-legend --no-pager 'earthx-*' 2>/dev/null); then
  failed=$(awk '$1 ~ /^earthx-[A-Za-z0-9_.@:-]+$/ { print $1 }' <<<"$units" | sort -u)
  if [ -n "$failed" ]; then
    while IFS= read -r unit; do warn "unit $unit: failed"; done <<<"$failed"
  else
    ok "units: no earthx unit failed"
  fi
else
  warn "units: systemctl not reachable"
fi

# --- pending reboot (M6-05 §3.6) ------------------------------------------------------------------------------------
if [ -e "$REBOOT_FLAG" ]; then
  days=$(((now - $(stat -c %Y -- "$REBOOT_FLAG")) / 86400))
  if [ "$days" -ge "$REBOOT_DAYS" ]; then warn "reboot: pending for $days days"; else ok "reboot: pending for $days days"; fi
fi

# --- RAID (mdadm) ---------------------------------------------------------------------------------------------------
if [ -r "$MDSTAT" ]; then
  raid=$(awk '
    /^md[0-9]+ :/ { name = $1; arrays++; if ($0 ~ /\(F\)/) print "raid " name ": failed member"; next }
    name != "" && match($0, /\[[0-9]+\/[0-9]+\] \[[U_]+\]/) {
      split(substr($0, RSTART, RLENGTH), part, " ")
      if (part[2] ~ /_/) print "raid " name ": degraded " part[2]
      name = ""
    }
    END { if (!arrays) print "none" }' "$MDSTAT")
  if [ "$raid" = none ]; then
    warn "raid: no array"
  elif [ -n "$raid" ]; then
    while IFS= read -r finding; do crit "$finding"; done <<<"$raid"
  else
    ok "raid: all mirrors"
  fi
else
  warn "raid: mdstat not readable"
fi

# --- events of mdadm and smartd (hw-event.sh, tag earthx-hw): reported until `ack hw` -------------------------------
since=(--since=-24h)
[ -s "$STATE/hw-cursor" ] && since=(--after-cursor="$(<"$STATE/hw-cursor")")
if events=$(journalctl -t earthx-hw -o cat -q --no-pager --show-cursor "${since[@]}" 2>/dev/null); then
  cursor=$(sed -n 's/^-- cursor: //p' <<<"$events" | tail -n 1)
  [ -z "$cursor" ] || echo "$cursor" >"$STATE/hw-cursor"
  # Only the kind of event and the device: smartd's message may carry a serial number.
  grep -v '^-- cursor: ' <<<"$events" | sed 's/:.*//; s/[^A-Za-z0-9/_. -]//g' | grep -v '^ *$' \
    >>"$STATE/hw-pending" || true
  tail -n "$HW_KEEP" "$STATE/hw-pending" >"$STATE/hw-pending.new" && mv -f "$STATE/hw-pending.new" "$STATE/hw-pending"
else
  warn "hw events: journal not readable"
fi
if [ -s "$STATE/hw-pending" ]; then
  crit "hw: $(wc -l <"$STATE/hw-pending") event(s) since the last ack: $(head -n 3 "$STATE/hw-pending" | paste -sd ';' -)"
else
  ok "hw: no event"
fi

# --- report ---------------------------------------------------------------------------------------------------------
# ntfy BODY: the way back for critical findings (P11 = 1). When the critical signal did not reach the heartbeat
# service, the same lines go straight to the topic on ntfy.sh, at most once an hour. The topic is the password of
# the channel (S9d): it goes to curl on stdin, never on a command line or into the output.
ntfy() {
  local body=$1 topic last=0
  [ -s "$SECRETS/monitoring/ntfy_topic" ] || { echo 'ntfy: off'; return 0; }
  topic=$(<"$SECRETS/monitoring/ntfy_topic")
  topic=${topic%$'\n'}
  if [[ ! $topic =~ ^[A-Za-z0-9_-]{32,64}$ ]]; then
    echo 'ntfy: not sent, monitoring/ntfy_topic is not 32 to 64 of A-Z a-z 0-9 _ -'
    return 0
  fi
  [ -s "$STATE/ntfy-last" ] && last=$(<"$STATE/ntfy-last")
  if [ $((now - last)) -lt "$NTFY_EVERY" ]; then
    echo 'ntfy: sent within the last hour, not again'
    return 0
  fi
  if printf 'url = "https://ntfy.sh/%s"\n' "$topic" | curl -fsS -o /dev/null --max-time 10 --retry 2 --retry-delay 3 \
    -H 'Title: EarthX critical (heartbeat service not reached)' -H 'Priority: high' -H 'Tags: rotating_light' \
    --data-binary "@$body" -K - 2>/dev/null; then
    echo "$now" >"$STATE/ntfy-last"
    echo 'ntfy: critical sent'
  else
    echo 'ntfy: not sent, ntfy.sh did not answer'
  fi
}

# signal NAME FINDINGS...: ok without findings, fail with one line each; a critical fail that does not get through
# goes to ntfy.
signal() {
  local name=$1 body
  shift
  [ "$dry_run" -eq 0 ] || return 0
  if [ "$#" -eq 0 ]; then
    "$HEARTBEAT" "$name" ok || true
    return 0
  fi
  body=$(mktemp)
  printf '%s\n' "$@" >"$body"
  if ! "$HEARTBEAT" "$name" fail --body "$body" && [ "$name" = watch_critical ]; then
    ntfy "$body"
  fi
  rm -f "$body"
}
signal watch_critical "${critical[@]}"
signal watch_warning "${warning[@]}"

printf 'earthx-watch: %d critical, %d warning\n' "${#critical[@]}" "${#warning[@]}"
if [ "${#critical[@]}" -gt 0 ]; then exit 1; fi
if [ "${#warning[@]}" -gt 0 ]; then exit 3; fi
exit 0
