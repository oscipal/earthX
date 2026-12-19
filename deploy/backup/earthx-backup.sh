#!/usr/bin/env bash
# Backup of the database to Scaleway and its restore (M6-08; docs/plans/m6/m6-08-sicherung.md §3, §4; docs/betrieb.md
# §12).
#
#   earthx-backup backup | restore-test | restore [<stamp>]
#
# Run by earthx-backup.service as earthx (in the group docker, owner of the secrets); deploy/setup.sh installs it as
# /usr/local/sbin/earthx-backup and pg-steps.sh next to it. Dumps the roles and the database inside the running
# postgres container, encrypts both with age to the recipient (S7) on the way out, so nothing unencrypted lands on
# the disk, and uploads them with a manifest of row counts to a bucket with Object Lock (COMPLIANCE, 30 days). The
# manifest goes last: a set without one is incomplete. On success a heartbeat (M6-09), if its file holds a URL.
# The database of Keycloak (M6-17a, adr/0043 §4.7), while it exists, goes into the same set as a second dump
# `keycloak.dump.age.*`; its lines in the manifest start with `keycloak:`. Sets from before have none and stay readable.
#
# restore-test (monthly, earthx-restore-test.service): the newest complete set into a throwaway container from the
# image of the running postgres, on an internal network; counts against the manifest, pg_amcheck, catalog-load with
# the image of the running api; RPO and RTO. The container, its volume and the network are gone afterwards. Then
# `earthx-wal restore-test`, the restore to a point in time from the WAL archive (M6-23); the heartbeat after both.
# restore (by hand, after a total loss, docs/betrieb.md §6): the same way into the postgres of the platform, which
# must run alone and hold no table yet.
#
# Prints steps, sizes, counts and times; never a value of a secret, the bucket, an address or a value of a row.
# Exit 0: done; 1: failed (backup: nothing complete uploaded; restore: see the message); 2: wrong arguments;
# 4: the shared lock stayed held.
set -euo pipefail
export LC_ALL=C

SECRETS_DIR=${EARTHX_SECRETS_DIR:-/etc/earthx/secrets}
SETTINGS=${EARTHX_SETTINGS:-$SECRETS_DIR/compose.env}
# The lock of M6-05 (J3): held shared, so a reboot (flock -n -x) and a deploy (release.sh, flock -x -w) never run
# into a backup, while a harvest run (shared too) may go on (N4 = 1).
LOCK=${EARTHX_LOCK:-/run/lock/earthx.lock}
LOCK_WAIT=${EARTHX_BACKUP_LOCK_WAIT:-7200}
# systemd's StateDirectory=earthx/sicherung sets STATE_DIRECTORY.
WORK_ROOT=${STATE_DIRECTORY:-/var/lib/earthx/sicherung}
PROJECT=earthx
PREFIX=earthx
# Below rclone's --s3-upload-cutoff, so every file is one PUT with Content-MD5 and never a multipart upload, which
# the key could not abort (AbortMultipartUpload is not granted, plan §6).
PART_BYTES=${EARTHX_BACKUP_PART_BYTES:-4294967296}
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PG_STEPS=${EARTHX_BACKUP_PG_STEPS:-$HERE/pg-steps.sh}
[ -f "$PG_STEPS" ] || PG_STEPS=/usr/local/lib/earthx/backup-pg-steps.sh
# The second part of the restore test, with pgBackRest (M6-23); it says so and ends with 0 while the archive is off.
WAL=${EARTHX_BACKUP_WAL:-$HERE/earthx-wal.sh}
[ -f "$WAL" ] || WAL=/usr/local/sbin/earthx-wal

# The second database of the cluster (deploy/auth/db.sh).
AUTH_DB=keycloak
# The throwaway container and network of a restore test carry this label; whatever has it is removed.
RESTORE_LABEL=earthx.restore-test
# Seconds the throwaway postgres may take to set its cluster up.
READY_WAIT=${EARTHX_BACKUP_READY_WAIT:-180}

