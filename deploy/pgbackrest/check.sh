#!/usr/bin/env bash
# The steps of the local check of M6-23 (docs/plans/m6/m6-23-sicherung-wal.md §9, §17) in the throwaway project
# earthx-wal-check (compose.check.yaml); never on the server, never against Otto's stack.
#
#   in s3, as root:            bash check.sh bucket | versions | attack
#   in postgres, as postgres:  bash check.sh start | pitr | size <s> | load <s> | status | catchup | expire | now | rtt <UTC>
#
# bucket:   the bucket with versions and Object Lock (COMPLIANCE, 1 day), the lifecycle, the user earthx-wal with the
#           six rights of docs/betrieb.md §10.6 (check-policy.json).
# versions: the versions and delete markers in the bucket, as numbers.
# attack:   the key of earthx-wal deletes the backups without a version (delete markers) and tries one version.
# start:    stanza, check, data (pgbench, a database keycloak), a full backup into repo1 and repo2, the subkeys.
# pitr:     markers A and B around a target time; the cluster restored to it from repo2 and from repo1, then keycloak
#           alone (--db-include), dumped and restored beside the original and counted.
# load:     writes and WAL switches for <seconds>; status: the queries of the watcher (watch.sh).
# catchup:  waits for the archive, checks it, verifies and counts the gaps of both, a full backup into each.
# expire:   a second full backup into repo2 and an expire down to one: pgBackRest deletes, the lock keeps the versions.
# now:      the time of the container, as rtt takes it; rtt: a restore from repo2 as the bucket was at <UTC>
#           (--repo-target-time), after the attack.
# size:     <seconds> of a write every 30 s with archive_timeout=60: the compressed size of each archived WAL file.
#
# Prints fixed words, numbers and times; the keys only go from the secret files into the environment of mc.
set -euo pipefail

BUCKET=earthx-wal-check
STANZA=earthx
since() { echo $(($(date +%s) - $1)); }
export PGUSER=${PGUSER:-${POSTGRES_USER:-postgres}} PGOPTIONS=-cclient_min_messages=warning
q() { psql -X -A -t -q -v ON_ERROR_STOP=1 -d "${2:-earthx}" -c "$1"; }
pgbr() { pgbackrest --stanza="$STANZA" "$@"; }

# --- in s3 -------------------------------------------------------------------------------------------------------------

s3_root() {
  MC_HOST_root="https://$(cat /run/secrets/access_key):$(cat /run/secrets/secret_key)@localhost:9000"
  MC_HOST_wal="https://$(cat /run/secrets/wal_access_key):$(cat /run/secrets/wal_secret_key)@localhost:9000"
  export MC_HOST_root MC_HOST_wal
  for _ in $(seq 1 60); do mc --insecure ready root >/dev/null 2>&1 && return 0; sleep 1; done
  echo 'bucket: s3 does not answer' >&2
  exit 1
}

