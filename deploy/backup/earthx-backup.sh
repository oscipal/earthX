#!/usr/bin/env bash
# Nightly backup of the database to Scaleway (M6-08; docs/plans/m6/m6-08-sicherung.md §3, docs/betrieb.md §12).
#
#   earthx-backup backup
#
# Run by earthx-backup.service as earthx (in the group docker, owner of the secrets); deploy/setup.sh installs it as
# /usr/local/sbin/earthx-backup and pg-steps.sh next to it. Dumps the roles and the database inside the running
# postgres container, encrypts both with age to the recipient (S7) on the way out, so nothing unencrypted lands on
# the disk, and uploads them with a manifest of row counts to a bucket with Object Lock (COMPLIANCE, 30 days). The
# manifest goes last: a set without one is incomplete. On success a heartbeat (M6-09), if its file holds a URL.
#
# Prints steps, sizes, counts and times; never a value of a secret, the bucket, an address or a value of a row.
# Exit 0: done; 1: failed, nothing complete uploaded; 2: wrong arguments; 4: the shared lock stayed held.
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

log() { printf '%s\n' "$*"; }
die() { printf 'earthx-backup: %s\n' "$*" >&2; exit 1; }
usage() { sed -n '4p' "$0" | sed 's/^# *//' >&2; exit 2; }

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
  POSTGRES=$(docker ps -q --filter "label=com.docker.compose.project=$PROJECT" \
    --filter label=com.docker.compose.service=postgres --filter status=running)
  [ -n "$POSTGRES" ] || die "the postgres container of project $PROJECT does not run"
  [ "$(wc -l <<<"$POSTGRES")" -eq 1 ] || die "more than one postgres container in project $PROJECT"
  PG_IMAGE=$(docker inspect --format '{{.Config.Image}}' "$POSTGRES")
  [ -d "$WORK_ROOT" ] || die "work directory $WORK_ROOT missing (StateDirectory of the unit)"
}

# in_postgres STEP: runs a step of pg-steps.sh in the postgres container; stdin and stdout pass through.
in_postgres() { docker exec -i -u postgres "$POSTGRES" bash -c "$(<"$PG_STEPS")" pg-steps "$@"; }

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

cmd_backup() {
  local started stamp work t parts=() n part uploaded lines tables rows size free need
  started=$(date +%s)
  preflight
  exec 9<"$LOCK"
  log "lock: waiting for the shared lock (at most ${LOCK_WAIT}s)"
  if ! flock -s -w "$LOCK_WAIT" 9; then
    printf 'earthx-backup: busy: a deploy or a reboot still holds %s\n' "$LOCK" >&2
    exit 4
  fi

  size=$(in_postgres size) || die "size of the database unknown"
  [[ $size =~ ^[0-9]+$ ]] || die "size of the database unknown"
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

  t=$(date +%s)
  if ! in_postgres dump 2>"$work/dump.log" | age -R "$SECRETS_DIR/backup/age_recipient" \
    | split --bytes="$PART_BYTES" --numeric-suffixes --suffix-length=3 - "$work/db.dump.age."; then
    grep -v $'^manifest\t' "$work/dump.log" | head -n 20 >&2 || true
    die "dump: pg_dump or age failed"
  fi
  mapfile -t parts < <(find "$work" -maxdepth 1 -name 'db.dump.age.*' -printf '%f\n' | sort)
  [ "${#parts[@]}" -gt 0 ] || die "dump: no output"
  lines=$(grep -c $'^manifest\t' "$work/dump.log" || true)
  tables=$(grep -c $'^manifest\tcount\t' "$work/dump.log" || true)
  [ "$tables" -gt 0 ] || die "dump: no table counted"
  [ "$lines" -gt "$tables" ] || die "dump: no meta lines"
  rows=$(awk -F'\t' '$2 == "count" { s += $4 } END { print s + 0 }' "$work/dump.log")
  log "dump: $(bytes "${parts[@]/#/$work/}") bytes in ${#parts[@]} part(s), $tables tables, $rows rows, $(since "$t") s"

  # The table of contents must be readable from the encrypted parts, as the restore will read them; age itself
  # refuses a file that is cut short or changed.
  t=$(date +%s)
  n=$(cat "${parts[@]/#/$work/}" | age -d -i "$IDENTITY" | in_postgres toc | awk -F'\t' '$1 == "toc" { print $2 }') \
    || die "check: the dump does not decrypt or has no readable table of contents"
  [[ $n =~ ^[1-9][0-9]*$ ]] || die "check: the dump has no readable table of contents"
  log "check: $n entries in the table of contents, $(since "$t") s"

  {
    printf 'meta\tformat\t1\n'
    printf 'meta\tstamp\t%s\n' "$stamp"
    printf 'meta\tpostgres_image\t%s\n' "$PG_IMAGE"
    printf 'meta\tparts\t%s\n' "${#parts[@]}"
    printf 'meta\ttoc_entries\t%s\n' "$n"
    grep $'^manifest\t' "$work/dump.log" | cut -f2-
  } | age -R "$SECRETS_DIR/backup/age_recipient" -o "$work/manifest.age" || die "manifest: age failed"
  rm -f "$work/dump.log"

  t=$(date +%s)
  upload "$work/globals.sql.age" "$stamp/globals.sql.age"
  for part in "${parts[@]}"; do upload "$work/$part" "$stamp/$part"; done
  # Last: only a set with a manifest is complete (plan §3 step 8).
  upload "$work/manifest.age" "$stamp/manifest.age"
  uploaded=$(bytes "$work"/*.age "${parts[@]/#/$work/}")
  log "upload: $((${#parts[@]} + 2)) objects, $uploaded bytes, $(since "$t") s"

  log "backup $stamp: done in $(since "$started") s"
  heartbeat monitoring/backup_heartbeat_url
}

[ "$#" -eq 1 ] || usage
case $1 in
  backup) cmd_backup ;;
  *) usage ;;
esac