log() { printf '%s\n' "$*"; }
die() { printf 'earthx-backup: %s\n' "$*" >&2; exit 1; }
usage() { grep -m1 '^#   earthx-backup ' "$0" | sed 's/^# *//' >&2; exit 2; }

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

# secret REL: the one line of a secret file; stops when it is missing or empty.
secret() {
  local path=$SECRETS_DIR/$1 value
  if [ -L "$path" ] || [ ! -f "$path" ]; then die "secret $1 missing (docs/betrieb.md §9.2)"; fi
  value=$(<"$path")
  [ -n "${value//[[:space:]]/}" ] || die "secret $1 empty"
  printf '%s' "$value"
}

preflight() {
  local tool
  for tool in docker age age-keygen rclone flock split curl; do
    command -v "$tool" >/dev/null || die "$tool not installed (deploy/setup.sh)"
  done
  [ -f "$PG_STEPS" ] || die "pg-steps.sh not found"
  [ -f "$SETTINGS" ] || die "settings $SETTINGS missing"
  BUCKET=$(setting EARTHX_BACKUP_BUCKET)
  REGION=$(setting EARTHX_BACKUP_REGION)
  [[ $BUCKET =~ ^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$ ]] || die "setting EARTHX_BACKUP_BUCKET missing or not a bucket name"
  [[ $REGION =~ ^(fr-par|nl-ams|pl-waw)$ ]] || die "setting EARTHX_BACKUP_REGION missing or unknown"
  ACCESS_KEY=$(secret backup/s3_access_key)
  SECRET_KEY=$(secret backup/s3_secret_key)
  RECIPIENT=$(secret backup/age_recipient)
  IDENTITY=$SECRETS_DIR/backup/age_identity
  secret backup/age_identity >/dev/null
  # Backups this identity cannot open are no backups: the recipient must belong to one of its keys.
  age-keygen -y "$IDENTITY" 2>/dev/null | grep -qxF -- "$RECIPIENT" \
    || die "backup/age_recipient belongs to no key in backup/age_identity"
  [ -f "$LOCK" ] || die "the shared lock $LOCK is missing (deploy/setup.sh, tmpfiles)"
  POSTGRES=$(service_container postgres) || die "the postgres container of project $PROJECT does not run"
  PG_IMAGE=$(docker inspect --format '{{.Config.Image}}' "$POSTGRES")
  [ -d "$WORK_ROOT" ] || die "work directory $WORK_ROOT missing (StateDirectory of the unit)"
}

# service_container SERVICE: the id of the one running container of that compose service; fails for none or more.
service_container() {
  local ids
  ids=$(docker ps -q --filter "label=com.docker.compose.project=$PROJECT" \
    --filter "label=com.docker.compose.service=$1" --filter status=running)
  [ -n "$ids" ] && [ "$(wc -l <<<"$ids")" -eq 1 ] || return 1
  printf '%s' "$ids"
}

# container_env ID NAME: a variable of the container's configuration (POSTGRES_USER, POSTGRES_DB: no secrets).
container_env() {
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$1" | sed -n "s/^$2=//p" | head -n1
}

# take_lock -s|-x: the shared lock for the rest of the script, waiting at most LOCK_WAIT seconds; exit 4 if held.
take_lock() {
  exec 9<"$LOCK"
  log "lock: waiting for the shared lock (at most ${LOCK_WAIT}s)"
  if ! flock "$1" -w "$LOCK_WAIT" 9; then
    printf 'earthx-backup: busy: %s\n' "another run holds $LOCK" >&2
    exit 4
  fi
}

# in_postgres STEP: runs a step of pg-steps.sh in the postgres container; stdin and stdout pass through.
in_postgres() { in_container "$POSTGRES" "$@"; }

