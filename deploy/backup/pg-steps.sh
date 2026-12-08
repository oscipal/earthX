#!/usr/bin/env bash
# The steps of the backup that run inside a Postgres container (M6-08; docs/plans/m6/m6-08-sicherung.md §3, §4).
#
#   bash pg-steps.sh <step>      steps: size, globals, dump, toc, count, restore-globals, restore, check, empty,
#                                exists <database>, roundtrip, copy-options, reason, shm
#
# deploy/backup/earthx-backup.sh runs this file in the running postgres container (`docker exec -u postgres`), where
# the local socket needs no password, and in the throwaway container of the restore test. The connection comes from
# libpq's variables; PGUSER and PGDATABASE fall back to POSTGRES_USER and POSTGRES_DB, which the image's environment
# holds. `roundtrip` is the local check of docs/plans/m6/m6-08-sicherung.md §9. Prints numbers and names of tables,
# never a value of a row: psql reports an error by its SQLSTATE alone (VERBOSITY=sqlstate), which quotes no value.
set -euo pipefail

export PGUSER=${PGUSER:-${POSTGRES_USER:?PGUSER or POSTGRES_USER}}
export PGDATABASE=${PGDATABASE:-${POSTGRES_DB:?PGDATABASE or POSTGRES_DB}}

# Every table that holds rows, one line each: count<TAB>schema.table<TAB>rows. Partitions are counted one by one and
# their parents never, so no row counts twice. ONLY keeps a parent of inheritance from counting its children.
COUNT_SQL="SELECT 'count', format('%I.%I', n.nspname, c.relname),
  (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM ONLY %I.%I', n.nspname, c.relname),
    false, true, '')))[1]::text
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind = 'r' AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname !~ '^pg_(toast|temp)'
ORDER BY 2;"

# What the restore test compares besides the rows: when the snapshot was taken and of what.
META_SQL="SELECT 'meta', 'snapshot_time', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"')
UNION ALL SELECT 'meta', 'server_version', current_setting('server_version_num')
UNION ALL SELECT 'meta', 'database_bytes', pg_database_size(current_database())::text
UNION ALL SELECT 'meta', 'data_checksums', current_setting('data_checksums')
UNION ALL SELECT 'meta', 'checksum_failures', coalesce(checksum_failures, 0)::text
  FROM pg_stat_database WHERE datname = current_database();"

psql_value() { psql -X -q -A -t -v ON_ERROR_STOP=1 -c "$1"; }

# The settings of every throwaway copy: the cluster of the local check (roundtrip) and the container of the restore
# test on the server (earthx-backup.sh takes them from here), so both behave the same (plan §4c).
# - dynamic_shared_memory_type=mmap: a parallel build of an index takes one dynamic shared memory segment of about
#   maintenance_work_mem (the HNSW index of the search, M5-41). As posix that segment lives in /dev/shm, which Docker
#   gives a container with 64 MB unless told otherwise; the build then stops with 53100 "could not resize shared
#   memory segment" [M, plan §4c]. As mmap it is a file under pg_dynshmem in the data directory, on the disk, which
#   the space check counts. PostgreSQL advises against mmap for production (the kernel may write the pages back);
#   for a copy that lives an hour that costs nothing.
# - maintenance_work_mem=1GB: the HNSW graph of 10^6 entries (1.1 GB, M5-41) is built in memory as far as it fits.
# - wal_level=minimal, max_wal_senders=0, max_wal_size=1GB: no archive, no replica, little WAL on the disk.
COPY_OPTIONS='-c dynamic_shared_memory_type=mmap -c maintenance_work_mem=1GB -c wal_level=minimal -c max_wal_senders=0 -c max_wal_size=1GB'

# The line pg_dump writes at the start of a script and after \connect. With pgstac it must not stay empty: a
# generated column of pgstac.collections calls PostGIS without its schema, and the restore stops with
# `function st_makeenvelope(...) does not exist` [M, plan §3a]. Set before the first data, it holds for the session.
EMPTY_PATH="SELECT pg_catalog.set_config('search_path', '', false);"
PGSTAC_PATH="SELECT pg_catalog.set_config('search_path', 'pgstac, public', false);"

