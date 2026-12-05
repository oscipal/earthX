#!/usr/bin/env bash
# Start of Keycloak in the service `auth` (M6-17a; docs/plans/m6/m6-17a-idp-betrieb.md §3.1; adr/0043 §4.7).
#
#   start.sh [option of kc.sh start]...
#
# Keycloak takes its passwords from the environment or from a configuration file, never from a file per secret. The
# secrets of the server are files (adr/0042 §6.3), so this script copies the two that Keycloak needs at start into a
# configuration file on the container's tmpfs, readable by the process alone, and hands it to kc.sh: the database
# password of the role `keycloak` and the password of the temporary bootstrap admin of the realm `master`. No value
# lands in the environment, in `docker inspect` or on a command line; the output names files, never values. The
# SMTP password stays out of here: Keycloak reads it through its file vault (KC_VAULT_DIR). `--config-file` is an
# option of kc.sh itself and goes before the command; after `start` Keycloak stops with "Unknown option".
set -euo pipefail

SECRETS=${EARTHX_AUTH_SECRETS:-/run/secrets}
CONF_DIR=${EARTHX_AUTH_CONF_DIR:-/run/earthx-kc}
KC=${EARTHX_AUTH_KC:-/opt/keycloak/bin/kc.sh}

die() { printf 'auth start: %s\n' "$*" >&2; exit 1; }

# secret NAME: the value of the file NAME under $SECRETS; 32 or more of 0-9a-f (openssl rand -hex 32), one line.
secret() {
  local path=$SECRETS/$1 value
  [ -f "$path" ] || die "$1: missing"
  value=$(<"$path")
  [[ $value =~ ^[0-9a-f]{32,}$ ]] || die "$1: want 32 or more of 0-9a-f"
  printf '%s' "$value"
}

db=$(secret auth-db-password)
admin=$(secret auth-admin-password)
umask 077
mkdir -p "$CONF_DIR"
conf=$CONF_DIR/keycloak.conf
printf '%s=%s\n' db-password "$db" bootstrap-admin-password "$admin" >"$conf"
unset db admin

exec "$KC" --config-file="$conf" start --import-realm "$@"
