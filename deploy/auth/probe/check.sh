#!/bin/sh
# The probe only (M6-17a, docs/plans/m6/m6-17a-idp-betrieb.md §5): in the container `proxy` of the project
# earthx-auth-probe, against the real Caddyfile in front of a real Keycloak. One line `ok` or `FEHLER` per check, no
# address but localhost; exit 1 on a failure. Run after setup.sh, which turns the registration on.
set -u

ORIGIN=http://localhost:18080
# Basic Auth probe/probe, the throwaway value of the probe (compose.probe.yaml).
BASIC='Authorization: Basic cHJvYmU6cHJvYmU='
CHALLENGE=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
QUERY="client_id=earthx-api&response_type=code&scope=openid&code_challenge=$CHALLENGE&code_challenge_method=S256&redirect_uri=$ORIGIN/account/callback"
WORK=$(mktemp -d)
H=$WORK/headers
B=$WORK/body
fails=0

ok() { printf 'ok      %s\n' "$*"; }
bad() { printf 'FEHLER  %s\n' "$*"; fails=$((fails + 1)); }
expect() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1: erwartet [$3], bekommen [$2]"; fi; }

# get PATH [auth]: status of $ORIGIN/PATH in $status, headers in $H, body in $B; with `auth` Basic Auth goes along.
get() {
  : >"$H"
  : >"$B"
  if [ "${2-}" = auth ]; then
    wget -S -q -T 20 -O "$B" --header "$BASIC" "$ORIGIN$1" 2>"$H"
  else
    wget -S -q -T 20 -O "$B" "$ORIGIN$1" 2>"$H"
  fi
  status=$(sed -n 's/^  HTTP\/[0-9.]* \([0-9][0-9][0-9]\).*/\1/p' "$H" | tail -n 1)
}
header() { sed -n "s/^  $1: //Ip" "$H" | tr -d '\r'; }

get /auth/realms/earthx/.well-known/openid-configuration
expect "ohne Basic Auth gesperrt" "$status" 401

get /auth/realms/earthx/.well-known/openid-configuration auth
expect "Discovery" "$status" 200
if grep -q "\"issuer\":\"$ORIGIN/auth/realms/earthx\"" "$B"; then ok "Discovery issuer"; else bad "Discovery issuer"; fi

get "/auth/realms/earthx/protocol/openid-connect/auth?$QUERY" auth
expect "Anmeldeseite" "$status" 200
if grep -q 'Probe.Name' "$B"; then ok "Anmeldeseite mit Anzeigename"; else bad "Anmeldeseite ohne Anzeigename"; fi
css=$(grep -o '/auth/resources/[^"]*/login/earthx/css/earthx.css' "$B" | head -n 1)
if [ -n "$css" ]; then ok "Theme earthx eingebunden"; else bad "Theme earthx nicht eingebunden"; fi
for header_name in Content-Security-Policy-Report-Only X-Content-Type-Options Referrer-Policy Strict-Transport-Security; do
  if [ -n "$(header "$header_name")" ]; then ok "Kopfzeile $header_name"; else bad "Kopfzeile $header_name fehlt"; fi
done
if [ -z "$(header Server)" ]; then ok "keine Kopfzeile Server"; else bad "Kopfzeile Server"; fi
if [ -n "$css" ]; then
  get "$css" auth
  expect "Theme-Datei unter /auth/resources/" "$status" 200
  get "${css%css/earthx.css}img/logo.svg" auth
  expect "Logo unter /auth/resources/" "$status" 200
fi

# Only the address: with verifyEmail Keycloak asks for the password after the link of the mail (UPDATE_PASSWORD), where
# the policy applies; the form shows no password field (RegistrationPassword, Keycloak 26; plan §7a F6).
get "/auth/realms/earthx/protocol/openid-connect/registrations?$QUERY" auth
expect "Registrierung" "$status" 200
if grep -q 'name="email"' "$B"; then ok "Registrierung Feld email"; else bad "Registrierung ohne Feld email"; fi
for name in password password-confirm firstName lastName username; do
  if grep -q "name=\"$name\"" "$B"; then bad "Registrierung mit Feld $name"; else ok "Registrierung ohne Feld $name"; fi
done
# The second email field comes from the theme's script in the browser (plan §3.6); B-steps of the probe try it.
script=$(grep -o '/auth/resources/[^"]*/login/earthx/js/earthx-email-confirm.js' "$B" | head -n 1)
if [ -n "$script" ]; then
  ok "Registrierung mit Skript fuer das zweite Feld"
  get "$script" auth
  expect "Skript unter /auth/resources/" "$status" 200
else
  bad "Registrierung ohne Skript fuer das zweite Feld"
fi

for path in /auth/ /auth/admin/ /auth/admin/master/console/ /auth/realms/master/ \
  /auth/realms/master/.well-known/openid-configuration /auth/.well-known/openid-configuration /auth/health/ready \
  /auth/metrics /auth/js/keycloak.js; do
  get "$path" auth
  expect "404 $path" "$status" 404
done

rm -rf -- "$WORK"
if [ "$fails" -gt 0 ]; then
  printf 'check: %d Fehler\n' "$fails"
  exit 1
fi
printf 'check: alles ok\n'