# restore_globals: the roles from stdin, without the line that creates POSTGRES_USER (the image made that role) and
# without `GRANTED BY`: PostgreSQL 16 refuses a grant in the name of a role that holds no ADMIN option on it, as the
# bootstrap superuser of another cluster does not [M, plan §3a]; the superuser restoring grants it instead.
restore_globals() {
  local user=$PGUSER
  local errors rc=0
  errors=$(mktemp)
  grep -vxE "CREATE ROLE (\"$user\"|$user);" \
    | sed -E 's/^(GRANT .*) GRANTED BY [^;]+;$/\1;/' \
    | psql -X -q -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate -d postgres -f - >/dev/null 2>"$errors" || rc=$?
  [ "$rc" -eq 0 ] || explain "$errors" roles "$rc"
  rm -f -- "$errors"
  return "$rc"
}

# sqlclass SQLSTATE: the class of an SQLSTATE in words (PostgreSQL, Appendix A); never a value.
sqlclass() {
  case $1 in
    53100) echo 'insufficient resources: disk full' ;;
    53200) echo 'insufficient resources: out of memory' ;;
    53*) echo 'insufficient resources' ;;
    54*) echo 'program limit exceeded' ;;
    42501) echo 'insufficient privilege' ;;
    42883) echo 'undefined function' ;;
    42704) echo 'undefined object' ;;
    42P01) echo 'undefined table' ;;
    42*) echo 'syntax error or access rule violation' ;;
    58P01) echo 'system error: undefined file (an extension not in the image?)' ;;
    58*) echo 'system error' ;;
    0A*) echo 'feature not supported' ;;
    22*) echo 'data exception' ;;
    23*) echo 'integrity constraint violation' ;;
    08*) echo 'connection exception' ;;
    57*) echo 'operator intervention' ;;
    XX*) echo 'internal error' ;;
    *) echo 'see PostgreSQL, Appendix A' ;;
  esac
}

# explain ERRORS WHAT RC [MAP]: why a restore failed, from psql's stderr (VERBOSITY=sqlstate: no message, no value)
# and, for the database, the object of pg_restore's script the failing line belongs to: its `-- Name: …; Type: …;
# Schema: …` header, without the owner. Then the free space where the cluster lies, for a disk that ran full.
explain() {
  local state line object
  state=$(grep -oE 'ERROR: +[0-9A-Z]{5}' "$1" | head -n1 | grep -oE '[0-9A-Z]{5}$' || true)
  line=$(grep -oE '^psql:[^:]*:[0-9]+:' "$1" | head -n1 | grep -oE '[0-9]+:$' | tr -d : || true)
  if [ -n "$state" ]; then
    printf 'restore: %s failed with SQLSTATE %s (%s), line %s of the script\n' "$2" "$state" "$(sqlclass "$state")" \
      "${line:-?}"
  elif [ -s "$1" ]; then
    printf 'restore: %s failed (exit %s) without SQLSTATE: %s\n' "$2" "$3" "$(head -n1 "$1" | cut -c1-160)"
  else
    printf 'restore: %s failed (exit %s) without a message of psql (pg_restore, or no search path to set)\n' "$2" "$3"
  fi
  if [ -n "${4:-}" ] && [ -n "$line" ]; then
    object=$(awk -F'\t' -v n="$line" '$1 <= n { h = $2 } END { print h }' "$4" | sed 's/; Owner: .*//')
    printf 'restore: object %s\n' "${object:-before the first object}"
  fi
}

