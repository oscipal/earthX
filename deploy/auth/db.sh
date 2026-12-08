#!/usr/bin/env bash
# The database of Keycloak in the Postgres of the platform (M6-17a; docs/plans/m6/m6-17a-idp-betrieb.md §3.2;
# adr/0043 §4.7, K8 = 1).
#
#   docker compose … exec -T postgres bash -s < deploy/auth/db.sh
#
# deploy/release.sh runs it in the running postgres container before every swap, as root, so it reads the secret
# file mounted there; psql connects over the local socket as POSTGRES_USER. Idempotent:
# - the role `keycloak`: login, nothing else; its password comes again from the file on every run, because a restore
#   brings the roles back without passwords (pg_dumpall --no-role-passwords, M6-08);
# - the database `keycloak`, owned by the role, which may connect to it alone;
# - no role but the superuser connects to the database of the platform (CONNECT taken from PUBLIC).
# psql reads the password itself (`\set` with backticks), so the value is in no command line; an error names its
# SQLSTATE alone, and log_min_error_statement keeps a failed statement with the value out of the server's log.
set -euo pipefail

export PGUSER=${PGUSER:-${POSTGRES_USER:?PGUSER or POSTGRES_USER}}
export PGDATABASE=${PGDATABASE:-${POSTGRES_DB:?PGDATABASE or POSTGRES_DB}}
export EARTHX_AUTH_DB_PASSWORD_FILE=${EARTHX_AUTH_DB_PASSWORD_FILE:-/run/secrets/auth-db-password}

die() { printf 'auth db: %s\n' "$*" >&2; exit 1; }

[ -f "$EARTHX_AUTH_DB_PASSWORD_FILE" ] || die "the password file of the role keycloak is missing"
[[ $(<"$EARTHX_AUTH_DB_PASSWORD_FILE") =~ ^[0-9a-f]{32,}$ ]] \
  || die "the password of the role keycloak: want 32 or more of 0-9a-f"
[ "$PGDATABASE" != keycloak ] || die "the database of the platform may not be named keycloak"

psql -X -q -v ON_ERROR_STOP=1 -v platform="$PGDATABASE" <<'SQL'
\set VERBOSITY sqlstate
SET log_min_error_statement = panic;
SET log_statement = 'none';
SELECT NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'keycloak') AS new_role \gset
\if :new_role
CREATE ROLE keycloak;
\endif
ALTER ROLE keycloak LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
\set value `cat "$EARTHX_AUTH_DB_PASSWORD_FILE"`
SELECT format('ALTER ROLE keycloak PASSWORD %L', :'value') \gexec
\unset value
SELECT NOT EXISTS (SELECT FROM pg_database WHERE datname = 'keycloak') AS new_database \gset
\if :new_database
CREATE DATABASE keycloak OWNER keycloak;
\endif
ALTER DATABASE keycloak OWNER TO keycloak;
REVOKE ALL ON DATABASE keycloak FROM PUBLIC;
REVOKE CONNECT ON DATABASE :"platform" FROM PUBLIC;
SQL
echo "auth db: role and database keycloak ready"
