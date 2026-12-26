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

# The files compose.prod.yaml mounts (its `secrets:`). M6-09 and M6-10 add theirs with their secret;
# backend/tests/test_deploy_check_secrets.py keeps this list and compose.prod.yaml the same. Files of processes on the
# host: HOST_FILES below.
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
  auth/db_password
  auth/admin_password
  auth-vault/earthx_smtp__password
  geocode/cache_key
  auth/client_secret
  auth/service_secret
  identity/db_password
  identity/pgpass
  identity/smtp_password
  identity/user_keys
  wal/s3_access_key
  wal/s3_secret_key
  wal/cipher_pass
)
S3_PROCESSES=(s3-api s3-tiler s3-jobs)
# The secrets of Keycloak's clients (S21, S22), which api reads from M6-17b on: empty while EARTHX_ACCESS is not
# accounts (the clients not set up yet).
CLIENT_FILES=(
  auth/client_secret
  auth/service_secret
)
# The key of the application earthx-wal at Scaleway and the passphrase of repo2 (M6-23, S26, S27), which postgres reads
# at its start: empty while EARTHX_WAL_ARCHIVE is not on.
WAL_FILES=(
  wal/s3_access_key
  wal/s3_secret_key
  wal/cipher_pass
)
# The files processes on the host read, not compose: the backup and its restore test (M6-08), the watcher and the
# heartbeat of the harvest run, Beszel's agent (M6-09), the key of the harvest run's GitHub App (S8, M6-10;
# docs/betrieb.md §9.1). The heartbeats, the ntfy topic, the hub's key and the App's key may be empty, which turns them
# off (Beszel or the App: not set up yet).
HEARTBEATS=(backup restore_test watch_critical watch_warning harvest wal)
HOST_FILES=(
  backup/s3_access_key
  backup/s3_secret_key
  backup/age_recipient
  backup/age_identity
  monitoring/backup_heartbeat_url
  monitoring/restore_test_heartbeat_url
  monitoring/watch_critical_heartbeat_url
  monitoring/watch_warning_heartbeat_url
  monitoring/harvest_heartbeat_url
  monitoring/wal_heartbeat_url
  monitoring/ntfy_topic
  monitoring/beszel_hub_key
  github-app/private_key.pem
)
EMPTY_ALLOWED=' monitoring/backup_heartbeat_url monitoring/restore_test_heartbeat_url '
EMPTY_ALLOWED+='monitoring/watch_critical_heartbeat_url monitoring/watch_warning_heartbeat_url '
EMPTY_ALLOWED+='monitoring/harvest_heartbeat_url monitoring/ntfy_topic monitoring/beszel_hub_key '
EMPTY_ALLOWED+='github-app/private_key.pem '
# M6-17a: no key of the relay is no mail (Keycloak's vault). M6-17b: the client secrets until accounts, and no key of
# identity's own account at the relay is no mail of the app (S25, I15).
EMPTY_ALLOWED+='auth-vault/earthx_smtp__password auth/client_secret auth/service_secret identity/smtp_password '
# M6-23: the files of the WAL archive until it is on, and its heartbeat.
EMPTY_ALLOWED+='wal/s3_access_key wal/s3_secret_key wal/cipher_pass monitoring/wal_heartbeat_url '
# M5-45: no instance key is no keys of the users (S29); /keys is a 404 then.
EMPTY_ALLOWED+='identity/user_keys '

