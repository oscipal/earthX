#!/usr/bin/env bash
# The WAL archive of the database with pgBackRest (M6-23; docs/plans/m6/m6-23-sicherung-wal.md §5, §8; docs/betrieb.md
# §17).
#
#   earthx-wal backup | check | info | stanza-create
#
# pgBackRest runs in the postgres container, as postgres, with the settings of deploy/pgbackrest/; this script starts it
# there over `docker exec`, holds the shared lock and sends the heartbeat. Installed by deploy/setup.sh as
# /usr/local/sbin/earthx-wal; earthx-wal.service runs `backup` every night as earthx (in the group docker).
#
# backup:        a full backup on Sundays (UTC), else a differential one, into repo1 (the disk), then into repo2
#                (Scaleway); pgBackRest expires what is past the retention after each. Then `check`: a WAL switch,
#                archived in both. On success the heartbeat S28 (monitoring/wal_heartbeat_url), if it holds a URL.
# check:         the same check alone.
# info:          what the repositories hold, and the subkeys of repo2 checked as the notice of 04.10.2026 says.
# stanza-create: once at the go-live (docs/betrieb.md §10.6): the stanza in both repositories, check, subkeys.
#
# With EARTHX_WAL_ARCHIVE off in compose.env, each command says so and ends with 0, without a heartbeat. The output is
# pgBackRest's, with the bucket replaced by <bucket>; never a key, the passphrase, a subkey or an address.
# Exit 0: done; 1: failed; 2: wrong arguments; 4: the shared lock stayed held.
set -euo pipefail
export LC_ALL=C

SECRETS_DIR=${EARTHX_SECRETS_DIR:-/etc/earthx/secrets}
SETTINGS=${EARTHX_SETTINGS:-$SECRETS_DIR/compose.env}
# The lock of M6-05, held shared like the dump (N4 = 1): no reboot and no deploy in the middle, a harvest run may go on.
LOCK=${EARTHX_LOCK:-/run/lock/earthx.lock}
LOCK_WAIT=${EARTHX_WAL_LOCK_WAIT:-7200}
# 1 to 7, Monday to Sunday, in UTC; a test sets it.
WEEKDAY=${EARTHX_WAL_WEEKDAY:-$(date -u +%u)}
PROJECT=earthx
STANZA=earthx
REPOS=(1 2)
# A subkey with this many zero bytes or more counts as weak (pgBackRest, "Weak Encryption Subkeys and Salts").
WEAK_ZEROS=6

log() { printf '%s\n' "$*"; }
die() { printf 'earthx-wal: %s\n' "$*" >&2; exit 1; }
usage() { grep -m1 '^#   earthx-wal ' "$0" | sed 's/^# *//' >&2; exit 2; }
since() { echo $(($(date +%s) - $1)); }

# setting NAME: the value from the settings file, read as text (never sourced), as check-secrets.sh does.
setting() {
  local line value
  while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}
    [[ $line =~ ^$1=(.*)$ ]] || continue
    value=${BASH_REMATCH[1]}
    if [[ $value =~ ^\"(.*)\"$ || $value =~ ^\'(.*)\'$ ]]; then value=${BASH_REMATCH[1]}; fi
  done <"$SETTINGS"
  printf '%s' "${value-}"
}

# service_container SERVICE: the id of the one running container of that compose service; fails for none or more.
service_container() {
  local ids
  ids=$(docker ps -q --filter "label=com.docker.compose.project=$PROJECT" \
    --filter "label=com.docker.compose.service=$1" --filter status=running)
  [ -n "$ids" ] && [ "$(wc -l <<<"$ids")" -eq 1 ] || return 1
  printf '%s' "$ids"
}

preflight() {
  local tool mode
  for tool in docker flock curl; do
    command -v "$tool" >/dev/null || die "$tool not installed (deploy/setup.sh)"
  done
  [ -f "$SETTINGS" ] || die "settings $SETTINGS missing"
  case $(setting EARTHX_WAL_ARCHIVE) in
    on) ;;
    '' | off) log "WAL archive off (EARTHX_WAL_ARCHIVE in compose.env); nothing to do"; exit 0 ;;
    *) die "EARTHX_WAL_ARCHIVE: want on or off" ;;
  esac
  BUCKET=$(setting EARTHX_WAL_BUCKET)
  [ -f "$LOCK" ] || die "the shared lock $LOCK is missing (deploy/setup.sh, tmpfiles)"
  POSTGRES=$(service_container postgres) || die "the postgres container of project $PROJECT does not run"
  # archive_mode takes effect at a start only: with the switch set but not yet deployed, nothing reaches the archive.
  mode=$(docker exec -u postgres "$POSTGRES" sh -c 'psql -X -A -t -q -U "$POSTGRES_USER" -d postgres -c "SHOW archive_mode"') \
    || die "the database cannot be read"
  [ "$mode" = on ] || die "archive_mode is ${mode:-unknown} in the running postgres; a deploy starts it anew (docs/betrieb.md §10.6)"
}

