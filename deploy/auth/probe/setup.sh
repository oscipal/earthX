#!/usr/bin/env bash
# The probe only (M6-17a, docs/plans/m6/m6-17a-idp-betrieb.md §5; M6-17b §5.1): in the container `auth` of the project
# earthx-auth-probe, never on the server. Reads the realm earthx as the import left it, one line `ok` or `FEHLER` per
# value of plan §3.5, then opens it for the browser steps: registration on, mail to Mailpit, the return addresses on
# PROBE_ORIGIN (http://localhost:18080 without it; https://earthx.localhost in the stack probe of M6-35) and the account
# op@probe.invalid with the role operator, without a password, and sends it the mail an admin sends (M6-37): password
# and security key. Prints no value of a secret; exit 1 when a value differs.
set -euo pipefail

KCADM=/opt/keycloak/bin/kcadm.sh
CONFIG=/tmp/kcadm.config
ORIGIN=${PROBE_ORIGIN:-http://localhost:18080}
OPERATOR=op@probe.invalid
fails=0

kc() { "$KCADM" "$@" --config "$CONFIG"; }
ok() { printf 'ok      %s\n' "$*"; }
bad() { printf 'FEHLER  %s\n' "$*"; fails=$((fails + 1)); }
expect() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1: erwartet [$3], bekommen [$2]"; fi; }
field() { kc get realms/earthx --fields "$1" --format csv --noquotes; }

kc config credentials --server http://localhost:8080/auth --realm master --user bootstrap-admin \
  --password "$(cat /run/secrets/auth-admin-password)" >/dev/null

# --- the realm as imported (plan §3.5) -------------------------------------------------------------------------------
expect "realm displayName" "$(field displayName)" Probe.Name
expect "realm registrationAllowed" "$(field registrationAllowed)" false
for pair in registrationEmailAsUsername=true loginWithEmailAllowed=true duplicateEmailsAllowed=false verifyEmail=true \
  resetPasswordAllowed=true rememberMe=false editUsernameAllowed=false bruteForceProtected=true \
  permanentLockout=false failureFactor=10 waitIncrementSeconds=60 maxFailureWaitSeconds=900 \
  ssoSessionIdleTimeout=1800 ssoSessionMaxLifespan=36000 accessTokenLifespan=300 \
  actionTokenGeneratedByUserLifespan=1800 eventsEnabled=true eventsExpiration=604800 adminEventsEnabled=false \
  internationalizationEnabled=false loginTheme=earthx emailTheme=earthx sslRequired=external; do
  expect "realm ${pair%%=*}" "$(field "${pair%%=*}")" "${pair#*=}"
done
expect "realm passwordPolicy" "$(field passwordPolicy)" \
  "length(12) and notUsername and notEmail and passwordBlacklist(xato-net-1000000-min12.txt) and hashAlgorithm(argon2)"
expect "realm browserFlow" "$(field browserFlow)" "earthx browser"
expect "realm resetCredentialsFlow" "$(field resetCredentialsFlow)" "earthx reset credentials"
listeners=$(kc get events/config -r earthx | tr -d ' \n')
case $listeners in
  *'"eventsListeners":[]'*) ok "realm eventsListeners leer" ;;
  *) bad "realm eventsListeners nicht leer" ;;
esac
# M6-17b A8 = 1: only UPDATE_EMAIL is stored, for 7 days, for the notice to the previous address.
case $listeners in
  *'"enabledEventTypes":["UPDATE_EMAIL"]'*) ok "realm speichert nur UPDATE_EMAIL" ;;
  *) bad "realm speichert andere Ereignisse als UPDATE_EMAIL" ;;
esac
# Required actions: with a list in the realm file Keycloak imports only those; UPDATE_EMAIL (F8 = 1) is on there.
actions=$(kc get authentication/required-actions -r earthx --fields alias,enabled --format csv --noquotes)
for alias in VERIFY_EMAIL UPDATE_PASSWORD UPDATE_PROFILE UPDATE_EMAIL webauthn-register webauthn-register-passwordless \
  CONFIGURE_TOTP; do
  if printf '%s\n' "$actions" | grep -qx "$alias,true"; then
    ok "realm Pflichtaktion $alias an"
  else
    bad "realm Pflichtaktion $alias nicht an"
  fi
done
case $(kc get authentication/required-actions/UPDATE_EMAIL/config -r earthx | tr -d ' \n') in
  *'"max_auth_age":"0"'*) ok "realm UPDATE_EMAIL verlangt frische Anmeldung" ;;
  *) bad "realm UPDATE_EMAIL ohne max_auth_age 0" ;;
esac
profile=$(kc get users/profile -r earthx | tr -d ' \n')
case $profile in
  *'"name":"firstName"'* | *'"name":"lastName"'*) bad "Profil hat Namensfelder" ;;
  *'"name":"email"'*) ok "Profil nur username und email" ;;
  *) bad "Profil ohne email" ;;
esac
client=$(kc get clients -r earthx -q clientId=earthx-api --fields id --format csv --noquotes)
redirects=$(kc get "clients/$client" -r earthx --fields redirectUris --format csv --noquotes)
expect "client earthx-api redirectUris" "$redirects" "https://${EARTHX_DOMAIN:?}/account/callback"
# M6-17b A6 = 1: the realm role in the id_token of api, claim earthx_roles.
mapper=$(kc get "clients/$client/protocol-mappers/models" -r earthx | tr -d ' \n')
case $mapper in
  *'"protocolMapper":"oidc-usermodel-realm-role-mapper"'*'"claim.name":"earthx_roles"'*) ok "client earthx-api Rolle im id_token" ;;
  *) bad "client earthx-api ohne Mapper earthx_roles" ;;
esac

# --- opened for the browser steps -------------------------------------------------------------------------------------
kc update realms/earthx -s registrationAllowed=true \
  -s 'smtpServer={"host":"mailpit","port":"1025","from":"noreply@probe.invalid","fromDisplayName":"Probe.Name"}'
kc update "clients/$client" -r earthx -s "redirectUris=[\"$ORIGIN/account/callback\"]" \
  -s "attributes.\"post.logout.redirect.uris\"=$ORIGIN/"
if [ -z "$(kc get users -r earthx -q exact=true -q "username=$OPERATOR" --fields id --format csv --noquotes)" ]; then
  kc create users -r earthx -s "username=$OPERATOR" -s "email=$OPERATOR" -s emailVerified=true -s enabled=true >/dev/null
  kc add-roles -r earthx --uusername "$OPERATOR" --rolename operator
  id=$(kc get users -r earthx -q exact=true -q "username=$OPERATOR" --fields id --format csv --noquotes)
  printf '["UPDATE_PASSWORD","webauthn-register"]' | kc update "users/$id/execute-actions-email" -r earthx -f -
fi
ok "Probe: Registrierung an, Mail an Mailpit, Ruecksprung auf localhost, Konto operator mit Mail zum Einrichten"
# The accounts of check.sh, which runs in the probe of Keycloak alone, not in the stack probe.
if [ -z "${PROBE_ORIGIN-}" ]; then bash "${0%/*}/operators.sh"; fi

if [ "$fails" -gt 0 ]; then
  printf 'setup: %d Abweichung(en)\n' "$fails"
  exit 1
fi
printf 'setup: alles ok\n'
