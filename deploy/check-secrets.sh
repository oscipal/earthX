#!/usr/bin/env bash
# Checks the secrets and settings of the server before a start (M6-06; docs/plans/m6/m6-06-secrets.md §5).
#
#   deploy/check-secrets.sh [--dir <dir>] [--env-file <file>] [--owner <user>]
#
# Defaults: /etc/earthx/secrets, <dir>/compose.env, earthx (the owner setup.sh gives the directory). Reports what is
# missing, empty, too open, malformed or contradicting, with the file or variable and what is wrong; never a value, a
# hash or a part of either. Values are read and compared inside bash, never passed to another program. Exit 0: all
# fine; 1: problems found; 2: wrong arguments. deploy/release.sh (M6-07) runs it before every start.
set -euo pipefail

DIR=/etc/earthx/secrets
ENV_FILE=""
OWNER=earthx

# The files compose.prod.yaml mounts (its `secrets:`). M6-08, M6-09 and M6-10 add theirs with their secret;
# backend/tests/test_deploy_check_secrets.py keeps this list and compose.prod.yaml the same.
SECRET_FILES=(
  postgres/password
  postgres/pgpass
  s3-api/access_key
  s3-api/secret_key
  s3-tiler/access_key
  s3-tiler/secret_key
  s3-jobs/access_key
  s3-jobs/secret_key
  proxy/basic_auth
)
S3_PROCESSES=(s3-api s3-tiler s3-jobs)

# What compose.prod.yaml requires (`${X:?…}`) and docker-compose.yml reads for Postgres; the same names as
# .env.prod.example. A value may come from the environment instead of the file, as release.sh passes the images.
SETTINGS=(
  POSTGRES_USER
  POSTGRES_DB
  EARTHX_SECRETS_DIR
  EARTHX_DOMAIN
  EARTHX_ACME_CA
  EARTHX_PUBLIC_NAME
  EARTHX_CONTACT
  EARTHX_SERVER_NAME
  S3_BUCKET
  EARTHX_IMAGE_POSTGRES
  EARTHX_IMAGE_APP
  EARTHX_IMAGE_WORKER
  EARTHX_IMAGE_SEARCH
  EARTHX_IMAGE_FRONTEND
)
# A setting whose name has one of these words (between underscores) or PASSWORD in it holds a secret; secrets belong
# in files. EARTHX_SECRETS_DIR and PGPASSFILE name a place, not a value.
SECRET_WORDS=' PASSWORD PASSWD PASS SECRET TOKEN KEY APIKEY CREDENTIAL CREDENTIALS PRIVATE '

usage() { sed -n '4p' "$0" | sed 's/^# *//' >&2; exit 2; }
while [ "$#" -gt 0 ]; do
  case $1 in
    --dir) [ "$#" -ge 2 ] || usage; DIR=$2; shift 2 ;;
    --env-file) [ "$#" -ge 2 ] || usage; ENV_FILE=$2; shift 2 ;;
    --owner) [ "$#" -ge 2 ] || usage; OWNER=$2; shift 2 ;;
    *) usage ;;
  esac
done
if [ -z "$DIR" ] || [ -z "$OWNER" ]; then usage; fi
ENV_FILE=${ENV_FILE:-$DIR/compose.env}

problems=0
checks=0
ok() { checks=$((checks + 1)); printf 'ok    %s\n' "$1"; }
fail() { checks=$((checks + 1)); problems=$((problems + 1)); printf 'FAIL  %s\n' "$1"; }

