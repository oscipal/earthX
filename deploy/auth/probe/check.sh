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
# inline LABEL: every inline script and handler of the page in $B whose hash is not in the CSP of the response in $H
# (M6-34 §3, stage 2), one FEHLER each with the start of its text. HTML comments do not count: there the copy of
# template.ftl catches Keycloak's script for the history (§1.5). The hash is that of the browser: sha256 of the text as
# it stands between the tags or in the attribute (the fixed handlers hold no entities).
inline() {
  rm -f "$WORK"/part.*
  awk -v dir="$WORK" 'BEGIN { RS = "\001" } {
    s = $0
    while ((i = index(s, "<!--")) > 0) {
      j = index(substr(s, i + 4), "-->")
      s = j ? substr(s, 1, i - 1) substr(s, i + j + 6) : substr(s, 1, i - 1)
    }
    low = tolower(s)
    while ((i = index(low, "<script")) > 0) {
      e = index(substr(low, i), ">")
      c = index(substr(low, i + e), "</script")
      if (!e || !c) break
      if (substr(low, i, e) !~ /[[:space:]]src=/) {
        n++
        printf "%s", substr(s, i + e, c - 1) > (dir "/part.s" n)
        close(dir "/part.s" n)
      }
      s = substr(s, i + e + c - 1)
      low = substr(low, i + e + c - 1)
    }
  }' "$B"
  awk -v dir="$WORK" 'BEGIN { RS = "\001" } {
    s = $0
    while ((i = index(s, "<!--")) > 0) {
      j = index(substr(s, i + 4), "-->")
      s = j ? substr(s, 1, i - 1) substr(s, i + j + 6) : substr(s, 1, i - 1)
    }
    while (match(s, /[[:space:]]on[a-z]+="[^"]*"/)) {
      text = substr(s, RSTART, RLENGTH)
      sub(/^[[:space:]]on[a-z]+="/, "", text)
      n++
      printf "%s", substr(text, 1, length(text) - 1) > (dir "/part.h" n)
      close(dir "/part.h" n)
      s = substr(s, RSTART + RLENGTH)
    }
  }' "$B"
  csp=$(header Content-Security-Policy)
  count=0
  missing=0
  for part in "$WORK"/part.*; do
    [ -f "$part" ] || continue
    count=$((count + 1))
    hash=sha256-$(sha256sum "$part" | cut -c1-64 | xxd -r -p | base64)
    case $csp in
      *"'$hash'"*) ;;
      *) bad "$1: Inline-Teil ohne Hash in der CSP: $hash $(tr -s ' \n' '  ' <"$part" | cut -c1-60)"; missing=1 ;;
    esac
  done
  if [ "$missing" = 0 ]; then ok "$1: $count Inline-Teile, alle mit Hash in der CSP"; fi
}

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
for header_name in X-Content-Type-Options Referrer-Policy Strict-Transport-Security; do
  if [ -n "$(header "$header_name")" ]; then ok "Kopfzeile $header_name"; else bad "Kopfzeile $header_name fehlt"; fi
done
# One CSP, enforced, the snippet csp_auth of the Caddyfile in place of Keycloak's own (M6-34).
csp_auth=$(sed -n '/^(csp_auth) {$/,/^}$/s/^[[:space:]]*Content-Security-Policy "\(.*\)"$/\1/p' /etc/caddy/Caddyfile)
expect "CSP von /auth/ erzwungen" "$(header Content-Security-Policy)" "$csp_auth"
expect "keine CSP, die nur berichtet" "$(header Content-Security-Policy-Report-Only)" ""
inline Anmeldeseite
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
inline Registrierung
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

# After a form Keycloak writes its script for the history before the first </head>; the copy of template.ftl catches
# it in a comment (M6-34 §1.5). A wrong password for an address no account has, so no lockout counts it.
get "/auth/realms/earthx/protocol/openid-connect/auth?$QUERY" auth
action=$(grep -o 'action="[^"]*/login-actions/authenticate?[^"]*"' "$B" | head -n 1 | sed 's/^action="//; s/"$//; s/&amp;/\&/g')
cookies=$(sed -n 's/^  Set-Cookie: \([^;]*\).*/\1/Ip' "$H" | tr -d '\r' | tr '\n' ';' | sed 's/;/; /g; s/; $//')
: >"$H"
: >"$B"
field=password
wget -S -q -T 20 -O "$B" --header "$BASIC" --header "Cookie: $cookies" \
  --post-data "username=nobody%40probe.invalid&$field=wrong" "$action" 2>"$H"
