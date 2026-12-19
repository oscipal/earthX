#!/usr/bin/env bash
# The stack probe only (M6-35, docs/plans/m6/m6-35-lokale-gesamtprobe.md §2.6): in the container `auth` of the project
# earthx-stack-probe, after clients.sh, never on the server. Creates the account of the start block's check of
# GET /account (confirmed, no required action, the throwaway password of the probe), anew if one is left from an
# earlier check. The password goes to kcadm on stdin, never on a command line; the output names the account only.
# The start block signs in with it and deletes it again through DELETE /account.
set -euo pipefail

KCADM=${PROBE_KCADM:-/opt/keycloak/bin/kcadm.sh}
CONFIG=${PROBE_KCADM_CONFIG:-/tmp/kcadm.config}
PASSWORD_FILE=${PROBE_CHECK_PASSWORD_FILE:-/run/secrets/probe/check_password}
ADMIN_FILE=${PROBE_ADMIN_PASSWORD_FILE:-/run/secrets/auth-admin-password}
ACCOUNT=pruef@probe.invalid

die() { printf 'check-account: %s\n' "$*" >&2; exit 1; }
kc() { "$KCADM" "$@" --config "$CONFIG"; }

[ -f "$PASSWORD_FILE" ] || die "check_password file missing"
value=$(<"$PASSWORD_FILE")
[[ $value =~ ^[0-9a-f]{32,}$ ]] || die "check_password file: want 32 or more of 0-9a-f"

kc config credentials --server http://localhost:8080/auth --realm master --user bootstrap-admin \
  --password "$(cat "$ADMIN_FILE")" >/dev/null 2>&1 || die "kcadm: no login as bootstrap-admin"

for id in $(kc get users -r earthx -q "email=$ACCOUNT" -q exact=true --fields id --format csv --noquotes); do
  [[ $id =~ ^[0-9a-f-]{36}$ ]] || die "unexpected answer for the old account"
  kc delete "users/$id" -r earthx
done
printf '{"username":"%s","email":"%s","emailVerified":true,"enabled":true,"credentials":[{"type":"password","value":"%s","temporary":false}]}' \
  "$ACCOUNT" "$ACCOUNT" "$value" | kc create users -r earthx -f - -i >/dev/null || die "$ACCOUNT: not created"
unset value
printf 'ok      account %s: created for the check of GET /account\n' "$ACCOUNT"