# shm: whether a parallel index build fits the dynamic shared memory of this cluster. As posix, a segment of about
# maintenance_work_mem must fit /dev/shm, with room for the small segments of parallel queries (64 MB). The
# postgres of the platform: shm_size 3 GB and maintenance_work_mem 2 GB in compose.prod.yaml (plan §4c).
shm() {
  local kind mwm size
  kind=$(psql_value 'SHOW dynamic_shared_memory_type')
  mwm=$(psql_value "SELECT setting::bigint * 1024 FROM pg_settings WHERE name = 'maintenance_work_mem'")
  size=$(df --output=size -B1 /dev/shm | tail -n1 | tr -d ' ')
  printf 'shm: dynamic shared memory %s, /dev/shm %s MB, maintenance_work_mem %s MB\n' "$kind" "$((size / 1048576))" \
    "$((mwm / 1048576))"
  if [ "$kind" = posix ] && [ "$size" -lt $((mwm + 67108864)) ]; then
    printf 'shm: an index build needs about %s MB in /dev/shm; raise shm_size or lower maintenance_work_mem\n' \
      "$(((mwm + 67108864) / 1048576))"
    return 1
  fi
}

# reason: the lines of the server (server_reason, from stdin) and the resource behind them. A segment of dynamic
# shared memory that did not fit names /dev/shm and the size asked for; anything else the free space of the cluster.
reason() {
  local lines asked
  lines=$(cat)
  [ -z "$lines" ] || printf '%s\n' "$lines"
  if grep -q 'shared memory' <<<"$lines"; then
    asked=$(grep -oE 'to [0-9]+ bytes' <<<"$lines" | head -n1 | grep -oE '[0-9]+' || true)
    printf 'restore: /dev/shm holds %s MB; a dynamic shared memory segment of %s MB did not fit\n' \
      "$(($(df --output=size -B1 /dev/shm | tail -n1) / 1048576))" "$((${asked:-0} / 1048576))"
    printf 'restore: a copy wants dynamic_shared_memory_type=mmap (COPY_OPTIONS in pg-steps.sh), the platform shm_size\n'
  elif [ -n "${PGDATA:-}" ] && [ -d "$PGDATA" ]; then
    printf 'restore: %s MB free where the cluster lies\n' "$(($(df --output=avail -B1 "$PGDATA" | tail -n1) / 1048576))"
  fi
}

# restore: a custom dump from stdin into a fresh database, as SQL (pg_restore -f -), with the search path of
# pgstac set where the dump empties it before its data. --clean --create drops and creates the database of the dump,
# with the settings of the database; connected to postgres meanwhile. Never in parallel: a parallel restore of
# partitioned tables can fail (M6 plan §4.4).
restore() {
  local map errors rc=0
  map=$(mktemp)
  errors=$(mktemp)
  # awk passes the script on line for line (psql's line numbers are its own) and notes the line of every header
  # `-- Name: …` or `-- Data for Name: …`, for explain.
  pg_restore -f - --clean --if-exists --create \
    | awk -v empty="$EMPTY_PATH" -v pgstac="$PGSTAC_PATH" -v map="$map" '
        /^-- (Data for )?Name: / { print NR "\t" substr($0, 4) > map; fflush(map) }
        !data && $0 == empty { print pgstac; set++; next }
        /^COPY / { data = 1 }
        { print }
        END { if (set == 0) exit 3 }' \
    | psql -X -q -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate -d postgres -f - >/dev/null 2>"$errors" || rc=$?
  [ "$rc" -eq 0 ] || explain "$errors" database "$rc" "$map"
  rm -f -- "$map" "$errors"
  return "$rc"
}

# check: pg_amcheck on heap and B-tree indexes (adr/0042 G4) and the data checksums of the cluster.
check() {
  local rc=0
  pg_amcheck --install-missing --heapallindexed --no-strict-names --database "$PGDATABASE" >/dev/null 2>&1 || rc=$?
  printf 'amcheck\t%s\n' "$([ "$rc" -eq 0 ] && echo ok || echo "failed:$rc")"
  printf 'checksums\t%s\n' "$(psql_value 'SHOW data_checksums')"
  return "$rc"
}

# empty: the number of tables outside the system schemas that no extension owns (PostGIS's image makes some).
empty() {
  psql_value "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
      AND n.nspname !~ '^pg_(toast|temp)'
      AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid
                      AND d.deptype = 'e')"
}