status=$(sed -n 's/^  HTTP\/[0-9.]* \([0-9][0-9][0-9]\).*/\1/p' "$H" | tail -n 1)
expect "falsches Passwort" "$status" 200
if grep -q '<!-- <SCRIPT> if (typeof history.replaceState' "$B"; then
  ok "Keycloaks Skript fuer den Verlauf im Kommentar"
else
  bad "Keycloaks Skript fuer den Verlauf nicht im Kommentar (BrowserHistoryHelper geaendert?)"
fi
inline "falsches Passwort"

get "/auth/realms/earthx/login-actions/reset-credentials?client_id=earthx-api" auth
expect "Passwort vergessen" "$status" 200
inline "Passwort vergessen"
get /auth/realms/earthx/protocol/openid-connect/logout auth
expect "Abmelden mit Rueckfrage" "$status" 200
inline "Abmelden mit Rueckfrage"

# --- operators and the second factor (M6-37), with the accounts of operators.sh ---------------------------------------
MAILPIT=http://mailpit:8025
# The same throwaway phrase as in operators.sh, and the first code of its OTP (RFC 4226, appendix D).
PHRASE='words+only+for+the+probe'
CODE=755224
JAR=$WORK/jar

# visit URL [DATA]: like get, for a whole URL, with the cookies of the browser session in $JAR; $signed_in is ja when
# Keycloak sent the browser back to the platform with a code. busybox follows a redirect by itself.
visit() {
  : >"$H"
  : >"$B"
  set -- "$1" "${2-}" "$(tr '\n' ';' <"$JAR" | sed 's/;/; /g; s/; $//')"
  if [ -n "$2" ]; then
    wget -S -q -T 20 -O "$B" --header "$BASIC" --header "Cookie: $3" --post-data "$2" "$1" 2>"$H"
  else
    wget -S -q -T 20 -O "$B" --header "$BASIC" --header "Cookie: $3" "$1" 2>"$H"
  fi
  status=$(sed -n 's/^  HTTP\/[0-9.]* \([0-9][0-9][0-9]\).*/\1/p' "$H" | tail -n 1)
  signed_in=nein
  if header Location | grep -q '/account/callback?.*code='; then signed_in=ja; fi
  sed -n 's/^  Set-Cookie: \([^;]*\).*/\1/Ip' "$H" | tr -d '\r' | while IFS= read -r cookie; do
    grep -v "^${cookie%%=*}=" "$JAR" >"$JAR.new"
    case $cookie in *=) ;; *) printf '%s\n' "$cookie" >>"$JAR.new" ;; esac
    mv "$JAR.new" "$JAR"
  done
}
# link PATTERN: the first address of the page in $B that holds PATTERN.
link() { grep -o "\(action\|href\)=\"[^\"]*$1[^\"]*\"" "$B" | head -n 1 | sed 's/^[a-z]*="//; s/"$//; s/&amp;/\&/g; s|^/|'"$ORIGIN"'/|'; }
has() { if grep -q "$1" "$B"; then echo ja; else echo nein; fi; }
# sign_in NAME: a new browser session, then the login form.
sign_in() {
  : >"$JAR"
  visit "$ORIGIN/auth/realms/earthx/protocol/openid-connect/auth?$QUERY"
  visit "$(link login-actions/authenticate)" "username=$1%40probe.invalid&$field=$PHRASE"
}
# mails NAME SUBJECT KEY: KEY of the newest mail to the account with this subject; Keycloak's two mails are RESET and ADMIN.
RESET=Reset%20password
ADMIN=Update%20Your%20Account
mails() { wget -q -T 20 -O - "$MAILPIT/api/v1/search?query=to:$1%40probe.invalid%20subject:%22$2%22&limit=1" | grep -o "\"$3\":\"*[^\",}]*" | head -n 1 | sed 's/.*[:"]//'; }
# open_mail NAME SUBJECT: the link of that mail, in the browser session of $JAR.
open_mail() { visit "$(wget -q -T 20 -O - "$MAILPIT/view/$(mails "$1" "$2" ID).txt" | grep -o "$ORIGIN/auth/[^ ]*action-token[^ ]*" | head -n 1 | tr -d '\r')"; }
# forgot NAME: "Forgot password?" in a new browser session, then the link of the mail.
forgot() {
  : >"$JAR"
  before=$(mails "$1" "$RESET" messages_count)
  visit "$ORIGIN/auth/realms/earthx/protocol/openid-connect/auth?$QUERY"
  visit "$(link login-actions/reset-credentials)"
  visit "$(link login-actions/reset-credentials)" "username=$1%40probe.invalid"
  tries=0
  while [ "$(mails "$1" "$RESET" messages_count)" = "$before" ] && [ "$tries" -lt 20 ]; do
    tries=$((tries + 1))
    sleep 1
  done
  if [ "$tries" -lt 20 ]; then ok "Passwort vergessen $1: Mail da"; else bad "Passwort vergessen $1: keine Mail"; fi
  open_mail "$1" "$RESET"
}