bucket() {
  s3_root
  if mc --insecure stat "root/$BUCKET" >/dev/null 2>&1; then echo 'bucket: there already'; return 0; fi
  mc --insecure mb --with-lock "root/$BUCKET" >/dev/null
  mc --insecure retention set --default COMPLIANCE 1d "root/$BUCKET" >/dev/null
  mc --insecure ilm rule add --noncurrent-expire-days 1 "root/$BUCKET" >/dev/null
  mc --insecure ilm rule add --expire-delete-marker "root/$BUCKET" >/dev/null
  mc --insecure admin policy create root earthx-wal /earthx/check-policy.json >/dev/null
  mc --insecure admin user add root "$(cat /run/secrets/wal_access_key)" "$(cat /run/secrets/wal_secret_key)" >/dev/null
  mc --insecure admin policy attach root earthx-wal --user "$(cat /run/secrets/wal_access_key)" >/dev/null
  # The image has no sed or grep: bash reads the JSON.
  [[ $(mc --insecure version info "root/$BUCKET" --json) =~ \"versioning\":\{\"status\":\"([A-Za-z]+)\" ]] && echo "bucket: versioning ${BASH_REMATCH[1]}"
  [[ $(mc --insecure retention info --default "root/$BUCKET" --json) =~ \"mode\":\"([A-Z]+)\".*\"validity\":\"([^\"]+)\" ]] \
    && echo "bucket: lock ${BASH_REMATCH[1]} ${BASH_REMATCH[2]}"
  echo 'bucket: user earthx-wal with six rights'
}

versions() {
  local line put=0 marker=0
  s3_root
  while IFS= read -r line; do
    case $line in
      *'"isDeleteMarker":true'*) marker=$((marker + 1)) ;;
      *'"versionId"'*) put=$((put + 1)) ;;
    esac
  done <<EOF
$(mc --insecure ls --versions --recursive --json "root/$BUCKET")
EOF
  echo "versions: $put object versions, $marker delete markers"
}

attack() {
  local version
  s3_root
  # Every current object under backup/ gets a delete marker; the versions stay under the lock.
  mc --insecure rm --recursive --force "wal/$BUCKET/earthx/backup/" >/dev/null 2>&1 || true
  if mc --insecure ls --recursive "wal/$BUCKET/earthx/backup/" 2>/dev/null | read -r _; then
    echo 'attack: objects under backup/ are still current'
  else
    echo 'attack: delete without a version by earthx-wal: every backup file has a delete marker'
  fi
  [[ $(mc --insecure ls --versions --recursive --json "root/$BUCKET/earthx/archive/" | head -n1) =~ \"key\":\"([^\"]+)\".*\"versionId\":\"([^\"]+)\" ]] \
    || { echo 'attack: no version under archive/'; return 1; }
  version="${BASH_REMATCH[1]} ${BASH_REMATCH[2]}"
  if mc --insecure rm --version-id "${version#* }" "wal/$BUCKET/earthx/archive/${version%% *}" >/dev/null 2>&1; then
    echo 'attack: FAIL, earthx-wal deleted a version'
  else
    echo 'attack: delete of a version by earthx-wal refused'
  fi
}

# --- in postgres -------------------------------------------------------------------------------------------------------

start() {
  local t keys
  t=$(date +%s)
  pgbr stanza-create >/dev/null
  pgbr check >/dev/null
  echo "stanza: ok, $(since "$t") s"
  echo "checksums $(q 'SHOW data_checksums'), archive $(q 'SHOW archive_mode'), compression $(q 'SHOW wal_compression')"
  t=$(date +%s)
  pgbench -i -q -s 20 earthx >/dev/null 2>&1
  [ "$(q "SELECT count(*) FROM pg_database WHERE datname = 'keycloak'" postgres)" = 1 ] || q 'CREATE DATABASE keycloak' postgres
  pgbench -i -q -s 2 keycloak >/dev/null 2>&1
  q 'CREATE DATABASE earthx_check' postgres 2>/dev/null || true
  q 'CREATE TABLE IF NOT EXISTS marker (id text PRIMARY KEY, at timestamptz NOT NULL DEFAULT clock_timestamp())' earthx_check
  echo "data: $(q "SELECT pg_size_pretty(sum(pg_database_size(datname))) FROM pg_database" postgres), $(since "$t") s"
  for repo in 1 2; do
    t=$(date +%s)
    pgbr --repo="$repo" --type=full backup >/dev/null
    echo "backup full repo$repo: ok, $(since "$t") s"
  done
  keys=$(pgbr --repo=2 repo-get "archive/$STANZA/archive.info" | grep -c '^cipher-pass=' || true)
  keys=$((keys + $(pgbr --repo=2 repo-get "backup/$STANZA/backup.info" | grep -c '^cipher-pass=' || true)))
  echo "subkeys repo2: $keys of 2"
}

# copy NAME PORT RESTORE-OPTIONS...: the cluster restored into /tmp/NAME and started without TCP on PORT; waits for
# the end of the recovery; prints the seconds in all and of both phases. A start and recovery over 10 s also prints
# the lines of the copy's log that show where the time went, as `slow NAME: …` on stderr.
copy() {
  local name=$1 port=$2 t r
  shift 2
  rm -rf -- "/tmp/$name"
  t=$(date +%s)
  pgbr --pg1-path="/tmp/$name" --archive-mode=off "$@" restore >/dev/null
  r=$(date +%s)
  pg_ctl -D "/tmp/$name" -l "/tmp/$name.log" -W start \
    -o "-c port=$port -c listen_addresses='' -k /tmp -c archive_mode=off" >/dev/null
  for _ in $(seq 1 300); do
    [ "$(psql -X -A -t -h /tmp -p "$port" -d postgres -c 'SELECT pg_is_in_recovery()' 2>/dev/null)" = f ] && break
    sleep 1
  done
  if [ "$(since "$r")" -gt 10 ]; then
    grep -E 'WARN|ERROR|FATAL|completed successfully \([0-9]{4,}ms\)|recovery|redo (starts|done)|ready to accept' \
      "/tmp/$name.log" | tail -n 10 | cut -c1-180 | sed "s/^/slow $name: /" >&2
  fi
  echo "$(since "$t") s (restore $((r - t)) s, start and recovery $(since "$r") s)"
}
cq() { psql -X -A -t -q -h /tmp -p "$1" -d "$2" -c "$3"; }
drop_copy() { pg_ctl -D "/tmp/$1" -m immediate stop >/dev/null 2>&1 || true; rm -rf -- "/tmp/$1" "/tmp/$1.log"; }

pitr() {
  local target s repo port answer
  q "INSERT INTO marker VALUES ('A')" earthx_check 2>/dev/null || q "UPDATE marker SET at = clock_timestamp() WHERE id = 'A'" earthx_check
  q "DELETE FROM marker WHERE id = 'B'" earthx_check
  pgbr check >/dev/null
  target=$(q "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS.US') || '+00'")
  sleep 2
  q "INSERT INTO marker VALUES ('B')" earthx_check
  pgbr check >/dev/null
  echo 'markers: A, target, B; archived'
  for repo in 2 1; do
    port=$((5500 + repo))
    s=$(copy "pitr$repo" "$port" --repo="$repo" --type=time "--target=$target" --target-action=promote)
    answer=$(cq "$port" earthx_check "SELECT string_agg(id, ',' ORDER BY id) FROM marker")
    echo "pitr repo$repo: $s, recovery $(cq "$port" postgres 'SELECT pg_is_in_recovery()'), markers $answer"
    echo "pitr repo$repo: checksums $(cq "$port" postgres 'SHOW data_checksums')"
    if pg_amcheck -h /tmp -p "$port" --all --install-missing --heapallindexed >/dev/null 2>&1; then
      echo "pitr repo$repo: amcheck ok"
    else echo "pitr repo$repo: amcheck FAILED"; fi
    drop_copy "pitr$repo"
  done
  s=$(copy dbinc 5503 --type=time "--target=$target" --target-action=promote --db-include=keycloak)
  q 'DROP DATABASE IF EXISTS keycloak_back' postgres
  q 'CREATE DATABASE keycloak_back' postgres
  pg_dump -Fc -h /tmp -p 5503 -d keycloak | pg_restore --no-owner -d keycloak_back
  answer=$(q 'SELECT sum(abalance)::text || count(*) FROM pgbench_accounts' keycloak)
  if [ "$answer" = "$(q 'SELECT sum(abalance)::text || count(*) FROM pgbench_accounts' keycloak_back)" ]; then
    echo "keycloak alone: $s, dumped and restored, $(q 'SELECT count(*) FROM pgbench_accounts' keycloak_back) rows equal"
  else echo 'keycloak alone: FAILED, the rows differ'; fi
  q 'DROP DATABASE keycloak_back' postgres
  drop_copy dbinc
}

load() {
  local until=$(($(date +%s) + $1))
  while [ "$(date +%s)" -lt "$until" ]; do
    pgbench -n -T 2 earthx >/dev/null 2>&1 || true
    q 'SELECT pg_switch_wal()' >/dev/null
  done
  status
}

status() {
  echo "status: oldest .ready $(q "SELECT coalesce(extract(epoch FROM now() - min(modification))::int, -1)
    FROM pg_ls_archive_statusdir() WHERE name LIKE '%.ready'") s, pg_wal $(q 'SELECT (sum(size) / 1048576)::bigint FROM pg_ls_waldir()') MB,
    failed $(q 'SELECT failed_count FROM pg_stat_archiver')" | tr -s ' \n' ' '
  echo
}

# gaps REPO: the WAL files missing between the first and the last of each timeline in that repository. verify does
# not count them: it checks the files that are there.
gaps() {
  local name tl n prev_tl='' prev=0 missing=0
  while read -r name; do
    [[ $name =~ ([0-9A-F]{8})([0-9A-F]{8})([0-9A-F]{8})-[0-9a-f]{40} ]] || continue
    tl=${BASH_REMATCH[1]}
    n=$((16#${BASH_REMATCH[2]} * 256 + 16#${BASH_REMATCH[3]}))
    if [ "$tl" = "$prev_tl" ] && [ "$n" -gt $((prev + 1)) ]; then missing=$((missing + n - prev - 1)); fi
    prev_tl=$tl prev=$n
  done < <(pgbr --repo="$1" repo-ls --recurse "archive/$STANZA" | sed 's|.*/||' | sort)
  echo "$missing"
}

catchup() {
  local t
  t=$(date +%s)
  for _ in $(seq 1 300); do
    [ "$(q "SELECT count(*) FROM pg_ls_archive_statusdir() WHERE name LIKE '%.ready'")" = 0 ] && break
    sleep 1
  done
  pgbr check >/dev/null && echo "catchup: check ok, $(since "$t") s"
  for repo in 1 2; do
    if pgbr --repo="$repo" verify >/dev/null 2>&1; then echo "verify repo$repo: ok"; else echo "verify repo$repo: FAILED"; fi
    echo "gaps repo$repo: $(gaps "$repo") WAL files missing"
  done
  # A drop leaves gaps in both repositories (plan §17.3, measured): a full backup into each closes them.
  for repo in 1 2; do pgbr --repo="$repo" --type=full backup >/dev/null && echo "backup full repo$repo: ok"; done
}

expire() {
  local before after
  pgbr --repo=2 --type=full backup >/dev/null
  before=$(pgbr --repo=2 --output=json info | grep -o '"label":"[^"]*F"' | wc -l)
  pgbr --repo=2 --repo2-retention-full=1 expire >/dev/null
  after=$(pgbr --repo=2 --output=json info | grep -o '"label":"[^"]*F"' | wc -l)
  echo "expire repo2: $before full backups before, $after after"
}

rtt() {
  local s
  s=$(copy rtt 5504 --repo=2 "--repo-target-time=$1" --type=immediate --target-action=promote)
  echo "restore with repo-target-time: $s, recovery $(cq 5504 postgres 'SELECT pg_is_in_recovery()'), $(cq 5504 earthx 'SELECT count(*) FROM pgbench_accounts') rows"
  drop_copy rtt
}

size() {
  local until=$(($(date +%s) + $1)) n bytes
  touch /tmp/size.start
  while [ "$(date +%s)" -lt "$until" ]; do
    q "UPDATE pgbench_accounts SET abalance = abalance + 1 WHERE aid = (random() * 100000)::int + 1"
    sleep 30
  done
  pgbr check >/dev/null
  read -r n bytes < <(find "/var/lib/pgbackrest/archive/$STANZA" -name '*.zst' -newer /tmp/size.start -printf '%s\n' \
    | awk '{ n++; s += $1 } END { print n + 0, s + 0 }')
  rm -f /tmp/size.start
  echo "size: $n WAL files in $1 s, $((bytes / 1048576)) MB, $((n > 0 ? bytes / n / 1024 : 0)) KB each (compressed)"
}

case ${1:-} in
  bucket | versions | attack | start | pitr | status | catchup | expire) "$1" ;;
  now) date -u '+%Y-%m-%d %H:%M:%S+00' ;;
  load | size) [[ ${2:-} =~ ^[0-9]+$ ]] || exit 2; "$1" "$2" ;;
  rtt) [[ ${2:-} =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}\ [0-9]{2}:[0-9]{2}:[0-9]{2}\+00$ ]] || exit 2; rtt "$2" ;;
  *) echo 'check.sh: unknown step' >&2; exit 2 ;;
esac