# What compose.prod.yaml requires (`${X:?…}`) and docker-compose.yml reads for Postgres; the same names as
# .env.prod.example. A value may come from the environment instead of the file, as release.sh passes the images.
SETTINGS=(
  POSTGRES_USER
  POSTGRES_DB
  EARTHX_SECRETS_DIR
  EARTHX_DOMAIN
  EARTHX_ACME_CA
  EARTHX_PUBLIC_NAME
  EARTHX_CRAWLER_AGENT
  EARTHX_CONTACT
  EARTHX_SERVER_NAME
  S3_BUCKET
  EARTHX_IMAGE_POSTGRES
  EARTHX_IMAGE_APP
  EARTHX_IMAGE_WORKER
  EARTHX_IMAGE_SEARCH
  EARTHX_IMAGE_FRONTEND
)
# What the backup reads from the same file (M6-08); compose does not use them.
HOST_SETTINGS=(
  EARTHX_BACKUP_BUCKET
  EARTHX_BACKUP_REGION
)
# What the harvest run reads (M6-10): the client ID of its GitHub App, empty with an empty key (not set up yet). An
# identifier, not a secret, but never in the repository.
OPTIONAL_SETTINGS=(
  EARTHX_HARVEST_APP_CLIENT_ID
  EARTHX_SMTP_HOST
  EARTHX_SMTP_USER
  EARTHX_MAIL_FROM
  EARTHX_ACCESS
  EARTHX_SIGNUP
  EARTHX_TERMS_VERSION
  EARTHX_ACCOUNTS
  EARTHX_OPERATORS
  EARTHX_IDENTITY_SMTP_USER
  EARTHX_CRAWLER_AGENT_FORMER
  EARTHX_WAL_ARCHIVE
  EARTHX_WAL_BUCKET
)
# The relay of Keycloak's mails (M6-17a, KLAERUNGEN B8 I13): the host deploy/firewall/docker-user.sh lets Keycloak
# reach on port 587, the user and the sender, with the key in auth-vault/; all four or none (no mail yet).
SMTP_SETTINGS=(EARTHX_SMTP_HOST EARTHX_SMTP_USER EARTHX_MAIL_FROM)
# The private key of the App as GitHub hands it out (PKCS#1), or the same key as PKCS#8: lines of base64 between the
# two markers, nothing else.
PEM='^-----BEGIN (RSA )?PRIVATE KEY-----'$'\n''[A-Za-z0-9+/='$'\n'']+'$'\n''-----END (RSA )?PRIVATE KEY-----$'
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
ALL_FILES=("${SECRET_FILES[@]}" "${HOST_FILES[@]}")
declare -A subs=()
for rel in "${ALL_FILES[@]}"; do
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
for rel in "${ALL_FILES[@]}"; do
  path=$DIR/$rel
  if [ -L "$path" ] || [ ! -f "$path" ]; then fail "$rel: missing or not a regular file"; continue; fi
  access "$path" "$rel" 8#177 0600 || continue
  value=$(<"$path")
  if [[ -z ${value//[[:space:]]/} ]]; then
    if [[ $EMPTY_ALLOWED == *" $rel "* ]]; then ok "$rel: empty, off"; else fail "$rel: empty"; fi
    continue
  fi
  if [ "$rel" = backup/age_identity ]; then
    # age-keygen writes comment lines above the key, and after a rotation the old key stays in the file (§9.3).
    keys=0
    bad=0
    while IFS= read -r line || [ -n "$line" ]; do
      if [[ $line =~ ^AGE-SECRET-KEY-1[0-9A-Z]{58}$ ]]; then keys=$((keys + 1));
      elif [[ ! $line =~ ^(#.*)?$ ]]; then bad=1; fi
    done <<<"$value"
    unset line
    if [ "$bad" -eq 1 ] || [ "$keys" -eq 0 ]; then
      fail "$rel: want lines AGE-SECRET-KEY-1... from age-keygen, comments allowed"
      continue
    fi
    values[$rel]=$value
    ok "$rel: $keys key(s)"
    continue
  fi
  if [ "$rel" = identity/user_keys ]; then
    # One to three lines `<version> <64 of 0-9a-f>` (S29, M5-45 plan §3.1): the highest seals, the others still open
    # during a rotation; each version and each key once.
    lines=0
    bad=0
    declare -A seen_versions=() seen_keys=()
    while IFS= read -r line || [ -n "$line" ]; do
      [ -z "$line" ] && continue
      lines=$((lines + 1))
      if [[ $line =~ ^([1-9][0-9]{0,3})\ ([0-9a-f]{64})$ ]]; then
        [ -n "${seen_versions[${BASH_REMATCH[1]}]+set}" ] && bad=1
        [ -n "${seen_keys[${BASH_REMATCH[2]}]+set}" ] && bad=1
        seen_versions[${BASH_REMATCH[1]}]=1
        seen_keys[${BASH_REMATCH[2]}]=1
      else
        bad=1
      fi
    done <<<"$value"
    unset line seen_versions seen_keys
    if [ "$bad" -eq 1 ] || [ "$lines" -gt 3 ]; then
      fail "$rel: want 1 to 3 lines '<version 1-9999> <64 characters of 0-9a-f>', each version and key once"
      continue
    fi
    values[$rel]=$value
    ok "$rel: $lines version(s)"
    continue
  fi
  if [ "$rel" = github-app/private_key.pem ]; then
    # The PEM file GitHub hands out for the App (PKCS#1), or the same key as PKCS#8.
    if [[ $value =~ $PEM ]]; then
      values[$rel]=$value
      ok "$rel: form"
    else
      fail "$rel: want the private key of the App as GitHub hands it out (PEM), or an empty file (off)"
    fi
    continue
  fi
  well_formed "$rel" || continue
  if [ "$rel" = auth-vault/earthx_smtp__password ]; then
    # Keycloak's vault takes the file as it is: a newline at the end would be part of the key.
    IFS= read -r -d '' raw <"$path" || true
    if [[ $raw == *$'\n' ]]; then
      unset raw
      fail "$rel: newline at the end; write it with printf '%s'"
      continue
    fi
    unset raw
  fi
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

for name in "${SETTINGS[@]}" "${HOST_SETTINGS[@]}"; do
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
# Keycloak (M6-17a): the password of the role keycloak and of the first admin, as for Postgres; the role has its own.
for rel in auth/db_password auth/admin_password; do
  [ -n "${values[$rel]+set}" ] || continue
  if [[ ${values[$rel]} =~ ^[0-9a-f]{32,}$ ]]; then ok "$rel: form"; else
    fail "$rel: want at least 32 characters of 0-9a-f (openssl rand -hex 32)"
  fi
done
if [ -n "${values[auth/db_password]+set}" ] && [ -n "${values[postgres/password]+set}" ] \
  && [ "${values[auth/db_password]}" = "${values[postgres/password]}" ]; then
  fail "auth/db_password equals postgres/password; the role keycloak has its own"
fi
for rel in "${CLIENT_FILES[@]}"; do
  [ -n "${values[$rel]+set}" ] || continue
  if [[ ${values[$rel]} =~ ^[A-Za-z0-9._~-]{32,}$ ]]; then ok "$rel: form"; else
    fail "$rel: want at least 32 of A-Z a-z 0-9 . _ ~ - as Keycloak shows it, or an empty file (no accounts yet)"
  fi
done
# identity (M6-17b, S24): the password of the role earthx_identity, its own, and the line api connects with.
rel=identity/db_password
if [ -n "${values[$rel]+set}" ]; then
  if [[ ${values[$rel]} =~ ^[0-9a-f]{32,}$ ]]; then ok "$rel: form"; else
    fail "$rel: want at least 32 characters of 0-9a-f (openssl rand -hex 32)"
  fi
  for other in postgres/password auth/db_password; do
    if [ -n "${values[$other]+set}" ] && [ "${values[$rel]}" = "${values[$other]}" ]; then
      fail "$rel equals $other; the role earthx_identity has its own"
    fi
  done
fi
if [ -n "${values[identity/pgpass]+set}" ]; then
  if [[ ! ${values[identity/pgpass]} =~ ^([^:]*):([^:]*):([^:]*):([^:]*):([^:]+)$ ]]; then
    fail "identity/pgpass: want postgres:5432:<db>:earthx_identity:<password>"
  else
    host=${BASH_REMATCH[1]} port=${BASH_REMATCH[2]} db=${BASH_REMATCH[3]} user=${BASH_REMATCH[4]}
    stored=${BASH_REMATCH[5]}
    pgpass_ok=1
    [ "$host:$port" = "postgres:5432" ] || { fail "identity/pgpass: host and port must be postgres:5432"; pgpass_ok=0; }
    [ "$db" = "$(setting POSTGRES_DB)" ] || { fail "identity/pgpass: database differs from POSTGRES_DB"; pgpass_ok=0; }
    [ "$user" = earthx_identity ] || { fail "identity/pgpass: user must be earthx_identity"; pgpass_ok=0; }
    if [ -n "${values[identity/db_password]+set}" ] && [ "$stored" != "${values[identity/db_password]}" ]; then
      fail "identity/pgpass: password differs from identity/db_password"
      pgpass_ok=0
    fi
    [ "$pgpass_ok" -eq 0 ] || ok "identity/pgpass: agrees with identity/db_password and the settings"
  fi
  unset stored
fi
# M6-16 E4, S23: the secret of the place-search cache's keys, as `openssl rand -hex 32` writes it; api refuses anything else.
if [ -n "${values[geocode/cache_key]+set}" ]; then
  if [[ ${values[geocode/cache_key]} =~ ^[0-9a-f]{64}$ ]]; then
    ok "geocode/cache_key: form"
  else
    fail "geocode/cache_key: want 64 characters of 0-9a-f (openssl rand -hex 32)"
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
for part in s3_access_key s3_secret_key; do
  rel=backup/$part
  [ -n "${values[$rel]+set}" ] || continue
  if [[ ${values[$rel]} =~ ^[A-Za-z0-9+/=._-]{16,}$ ]]; then ok "$rel: form"; else
    fail "$rel: want at least 16 characters of A-Z a-z 0-9 + / = . _ -"
  fi
  for process in "${S3_PROCESSES[@]}"; do
    other=$process/${part#s3_}
    if [ -n "${values[$other]+set}" ] && [ "${values[$other]}" = "${values[$rel]}" ]; then
      fail "$rel equals $other; the backup has its own key at another provider"
    fi
  done
done
# The WAL archive (M6-23, S26, S27): its own key at Scaleway, never that of the dump or of a process at Hetzner, and a
# passphrase as openssl rand -base64 48 writes it.
for part in s3_access_key s3_secret_key; do
  rel=wal/$part
  [ -n "${values[$rel]+set}" ] || continue
  if [[ ${values[$rel]} =~ ^[A-Za-z0-9+/=._-]{16,}$ ]]; then ok "$rel: form"; else
    fail "$rel: want at least 16 characters of A-Z a-z 0-9 + / = . _ -"
  fi
  for other in "backup/$part" "${S3_PROCESSES[@]/%//${part#s3_}}"; do
    if [ -n "${values[$other]+set}" ] && [ "${values[$other]}" = "${values[$rel]}" ]; then
      fail "$rel equals $other; the WAL archive has its own key (application earthx-wal)"
    fi
  done
done
if [ -n "${values[wal/cipher_pass]+set}" ]; then
  if [[ ${values[wal/cipher_pass]} =~ ^[A-Za-z0-9+/=]{64,}$ ]]; then ok "wal/cipher_pass: form"; else
    fail "wal/cipher_pass: want at least 64 of A-Z a-z 0-9 + / = (openssl rand -base64 48)"
  fi
fi
if [ -n "${values[backup/age_recipient]+set}" ]; then
  if [[ ${values[backup/age_recipient]} =~ ^age1[0-9a-z]{58}$ ]]; then ok "backup/age_recipient: form"; else
    fail "backup/age_recipient: want one line age1... from age-keygen"
  fi
fi
declare -A heartbeat_of=()
for name in "${HEARTBEATS[@]}"; do
  rel=monitoring/${name}_heartbeat_url
  [ -n "${values[$rel]+set}" ] || continue
  if [[ ${values[$rel]} =~ ^https:[/][/][^[:space:]\"]+$ ]]; then ok "$rel: form"; else
    fail "$rel: want one https:// URL or an empty file (off)"
    continue
  fi
  # One check for two purposes would hide that one of them stopped (M6-09).
  if [ -n "${heartbeat_of[${values[$rel]}]+set}" ]; then
    fail "$rel: the same URL as ${heartbeat_of[${values[$rel]}]}"
  else
    heartbeat_of[${values[$rel]}]=$rel
  fi
done
# The topic is the password of the channel on ntfy.sh (M6-09, P2 = 1): random, 32 to 64 characters.
if [ -n "${values[monitoring/ntfy_topic]+set}" ]; then
  if [[ ${values[monitoring/ntfy_topic]} =~ ^[A-Za-z0-9_-]{32,64}$ ]]; then ok "monitoring/ntfy_topic: form"; else
    fail "monitoring/ntfy_topic: want 32 to 64 of A-Z a-z 0-9 _ - or an empty file (off)"
  fi
fi
# The public key of Beszel's hub, which the agent takes as the only one (M6-09 PR 2): not a secret, but checked here
# with the other values of the server.
if [ -n "${values[monitoring/beszel_hub_key]+set}" ]; then
  if [[ ${values[monitoring/beszel_hub_key]} =~ ^ssh-ed25519\ AAAAC3NzaC1lZDI1NTE5[A-Za-z0-9+/]{48}(\ [^[:space:]].*)?$ ]]; then
    ok "monitoring/beszel_hub_key: form"
  else
    fail "monitoring/beszel_hub_key: want the one line of the hub's public key as Beszel shows it, or an empty file (off)"
  fi
fi
for name in "${OPTIONAL_SETTINGS[@]}"; do
  [ -n "$(setting "$name")" ] || ok "settings: $name empty, off"
done
# The App of the harvest run (M6-10): its client ID and its key together, or neither.
client=$(setting EARTHX_HARVEST_APP_CLIENT_ID)
if [ -n "${values[github-app/private_key.pem]+set}" ] && [ -z "$client" ]; then
  fail "settings: EARTHX_HARVEST_APP_CLIENT_ID is missing for the key of the App"
elif [ -n "$client" ] && [ -z "${values[github-app/private_key.pem]+set}" ]; then
  fail "settings: EARTHX_HARVEST_APP_CLIENT_ID is set, but github-app/private_key.pem is empty or not valid"
elif [ -n "$client" ]; then
  if [[ $client =~ ^[A-Za-z0-9.]{8,64}$ ]]; then ok "settings: EARTHX_HARVEST_APP_CLIENT_ID form"; else
    fail "settings: EARTHX_HARVEST_APP_CLIENT_ID is not a client ID (8-64 of A-Z a-z 0-9 .)"
  fi
fi
# The relay (M6-17a): host, user, sender and key together, or none of them.
domain=$(setting EARTHX_DOMAIN)
smtp_set=0
for name in "${SMTP_SETTINGS[@]}"; do
  [ -z "$(setting "$name")" ] || smtp_set=$((smtp_set + 1))
done
smtp_key=0
[ -z "${values[auth-vault/earthx_smtp__password]+set}" ] || smtp_key=1
if [ "$smtp_set" -eq 0 ] && [ "$smtp_key" -eq 0 ]; then
  :
elif [ "$smtp_set" -lt "${#SMTP_SETTINGS[@]}" ] || [ "$smtp_key" -eq 0 ]; then
  fail "settings: EARTHX_SMTP_HOST, EARTHX_SMTP_USER, EARTHX_MAIL_FROM and the vault file of the relay: all or none"
else
  smtp_ok=1
  if [[ ! $(setting EARTHX_SMTP_HOST) =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]+$ ]]; then
    fail "settings: EARTHX_SMTP_HOST: want the lower-case host name of the relay"
    smtp_ok=0
  fi
  if [[ ! $(setting EARTHX_SMTP_USER) =~ ^[^[:space:]\"\']{1,128}$ ]]; then
    fail "settings: EARTHX_SMTP_USER: want one word, no space or quote"
    smtp_ok=0
  fi
  if [[ ! $(setting EARTHX_MAIL_FROM) =~ ^[A-Za-z0-9._+-]+@([a-z0-9-]+\.)+[a-z]+$ ]]; then
    fail "settings: EARTHX_MAIL_FROM: want one mail address"
    smtp_ok=0
  elif [ -n "$domain" ] && [[ $(setting EARTHX_MAIL_FROM) != *"@$domain" && $(setting EARTHX_MAIL_FROM) != *".$domain" ]]; then
    fail "settings: EARTHX_MAIL_FROM: want an address of EARTHX_DOMAIN or a name under it (SPF, DKIM, DMARC)"
    smtp_ok=0
  fi
  [ "$smtp_ok" -eq 0 ] || ok "settings: the relay of Keycloak's mails"
fi
# The accounts (M6-17b §3.5, A3 = 1): locked (or empty) or accounts; public comes with M6-12 part B.
access_level=$(setting EARTHX_ACCESS)
case $access_level in
  "" | locked) ok "settings: EARTHX_ACCESS locked" ;;
  accounts)
    access_ok=1
    for rel in "${CLIENT_FILES[@]}"; do
      [ -n "${values[$rel]+set}" ] || { fail "settings: EARTHX_ACCESS=accounts needs $rel"; access_ok=0; }
    done
    [ "$access_ok" -eq 0 ] || ok "settings: EARTHX_ACCESS accounts"
    ;;
  *) fail "settings: EARTHX_ACCESS: want locked or accounts" ;;
esac
# The WAL archive (M6-23, W10 = 1): off until the go-live; on needs its bucket, its key and its passphrase.
wal_archive=$(setting EARTHX_WAL_ARCHIVE)
case $wal_archive in
  "" | off) ok "settings: EARTHX_WAL_ARCHIVE off" ;;
  on)
    wal_ok=1
    for rel in "${WAL_FILES[@]}"; do
      [ -n "${values[$rel]+set}" ] || { fail "settings: EARTHX_WAL_ARCHIVE=on needs $rel"; wal_ok=0; }
    done
    wal_bucket=$(setting EARTHX_WAL_BUCKET)
    if [[ ! $wal_bucket =~ ^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$ ]]; then
      fail "settings: EARTHX_WAL_ARCHIVE=on needs EARTHX_WAL_BUCKET, a bucket name (3-63 of a-z 0-9 . -)"
      wal_ok=0
    elif [ "$wal_bucket" = "$(setting EARTHX_BACKUP_BUCKET)" ] || [ "$wal_bucket" = "$(setting S3_BUCKET)" ]; then
      fail "settings: EARTHX_WAL_BUCKET is the bucket of the dump or of the platform; the archive has its own (W3 = 1)"
      wal_ok=0
    fi
    [ "$wal_ok" -eq 0 ] || ok "settings: EARTHX_WAL_ARCHIVE on"
    ;;
  *) fail "settings: EARTHX_WAL_ARCHIVE: want on or off" ;;
esac
case $(setting EARTHX_SIGNUP) in
  "") ;;
  # adr/0043 §5.2: no accounts of others without the backup with WAL (I11).
  open)
    if [ "$wal_archive" = on ]; then ok "settings: EARTHX_SIGNUP open"; else
      fail "settings: EARTHX_SIGNUP=open needs EARTHX_WAL_ARCHIVE=on (adr/0043 §5.2, I11)"
    fi
    ;;
  *) fail "settings: EARTHX_SIGNUP: want open or empty" ;;
esac
# The version of the terms of use (M6-18 §2.7, T4): empty until M6-12 part B brings the text; the form of migration 055.
terms_version=$(setting EARTHX_TERMS_VERSION)
if [ -n "$terms_version" ]; then
  if [[ $terms_version =~ ^[A-Za-z0-9._-]{1,32}$ ]]; then ok "settings: EARTHX_TERMS_VERSION form"; else
    fail "settings: EARTHX_TERMS_VERSION: want 1 to 32 letters, digits, dots, hyphens or underscores"
  fi
fi
# The lists name `sub` values of Keycloak (UUIDs), never a name or an address (A14 = 1).
SUBJECTS='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(,[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})*$'
for name in EARTHX_ACCOUNTS EARTHX_OPERATORS; do
  list=$(setting "$name")
  [ -n "$list" ] || continue
  if [[ $list =~ $SUBJECTS ]]; then ok "settings: $name form"; else
    fail "settings: $name: want sub values of Keycloak (UUIDs), separated by commas, no space"
  fi
done
# identity's own account at the relay (M6-17b, I15): user and key together, only with the relay of Keycloak set, and
# not Keycloak's account.
identity_user=$(setting EARTHX_IDENTITY_SMTP_USER)
if [ -z "$identity_user" ] && [ -z "${values[identity/smtp_password]+set}" ]; then
  :
elif [ -z "$identity_user" ] || [ -z "${values[identity/smtp_password]+set}" ]; then
  fail "settings: EARTHX_IDENTITY_SMTP_USER and identity/smtp_password come together or not at all"
elif [ "$smtp_set" -lt "${#SMTP_SETTINGS[@]}" ]; then
  fail "settings: EARTHX_IDENTITY_SMTP_USER needs the relay of Keycloak (EARTHX_SMTP_HOST, EARTHX_MAIL_FROM)"
elif [[ ! $identity_user =~ ^[^[:space:]\"\']{1,128}$ ]]; then
  fail "settings: EARTHX_IDENTITY_SMTP_USER: want one word, no space or quote"
elif [ "$identity_user" = "$(setting EARTHX_SMTP_USER)" ]; then
  fail "settings: EARTHX_IDENTITY_SMTP_USER equals EARTHX_SMTP_USER; identity has an account of its own"
elif [ -n "${values[auth-vault/earthx_smtp__password]+set}" ] \
  && [ "${values[identity/smtp_password]}" = "${values[auth-vault/earthx_smtp__password]}" ]; then
  fail "identity/smtp_password equals the key of Keycloak's account; identity has an account of its own"
else
  ok "settings: identity's account at the relay"
fi
region=$(setting EARTHX_BACKUP_REGION)
if [ -n "$region" ]; then
  if [[ $region =~ ^(fr-par|nl-ams|pl-waw)$ ]]; then ok "settings: EARTHX_BACKUP_REGION form"; else
    fail "settings: EARTHX_BACKUP_REGION is not fr-par, nl-ams or pl-waw"
  fi
fi
bucket=$(setting EARTHX_BACKUP_BUCKET)
if [ -n "$bucket" ]; then
  if [[ $bucket =~ ^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$ ]]; then ok "settings: EARTHX_BACKUP_BUCKET form"; else
    fail "settings: EARTHX_BACKUP_BUCKET is not a bucket name (3-63 of a-z 0-9 . -)"
  fi
  if [ "$bucket" = "$(setting S3_BUCKET)" ]; then fail "settings: the backup bucket is the bucket of the platform"; fi
fi
if [ -n "${values[proxy/basic_auth]+set}" ]; then
  if [[ ${values[proxy/basic_auth]} =~ ^[A-Za-z0-9._-]+\ \$2[aby]\$[0-9]{2}\$[./A-Za-z0-9]{53}$ ]]; then
    ok "proxy/basic_auth: form"
  else
    fail "proxy/basic_auth: want '<user> <bcrypt hash>' from caddy hash-password"
  fi
fi

# M6-11: the display name is for the page only and may hold a dot and a hyphen. The crawler token is the start of the
# User-Agent and what robots.txt groups are matched against, an `identifier` of RFC 9309 §2.2.1: A-Z, a-z, `_` and `-`
# only, so no dot, digit, slash, space or `@`. The contact is one mail address; the server's name lies under the domain
# but is not the domain (Q6 = 2: a CDN in front of the domain would separate reverse and forward DNS).
name=$(setting EARTHX_PUBLIC_NAME)
if [ -n "$name" ]; then
  if [[ $name =~ ^[A-Za-z][A-Za-z0-9._-]{0,31}$ ]]; then ok "settings: EARTHX_PUBLIC_NAME form"; else
    fail "settings: EARTHX_PUBLIC_NAME: want a letter, then up to 31 of A-Z a-z 0-9 . _ -"
  fi
fi
crawler=$(setting EARTHX_CRAWLER_AGENT)
if [ -n "$crawler" ]; then
  if [[ $crawler =~ ^[A-Za-z_-]+$ ]] && [ "${#crawler}" -le 32 ]; then ok "settings: EARTHX_CRAWLER_AGENT form"
  elif [[ $crawler == *.* ]]; then
    fail "settings: EARTHX_CRAWLER_AGENT: a dot is not allowed in a robots.txt token (RFC 9309 §2.2.1: only A-Z a-z _ -); the display name is EARTHX_PUBLIC_NAME"
  else
    fail "settings: EARTHX_CRAWLER_AGENT: want 1 to 32 of A-Z a-z _ - (RFC 9309 §2.2.1)"
  fi
fi
# The tokens fetched under before (M6-32): each like EARTHX_CRAWLER_AGENT, at most 8, none twice and never the current
# one in any spelling, so a switch is either done or not begun. The gateway refuses the same form at its start, but drops
# the current token silently. The token of the local runs (the default User-Agent in gateway/policy.py) counts by itself
# and stands on /about/crawler already, so the list does not name it.
former=$(setting EARTHX_CRAWLER_AGENT_FORMER)
if [ -n "$former" ]; then
  former_bad='' seen=",${crawler,,},earthx,"
  IFS=, read -r -a former_agents <<<"$former,"
  if [ "${#former_agents[@]}" -gt 8 ]; then former_bad='want at most 8 tokens'; fi
  for agent in "${former_agents[@]}"; do
    agent=${agent#"${agent%%[! ]*}"} agent=${agent%"${agent##*[! ]}"}
    [ -z "$former_bad" ] || break
    if ! [[ $agent =~ ^[A-Za-z_-]{1,32}$ ]]; then
      former_bad='want tokens of 1 to 32 of A-Z a-z _ - (RFC 9309 §2.2.1), separated by commas'
    elif [[ ,${crawler,,}, == ",${agent,,}," ]]; then
      former_bad='names the current EARTHX_CRAWLER_AGENT; a switch moves the old token here and sets a new one'
    elif [[ ${agent,,} == earthx ]]; then
      former_bad='names the token of the local runs, which counts by itself'
    elif [[ $seen == *",${agent,,},"* ]]; then
      former_bad='names a token twice'
    fi
    seen+="${agent,,},"
  done
  if [ -z "$former_bad" ]; then ok "settings: EARTHX_CRAWLER_AGENT_FORMER form"; else
    fail "settings: EARTHX_CRAWLER_AGENT_FORMER: $former_bad"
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

# The switches of the stack probe (M5-46 G8, Otto 19.12.2026): with them the gateway lets names under .invalid reach
# private addresses, trusts a certificate of the probe for them and waits before each request to them (M5-48, J-K4).
# Never on the server, neither in the settings nor in the environment, not even empty.
for name in EARTHX_GATEWAY_PROBE_HOSTS EARTHX_GATEWAY_PROBE_CA_FILE EARTHX_GATEWAY_PROBE_DELAY_MS; do
  if [ -n "${!name+set}" ] || [ -n "${settings[$name]+set}" ]; then
    fail "settings: $name is a switch of the stack probe and must not be set on the server"
  else
    ok "settings: $name not set"
  fi
done

if [ "$problems" -gt 0 ]; then
  printf 'check-secrets: %d problem(s) in %d checks\n' "$problems" "$checks"
  exit 1
fi
printf 'check-secrets: all %d checks passed\n' "$checks"
