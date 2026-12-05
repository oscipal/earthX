#!/usr/bin/env bash
# The probe only (M6-17a, docs/plans/m6/m6-17a-idp-betrieb.md §5): in the container `auth` of the project
# earthx-auth-probe, after the browser steps. One line per account of the probe: confirmed or not, the kinds of
# credentials, failed sign-ins counted by the lockout, open required actions. Bash alone: the image may lack grep and
# sed. Prints no value of a secret.
set -euo pipefail

KCADM=/opt/keycloak/bin/kcadm.sh
CONFIG=/tmp/kcadm.config

kc() { "$KCADM" "$@" --config "$CONFIG"; }
csv() { kc "$@" --format csv --noquotes; }

kc config credentials --server http://localhost:8080/auth --realm master --user bootstrap-admin \
  --password "$(cat /run/secrets/auth-admin-password)" >/dev/null

printf 'konten im realm: %s\n' "$(kc get users/count -r earthx)"
for user in a@probe.invalid b@probe.invalid op@probe.invalid; do
  id=$(csv get users -r earthx -q exact=true -q "username=$user" --fields id)
  if [ -z "$id" ]; then
    printf 'konto %s: keins\n' "$user"
    continue
  fi
  verified=$(csv get "users/$id" -r earthx --fields emailVerified)
  actions=$(csv get "users/$id" -r earthx --fields requiredActions)
  mapfile -t types < <(csv get "users/$id/credentials" -r earthx --fields type)
  status=$(kc get "attack-detection/brute-force/users/$id" -r earthx)
  failures=unknown
  if [[ $status =~ \"numFailures\"[[:space:]]*:[[:space:]]*([0-9]+) ]]; then failures=${BASH_REMATCH[1]}; fi
  roles=$(csv get "users/$id/role-mappings/realm" -r earthx --fields name)
  printf 'konto %s: verified=%s credentials=[%s] failures=%s required=[%s] roles=[%s]\n' "$user" "$verified" \
    "${types[*]}" "$failures" "$actions" "${roles//$'\n'/ }"
done
