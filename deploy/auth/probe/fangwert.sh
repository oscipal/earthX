#!/usr/bin/env bash
# The probe only (M6-17b, docs/plans/m6/m6-17b-konten-backend.md §5.1): in the container `auth` of the project
# earthx-auth-probe, around the browser steps with the canary addresses fangwert@probe.invalid and
# fangwert-neu@probe.invalid. Bash alone: the image may lack grep and sed.
#
#   fangwert.sh passkey   the ID of the canary account's passkey, for the link kc_action=delete_credential:<ID> (A7);
#                         the block writes it to a file of its output, never to the screen
#   fangwert.sh report    counts only: accounts, passkeys, the stored events UPDATE_EMAIL and the names (never the
#                         values) of their details (A8: previous_email, updated_email)
set -euo pipefail

KCADM=/opt/keycloak/bin/kcadm.sh
CONFIG=/tmp/kcadm.config

kc() { "$KCADM" "$@" --config "$CONFIG"; }
csv() { kc "$@" --format csv --noquotes; }

kc config credentials --server http://localhost:8080/auth --realm master --user bootstrap-admin \
  --password "$(cat /run/secrets/auth-admin-password)" >/dev/null

# account: the ID of the canary account under its new address, else under its first one; empty without one.
account() {
  local user id
  for user in fangwert-neu@probe.invalid fangwert@probe.invalid; do
    id=$(csv get users -r earthx -q exact=true -q "username=$user" --fields id)
    if [ -n "$id" ]; then printf '%s' "$id"; return; fi
  done
}

# passkeys ID: the credential ID of each passkey of the account, one per line.
passkeys() {
  local line
  while IFS=, read -r -a line; do
    [ "${line[1]-}" = webauthn-passwordless ] && printf '%s\n' "${line[0]}"
  done < <(csv get "users/$1/credentials" -r earthx --fields id,type)
}

case ${1-} in
  passkey)
    id=$(account)
    [ -n "$id" ] || { echo 'fangwert: kein Konto' >&2; exit 1; }
    mapfile -t keys < <(passkeys "$id")
    [ "${#keys[@]}" -eq 1 ] || { printf 'fangwert: %s Passkeys statt 1\n' "${#keys[@]}" >&2; exit 1; }
    printf 'passkey %s\n' "${keys[0]}"
    ;;
  report)
    id=$(account)
    if [ -z "$id" ]; then
      echo 'fangwert konto: keins'
    else
      new=no
      [ -n "$(csv get users -r earthx -q exact=true -q username=fangwert-neu@probe.invalid --fields id)" ] && new=yes
      mapfile -t keys < <(passkeys "$id")
      printf 'fangwert konto: neue-adresse=%s passkeys=%s verified=%s\n' "$new" "${#keys[@]}" \
        "$(csv get "users/$id" -r earthx --fields emailVerified)"
    fi
    events=$(kc get events -r earthx -q type=UPDATE_EMAIL)
    count=0
    rest=$events
    while [[ $rest =~ \"type\"[[:space:]]*:[[:space:]]*\"UPDATE_EMAIL\"(.*)$ ]]; do
      count=$((count + 1))
      rest=${BASH_REMATCH[1]}
    done
    keys=()
    if [[ $events =~ \"details\"[[:space:]]*:[[:space:]]*\{([^}]*)\} ]]; then
      rest=${BASH_REMATCH[1]}
      while [[ $rest =~ \"([A-Za-z_]+)\"[[:space:]]*:(.*)$ ]]; do
        keys+=("${BASH_REMATCH[1]}")
        rest=${BASH_REMATCH[2]}
        [[ $rest =~ ^[[:space:]]*\"[^\"]*\"(.*)$ ]] && rest=${BASH_REMATCH[1]}
      done
    fi
    printf 'events UPDATE_EMAIL: %s; details: [%s]\n' "$count" "${keys[*]}"
    ;;
  *)
    echo 'usage: fangwert.sh passkey|report' >&2
    exit 2
    ;;
esac