# access PATH NAME MASK WANT: owner and mode of PATH; MASK holds the bits that must be clear. 0 when both fit.
access() {
  local path=$1 name=$2 mask=$3 want=$4 mode owner
  mode=$(stat -c '%a' -- "$path")
  owner=$(stat -c '%U' -- "$path")
  if (( 8#$mode & mask )); then
    fail "$name: mode $(printf '%04o' "$((8#$mode))"), want $want"
    return 1
  fi
  if [ "$owner" != "$OWNER" ]; then
    fail "$name: owner $owner, want $OWNER"
    return 1
  fi
}

# One line, no carriage return, no space or tab at the ends, no placeholder. The value is in $value.
well_formed() {
  local name=$1 lower
  if [[ $value == *$'\r'* ]]; then fail "$name: carriage return (written on Windows?)"; return 1; fi
  if [[ $value == *$'\n'* ]]; then fail "$name: more than one line"; return 1; fi
  if [[ $value =~ ^[[:space:]] || $value =~ [[:space:]]$ ]]; then fail "$name: space at the start or end"; return 1; fi
  lower=${value,,}
  if [[ $lower =~ changeme|change_me|change-me|placeholder|example|dummy|xxxx|[\<\>] ]]; then
    fail "$name: looks like a placeholder"
    return 1
  fi
}

# --- the directory ----------------------------------------------------------------------------------------------
if [ -L "$DIR" ] || [ ! -d "$DIR" ]; then
  fail "secrets dir: missing or not a directory"
  printf 'check-secrets: %d problem(s)\n' "$problems"
  exit 1
fi
access "$DIR" "secrets dir" 8#077 0700 && ok "secrets dir"
declare -A subs=()
for rel in "${SECRET_FILES[@]}"; do
  sub=${rel%%/*}
  [ -n "${subs[$sub]+set}" ] && continue
  subs[$sub]=1
  if [ -L "$DIR/$sub" ] || [ ! -d "$DIR/$sub" ]; then
    fail "$sub/: missing or not a directory"
  else
    access "$DIR/$sub" "$sub/" 8#077 0700 && ok "$sub/"
  fi
done

# --- the files of the secrets -----------------------------------------------------------------------------------
declare -A values=()
for rel in "${SECRET_FILES[@]}"; do
  path=$DIR/$rel
  if [ -L "$path" ] || [ ! -f "$path" ]; then fail "$rel: missing or not a regular file"; continue; fi
  access "$path" "$rel" 8#177 0600 || continue
  value=$(<"$path")
  if [[ -z ${value//[[:space:]]/} ]]; then fail "$rel: empty"; continue; fi
  well_formed "$rel" || continue
  values[$rel]=$value
  ok "$rel"
done

# --- the settings -----------------------------------------------------------------------------------------------
declare -A settings=()
env_text=""
if [ -L "$ENV_FILE" ] || [ ! -f "$ENV_FILE" ]; then
  fail "settings: $ENV_FILE missing or not a regular file"
elif access "$ENV_FILE" "settings" 8#137 "0640 or 0600"; then
  env_text=$(<"$ENV_FILE")
  number=0
  bad=0
  while IFS= read -r line || [ -n "$line" ]; do
    number=$((number + 1))
    line=${line%$'\r'}
    [[ $line =~ ^[[:space:]]*(#|$) ]] && continue
    if [[ $line =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
      name=${BASH_REMATCH[1]}
      value=${BASH_REMATCH[2]}
      if [[ $value =~ ^\"(.*)\"$ || $value =~ ^\'(.*)\'$ ]]; then value=${BASH_REMATCH[1]}; fi
      settings[$name]=$value
    else
      fail "settings: line $number is not NAME=value"
      bad=1
    fi
  done <"$ENV_FILE"
  [ "$bad" -eq 1 ] || ok "settings"
fi

# setting NAME: the value compose would use; the environment wins over the file, as in compose.
setting() {
  if [ -n "${!1+set}" ]; then printf '%s' "${!1}"; else printf '%s' "${settings[$1]-}"; fi
}

for name in "${SETTINGS[@]}"; do
  if [ -z "$(setting "$name")" ]; then fail "settings: $name is missing or empty"; else ok "settings: $name"; fi
done
# secret_name NAME: 0 when NAME is the name of a secret.
secret_name() {
  local word
  [[ $1 == *PASSWORD* || $1 == *PASSWD* ]] && return 0
  for word in ${1//_/ }; do
    [[ $SECRET_WORDS == *" $word "* ]] && return 0
  done
  return 1
}
for name in "${!settings[@]}"; do
  if [ "$name" != POSTGRES_PASSWORD ] && [[ $name != *_FILE ]] && [ -n "${settings[$name]}" ] && secret_name "$name"; then
    fail "settings: $name has a value; secrets belong in files under the secrets dir"
  fi
done
for name in "${!settings[@]}"; do
  value=${settings[$name]}
  if [[ $value == *'-----BEGIN'* || $value =~ ^\$2[aby]\$ ]]; then fail "settings: $name holds a key or a hash"; fi
done
for rel in "${!values[@]}"; do
  if [ -n "$env_text" ] && [[ $env_text == *"${values[$rel]}"* ]]; then fail "settings: contain the value of $rel"; fi
done
if [ -n "${settings[POSTGRES_PASSWORD]+set}" ] && [ -z "${settings[POSTGRES_PASSWORD]}" ] \
  && [ -z "${POSTGRES_PASSWORD-}" ]; then
  ok "settings: POSTGRES_PASSWORD empty"
else
  fail "settings: POSTGRES_PASSWORD must be there and empty (the password lies in postgres/password)"
fi
wanted_dir=$(setting EARTHX_SECRETS_DIR)
if [ -n "$wanted_dir" ]; then
  if [ "$(realpath -m -- "$wanted_dir")" = "$(realpath -m -- "$DIR")" ]; then
    ok "settings: EARTHX_SECRETS_DIR is the checked directory"
  else
    fail "settings: EARTHX_SECRETS_DIR is not the checked directory"
  fi
fi

# --- forms and agreement ----------------------------------------------------------------------------------------
if [ -n "${values[postgres/password]+set}" ]; then
  if [[ ${values[postgres/password]} =~ ^[0-9a-f]{32,}$ ]]; then
    ok "postgres/password: form"
  else
    fail "postgres/password: want at least 32 characters of 0-9a-f (openssl rand -hex 32)"
  fi
fi
if [ -n "${values[postgres/pgpass]+set}" ]; then
  # Split in bash: a here-string could land in a temporary file.
  if [[ ! ${values[postgres/pgpass]} =~ ^([^:]*):([^:]*):([^:]*):([^:]*):([^:]+)$ ]]; then
    fail "postgres/pgpass: want postgres:5432:<db>:<user>:<password>"
  else
    host=${BASH_REMATCH[1]} port=${BASH_REMATCH[2]} db=${BASH_REMATCH[3]} user=${BASH_REMATCH[4]}
    stored=${BASH_REMATCH[5]}
    pgpass_ok=1
    [ "$host:$port" = "postgres:5432" ] || { fail "postgres/pgpass: host and port must be postgres:5432"; pgpass_ok=0; }
    [ "$db" = "$(setting POSTGRES_DB)" ] || { fail "postgres/pgpass: database differs from POSTGRES_DB"; pgpass_ok=0; }
    [ "$user" = "$(setting POSTGRES_USER)" ] || { fail "postgres/pgpass: user differs from POSTGRES_USER"; pgpass_ok=0; }
    if [ -n "${values[postgres/password]+set}" ] && [ "$stored" != "${values[postgres/password]}" ]; then
      fail "postgres/pgpass: password differs from postgres/password"
      pgpass_ok=0
    fi
    [ "$pgpass_ok" -eq 0 ] || ok "postgres/pgpass: agrees with postgres/password and the settings"
  fi
  unset stored
fi
for process in "${S3_PROCESSES[@]}"; do
  for part in access_key secret_key; do
    rel=$process/$part
    [ -n "${values[$rel]+set}" ] || continue
    min=8
    [ "$part" = secret_key ] && min=16
    if [[ ${values[$rel]} =~ ^[A-Za-z0-9+/=._-]+$ ]] && [ "${#values[$rel]}" -ge "$min" ]; then
      ok "$rel: form"
    else
      fail "$rel: want at least $min characters of A-Z a-z 0-9 + / = . _ -"
    fi
  done
done
for ((i = 0; i < ${#S3_PROCESSES[@]}; i++)); do
  for ((j = i + 1; j < ${#S3_PROCESSES[@]}; j++)); do
    a=${S3_PROCESSES[i]}
    b=${S3_PROCESSES[j]}
    for part in access_key secret_key; do
      if [ -n "${values[$a/$part]+set}" ] && [ -n "${values[$b/$part]+set}" ] \
        && [ "${values[$a/$part]}" = "${values[$b/$part]}" ]; then
        fail "$a and $b share the same $part; each process has its own key"
      fi
    done
  done
done
if [ -n "${values[proxy/basic_auth]+set}" ]; then
  if [[ ${values[proxy/basic_auth]} =~ ^[A-Za-z0-9._-]+\ \$2[aby]\$[0-9]{2}\$[./A-Za-z0-9]{53}$ ]]; then
    ok "proxy/basic_auth: form"
  else
    fail "proxy/basic_auth: want '<user> <bcrypt hash>' from caddy hash-password"
  fi
fi

# M6-11: the name is the token of robots.txt and the start of the User-Agent, so no slash, space or `@`; the contact is
# one mail address; the server's name lies under the domain but is not the domain (Q6 = 2: a CDN in front of the domain
# would separate reverse and forward DNS).
name=$(setting EARTHX_PUBLIC_NAME)
if [ -n "$name" ]; then
  if [[ $name =~ ^[A-Za-z][A-Za-z0-9._-]{0,31}$ ]]; then ok "settings: EARTHX_PUBLIC_NAME form"; else
    fail "settings: EARTHX_PUBLIC_NAME: want a letter, then up to 31 of A-Z a-z 0-9 . _ -"
  fi
fi
contact=$(setting EARTHX_CONTACT)
if [ -n "$contact" ]; then
  if [[ $contact =~ ^[A-Za-z0-9._+-]+@[a-z0-9.-]+\.[a-z]+$ ]]; then ok "settings: EARTHX_CONTACT form"; else
    fail "settings: EARTHX_CONTACT: want one mail address"
  fi
fi
server=$(setting EARTHX_SERVER_NAME)
domain=$(setting EARTHX_DOMAIN)
if [ -n "$server" ] && [ -n "$domain" ]; then
  if [[ $server =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]+$ && $server == *".$domain" ]]; then
    ok "settings: EARTHX_SERVER_NAME lies under the domain"
  else
    fail "settings: EARTHX_SERVER_NAME: want a lower-case name under EARTHX_DOMAIN, not the domain itself"
  fi
fi

if [ "$problems" -gt 0 ]; then
  printf 'check-secrets: %d problem(s) in %d checks\n' "$problems" "$checks"
  exit 1
fi
printf 'check-secrets: all %d checks passed\n' "$checks"
