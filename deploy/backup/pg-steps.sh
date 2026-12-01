#!/usr/bin/env bash
# The steps of the backup that run inside a Postgres container (M6-08; docs/plans/m6/m6-08-sicherung.md §3, §4).
#
#   bash pg-steps.sh <step>      steps: size, globals, dump, toc, count, restore-globals, restore, check, empty,
#                                roundtrip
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
  grep -vxE "CREATE ROLE (\"$user\"|$user);" \
    | sed -E 's/^(GRANT .*) GRANTED BY [^;]+;$/\1;/' \
    | psql -X -q -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate -d postgres >/dev/null
}

# restore: a custom dump from stdin into a fresh database, as SQL (pg_restore -f -), with the search path of
# pgstac set where the dump empties it before its data. --clean --create drops and creates the database of the dump,
# with the settings of the database; connected to postgres meanwhile. Never in parallel: a parallel restore of
# partitioned tables can fail (M6 plan §4.4).
restore() {
  pg_restore -f - --clean --if-exists --create \
    | awk -v empty="$EMPTY_PATH" -v pgstac="$PGSTAC_PATH" '
        !data && $0 == empty { print pgstac; set++; next }
        /^COPY / { data = 1 }
        { print }
        END { if (set == 0) exit 3 }' \
    | psql -X -q -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate -d postgres >/dev/null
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
  local tmp=/tmp/earthx-rundlauf pgdata=/tmp/earthx-rundlauf/data t0 t sock size
  # One stream for the caller: PowerShell 5.1 turns lines on stderr into errors.
  exec 2>&1
  [ "$(id -u)" -eq 0 ] || { echo 'roundtrip: run as root in the container' >&2; return 2; }
  [ -n "${PGHOST:-}" ] || { echo 'roundtrip: PGHOST of the running database is not set' >&2; return 2; }
  [ "$pgdata" != "${PGDATA:-}" ] || { echo 'roundtrip: refuses the data directory of the service' >&2; return 2; }
  # The password of the running service, from its environment (docker-compose.yml), for the dump over the network.
  [ -n "${PGPASSWORD+set}" ] || printf -v PGPASSWORD '%s' "${POSTGRES_PASSWORD-}"
  export PGPASSWORD
  mkdir -p "$tmp" && chown postgres "$tmp" && chmod 0700 "$tmp"
  trap 'rm -rf -- /tmp/earthx-rundlauf' EXIT
  if ! command -v age >/dev/null; then
    echo 'age: installing from Debian'
    { apt-get update -q && apt-get install -y -q --no-install-recommends age; } >/dev/null 2>&1 \
      || { echo 'roundtrip: age could not be installed' >&2; return 1; }
  fi
  age-keygen -o "$tmp/identity" 2>/dev/null && age-keygen -y "$tmp/identity" >"$tmp/recipient"

  t0=$(date +%s)
  size=$(psql_value 'SELECT pg_database_size(current_database())')
  printf 'source: %s bytes in the database\n' "$size"
  t=$(date +%s)
  pg_dumpall --globals-only --no-role-passwords | age -R "$tmp/recipient" -o "$tmp/globals.sql.age"
  dump 2>"$tmp/dump.log" | age -R "$tmp/recipient" -o "$tmp/db.dump.age" \
    || { grep -v $'^manifest\t' "$tmp/dump.log" | head -n 20 >&2; return 1; }
  grep $'^manifest\tcount\t' "$tmp/dump.log" | cut -f3- | sort >"$tmp/source.counts"
  printf 'dump: %s bytes encrypted (globals %s), %s tables, %s rows, %s s\n' "$(stat -c %s "$tmp/db.dump.age")" \
    "$(stat -c %s "$tmp/globals.sql.age")" "$(wc -l <"$tmp/source.counts")" \
    "$(awk -F'\t' '{ s += $2 } END { print s + 0 }' "$tmp/source.counts")" "$(($(date +%s) - t))"

  t=$(date +%s)
  sock=$tmp
  gosu postgres initdb -D "$pgdata" --data-checksums -U "$PGUSER" >/dev/null 2>&1
  gosu postgres pg_ctl -D "$pgdata" -o "-c listen_addresses='' -k $sock -c maintenance_work_mem=512MB" \
    -l "$tmp/server.log" -w start >/dev/null
  if ! age -d -i "$tmp/identity" "$tmp/globals.sql.age" | gosu postgres env -u PGPASSWORD PGHOST="$sock" PGUSER="$PGUSER" \
    bash -o pipefail -c "$(declare -f restore_globals); restore_globals"; then
    echo 'restore: the roles failed'
    gosu postgres pg_ctl -D "$pgdata" -m immediate stop >/dev/null
    return 1
  fi
  if ! age -d -i "$tmp/identity" "$tmp/db.dump.age" | gosu postgres env -u PGPASSWORD PGHOST="$sock" PGUSER="$PGUSER" \
    EMPTY_PATH="$EMPTY_PATH" PGSTAC_PATH="$PGSTAC_PATH" bash -o pipefail -c "$(declare -f restore); restore"
  then
    echo 'restore: the database failed'
    gosu postgres pg_ctl -D "$pgdata" -m immediate stop >/dev/null
    return 1
  fi
  printf 'restore: %s s\n' "$(($(date +%s) - t))"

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
  roundtrip) roundtrip ;;
  # compare WANT GOT: on the host, two files of table<TAB>rows (earthx-backup.sh).
  compare) compare "$2" "$3" ;;
  *) printf 'usage: pg-steps.sh size|globals|dump|toc|count|restore-globals|restore|check|empty|roundtrip\n' >&2; exit 2 ;;
esac