sign_in op-none
expect "Operator ohne Faktor: Fehlerseite" "$status" 400
expect "Operator ohne Faktor: nicht angemeldet" "$signed_in" nein
sign_in op-otp
expect "Operator mit OTP: Frage nach dem Code" "$(has 'name="otp"')" ja
expect "Operator mit OTP, nur Passwort: nicht angemeldet" "$signed_in" nein
inline "Operator mit OTP"
visit "$(link login-actions/authenticate)" otp=000000
expect "Operator mit OTP, falscher Code: nicht angemeldet" "$signed_in" nein
visit "$(link login-actions/authenticate)" "otp=$CODE"
expect "Operator mit OTP, richtiger Code: angemeldet" "$signed_in" ja

# After the link of the mail Keycloak refuses an operator (401 without the header of Basic Auth) and shows anyone else
# the form for the new password.
for name in op-none op-otp; do
  forgot "$name"
  expect "Passwort vergessen $name: gesperrt" "$status$(header WWW-Authenticate)" 401
  expect "Passwort vergessen $name: nicht angemeldet" "$signed_in" nein
done
forgot user
expect "Passwort vergessen user: Formular fuer das Passwort" "$status $(has 'name="password-new"')" "200 ja"

# The mail of an admin: password, then the page for the key, never signed in; the password alone does not suffice. It
# waits in the mailbox while "Forgot password?" is refused, and its link goes on in the same window and in a new one.
forgot op-new
expect "Passwort vergessen op-new: gesperrt" "$status$(header WWW-Authenticate)" 401
open_mail op-new "$ADMIN"
expect "Mail des Admins nach der Sperre, selbes Fenster: Seite mit den Aktionen" "$status $(has kc-info-message)" "200 ja"
: >"$JAR"
open_mail op-new "$ADMIN"
expect "Mail des Admins, zweites Oeffnen in neuem Fenster: Seite mit den Aktionen" "$status $(has kc-info-message)" "200 ja"
visit "$(link login-actions)"
expect "Mail des Admins: Formular fuer das Passwort" "$(has 'name="password-new"')" ja
visit "$(link login-actions/required-action)" "$field-new=$PHRASE&$field-confirm=$PHRASE"
expect "Mail des Admins: dann die Seite fuer den Key" "$(has data-earthx-webauthn-register)" ja
expect "Mail des Admins: nicht angemeldet" "$signed_in" nein
inline "Seite fuer den Key"
sign_in op-new
expect "Mail des Admins, Key fehlt: Fehlerseite" "$status" 400
expect "Mail des Admins, Key fehlt: nicht angemeldet" "$signed_in" nein
: >"$JAR"
open_mail op-new "$ADMIN"
visit "$(link login-actions)"
expect "Mail des Admins, Key fehlt: Link geht noch einmal" "$(has 'name="password-new"')" ja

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
