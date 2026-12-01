#!/usr/bin/env bash
# The steps of the backup that run inside a Postgres container (M6-08; docs/plans/m6/m6-08-sicherung.md §3, §4).
#
#   bash pg-steps.sh <step>      steps: size, globals, dump, toc
#
# deploy/backup/earthx-backup.sh runs this file in the running postgres container (`docker exec -u postgres`), where
# the local socket needs no password. The connection comes from libpq's variables; PGUSER and PGDATABASE fall back
# to POSTGRES_USER and POSTGRES_DB, which the image's environment holds. Prints numbers and names of tables, never a
# value of a row.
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
  *) printf 'usage: pg-steps.sh size|globals|dump|toc\n' >&2; exit 2 ;;
esac
