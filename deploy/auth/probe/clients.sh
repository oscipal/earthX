#!/usr/bin/env bash
# The stack probe only (M6-35, docs/plans/m6/m6-35-lokale-gesamtprobe.md §2.4): in the container `auth` of the project
# earthx-stack-probe, after setup.sh, never on the server (there Otto sets them in the admin console, docs/go-live.md
# P8.10). Sets the secrets of the clients earthx-api and earthx-admin-api to the throwaway values api of the probe reads
# from the same files. Each value goes to kcadm on stdin, never on a command line; the output names clients, never values.
set -euo pipefail

KCADM=${PROBE_KCADM:-/opt/keycloak/bin/kcadm.sh}
CONFIG=${PROBE_KCADM_CONFIG:-/tmp/kcadm.config}
SECRETS=${PROBE_CLIENT_SECRETS:-/run/secrets/probe}
ADMIN_FILE=${PROBE_ADMIN_PASSWORD_FILE:-/run/secrets/auth-admin-password}

die() { printf 'clients: %s\n' "$*" >&2; exit 1; }
kc() { "$KCADM" "$@" --config "$CONFIG"; }

# secret FILE: the value of FILE; 32 or more of 0-9a-f, one line.
secret() {
  local path=$SECRETS/$1 value
  [ -f "$path" ] || die "$1: missing"
  value=$(<"$path")
  [[ $value =~ ^[0-9a-f]{32,}$ ]] || die "$1: want 32 or more of 0-9a-f"
  printf '%s' "$value"
}

kc config credentials --server http://localhost:8080/auth --realm master --user bootstrap-admin \
  --password "$(cat "$ADMIN_FILE")" >/dev/null

for pair in earthx-api:client_secret earthx-admin-api:service_secret; do
  client=${pair%%:*}
  value=$(secret "${pair#*:}")
  id=$(kc get clients -r earthx -q "clientId=$client" --fields id --format csv --noquotes)
  [[ $id =~ ^[0-9a-f-]{36}$ ]] || die "$client: not found in the realm earthx"
  printf '{"secret":"%s"}' "$value" | kc update "clients/$id" -r earthx -f - >/dev/null
  unset value
  printf 'ok      client %s: secret of the probe set\n' "$client"
done
