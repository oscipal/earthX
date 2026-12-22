#!/usr/bin/env bash
# The probe only (M6-37): in the container `auth` of the project earthx-auth-probe. Takes the reset flow of M6-37 out
# of the realm, which then is as on a server that imported it before; reset-flow.sh has to bring it back.
set -euo pipefail

KCADM=/opt/keycloak/bin/kcadm.sh
CONFIG=/tmp/kcadm.config
FLOW='earthx reset credentials'

kc() { "$KCADM" "$@" --config "$CONFIG"; }

kc config credentials --server http://localhost:8080/auth --realm master --user bootstrap-admin \
  --password "$(cat /run/secrets/auth-admin-password)" >/dev/null
kc update realms/earthx -s 'resetCredentialsFlow=reset credentials'
while IFS=, read -r id alias; do
  if [ "$alias" = "$FLOW" ]; then kc delete "authentication/flows/$id" -r earthx; fi
done <<<"$(kc get authentication/flows -r earthx --fields id,alias --format csv --noquotes)"
[ "$(kc get realms/earthx --fields resetCredentialsFlow --format csv --noquotes)" = 'reset credentials' ]
printf 'ok      Probe: Realm wie vor M6-37\n'
