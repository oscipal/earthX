#!/usr/bin/env bash
# "Forgot password?" closed for operators on a realm that was imported before (M6-37; K5 = 1: the realm file has the
# same flow for a new import). Run by hand after the deploy, docs/betrieb.md §4.2 "Realm-Schritt von M6-37":
#
#   dc exec -T auth bash -s < deploy/auth/reset-flow.sh
#
# In the container `auth`, after `kcadm.sh config credentials` has written the login to /tmp/kcadm.config. Builds the
# flow `earthx reset credentials` beside Keycloak's own, reads it back and only then binds it to the realm, so a run
# that stops half way changes nothing for anyone; the next run starts it over. A flow already bound is only read back.
# Bash and kcadm alone: the image may lack grep and sed. No value of a secret is read or printed.
set -euo pipefail

KCADM=${KCADM:-/opt/keycloak/bin/kcadm.sh}
CONFIG=${KCADM_CONFIG:-/tmp/kcadm.config}
FLOW='earthx reset credentials'
DENY='earthx operator reset'
OTP='earthx reset OTP'
# level,priority,requirement,provider (none for a sub-flow), as in the realm file.
WANT='0,10,REQUIRED,reset-credentials-choose-user
0,20,REQUIRED,reset-credential-email
0,30,CONDITIONAL,
1,10,REQUIRED,conditional-user-role
1,20,REQUIRED,deny-access-authenticator
0,40,REQUIRED,reset-password
0,50,CONDITIONAL,
1,10,REQUIRED,conditional-user-configured
1,20,REQUIRED,reset-otp'

die() { printf 'reset flow: %s\n' "$*" >&2; exit 1; }
# stdin closed: the script itself comes in on it.
kc() { "$KCADM" "$@" --config "$CONFIG" </dev/null; }
csv() { kc get "$1" -r earthx --fields "$2" --format csv --noquotes; }
# at ALIAS: the path of the executions of a flow.
at() { printf 'authentication/flows/%s/executions' "${1// /%20}"; }

# id_of PATH FIELD VALUE: the id of the row whose FIELD is VALUE, or nothing.
id_of() {
  local rows id value
  rows=$(csv "$1" "id,$2")
  while IFS=, read -r id value; do
    if [ "$value" = "$3" ]; then
      printf '%s\n' "$id"
      return
    fi
  done <<<"$rows"
}

# set_requirement ID REQUIREMENT PRIORITY: Keycloak creates most executions as DISABLED.
set_requirement() {
  kc update "$(at "$FLOW")" -r earthx -b "{\"id\":\"$1\",\"requirement\":\"$2\",\"priority\":$3}"
}

# step FLOW PRIORITY PROVIDER: one required authenticator of a flow. Prints its id.
step() {
  local id
  id=$(kc create "$(at "$1")/execution" -r earthx -s "provider=$3" -s "priority=$2" -i)
  set_requirement "$id" REQUIRED "$2"
  printf '%s\n' "$id"
}

# branch PRIORITY ALIAS DESCRIPTION: one conditional sub-flow of $FLOW.
branch() {
  local id
  kc create "$(at "$FLOW")/flow" -r earthx -s "alias=$2" -s type=basic-flow -s "description=$3" -s "priority=$1" -i >/dev/null
  id=$(id_of "$(at "$FLOW")" displayName "$2")
  [ -n "$id" ] || die "the sub-flow $2 is missing after its creation"
  set_requirement "$id" CONDITIONAL "$1"
}

# The flow as Keycloak holds it now, against WANT, and the role its condition asks for.
check() {
  local provider config
  [ "$(csv "$(at "$FLOW")" level,priority,requirement,providerId)" = "$WANT" ] || die "$FLOW is not as expected"
  while IFS=, read -r provider config; do
    if [ "$provider" = conditional-user-role ]; then break; fi
  done <<<"$(csv "$(at "$FLOW")" providerId,authenticationConfig)"
  [ -n "$config" ] || die "the condition of $DENY has no config"
  config=$(kc get "authentication/config/$config" -r earthx)
  [[ ${config//[[:space:]]/} == *'"condUserRole":"operator"'* && ${config//[[:space:]]/} == *'"negate":"false"'* ]] \
    || die "the condition of $DENY does not ask for the role operator"
}

[ -f "$CONFIG" ] || die "no login: kcadm.sh config credentials first (docs/betrieb.md §4.2)"
bound=$(csv realms/earthx resetCredentialsFlow) || die "no answer from the admin API"
if [ "$bound" = "$FLOW" ]; then
  check
  echo "reset flow: already bound, as expected"
  exit 0
fi

old=$(id_of authentication/flows alias "$FLOW")
if [ -n "$old" ]; then kc delete "authentication/flows/$old" -r earthx; fi

kc create authentication/flows -r earthx -s "alias=$FLOW" -s providerId=basic-flow -s topLevel=true -s builtIn=false \
  -s "description=Keycloak's own reset by mail, closed for operators after the link" -i >/dev/null
step "$FLOW" 10 reset-credentials-choose-user >/dev/null
step "$FLOW" 20 reset-credential-email >/dev/null
branch 30 "$DENY" "No reset by mail alone for the role operator (adr/0043 I3)"
condition=$(step "$DENY" 10 conditional-user-role)
kc create "authentication/executions/$condition/config" -r earthx -s "alias=$DENY" -s config.condUserRole=operator \
  -s 'config.negate="false"' -i >/dev/null
step "$DENY" 20 deny-access-authenticator >/dev/null
step "$FLOW" 40 reset-password >/dev/null
branch 50 "$OTP" "As in Keycloak's own flow: a new OTP for accounts that have one"
step "$OTP" 10 conditional-user-configured >/dev/null
step "$OTP" 20 reset-otp >/dev/null

check
kc update realms/earthx -s "resetCredentialsFlow=$FLOW"
[ "$(csv realms/earthx resetCredentialsFlow)" = "$FLOW" ] || die "the realm does not use $FLOW"
echo "reset flow: built and bound"