# dump: pg_dump -Fc of the database to stdout. Before it, in one read-only transaction whose snapshot pg_dump then
# uses, the meta lines and the count of every table go to stderr as `manifest<TAB>…`: the counts belong to exactly
# the state in the dump, however much is written meanwhile (a harvest run may go on, N4 = 1).
dump() {
  local snapshot line rc=0
  coproc PSQL { psql -X -q -A -t -F $'\t' -v ON_ERROR_STOP=1 2>&1; }
  local to=${PSQL[1]} from=${PSQL[0]}
  printf '%s\n' 'BEGIN ISOLATION LEVEL REPEATABLE READ, READ ONLY;' 'SELECT pg_export_snapshot();' >&"$to"
  if ! read -r -t 120 snapshot <&"$from" || [[ ! $snapshot =~ ^[0-9A-F]+-[0-9A-F]+-[0-9]+$ ]]; then
    printf 'pg-steps: no snapshot: %s\n' "${snapshot:-timeout}" >&2
    return 1
  fi
  printf '%s\n' "$META_SQL" "$COUNT_SQL" '\echo earthx-end' >&"$to"
  while :; do
    if ! read -r -t 21600 line <&"$from"; then
      printf 'pg-steps: the count stopped\n' >&2
      return 1
    fi
    [ "$line" = earthx-end ] && break
    if [[ $line != meta$'\t'* && $line != count$'\t'* ]]; then
      printf 'pg-steps: %s\n' "$line" >&2
      return 1
    fi
    printf 'manifest\t%s\n' "$line" >&2
  done
  pg_dump -Fc --snapshot="$snapshot" || rc=$?
  printf '%s\n' 'COMMIT;' '\q' >&"$to"
  wait "$PSQL_PID" || { [ "$rc" -ne 0 ] || rc=1; }
  return "$rc"
}

