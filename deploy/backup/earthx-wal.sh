#!/usr/bin/env bash
# The WAL archive of the database with pgBackRest (M6-23; docs/plans/m6/m6-23-sicherung-wal.md §5, §7, §8;
# docs/betrieb.md §6, §12.3, §12.4, §17).
#
#   earthx-wal backup | check | info | stanza-create | restore-test | restore [--time <UTC>] | restore-db keycloak --time <UTC>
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
# restore-test:  monthly, from earthx-backup restore-test (plan §7.1): marker A, a target time, marker B, each archived;
#                a throwaway container restores the cluster from repo2 to that time and must hold A but not B; pg_amcheck,
#                checksums, counts; verify of repo1; RPO, RTO, sizes, the age of the oldest backup, the subkeys.
# restore:       after a total loss (docs/betrieb.md §12.4): into the empty volume of postgres, with no container of the
#                project running; up to the end of the archive or to --time. Postgres replays the rest at its next start.
# restore-db:    the database keycloak alone, as it was at --time (plan §7.3): restored in a throwaway container, then
#                dumped into the running postgres in place of the current one, with auth stopped meanwhile.
#
# With EARTHX_WAL_ARCHIVE off in compose.env, each command says so and ends with 0, without a heartbeat. The output is
# pgBackRest's, with the bucket replaced by <bucket>; never a key, the passphrase, a subkey, an address or a row.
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
# The compose project; a local check points it at its throwaway project (plan §9).
PROJECT=${EARTHX_WAL_PROJECT:-earthx}
STANZA=earthx
# The checkout of the release and its images (deploy/release.sh): `restore` starts postgres through compose.
CHECKOUT=${EARTHX_RELEASE_CHECKOUT:-/srv/earthx/betrieb}
RELEASE_ENV=${EARTHX_RELEASE_STATE:-/var/lib/earthx/release}/current.env
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PG_STEPS=${EARTHX_BACKUP_PG_STEPS:-$HERE/pg-steps.sh}
[ -f "$PG_STEPS" ] || PG_STEPS=/usr/local/lib/earthx/backup-pg-steps.sh
AUTH_DB=keycloak
# The markers of the restore test (W7 = 1): a database of their own, in neither dump.
PITR_DB=earthx_pitr
# The throwaway containers carry this label with the value wal; earthx-backup removes every value of it.
LABEL=earthx.restore-test
LABEL_VALUE=wal
COPY_DATA=/var/lib/postgresql/data
# Seconds a throwaway copy may take to replay the WAL up to its target; a test sets less.
RECOVERY_WAIT=${EARTHX_WAL_RECOVERY_WAIT:-21600}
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

# settings_on: the tools, the settings and the switch; with the switch off it ends the script with 0.
settings_on() {
  local tool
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
}

preflight() {
  local mode
  settings_on
  POSTGRES=$(service_container postgres) || die "the postgres container of project $PROJECT does not run"
  # archive_mode takes effect at a start only: with the switch set but not yet deployed, nothing reaches the archive.
  mode=$(docker exec -u postgres "$POSTGRES" sh -c 'psql -X -A -t -q -U "$POSTGRES_USER" -d postgres -c "SHOW archive_mode"') \
    || die "the database cannot be read"
  [ "$mode" = on ] || die "archive_mode is ${mode:-unknown} in the running postgres; a deploy starts it anew (docs/betrieb.md §10.6)"
}

