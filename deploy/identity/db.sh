#!/usr/bin/env bash
# The login of the role earthx_identity, the only role that reads the schema identity (M6-17b;
# docs/plans/m6/m6-17b-konten-backend.md §3.1, A5 = 1; adr/0043 §7.2).
#
#   docker compose … exec -T postgres bash -s < deploy/identity/db.sh
#
# deploy/release.sh runs it in the running postgres container before every swap, as root, next to deploy/auth/db.sh.
# Idempotent: the role (NOLOGIN in migration 051, which may run later on the first release) gets LOGIN and nothing
# else, its password again from the file on every run, because a restore brings the roles back without passwords
# (pg_dumpall --no-role-passwords, M6-08), and CONNECT on the database of the platform. The rights on the schema come
# from migration 051 alone. psql reads the password itself (`\set` with backticks), so the value is in no command
# line; an error names its SQLSTATE alone, and log_min_error_statement keeps a failed statement out of the server's log.
set -euo pipefail

export PGUSER=${PGUSER:-${POSTGRES_USER:?PGUSER or POSTGRES_USER}}
export PGDATABASE=${PGDATABASE:-${POSTGRES_DB:?PGDATABASE or POSTGRES_DB}}
export EARTHX_IDENTITY_DB_PASSWORD_FILE=${EARTHX_IDENTITY_DB_PASSWORD_FILE:-/run/secrets/identity-db-password}

die() { printf 'identity db: %s\n' "$*" >&2; exit 1; }

[ -f "$EARTHX_IDENTITY_DB_PASSWORD_FILE" ] || die "the password file of the role earthx_identity is missing"
[[ $(<"$EARTHX_IDENTITY_DB_PASSWORD_FILE") =~ ^[0-9a-f]{32,}$ ]] \
  || die "the password of the role earthx_identity: want 32 or more of 0-9a-f"

psql -X -q -v ON_ERROR_STOP=1 -v platform="$PGDATABASE" <<'SQL'
\set VERBOSITY sqlstate
SET log_min_error_statement = panic;
SET log_statement = 'none';
SELECT NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'earthx_identity') AS new_role \gset
\if :new_role
CREATE ROLE earthx_identity;
\endif
ALTER ROLE earthx_identity LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\set value `cat "$EARTHX_IDENTITY_DB_PASSWORD_FILE"`
SELECT format('ALTER ROLE earthx_identity PASSWORD %L', :'value') \gexec
\unset value
GRANT CONNECT ON DATABASE :"platform" TO earthx_identity;
SQL
echo "identity db: role earthx_identity ready"