# roundtrip: the whole way once, inside one container started from the image of the local postgres service (the
# local check `m6-08-rundlauf`): dump the running database read-only over the compose network (PGHOST), encrypt and
# decrypt with a fresh age key, restore into a cluster of its own under /tmp with data checksums, count, compare,
# pg_amcheck. Runs as root (gosu is in the image); prints numbers and fixed words only; leaves nothing behind.
roundtrip() {
  local tmp=/tmp/earthx-rundlauf pgdata=/tmp/earthx-rundlauf/data t0 t sock size free need
  # One stream for the caller: PowerShell 5.1 turns lines on stderr into errors.
  exec 2>&1
  [ "$(id -u)" -eq 0 ] || { echo 'roundtrip: run as root in the container' >&2; return 2; }
  [ -n "${PGHOST:-}" ] || { echo 'roundtrip: PGHOST of the running database is not set' >&2; return 2; }
  [ "$pgdata" != "${PGDATA:-}" ] || { echo 'roundtrip: refuses the data directory of the service' >&2; return 2; }
  # The password of the running service, from its environment (docker-compose.yml), for the dump over the network.
  [ -n "${PGPASSWORD+set}" ] || printf -v PGPASSWORD '%s' "${POSTGRES_PASSWORD-}"
  export PGPASSWORD
  mkdir -p "$tmp" && chown postgres "$tmp" && chmod 0700 "$tmp"
  # Stop the copy's server first, also after a crash, so nothing writes while the directory goes.
  trap 'gosu postgres pg_ctl -D /tmp/earthx-rundlauf/data -m immediate stop >/dev/null 2>&1 || true; rm -rf -- /tmp/earthx-rundlauf' EXIT
  if ! command -v age >/dev/null; then
    echo 'age: installing from Debian'
    { apt-get update -q && apt-get install -y -q --no-install-recommends age; } >/dev/null 2>&1 \
      || { echo 'roundtrip: age could not be installed' >&2; return 1; }
  fi
  age-keygen -o "$tmp/identity" 2>/dev/null && age-keygen -y "$tmp/identity" >"$tmp/recipient"

  t0=$(date +%s)
  size=$(psql_value 'SELECT pg_database_size(current_database())')
  printf 'source: %s bytes in the database\n' "$size"
  # The copy takes about the size of the source (tables and indexes), the build of the indexes sorts in temporary
  # files, the WAL stays below max_wal_size (1 GB) and a parallel index build maps a file of maintenance_work_mem
  # (1 GB, COPY_OPTIONS). The dump is not kept: it streams from pg_dump through age into the restore (plan §4b).
  free=$(df --output=avail -B1 /tmp | tail -n1 | tr -d ' ')
  need=$((size * 3 / 2 + 2147483648))
  printf 'space: %s MB free under /tmp, %s MB wanted\n' "$((free / 1048576))" "$((need / 1048576))"
  if [ "$free" -lt "$need" ]; then
    echo 'roundtrip: not enough space for the copy; free space in the disk of Docker (Docker Desktop: Settings,'
    echo '  Resources, Disk usage limit; or docker system df / docker builder prune), then run it again'
    return 1
  fi

  sock=$tmp
  gosu postgres initdb -D "$pgdata" --data-checksums -U "$PGUSER" >/dev/null 2>&1
  gosu postgres pg_ctl -D "$pgdata" -l "$tmp/server.log" -w start \
    -o "-c listen_addresses='' -k $sock $COPY_OPTIONS" >/dev/null
  t=$(date +%s)
  if ! pg_dumpall --globals-only --no-role-passwords | age -R "$tmp/recipient" | tee >(wc -c >"$tmp/globals.bytes") \
    | age -d -i "$tmp/identity" | gosu postgres env -u PGPASSWORD PGHOST="$sock" PGUSER="$PGUSER" PGDATA="$pgdata" \
    bash -o pipefail -c "$(declare -f restore_globals explain sqlclass); restore_globals"; then
    echo 'restore: the roles failed'
    gosu postgres pg_ctl -D "$pgdata" -m immediate stop >/dev/null
    return 1
  fi
  # Dump, encryption, decryption and restore in one stream; tee counts the encrypted bytes for the cost (plan §8).
  if ! dump 2>"$tmp/dump.log" | age -R "$tmp/recipient" | tee >(wc -c >"$tmp/dump.bytes") \
    | age -d -i "$tmp/identity" | gosu postgres env -u PGPASSWORD PGHOST="$sock" PGUSER="$PGUSER" PGDATA="$pgdata" \
    EMPTY_PATH="$EMPTY_PATH" PGSTAC_PATH="$PGSTAC_PATH" bash -o pipefail -c "$(declare -f restore explain sqlclass); restore"
  then
    grep -v $'^manifest\t' "$tmp/dump.log" | head -n 20 || true
    server_reason "$tmp/server.log" | PGDATA=$pgdata reason
    echo 'restore: the database failed'
    gosu postgres pg_ctl -D "$pgdata" -m immediate stop >/dev/null
    return 1
  fi
  for _ in $(seq 1 50); do [ -s "$tmp/dump.bytes" ] && [ -s "$tmp/globals.bytes" ] && break; sleep 0.2; done
  grep $'^manifest\tcount\t' "$tmp/dump.log" | cut -f3- | sort >"$tmp/source.counts"
  printf 'dump: %s bytes encrypted (globals %s), %s tables, %s rows\n' "$(<"$tmp/dump.bytes")" \
    "$(<"$tmp/globals.bytes")" "$(wc -l <"$tmp/source.counts")" \
    "$(awk -F'\t' '{ s += $2 } END { print s + 0 }' "$tmp/source.counts")"
  printf 'dump and restore: %s s; copy %s bytes, %s MB free under /tmp\n' "$(($(date +%s) - t))" \
    "$(gosu postgres psql -X -q -A -t -h "$sock" -U "$PGUSER" -d "$PGDATABASE" -c 'SELECT pg_database_size(current_database())')" \
    "$(($(df --output=avail -B1 /tmp | tail -n1) / 1048576))"

  t=$(date +%s)
  # shellcheck disable=SC2016 # COUNT_SQL comes through the environment of the inner shell
  gosu postgres env PGHOST="$sock" PGUSER="$PGUSER" PGDATABASE="$PGDATABASE" COUNT_SQL="$COUNT_SQL" \
    bash -c 'psql -X -q -A -t -F "	" -v ON_ERROR_STOP=1 -c "$COUNT_SQL"' | cut -f2- | sort >"$tmp/copy.counts"
  local same=0 sound=0
  compare "$tmp/source.counts" "$tmp/copy.counts" || same=1
  gosu postgres env PGHOST="$sock" PGUSER="$PGUSER" PGDATABASE="$PGDATABASE" \
    bash -c "$(declare -f check psql_value); check" || sound=1
  printf 'count and check: %s s\n' "$(($(date +%s) - t))"
  gosu postgres pg_ctl -D "$pgdata" -m fast stop >/dev/null
  if [ "$same" -eq 0 ] && [ "$sound" -eq 0 ]; then
    printf 'roundtrip: ok, %s s in all\n' "$(($(date +%s) - t0))"
  else
    printf 'roundtrip: FAILED, %s s in all\n' "$(($(date +%s) - t0))"
    return 1
  fi
}