# take_lock [-x]: the shared lock (exclusive with -x) for the rest of the script, waiting at most LOCK_WAIT seconds;
# exit 4 if held.
take_lock() {
  exec 9<"$LOCK"
  log "lock: waiting for the ${1:+exclusive }lock (at most ${LOCK_WAIT}s)"
  if ! flock "${1:--s}" -w "$LOCK_WAIT" 9; then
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
# pgbr_in CONTAINER ARGS...: the same in another container.
pgbr() { pgbr_in "$POSTGRES" "$@"; }
pgbr_in() {
  local out rc=0 target=$1
  shift
  out=$(docker exec -u postgres "$target" pgbackrest --stanza="$STANZA" "$@" 2>&1) || rc=$?
  redact <<<"$out"
  return "$rc"
}

# sql CONTAINER DATABASE QUERY: one query over the container's socket as POSTGRES_USER; unaligned, tuples only.
sql() {
  # shellcheck disable=SC2016 # expanded in the container
  docker exec -u postgres -e PGOPTIONS=-cclient_min_messages=warning "$1" \
    sh -c 'psql -X -A -t -q -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate -U "$POSTGRES_USER" -d "$1" -c "$2"' sh "$2" "$3"
}

# container_env ID NAME: a variable of the container's configuration (POSTGRES_USER, POSTGRES_DB: no secrets).
container_env() {
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$1" | sed -n "s/^$2=//p" | head -n1
}

# in_steps CONTAINER DATABASE STEP...: a step of pg-steps.sh (M6-08) in a container, in that database.
in_steps() {
  local target=$1 db=$2
  shift 2
  docker exec -i -u postgres -e PGDATABASE="$db" "$target" bash -c "$(<"$PG_STEPS")" pg-steps "$@"
}

# utc_target WORD: a time YYYY-MM-DDTHH:MM:SSZ as pgBackRest's target in UTC; exit 2 for anything else.
utc_target() {
  [[ $1 =~ ^([0-9]{4}-[0-9]{2}-[0-9]{2})T([0-9]{2}:[0-9]{2}:[0-9]{2})Z$ ]] || usage
  date -u -d "${BASH_REMATCH[1]} ${BASH_REMATCH[2]}" +%s >/dev/null 2>&1 || usage
  printf '%s %s+00' "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}"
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

# --- restore (plan §7) ------------------------------------------------------------------------------------------------

remove_copies() {
  local ids
  ids=$(docker ps -aq --filter "label=$LABEL=$LABEL_VALUE")
  # shellcheck disable=SC2086 # one id per word
  [ -z "$ids" ] || docker rm -f -v $ids >/dev/null
}

# room BYTES: stops unless Docker's disk has that much free.
room() {
  local free
  free=$(df --output=avail -B1 "$(docker info --format '{{.DockerRootDir}}')" | tail -n1 | tr -d ' ')
  if ! [[ $free =~ ^[0-9]+$ ]] || [ "$free" -lt "$1" ]; then
    die "not enough space for the copy: $(($1 / 1048576)) MB wanted"
  fi
}

# start_copy NAME [-v VOLUME:PATH:ro] -- RESTORE-OPTIONS...: a throwaway container from the image of the running postgres,
# with the label, Docker's init, only in the network backup-out (it fetches from repo2, the firewall lets it reach
# nothing else, KLAERUNGEN B8 I16) and no port. pgBackRest's settings of the running postgres, keys included, go from
# its tmpfs through a pipe into the copy's tmpfs, so does any PGBACKREST_ variable of its configuration (a local check
# sets some). Then pgBackRest restores into the copy's own volume and Postgres starts without TCP and without archive:
# the copy never writes into the stanza. Waits until the recovery ends; RTO is the time of this function.
start_copy() {
  local name=$1 net image mounts=() env=() file t=0 state
  shift
  while [ "$1" != -- ]; do mounts+=("$1"); shift; done
  shift
  net=$(docker network ls --format '{{.Name}}' --filter "label=com.docker.compose.project=$PROJECT" \
    --filter label=com.docker.compose.network=backup-out)
  if [ -z "$net" ] || [ "$(wc -l <<<"$net")" -ne 1 ]; then
    die "the network backup-out of project $PROJECT is missing"
  fi
  image=$(docker inspect --format '{{.Config.Image}}' "$POSTGRES")
  while IFS= read -r file; do env+=(-e "$file"); done \
    < <(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$POSTGRES" | grep '^PGBACKREST_' || true)
  docker run -d --name "$name" --label "$LABEL=$LABEL_VALUE" --init --network "$net" --memory 8g --cpus 4 \
    --tmpfs /etc/pgbackrest:mode=0700 -e POSTGRES_USER="$(container_env "$POSTGRES" POSTGRES_USER)" \
    -e POSTGRES_DB="$(container_env "$POSTGRES" POSTGRES_DB)" "${env[@]}" "${mounts[@]}" \
    --entrypoint sleep "$image" infinity >/dev/null || die "the throwaway container did not start"
  docker exec "$name" sh -c 'mkdir /etc/pgbackrest/conf.d && chown -R postgres:postgres /etc/pgbackrest' \
    || die "the throwaway container: no room for the settings"
  for file in pgbackrest.conf conf.d/earthx.conf; do
    docker exec -u postgres "$POSTGRES" cat "/etc/pgbackrest/$file" \
      | docker exec -i -u postgres "$name" sh -c 'umask 077 && cat >"/etc/pgbackrest/$1"' sh "$file" \
      || die "the settings of pgBackRest did not reach the throwaway container"
  done
  pgbr_in "$name" "$@" restore || die "the restore in the throwaway container failed"
  # Not the settings of the dump's copy (pg-steps.sh copy-options): with wal_level=minimal, Postgres refuses to replay WAL.
  docker exec -u postgres "$name" pg_ctl -D "$COPY_DATA" -l /tmp/postgres.log -W start \
    -o "-c listen_addresses='' -c archive_mode=off" >/dev/null || die "the throwaway postgres did not start"
  while [ "$t" -lt "$RECOVERY_WAIT" ]; do
    state=$(sql "$name" postgres 'SELECT pg_is_in_recovery()' 2>/dev/null || true)
    [ "$state" != f ] || return 0
    docker exec -u postgres "$name" pg_ctl -D "$COPY_DATA" status >/dev/null 2>&1 || break
    sleep 2
    t=$((t + 2))
  done
  # Only the lines that say why; they name files and positions in the WAL, never rows.
  docker exec "$name" grep -E 'FATAL|PANIC' /tmp/postgres.log 2>/dev/null | tail -n 3 | cut -c1-200 \
    | sed 's/^/copy: server: /' || true
  die "the throwaway postgres did not end its recovery"
}

# marker: a new row in the markers, its id.
marker() { sql "$POSTGRES" "$PITR_DB" 'INSERT INTO marker DEFAULT VALUES RETURNING id'; }

# counts CONTAINER DATABASE: the tables and rows of a database, as numbers.
counts() {
  in_steps "$1" "$2" count | awk -F'\t' '{ n++; s += $3 } END { printf "%d tables, %d rows", n, s }'
}

# report: the backups of each repository, their size and the age of the oldest; over 35 days in repo2, expire does not
# run (plan §4.3).
report() {
  local info now oldest
  info=$(pgbr --output=json info) || { log "info: FAILED"; return 1; }
  now=$(date +%s)
  jq -r --argjson now "$now" '.[0].backup | group_by(.database["repo-key"])[]
    | "repo\(.[0].database["repo-key"]): \(length) backups, \((map(.info.repository.delta) | add) / 1048576 | floor) MB, "
      + "oldest \(($now - (map(.timestamp.start) | min)) / 86400 | floor) days"' <<<"$info"
  oldest=$(jq -r '[.[0].backup[] | select(.database["repo-key"] == 2) | .timestamp.start] | min // empty' <<<"$info")
  if [ -n "$oldest" ] && [ $((now - oldest)) -gt $((35 * 86400)) ]; then
    log "WARNING: a backup in repo2 is older than 35 days; expire does not run (docs/betrieb.md §17)"
  fi
}

cmd_restore_test() {
  local a b target rpo size t0 copy=earthx-wal-restore-test answer failed=() line
  preflight
  command -v jq >/dev/null || die "jq not installed (deploy/setup.sh)"
  take_lock
  remove_copies
  trap remove_copies EXIT
  [ "$(sql "$POSTGRES" postgres "SELECT count(*) FROM pg_database WHERE datname = '$PITR_DB'")" = 1 ] \
    || sql "$POSTGRES" postgres "CREATE DATABASE $PITR_DB" || die "the database of the markers cannot be created"
  sql "$POSTGRES" "$PITR_DB" "CREATE TABLE IF NOT EXISTS marker (id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    at timestamptz NOT NULL DEFAULT clock_timestamp()); DELETE FROM marker WHERE at < now() - interval '40 days'" \
    || die "the markers cannot be written"
  rpo=$(sql "$POSTGRES" postgres \
    "SELECT coalesce(extract(epoch FROM now() - last_archived_time)::bigint::text, 'none') FROM pg_stat_archiver")
  log "rpo: the newest WAL file was archived $rpo s ago"

  a=$(marker) || die "marker A failed"
  pgbr check >/dev/null || die "check after marker A failed: WAL does not reach both repositories"
  target=$(sql "$POSTGRES" postgres \
    "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS.US') || '+00'")
  sleep 2
  b=$(marker) || die "marker B failed"
  pgbr check >/dev/null || die "check after marker B failed"
  log "markers: A, target, B; both archived"

  size=$(sql "$POSTGRES" postgres 'SELECT sum(pg_database_size(datname)) FROM pg_database')
  [[ $size =~ ^[0-9]+$ ]] || die "size of the cluster unknown"
  room $((size * 3 / 2 + 2147483648))
  t0=$(date +%s)
  start_copy "$copy" -- --repo=2 --type=time "--target=$target" --target-action=promote --archive-mode=off
  log "rto: $(since "$t0") s from the start of the copy to the end of its recovery, $((size / 1048576)) MB"

  answer=$(sql "$copy" "$PITR_DB" "SELECT count(*) FILTER (WHERE id = '$a') || ' ' || count(*) FILTER (WHERE id = '$b')
    FROM marker") || answer=unreadable
  if [ "$answer" = "1 0" ]; then log "markers: A yes, B no"; else log "markers: FAILED ($answer)"; failed+=(markers); fi
  # shellcheck disable=SC2016 # expanded in the container
  if docker exec -u postgres "$copy" sh -c \
    'pg_amcheck --all --install-missing --heapallindexed -U "$POSTGRES_USER" >/dev/null 2>&1'; then
    log "amcheck: ok"
  else log "amcheck: FAILED"; failed+=(amcheck); fi
  line=$(sql "$copy" postgres 'SHOW data_checksums' || true)
  log "checksums ${line:-unknown}"
  [ "$line" = on ] || failed+=(checksums)
  line=$(container_env "$POSTGRES" POSTGRES_DB)
  log "count: $(counts "$copy" "$line")"
  if [ "$(sql "$copy" postgres "SELECT count(*) FROM pg_database WHERE datname = '$AUTH_DB'")" = 1 ]; then
    log "count $AUTH_DB: $(counts "$copy" "$AUTH_DB")"
  fi
  remove_copies

  if pgbr --repo=1 verify >/dev/null; then log "verify repo1: ok"; else log "verify repo1: FAILED"; failed+=(verify); fi
  report || failed+=(info)
  subkeys || failed+=(subkeys)
  [ "${#failed[@]}" -eq 0 ] || die "restore-test: FAILED (${failed[*]})"
  [ -z "$(docker ps -aq --filter "label=$LABEL=$LABEL_VALUE")" ] || die "a throwaway container is left"
  log "restore-test: ok; the throwaway container is removed"
}

# The script `restore` runs in the postgres service, as postgres, through the service's own entrypoint (start.sh
# writes the settings and keys of repo2).
# shellcheck disable=SC2016 # expanded in the container
RESTORE_SCRIPT='set -euo pipefail
[ -z "$(ls -A "$PGDATA")" ] || { echo "restore: the data directory is not empty; nothing changed" >&2; exit 3; }
exec pgbackrest --stanza=earthx "$@" restore'

cmd_restore() {
  local options=() files=(-f "$CHECKOUT/docker-compose.yml" -f "$CHECKOUT/compose.prod.yaml" --env-file "$SETTINGS") rc=0
  settings_on
  [ "$#" -eq 0 ] || options=(--type=time "--target=$1" --target-action=promote)
  take_lock -x
  [ -z "$(docker ps -q --filter "label=com.docker.compose.project=$PROJECT")" ] \
    || die "restore: a container of project $PROJECT runs; stop them all first (docs/betrieb.md §12.4)"
  [ ! -f "$RELEASE_ENV" ] || files+=(--env-file "$RELEASE_ENV")
  if [ "$#" -eq 0 ]; then log "restore: to the end of the archive"; else log "restore: to $1"; fi
  log "restore: the newest fitting backup, from repo1 or else repo2"
  docker compose --project-name "$PROJECT" --project-directory "$CHECKOUT" "${files[@]}" run --rm --no-deps -T postgres \
    gosu postgres bash -c "$RESTORE_SCRIPT" restore "${options[@]}" 2>&1 | redact || rc=$?
  [ "$rc" -ne 3 ] || die "restore: the volume of postgres holds data; nothing changed (docs/betrieb.md §12.4)"
  [ "$rc" -eq 0 ] \
    || die "restore failed; the volume of postgres may hold a part: remove it before the next try (docs/betrieb.md §12.4)"
  log "restore: done; next \`up -d postgres\`: it fetches the WAL and ends the recovery (docs/betrieb.md §12.4)"
}

cmd_restore_db() {
  local target=$1 copy=earthx-wal-restore-db repo size auth="" platform missing
  preflight
  take_lock -x
  remove_copies
  WORK=$(mktemp -d)
  # shellcheck disable=SC2064 # the path is fixed now
  trap "remove_copies; rm -rf -- '$WORK'" EXIT
  repo=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/var/lib/pgbackrest"}}{{.Name}}{{end}}{{end}}' \
    "$POSTGRES")
  [ -n "$repo" ] || die "the volume of repo1 is not mounted in postgres"
  size=$(sql "$POSTGRES" postgres "SELECT coalesce(pg_database_size('$AUTH_DB'), 0)" 2>/dev/null || echo 0)
  [[ $size =~ ^[0-9]+$ ]] || size=0
  # Only keycloak is restored; the other databases become sparse files of zeros (pgBackRest --db-include).
  room $((size * 2 + 2147483648))
  start_copy "$copy" -v "$repo:/var/lib/pgbackrest:ro" -- --type=time "--target=$target" --target-action=promote \
    --archive-mode=off "--db-include=$AUTH_DB"
  log "copy: $AUTH_DB as of $target, $(counts "$copy" "$AUTH_DB")"
  in_steps "$copy" "$AUTH_DB" count | cut -f2- | sort >"$WORK/want.counts" || die "the copy cannot be counted"

  auth=$(service_container auth || true)
  if [ -n "$auth" ]; then docker stop "$auth" >/dev/null || die "auth does not stop; nothing changed"; log "auth: stopped"; fi
  sql "$POSTGRES" postgres "DROP DATABASE IF EXISTS $AUTH_DB WITH (FORCE)" >/dev/null \
    || die "the database $AUTH_DB cannot be dropped; auth stays stopped"
  # shellcheck disable=SC2016 # expanded in the container
  docker exec -u postgres "$copy" sh -c 'pg_dump -Fc -U "$POSTGRES_USER" -d "$1"' sh "$AUTH_DB" \
    | in_steps "$POSTGRES" "$AUTH_DB" restore \
    || die "the restore of $AUTH_DB failed; auth stays stopped (docs/betrieb.md §12.4)"
  docker exec -i "$POSTGRES" bash -s <"$CHECKOUT/deploy/auth/db.sh" \
    || die "the role of $AUTH_DB (deploy/auth/db.sh) failed; auth stays stopped"
  in_steps "$POSTGRES" "$AUTH_DB" count | cut -f2- | sort >"$WORK/got.counts" || die "$AUTH_DB cannot be counted"
  PGUSER=- PGDATABASE=- bash "$PG_STEPS" compare "$WORK/want.counts" "$WORK/got.counts" | tr '\t' ' ' \
    || die "the counts of $AUTH_DB differ from the copy; auth stays stopped"
  remove_copies
  if [ -n "$auth" ]; then docker start "$auth" >/dev/null || die "auth does not start"; log "auth: started"; fi

  # Accounts made after the target are in identity but not in Keycloak; their number only.
  platform=$(container_env "$POSTGRES" POSTGRES_DB)
  if [ "$(sql "$POSTGRES" "$platform" "SELECT to_regclass('identity.account') IS NOT NULL")" = t ]; then
    missing=$(comm -23 <(sql "$POSTGRES" "$platform" 'SELECT subject FROM identity.account' | sort) \
      <(sql "$POSTGRES" "$AUTH_DB" 'SELECT id FROM user_entity' | sort) | wc -l)
    log "accounts: $missing in identity without a user in $AUTH_DB"
  fi
  log "restore-db: done; next account_sweep and the deletions since the target (docs/betrieb.md §12.4)"
}

case ${1:-} in
  backup | check | info | stanza-create | restore-test)
    [ "$#" -eq 1 ] || usage
    case $1 in
      backup) cmd_backup ;;
      check) cmd_check ;;
      info) cmd_info ;;
      stanza-create) cmd_stanza_create ;;
      restore-test) cmd_restore_test ;;
    esac
    ;;
  restore)
    if [ "$#" -eq 1 ]; then cmd_restore
    elif [ "$#" -eq 3 ] && [ "$2" = --time ]; then target=$(utc_target "$3") && cmd_restore "$target"
    else usage; fi
    ;;
  restore-db)
    if [ "$#" -ne 4 ] || [ "$2" != "$AUTH_DB" ] || [ "$3" != --time ]; then usage; fi
    target=$(utc_target "$4")
    cmd_restore_db "$target"
    ;;
  *) usage ;;
esac
