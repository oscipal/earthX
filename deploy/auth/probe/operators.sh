#!/usr/bin/env bash
# The probe only (M6-37, docs/plans/m6/m6-37-operator-reset.md): in the container `auth` of the project
# earthx-auth-probe, run by setup.sh and again before a second run of check.sh. Makes the accounts check.sh signs in
# with anew, so every run starts without failed sign-ins and without the 30 s pause between two mails:
#   op-none@  operator with a password and no second factor, the state the probe of 22.12.2026 ended in
#   op-otp@   operator with a password and an OTP
#   op-new@   operator without anything; the mail an admin sends (password and key) is on its way to Mailpit
#   user@     no operator, the control of "Forgot password?"
# The OTP counts sign-ins instead of time (HOTP), with the public test value of RFC 4226 appendix D, so check.sh knows
# its codes without computing one. Prints no value of a secret.
set -euo pipefail

KCADM=/opt/keycloak/bin/kcadm.sh
CONFIG=/tmp/kcadm.config
# The same throwaway phrase as in check.sh.
PHRASE='words only for the probe'
OTP_VALUE=12345678901234567890

kc() { "$KCADM" "$@" --config "$CONFIG"; }
id_of() { kc get users -r earthx -q exact=true -q "username=$1" --fields id --format csv --noquotes; }

# account NAME CREDENTIALS ACTIONS: a confirmed account, made anew.
account() {
  local address=$1@probe.invalid old
  old=$(id_of "$address")
  if [ -n "$old" ]; then kc delete "users/$old" -r earthx; fi
  printf '{"username":"%s","email":"%s","emailVerified":true,"enabled":true,"credentials":[%s],"requiredActions":[%s]}' \
    "$address" "$address" "$2" "$3" | kc create users -r earthx -f - >/dev/null 2>&1
}
operator() { kc add-roles -r earthx --uusername "$1@probe.invalid" --rolename operator; }

kc config credentials --server http://localhost:8080/auth --realm master --user bootstrap-admin \
  --password "$(cat /run/secrets/auth-admin-password)" >/dev/null

phrase="{\"type\":\"password\",\"value\":\"$PHRASE\",\"temporary\":false}"
otp="{\"type\":\"otp\",\"secretData\":\"{\\\"value\\\":\\\"$OTP_VALUE\\\"}\",\"credentialData\":\"{\\\"subType\\\":\\\"hotp\\\",\\\"digits\\\":6,\\\"counter\\\":0,\\\"period\\\":30,\\\"algorithm\\\":\\\"HmacSHA1\\\"}\"}"
account op-none "$phrase" '"webauthn-register"'
operator op-none
account op-otp "$phrase,$otp" ''
operator op-otp
account op-new '' ''
operator op-new
account user "$phrase" ''
# What the admin console sends with Users -> account -> Credentials -> Credential Reset.
printf '["UPDATE_PASSWORD","webauthn-register"]' \
  | kc update "users/$(id_of op-new@probe.invalid)/execute-actions-email" -r earthx -f - >/dev/null
printf 'ok      Probe: Konten fuer die Pruefung der Operatoren neu angelegt\n'