# s3 ARGS...: rclone against the backup bucket. The keys go into the environment of this one call, never into a
# command line or a file; no config file is read. Never a command that deletes (the key could not anyway).
s3() {
  RCLONE_CONFIG=/dev/null \
    RCLONE_CONFIG_SICHERUNG_TYPE=s3 \
    RCLONE_CONFIG_SICHERUNG_PROVIDER=Scaleway \
    RCLONE_CONFIG_SICHERUNG_REGION="$REGION" \
    RCLONE_CONFIG_SICHERUNG_ENDPOINT="https://s3.$REGION.scw.cloud" \
    RCLONE_CONFIG_SICHERUNG_ACCESS_KEY_ID="$ACCESS_KEY" \
    RCLONE_CONFIG_SICHERUNG_SECRET_ACCESS_KEY="$SECRET_KEY" \
    rclone --quiet --retries 3 --low-level-retries 10 --s3-no-check-bucket "$@"
}

# upload FILE KEY: one PUT, nothing before or after it (no HEAD, no listing): PutObject is all the key needs here.
upload() {
  s3 copyto "$1" "sicherung:$BUCKET/$PREFIX/$2" --no-check-dest --s3-no-head --s3-upload-cutoff 5G \
    || die "upload of $(basename "$2") failed"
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

bytes() { stat -c %s -- "$@" | awk '{ s += $1 } END { print s + 0 }'; }
since() { echo $(($(date +%s) - $1)); }

# dump_db NAME RUN LABEL: one database through age into the parts $work/NAME.dump.age.*, its manifest lines into
# $work/NAME.log; then the table of contents read back from the encrypted parts, as the restore will read them (age
# itself refuses a file that is cut short or changed). RUN is in_container or in_auth; LABEL follows `dump` and
# `check` in the output. Sets PARTS (the file names) and TOC.
dump_db() {
  local name=$1 run=$2 label=$3 t lines tables rows
  t=$(date +%s)
  if ! "$run" "$POSTGRES" dump 2>"$work/$name.log" | age -R "$SECRETS_DIR/backup/age_recipient" \
    | split --bytes="$PART_BYTES" --numeric-suffixes --suffix-length=3 - "$work/$name.dump.age."; then
    grep -v $'^manifest\t' "$work/$name.log" | head -n 20 >&2 || true
    die "dump$label: pg_dump or age failed"
  fi
  mapfile -t PARTS < <(find "$work" -maxdepth 1 -name "$name.dump.age.*" -printf '%f\n' | sort)
  [ "${#PARTS[@]}" -gt 0 ] || die "dump$label: no output"
  lines=$(grep -c $'^manifest\t' "$work/$name.log" || true)
  tables=$(grep -c $'^manifest\tcount\t' "$work/$name.log" || true)
  [ "$tables" -gt 0 ] || die "dump$label: no table counted"
  [ "$lines" -gt "$tables" ] || die "dump$label: no meta lines"
  rows=$(awk -F'\t' '$2 == "count" { s += $4 } END { print s + 0 }' "$work/$name.log")
  log "dump$label: $(bytes "${PARTS[@]/#/$work/}") bytes in ${#PARTS[@]} part(s), $tables tables, $rows rows, $(since "$t") s"

  t=$(date +%s)
  TOC=$(cat "${PARTS[@]/#/$work/}" | age -d -i "$IDENTITY" | "$run" "$POSTGRES" toc | awk -F'\t' '$1 == "toc" { print $2 }') \
    || die "check$label: the dump does not decrypt or has no readable table of contents"
  [[ $TOC =~ ^[1-9][0-9]*$ ]] || die "check$label: the dump has no readable table of contents"
  log "check$label: $TOC entries in the table of contents, $(since "$t") s"
}

cmd_backup() {
  local started stamp work t parts=() auth_parts=() n auth_n=0 part uploaded size free need auth auth_size
  started=$(date +%s)
  preflight
  take_lock -s

  size=$(in_postgres size) || die "size of the database unknown"
  [[ $size =~ ^[0-9]+$ ]] || die "size of the database unknown"
  auth=$(in_postgres exists "$AUTH_DB") || die "the databases cannot be listed"
  # Created by the step auth-db before Keycloak's first start: without a table yet, there is nothing to keep.
  if [ "$auth" = 1 ] && [ "$(in_auth "$POSTGRES" empty)" = 0 ]; then
    log "$AUTH_DB: no table yet; not in this set"
    auth=0
  fi
  if [ "$auth" = 1 ]; then
    auth_size=$(in_auth "$POSTGRES" size) || die "size of the database $AUTH_DB unknown"
    [[ $auth_size =~ ^[0-9]+$ ]] || die "size of the database $AUTH_DB unknown"
    size=$((size + auth_size))
  fi
  free=$(df --output=avail -B1 "$WORK_ROOT" | tail -n1 | tr -d ' ')
  [[ $free =~ ^[0-9]+$ ]] || die "free space unknown"
  # A custom dump compresses JSON and text three- to fivefold (plan M6-07 §3.4a); half the size plus 2 GiB is room.
  need=$((size / 2 + 2147483648))
  [ "$free" -ge "$need" ] || die "not enough space: $((free / 1048576)) MB free, $((need / 1048576)) MB wanted"

  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  work=$WORK_ROOT/$stamp
  mkdir -m 0700 "$work"
  # shellcheck disable=SC2064 # the path is fixed now
  trap "rm -rf -- '$work'" EXIT
  log "backup $stamp: database $((size / 1048576)) MB"

  t=$(date +%s)
  in_postgres globals | age -R "$SECRETS_DIR/backup/age_recipient" -o "$work/globals.sql.age" \
    || die "globals: pg_dumpall or age failed"
  log "globals: $(bytes "$work/globals.sql.age") bytes, $(since "$t") s"

  dump_db db in_container ""
  parts=("${PARTS[@]}")
  n=$TOC
  if [ "$auth" = 1 ]; then
    dump_db "$AUTH_DB" in_auth " $AUTH_DB"
    auth_parts=("${PARTS[@]}")
    auth_n=$TOC
  fi

  {
    printf 'meta\tformat\t1\n'
    printf 'meta\tstamp\t%s\n' "$stamp"
    printf 'meta\tpostgres_image\t%s\n' "$PG_IMAGE"
    printf 'meta\tparts\t%s\n' "${#parts[@]}"
    printf 'meta\ttoc_entries\t%s\n' "$n"
    if [ "$auth" = 1 ]; then
      printf 'meta\tauth_parts\t%s\n' "${#auth_parts[@]}"
      printf 'meta\tauth_toc_entries\t%s\n' "$auth_n"
    fi
    grep $'^manifest\t' "$work/db.log" | cut -f2-
    if [ "$auth" = 1 ]; then grep $'^manifest\t' "$work/$AUTH_DB.log" | cut -f2- | sed "s/^/$AUTH_DB:/"; fi
  } | age -R "$SECRETS_DIR/backup/age_recipient" -o "$work/manifest.age" || die "manifest: age failed"
  rm -f "$work/db.log" "$work/$AUTH_DB.log"

  t=$(date +%s)
  upload "$work/globals.sql.age" "$stamp/globals.sql.age"
  for part in "${parts[@]}" "${auth_parts[@]}"; do upload "$work/$part" "$stamp/$part"; done
  # Last: only a set with a manifest is complete (plan §3 step 8).
  upload "$work/manifest.age" "$stamp/manifest.age"
  uploaded=$(bytes "$work"/*.age "$work"/*.dump.age.*)
  log "upload: $((${#parts[@]} + ${#auth_parts[@]} + 2)) objects, $uploaded bytes, $(since "$t") s"

  log "backup $stamp: done in $(since "$started") s"
  heartbeat monitoring/backup_heartbeat_url
}

# list_sets: reads the bucket once. STAMPS: complete sets (with manifest), oldest first; ALL_STAMPS: every set.
list_sets() {
  LISTING=$(s3 lsf "sicherung:$BUCKET/$PREFIX/" --recursive --files-only) || die "list: the bucket cannot be listed"
  ALL_STAMPS=$(cut -d/ -f1 <<<"$LISTING" | grep -E '^[0-9]{8}T[0-9]{6}Z$' | sort -u || true)
  STAMPS=$(grep -E '^[0-9]{8}T[0-9]{6}Z/manifest\.age$' <<<"$LISTING" | cut -d/ -f1 | sort -u || true)
  [ -n "$STAMPS" ] || die "list: no complete set in the bucket"
}

# epoch STAMP: seconds since 1970 of a stamp YYYYMMDDTHHMMSSZ.
epoch() { date -u -d "${1:0:4}-${1:4:2}-${1:6:2} ${1:9:2}:${1:11:2}:${1:13:2}" +%s; }

# rpo: the age of the newest complete set and the largest gap between complete sets in the last 31 days, up to now;
# the age of the oldest set still listed (over 33 days: the lifecycle does not expire, plan §7 O-S2).
rpo() {
  local now stamp at prev="" gap=0 newest oldest
  now=$(date +%s)
  for stamp in $STAMPS; do
    at=$(epoch "$stamp")
    [ "$at" -ge $((now - 31 * 86400)) ] || continue
    if [ -n "$prev" ] && [ $((at - prev)) -gt "$gap" ]; then gap=$((at - prev)); fi
    prev=$at
  done
  newest=$(tail -n1 <<<"$STAMPS")
  [ -n "$prev" ] || prev=$(epoch "$newest")
  if [ $((now - prev)) -gt "$gap" ]; then gap=$((now - prev)); fi
  oldest=$(head -n1 <<<"$ALL_STAMPS")
  log "rpo: newest set $(((now - $(epoch "$newest")) / 3600)) h old, largest gap in 31 days $((gap / 3600)) h"
  log "sets: $(wc -l <<<"$STAMPS") complete, $(wc -l <<<"$ALL_STAMPS") in all, oldest $(((now - $(epoch "$oldest")) / 86400)) days old"
  if [ $((now - $(epoch "$oldest"))) -gt $((33 * 86400)) ]; then
    log "WARNING: a set older than 33 days is still listed; check the lifecycle (docs/betrieb.md §10.3 step 12)"
  fi
}

# fetch STAMP DIR: downloads every object of the set (GetObject; rclone lists first, ListBucket).
fetch() {
  local file
  while IFS= read -r file; do
    [ -n "$file" ] || continue
    s3 copyto "sicherung:$BUCKET/$PREFIX/$file" "$2/${file#*/}" || die "download of ${file#*/} failed"
  done < <(grep "^$1/" <<<"$LISTING")
  if [ ! -f "$2/manifest.age" ] || [ ! -f "$2/globals.sql.age" ] || [ ! -f "$2/db.dump.age.000" ]; then
    die "set $1 is incomplete"
  fi
}

# manifest DIR: the decrypted manifest; meta MANIFEST KEY [KIND]: one of its meta values, of the platform's database
# or, with KIND `keycloak:meta`, of Keycloak's.
manifest() { age -d -i "$IDENTITY" "$1/manifest.age" || die "the manifest does not decrypt with backup/age_identity"; }
meta() { awk -F'\t' -v key="$2" -v kind="${3:-meta}" '$1 == kind && $2 == key { print $3 }' <<<"$1"; }

# auth_parts MANIFEST DIR STAMP: the number of parts of Keycloak's dump the set holds, 0 for a set without it (before
# M6-17a); stops when the manifest names parts the download lacks.
auth_parts() {
  local want got
  want=$(meta "$1" auth_parts)
  [ -n "$want" ] || { echo 0; return 0; }
  got=$(find "$2" -maxdepth 1 -name "$AUTH_DB.dump.age.*" | wc -l)
  if [[ ! $want =~ ^[1-9][0-9]*$ ]] || [ "$got" -ne "$want" ]; then die "set $3 is incomplete: the dump of $AUTH_DB"; fi
  echo "$want"
}

# load_set DIR TARGET AUTH: roles and database of the set in DIR into the container TARGET (pg-steps.sh
# restore-globals, restore), and the database of Keycloak when AUTH is not 0; decrypted only in the pipe.
load_set() {
  local t
  t=$(date +%s)
  age -d -i "$IDENTITY" "$1/globals.sql.age" | in_container "$2" restore-globals || die "restore: the roles failed"
  log "roles: $(since "$t") s"
  t=$(date +%s)
  if ! cat "$1"/db.dump.age.* | age -d -i "$IDENTITY" | in_container "$2" restore; then
    # A full disk stops the server with PANIC, a full /dev/shm an index build; the log says which, without rows.
    docker logs "$2" 2>&1 | grep -E 'PANIC|No space left on device|could not (write|extend|resize)' | head -n 3 \
      | cut -c1-200 | sed 's/^/restore: server: /' | in_container "$2" reason || true
    die "restore: the database failed"
  fi
  log "data: $(since "$t") s"
  [ "$3" != 0 ] || return 0
  t=$(date +%s)
  cat "$1/$AUTH_DB".dump.age.* | age -d -i "$IDENTITY" | in_auth "$2" restore || die "restore: the database $AUTH_DB failed"
  log "data $AUTH_DB: $(since "$t") s"
}

# in_container TARGET STEP...: a step of pg-steps.sh in the container TARGET, in the database of the platform;
# in_auth TARGET STEP...: the same in the database of Keycloak.
in_container() {
  local target=$1
  shift
  docker exec -i -u postgres "$target" bash -c "$(<"$PG_STEPS")" pg-steps "$@"
}
in_auth() {
  local target=$1
  shift
  docker exec -i -u postgres -e PGDATABASE="$AUTH_DB" "$target" bash -c "$(<"$PG_STEPS")" pg-steps "$@"
}

# compare_counts MANIFEST TARGET DIR [auth]: the rows of every table in TARGET against the manifest, of the platform's
# database or of Keycloak's; 1 on any difference.
compare_counts() {
  local kind=count run=in_container label=''
  if [ "${4:-}" = auth ]; then kind=$AUTH_DB:count run=in_auth label="$AUTH_DB: "; fi
  awk -F'\t' -v kind="$kind" '$1 == kind { print $2 "\t" $3 }' <<<"$1" | sort >"$3/want.counts"
  "$run" "$2" count | cut -f2- | sort >"$3/got.counts" || die "count: the copy cannot be counted"
  PGUSER=- PGDATABASE=- bash "$PG_STEPS" compare "$3/want.counts" "$3/got.counts" | tr '\t' ' ' | sed "s/^/$label/"
}

remove_throwaways() {
  local ids
  ids=$(docker ps -aq --filter "label=$RESTORE_LABEL")
  # shellcheck disable=SC2086 # one id per word
  [ -z "$ids" ] || docker rm -f -v $ids >/dev/null
  ids=$(docker network ls -q --filter "label=$RESTORE_LABEL")
  # shellcheck disable=SC2086
  [ -z "$ids" ] || docker network rm $ids >/dev/null
}

cmd_restore_test() {
  local t0 t stamp work copy net search_image man size free need ready same=0 sound=0 loaded=0 check copy_options auth
  preflight
  local api
  api=$(service_container api) || die "the api container does not run; its image is the image of catalog-load"
  search_image=$(docker inspect --format '{{.Config.Image}}' "$api")
  take_lock -s
  remove_throwaways
  list_sets
  rpo
  stamp=$(tail -n1 <<<"$STAMPS")
  work=$WORK_ROOT/restore-$stamp
  copy=earthx-restore-$stamp
  net=earthx-restore-$stamp
  mkdir -m 0700 "$work"
  # shellcheck disable=SC2064 # the names are fixed now
  trap "remove_throwaways; rm -rf -- '$work'" EXIT
  log "restore-test $stamp"

  t0=$(date +%s)
  fetch "$stamp" "$work"
  man=$(manifest "$work")
  auth=$(auth_parts "$man" "$work" "$stamp")
  log "download: $(bytes "$work"/*.age "$work"/*.dump.age.*) bytes, $(since "$t0") s"
  size=$(meta "$man" database_bytes)
  [[ $size =~ ^[0-9]+$ ]] || die "the manifest has no size of the database"
  size=$((size + $(meta "$man" database_bytes "$AUTH_DB:meta" | grep -E '^[0-9]+$' || echo 0)))
  free=$(df --output=avail -B1 "$(docker info --format '{{.DockerRootDir}}')" | tail -n1 | tr -d ' ')
  # The copy with its indexes, WAL up to 1 GB, the mapped segment of an index build (1 GB, COPY_OPTIONS), margin.
  need=$((size * 2 + 3221225472))
  if [[ ! $free =~ ^[0-9]+$ ]] || [ "$free" -lt "$need" ]; then
    die "not enough space for the copy: $((need / 1048576)) MB wanted"
  fi
  if [ "$(meta "$man" postgres_image)" = "$PG_IMAGE" ]; then log "image: the postgres of the backup"
  else log "image: the postgres now running, not the one of the backup"; fi

  docker network create --internal --label "$RESTORE_LABEL=1" "$net" >/dev/null
  # The settings of the copy come from pg-steps.sh, the same as in the local check (no --shm-size: dynamic shared
  # memory as mmap does not use /dev/shm, plan §4c).
  read -ra copy_options <<<"$(PGUSER=- PGDATABASE=- bash "$PG_STEPS" copy-options)"
  docker run -d --name "$copy" --label "$RESTORE_LABEL=1" --network "$net" --memory 8g --cpus 4 \
    -e POSTGRES_USER="$(container_env "$POSTGRES" POSTGRES_USER)" -e POSTGRES_DB="$(container_env "$POSTGRES" POSTGRES_DB)" \
    -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_INITDB_ARGS=--data-checksums \
    "$PG_IMAGE" postgres "${copy_options[@]}" >/dev/null
  ready=0
  for _ in $(seq 1 "$READY_WAIT"); do
    # Over TCP: the image's first, temporary server listens on the socket only, while it sets the cluster up.
    if docker exec "$copy" sh -c 'pg_isready -q -h 127.0.0.1 -U "$POSTGRES_USER"' 2>/dev/null; then ready=1; break; fi
    sleep 1
  done
  [ "$ready" -eq 1 ] || die "the throwaway postgres did not start"
  load_set "$work" "$copy" "$auth"

  compare_counts "$man" "$copy" "$work" || same=1
  check=$(in_container "$copy" check) || sound=1
  log "$(tr '\t\n' '  ' <<<"$check")"
  if [ "$auth" != 0 ]; then
    compare_counts "$man" "$copy" "$work" auth || same=1
    check=$(in_auth "$copy" check) || sound=1
    log "$AUTH_DB: $(tr '\t\n' '  ' <<<"$check")"
  else
    log "$AUTH_DB: not in this set (before M6-17a)"
  fi

  t=$(date +%s)
  if docker run --rm --label "$RESTORE_LABEL=1" --network "$net" --memory 4g \
    -e PGHOST="$copy" -e PGPORT=5432 -e PGUSER="$(container_env "$POSTGRES" POSTGRES_USER)" \
    -e PGDATABASE="$(container_env "$POSTGRES" POSTGRES_DB)" -e EARTHX_PROFILE=cloud \
    "$search_image" python -m earthx.catalog.load >"$work/catalog-load.log" 2>&1; then
    log "catalog-load: ok, $(since "$t") s"
  else
    loaded=1
    log "catalog-load: FAILED (exit code in the journal of this run only), $(since "$t") s"
  fi
  log "rto: $(since "$t0") s from the download to a loaded catalogue (database only; the server itself: docs/betrieb.md §6)"

  if [ "$same" -ne 0 ] || [ "$sound" -ne 0 ] || [ "$loaded" -ne 0 ]; then
    die "restore-test $stamp: FAILED (counts $same, check $sound, catalog-load $loaded)"
  fi
  remove_throwaways
  [ -z "$(docker ps -aq --filter "label=$RESTORE_LABEL")" ] || die "a throwaway container is left"
  log "restore-test $stamp: ok; the throwaway container and its network are removed"
  # One heartbeat S17 for both parts (M6-23 plan §7.1).
  bash "$WAL" restore-test || die "restore-test with pgBackRest: FAILED; no heartbeat (docs/betrieb.md §12.3)"
  heartbeat monitoring/restore_test_heartbeat_url
}

cmd_restore() {
  local stamp=${1:-} work man others tables auth
  preflight
  take_lock -x
  others=$(docker ps -q --filter "label=com.docker.compose.project=$PROJECT" | grep -cvx "$POSTGRES" || true)
  [ "$others" -eq 0 ] || die "restore: $others other container(s) of project $PROJECT run; start postgres alone (docs/betrieb.md §12.4)"
  tables=$(in_postgres empty) || die "restore: the database cannot be read"
  [ "$tables" = 0 ] || die "restore: the database holds $tables table(s); nothing changed"
  # Its role would exist too, and the roles of the set would stop at it: only into a cluster without it.
  auth=$(in_postgres exists "$AUTH_DB") || die "restore: the databases cannot be listed"
  [ "$auth" = 0 ] || die "restore: the database $AUTH_DB exists already (a deploy ran?); nothing changed (docs/betrieb.md §12.4)"
  # The HNSW index is built in parallel, in one segment of about maintenance_work_mem in /dev/shm (plan §4c).
  in_postgres shm || die "restore: /dev/shm too small for the index build; nothing changed"
  list_sets
  if [ -z "$stamp" ]; then stamp=$(tail -n1 <<<"$STAMPS"); fi
  grep -qx -- "$stamp" <<<"$STAMPS" || die "restore: no complete set $stamp"
  work=$WORK_ROOT/restore-$stamp
  mkdir -m 0700 "$work"
  # shellcheck disable=SC2064
  trap "rm -rf -- '$work'" EXIT
  log "restore $stamp into the postgres of the platform"
  fetch "$stamp" "$work"
  man=$(manifest "$work")
  auth=$(auth_parts "$man" "$work" "$stamp")
  load_set "$work" "$POSTGRES" "$auth"
  compare_counts "$man" "$POSTGRES" "$work" || die "restore $stamp: the counts differ from the manifest"
  if [ "$auth" != 0 ]; then
    compare_counts "$man" "$POSTGRES" "$work" auth || die "restore $stamp: the counts of $AUTH_DB differ from the manifest"
  fi
  log "restore $stamp: done; next the deploy of M6-07 (auth-db, pgstac-migrate, catalog-load), docs/betrieb.md §6"
}

case ${1:-} in
  backup) [ "$#" -eq 1 ] || usage; cmd_backup ;;
  restore-test) [ "$#" -eq 1 ] || usage; cmd_restore_test ;;
  restore)
    [ "$#" -le 2 ] || usage
    [ "$#" -eq 1 ] || [[ $2 =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || usage
    cmd_restore "${2:-}"
    ;;
  *) usage ;;
esac