# take_lock: the shared lock for the rest of the script, waiting at most LOCK_WAIT seconds; exit 4 if held.
take_lock() {
  exec 9<"$LOCK"
  log "lock: waiting for the shared lock (at most ${LOCK_WAIT}s)"
  if ! flock -s -w "$LOCK_WAIT" 9; then
    printf 'earthx-wal: busy: %s\n' "another run holds $LOCK" >&2
    exit 4
  fi
}

# redact: stdin to stdout with the bucket replaced; pgBackRest names it in some of its errors.
redact() {
  local line
  while IFS= read -r line || [ -n "$line" ]; do
    [ -z "$BUCKET" ] || line=${line//"$BUCKET"/<bucket>}
    printf '%s\n' "$line"
  done
}

# pgbr ARGS...: pgBackRest in the postgres container as postgres, its output through redact; its exit code.
pgbr() {
  local out rc=0
  out=$(docker exec -u postgres "$POSTGRES" pgbackrest --stanza="$STANZA" "$@" 2>&1) || rc=$?
  redact <<<"$out"
  return "$rc"
}

# subkeys: the subkeys of archive.info and backup.info in repo2 (the encrypted one), as the notice says: decoded, the
# zero bytes counted. They stay inside the container; only the counts come out.
subkeys() {
  local answer keys weak
  # shellcheck disable=SC2016  # expanded in the container
  answer=$(docker exec -i -u postgres -e STANZA="$STANZA" "$POSTGRES" bash -s "$WEAK_ZEROS" <<'EOF'
set -euo pipefail
keys=0 weak=0
for file in "archive/$STANZA/archive.info" "backup/$STANZA/backup.info"; do
  while read -r key; do
    keys=$((keys + 1))
    zeros=$(printf '%s' "$key" | base64 -d | od -An -v -tx1 | tr -s ' ' '\n' | grep -c '^00$' || true)
    [ "$zeros" -lt "$1" ] || weak=$((weak + 1))
  done < <(pgbackrest --stanza="$STANZA" --repo=2 repo-get "$file" 2>/dev/null \
             | sed -n 's/^cipher-pass="\{0,1\}\([A-Za-z0-9+/]\{64\}\).*/\1/p')
done
echo "$keys $weak"
EOF
  ) || { log "subkeys repo2: not readable"; return 1; }
  read -r keys weak <<<"$answer"
  if [ "${keys:-0}" -lt 2 ]; then
    log "subkeys repo2: ${keys:-0} of 2 found"
    return 1
  elif [ "$weak" -gt 0 ]; then
    log "subkeys repo2: $weak weak; create the stanza in a new repository (docs/betrieb.md §17)"
    return 1
  fi
  log "subkeys repo2: ok"
}

# heartbeat FILE: calls the URL in the secret file, if it holds one; empty means off. The URL goes to curl on stdin,
# and curl's own messages, which can name the host, are dropped.
heartbeat() {
  local path=$SECRETS_DIR/$1 url rc=0
  if [ ! -f "$path" ]; then log "heartbeat: off (no $1)"; return 0; fi
  url=$(<"$path")
  if [ -z "${url//[[:space:]]/}" ]; then log "heartbeat: off"; return 0; fi
  printf 'url = "%s"\n' "$url" | curl -K - --silent --fail --max-time 10 --retry 3 --output /dev/null 2>/dev/null \
    || rc=$?
  unset url
  if [ "$rc" -eq 0 ]; then log "heartbeat: sent"; else log "heartbeat: FAILED (curl exit $rc); the backup itself is done"; fi
}

cmd_backup() {
  local type=diff repo t0 failed=()
  preflight
  take_lock
  [ "$WEEKDAY" != 7 ] || type=full
  # Each repository on its own: one that is down does not keep the other from its backup.
  for repo in "${REPOS[@]}"; do
    t0=$(date +%s)
    log "backup: $type into repo$repo"
    if pgbr --repo="$repo" --type="$type" backup; then
      log "backup repo$repo: done, $(since "$t0") s"
    else
      log "backup repo$repo: FAILED, $(since "$t0") s"
      failed+=("repo$repo")
    fi
  done
  [ "${#failed[@]}" -eq 0 ] || die "backup failed in ${failed[*]}; no heartbeat"
  pgbr check || die "check after the backups failed: WAL does not reach both repositories; no heartbeat"
  log "backup: done in both repositories"
  heartbeat monitoring/wal_heartbeat_url
}

cmd_check() {
  preflight
  take_lock
  pgbr check || die "check failed: WAL does not reach both repositories"
  log "check: ok"
}

cmd_info() {
  preflight
  pgbr info || die "info failed"
  subkeys || exit 1
}

cmd_stanza_create() {
  preflight
  take_lock
  pgbr stanza-create || die "stanza-create failed"
  pgbr check || die "check after stanza-create failed"
  subkeys || exit 1
  log "stanza-create: done; next earthx-wal backup, a full one in both (pgBackRest makes the first backup full)"
}

[ "$#" -eq 1 ] || usage
case $1 in
  backup) cmd_backup ;;
  check) cmd_check ;;
  info) cmd_info ;;
  stanza-create) cmd_stanza_create ;;
  *) usage ;;
esac
