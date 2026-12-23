#!/usr/bin/env bash
# The probe only (M6-37, docs/plans/m6/m6-37-operator-reset.md §5): in the container `auth` of the project
# earthx-auth-probe. Sends op@probe.invalid the mail an admin sends (password and key) once more, so step E14 can be
# repeated without a new probe, and forgets its failed sign-ins: every time the refused link of "Forgot password?" is
# opened counts as one. Links sent before stay valid. Prints no value of a secret.
set -euo pipefail

KCADM=/opt/keycloak/bin/kcadm.sh
CONFIG=/tmp/kcadm.config
OPERATOR=op@probe.invalid

kc() { "$KCADM" "$@" --config "$CONFIG"; }

kc config credentials --server http://localhost:8080/auth --realm master --user bootstrap-admin \
  --password "$(cat /run/secrets/auth-admin-password)" >/dev/null
id=$(kc get users -r earthx -q exact=true -q "username=$OPERATOR" --fields id --format csv --noquotes)
if [ -z "$id" ]; then
  printf 'FEHLER  Konto %s fehlt (setup.sh legt es an)\n' "$OPERATOR"
  exit 1
fi
kc delete "attack-detection/brute-force/users/$id" -r earthx
printf '["UPDATE_PASSWORD","webauthn-register"]' | kc update "users/$id/execute-actions-email" -r earthx -f - >/dev/null
printf 'ok      Probe: neue Mail an %s, Fehlversuche geloescht\n' "$OPERATOR"