# server_reason LOG: the lines of a server log that say why the server stopped (a full disk ends in PANIC, not in an
# ERROR the client sees); only these lines, which name files, never rows.
server_reason() {
  grep -E 'PANIC|No space left on device|could not (write|extend|resize)' "$1" | head -n 3 | cut -c1-200 \
    | sed 's/^/restore: server: /' || true
}


# compare SOURCE COPY: two files of `table<TAB>rows`; prints the numbers of the comparison and returns 1 on any
# difference. Names of tables are not printed.
compare() {
  awk -F'\t' '
    FNR == NR { want[$1] = $2; next }
    { got[$1] = $2 }
    END {
      for (t in want) { tables++; rows += want[t]; if (!(t in got)) missing++; else if (got[t] != want[t]) differ++ }
      for (t in got) { copy_rows += got[t]; if (!(t in want)) extra++ }
      printf "count\t%d tables, %d rows in the dump, %d rows in the copy\n", tables, rows, copy_rows
      printf "differences\t%d (rows %d, missing %d, extra %d)\n", differ + missing + extra, differ, missing, extra
      exit (differ + missing + extra > 0)
    }' "$1" "$2"
}

case ${1:-} in
  size) psql_value 'SELECT pg_database_size(current_database())' ;;
  # Roles without their password hashes: the target cluster sets the password of POSTGRES_USER from S1.
  globals) pg_dumpall --globals-only --no-role-passwords ;;
  dump) dump ;;
  # toc: reads a dump from stdin and prints the number of entries of its table of contents. pg_restore --list stops
  # after the table of contents; the rest is read too, so whoever writes into the pipe (age, which checks every block
  # of the file) gets to the end.
  toc)
    entries=$(pg_restore --list | grep -v '^;' | grep -c .)
    cat >/dev/null
    printf 'toc\t%s\n' "$entries"
    ;;
  count) psql -X -q -A -t -F $'\t' -v ON_ERROR_STOP=1 -c "$COUNT_SQL" ;;
  restore-globals) restore_globals ;;
  restore) restore ;;
  check) check ;;
  empty) empty ;;
  # exists NAME: 1 when the cluster has the database NAME (Keycloak's, M6-17a), else 0.
  exists)
    psql -X -q -A -t -v ON_ERROR_STOP=1 -v name="${2:?exists NAME}" \
      <<<"SELECT count(*) FROM pg_database WHERE datname = :'name';"
    ;;
  roundtrip) roundtrip ;;
  copy-options) printf '%s\n' "$COPY_OPTIONS" ;;
  shm) shm ;;
  reason) reason ;;
  # compare WANT GOT: on the host, two files of table<TAB>rows (earthx-backup.sh).
  compare) compare "$2" "$3" ;;
  *) printf 'usage: pg-steps.sh size|globals|dump|toc|count|restore-globals|restore|check|empty|exists|roundtrip\n' >&2; exit 2 ;;
esac
