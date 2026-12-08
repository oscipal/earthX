#!/usr/bin/env bash
# Rolls a release of EarthX out on the server, or back (M6-07; docs/plans/m6/m6-07-deployment.md §3.3).
#
#   release.sh deploy <commit> <postgres> <app> <worker> <search> <frontend> [--probe-red] | rollback | status
#
# The deploy key of GitHub's workflow may run only this script (command= in authorized_keys of earthx, ForceCommand in
# the SSH drop-in of setup.sh); its words then come in SSH_ORIGINAL_COMMAND and are checked one by one, never
# evaluated. By hand: sudo -u earthx /srv/earthx/betrieb/deploy/release.sh <form>.
#
# deploy: refuses a commit that is not on main or does not contain the running release; takes the lock of releases and, for the whole run, the shared lock of harvest runs, backups and reboots
# exclusively; checks out <commit> from main, checks the secrets, pulls the five images by digest, starts Postgres and
# checks its data checksums, dumps the database before a new migration (keeps two), gives Keycloak its role and
# database (deploy/auth/db.sh) and identity its login (deploy/identity/db.sh), runs pgstac-migrate and catalog-load
# once, swaps the long-running services and waits for their health and for /health through the proxy.
# On a failure after the swap it returns to the release that ran before. rollback: to the release before the running
# one. status: both releases. --probe-red, by hand only (refused over SSH): rolls the running release out again with
# every step, recreating the services, then takes the health check as red and goes the real way back; expected exit 2,
# the same release running and current and previous unchanged (acceptance 9.1 point 3, docs/betrieb.md §10.1, M9 = 1).
#
# Exit: 0 rolled out; 1 failed before the swap, nothing changed for the services; 2 failed, back on the release that
# ran before; 3 failed and no way back (or the way back failed): docs/betrieb.md §4.1; 4 busy (another release, or a
# harvest run or backup still held the shared lock after the wait); 64 wrong words.
#
# Never prints a value of a secret, the domain or an address. The output of docker and compose goes to last.log on
# the server only, not back over SSH into the public log of the workflow.
set -euo pipefail
export LC_ALL=C

# The places on the server (setup.sh); a test points them elsewhere.
CHECKOUT=${EARTHX_RELEASE_CHECKOUT:-/srv/earthx/betrieb}
STATE=${EARTHX_RELEASE_STATE:-/var/lib/earthx/release}
SECRETS=${EARTHX_RELEASE_SECRETS:-/etc/earthx/secrets}
SHARED_LOCK=${EARTHX_RELEASE_SHARED_LOCK:-/run/lock/earthx.lock}
OWNER=${EARTHX_RELEASE_OWNER:-earthx}
LOCK_WAIT=${EARTHX_RELEASE_LOCK_WAIT:-1800}
HEALTH_WAIT=${EARTHX_RELEASE_HEALTH_WAIT:-120}
# Written by earthx-docker-user once the chain EARTHX-AUTH stands (deploy/firewall/docker-user.sh, M6-17a).
AUTH_FIREWALL=${EARTHX_RELEASE_AUTH_FIREWALL:-/run/earthx-auth-egress}
SETTINGS=$SECRETS/compose.env
DUMPS=$STATE/dumps
KEEP_DUMPS=2
# Dumps of Keycloak's database before a change of its image (M6-17a F5): a folder of their own below DUMPS, named
# like the others (<time>_<commit>.dump), so deploy/dump-prune.sh of M6-16 (L8) expires them when started on this
# folder, and counted apart from the dumps before migrations. Two at most, none older than 14 days.
AUTH_DUMPS=$DUMPS/keycloak
AUTH_DUMP_DAYS=14
# The services with `restart: unless-stopped` in compose.prod.yaml; backend/tests/test_deploy_release.py keeps both
# the same. --no-deps on these keeps the one-shot steps from running a second time. A release before M6-17a has no
# `auth`: `long_running` leaves out what the checkout does not define, so the way back to it works.
LONG_RUNNING=(postgres api tiler worker harvester proxy auth)
IMAGES=(postgres app worker search frontend)
# A change under these paths between two releases is a new migration: a dump before it (adr/0042 §6.2, M5 = 2).
MIGRATIONS=backend/earthx/catalog/migrations
REQUIREMENTS=backend/requirements.txt

LOG=$STATE/last.log

log() {
  printf 'release: %s\n' "$*"
  logger -t earthx-release -- "$*" 2>/dev/null || true
}
# quiet CMD...: CMD with its output into last.log only.
quiet() { "$@" >>"$LOG" 2>&1; }
usage() {
  printf 'usage: release.sh deploy <commit> <postgres> <app> <worker> <search> <frontend> [--probe-red] | rollback | status\n' >&2
  exit 64
}

# --- the words ------------------------------------------------------------------------------------------------------
by_ssh=0
if [ -n "${SSH_ORIGINAL_COMMAND+set}" ]; then
  by_ssh=1
  line=$SSH_ORIGINAL_COMMAND
  # read takes one line only; a second line or a control character would be lost or hide something.
  [[ $line == *[![:print:]]* ]] && usage
  read -ra words <<<"$line"
else
  words=("$@")
fi
# Nothing below reads the SSH channel; compose's exec and run would otherwise.
exec </dev/null
[ "${#words[@]}" -gt 0 ] || usage

# Images come only from the GHCR account of the repository the checkout was cloned from (setup.sh), never from an
# account the caller names. The configured URL, not one rewritten by insteadOf.
origin_url=$(git -C "$CHECKOUT" config --get remote.origin.url 2>/dev/null) || origin_url=""
if [[ $origin_url == https://github.com/* && ${origin_url#https://github.com/} =~ ^([A-Za-z0-9-]+)/[A-Za-z0-9._-]+$ ]]; then
  IMAGE_OWNER=${BASH_REMATCH[1],,}
else
  printf 'release: the checkout has no GitHub origin\n' >&2
  exit 3
fi

is_commit() { [[ $1 =~ ^[0-9a-f]{40}$ ]]; }
# is_ref NAME REF: a reference of earthx-NAME in the GHCR account of the repository, with digest.
is_ref() { [[ $2 =~ ^ghcr\.io/$IMAGE_OWNER/earthx-$1@sha256:[0-9a-f]{64}$ ]]; }

action=${words[0]}
case $action in
  deploy)
    probe=0
    count=$((2 + ${#IMAGES[@]}))
    if [ "${#words[@]}" -eq $((count + 1)) ] && [ "${words[count]}" = --probe-red ] && [ "$by_ssh" -eq 0 ]; then
      probe=1
    elif [ "${#words[@]}" -ne "$count" ]; then
      usage
    fi
    is_commit "${words[1]}" || usage
    for i in "${!IMAGES[@]}"; do
      is_ref "${IMAGES[i]}" "${words[i + 2]}" || usage
    done
    new_commit=${words[1]}
    new_refs=("${words[@]:2:${#IMAGES[@]}}")
    ;;
  rollback | status) [ "${#words[@]}" -eq 1 ] || usage ;;
  *) usage ;;
esac

[ "$(id -un)" = "$OWNER" ] || { log "run as $OWNER (sudo -u $OWNER ...)"; exit 64; }
umask 027

# --- the state of the releases --------------------------------------------------------------------------------------
# read_state FILE: sets state_commit and state_refs from FILE (current.env or previous.env), checked like the words.
# 1 when the file is missing.
read_state() {
  local file=$1 line name value i
  state_commit=""
  state_refs=()
  [ -f "$file" ] || return 1
  while IFS= read -r line || [ -n "$line" ]; do
    [[ $line =~ ^([A-Z_]+)=(.*)$ ]] || continue
    name=${BASH_REMATCH[1]}
    value=${BASH_REMATCH[2]}
    if [ "$name" = EARTHX_RELEASE_COMMIT ]; then state_commit=$value; continue; fi
    for i in "${!IMAGES[@]}"; do
      [ "$name" = "EARTHX_IMAGE_${IMAGES[i]^^}" ] && state_refs[i]=$value
    done
  done <"$file"
  is_commit "$state_commit" || { log "$file: no valid commit"; exit 3; }
  for i in "${!IMAGES[@]}"; do
    is_ref "${IMAGES[i]}" "${state_refs[i]:-}" || { log "$file: no valid ${IMAGES[i]} image"; exit 3; }
  done
}

# write_state FILE COMMIT REF...: atomically, so a crash leaves the old file or the new one.
write_state() {
  local file=$1 commit=$2 tmp i
  shift 2
  local refs=("$@")
  tmp=$(mktemp "$file.XXXXXX")
  {
    printf '# Written by deploy/release.sh; read by compose as the second --env-file (docs/betrieb.md).\n'
    printf 'EARTHX_RELEASE_COMMIT=%s\n' "$commit"
    for i in "${!IMAGES[@]}"; do printf 'EARTHX_IMAGE_%s=%s\n' "${IMAGES[i]^^}" "${refs[i]}"; done
  } >"$tmp"
  chmod 0640 "$tmp"
  mv -f "$tmp" "$file"
}

# record ACTION COMMIT RESULT REF...: one line per run in history.log.
record() {
  local line
  line="$(date -u +%FT%TZ) $1 $2 $3"
  shift 3
  [ "$#" -eq 0 ] || line="$line $*"
  printf '%s\n' "$line" >>"$STATE/history.log"
}

if [ "$action" = status ]; then
  for which in current previous; do
    if read_state "$STATE/$which.env"; then
      printf '%-8s %s\n' "$which" "$state_commit"
      for i in "${!IMAGES[@]}"; do printf '         %s\n' "${state_refs[i]}"; done
    else
      printf '%-8s none\n' "$which"
    fi
  done
  [ -f "$STATE/current.env" ] || printf 'no release yet\n'
  exit 0
fi

# --- locks and output: held until this script ends -----------------------------------------------------------------
mkdir -p "$STATE" "$DUMPS" "$AUTH_DUMPS"
exec 8>"$STATE/lock"
# Before last.log is touched, so a refused run leaves the log of the running one alone.
flock -n 8 || { log "busy: another release runs"; exit 4; }
# A run that has begun ends on its own, also when the SSH connection of the workflow breaks: hangups are ignored, and
# the output goes through tee, which keeps writing last.log when the connection is gone (-p: no stop on a closed pipe).
trap '' HUP
: >"$LOG"
exec > >(tee -p -a "$LOG") 2>&1
# Shared with harvest runs (M6-10), backups (M6-08) and earthx-reboot (J3); open read-only is enough for flock.
[ -f "$SHARED_LOCK" ] || { log "the shared lock $SHARED_LOCK is missing (setup.sh, tmpfiles)"; exit 1; }
exec 9<"$SHARED_LOCK"
log "waiting for the shared lock (at most ${LOCK_WAIT}s)"
flock -x -w "$LOCK_WAIT" 9 || { log "busy: a harvest run or a backup still holds the shared lock"; exit 4; }

# --- helpers --------------------------------------------------------------------------------------------------------
# setting NAME: the value compose would use; the environment wins over compose.env.
setting() {
  local name=$1 line value=""
  if [ -n "${!name+set}" ]; then printf '%s' "${!name}"; return; fi
  [ -f "$SETTINGS" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}
    if [[ $line =~ ^$name=(.*)$ ]]; then
      value=${BASH_REMATCH[1]}
      if [[ $value =~ ^\"(.*)\"$ || $value =~ ^\'(.*)\'$ ]]; then value=${BASH_REMATCH[1]}; fi
    fi
  done <"$SETTINGS"
  printf '%s' "$value"
}

# use_images REF...: the images of compose.prod.yaml for every following compose command; the environment wins over
# the env files (M3 = 1).
use_images() {
  [ "$#" -eq "${#IMAGES[@]}" ] || { log "use_images: $# images, want ${#IMAGES[@]}"; exit 3; }
  local i=0 ref
  for ref in "$@"; do
    export "EARTHX_IMAGE_${IMAGES[i]^^}=$ref"
    i=$((i + 1))
  done
}

dc() {
  docker compose --project-directory "$CHECKOUT" -f "$CHECKOUT/docker-compose.yml" -f "$CHECKOUT/compose.prod.yaml" \
    --env-file "$SETTINGS" "$@"
}

# psql_value SQL: one value from the database, over the container's local socket (no password).
psql_value() {
  # shellcheck disable=SC2016 # expanded inside the container
  dc exec -T postgres sh -c 'psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "$1"' sh "$1" 2>>"$LOG"
}

# git without background maintenance, which would inherit the locks and hold them past the end of this script.
git_co() { git -c gc.auto=0 -c maintenance.auto=false -C "$CHECKOUT" "$@" 8>&- 9<&-; }

# health: every long-running service healthy (compose's health checks), then /health through the proxy as visitors
# reach it. The domain is used, never printed.
health() {
  local domain ca insecure=() waited=0
  domain=$(setting EARTHX_DOMAIN)
  ca=$(setting EARTHX_ACME_CA)
  [ -n "$domain" ] || { log "health: EARTHX_DOMAIN is not set"; return 1; }
  # The staging CA of Let's Encrypt (M6-04, first start) issues certificates no client trusts.
  [[ $ca == *staging* ]] && insecure=(--insecure)
  while ! curl -s -f -o /dev/null --max-time 5 "${insecure[@]}" --resolve "$domain:443:127.0.0.1" \
    "https://$domain/health"; do
    waited=$((waited + 5))
    [ "$waited" -le "$HEALTH_WAIT" ] || { log "health via proxy: failed"; return 1; }
    sleep 5
  done
  log "health via proxy: ok"
}

# defines SERVICE: whether compose.prod.yaml of the checkout defines SERVICE under `services:` (a network or volume of
# the same name does not count).
defines() {
  awk -v want="  $1:" '/^[^ #]/ { in_services = ($0 ~ /^services:/) }
    in_services && (substr($0, 1, length(want)) == want) && (length($0) == length(want) || substr($0, length(want) + 1, 1) == " ") { found = 1 }
    END { exit !found }' "$CHECKOUT/compose.prod.yaml"
}

# auth_image COMMIT: the image of the service auth in compose.prod.yaml of COMMIT; nothing when it has none.
auth_image() {
  git_co show "$1:compose.prod.yaml" 2>/dev/null | awk '/^[^ #]/ { in_services = ($0 ~ /^services:/) }
    in_services && /^  [^ #]/ { in_auth = ($0 ~ /^  auth:( |$)/) }
    in_services && in_auth && /^    image: / { print $2; exit }'
}

# long_running: the services of LONG_RUNNING that compose.prod.yaml of the checkout defines, one per line.
long_running() {
  local service
  for service in "${LONG_RUNNING[@]}"; do
    if defines "$service"; then echo "$service"; fi
  done
}

# activate COMMIT REF...: this release's checkout and images, the long-running services swapped, then health.
activate() {
  local commit=$1 services
  shift
  git_co checkout --quiet --detach "$commit" || return 1
  use_images "$@"
  export EARTHX_RELEASE_COMMIT=$commit # the version in the User-Agent of the services (M6-11 Q8)
  mapfile -t services < <(long_running)
  if [ "${#services[@]}" -eq 0 ]; then
    log "compose.prod.yaml of $commit defines none of the long-running services"
    return 1
  fi
  # A way back leaves Keycloak on its image: it migrated its schema and does not start on it in an older version
  # (M6-17a F5). Back to an older Keycloak only by hand, with the dump of its database (docs/betrieb.md §4.2).
  if [ -n "${leaving:-}" ] && [ -n "$(auth_image "$leaving")" ] && [ "$(auth_image "$leaving")" != "$(auth_image "$commit")" ]; then
    mapfile -t services < <(printf '%s\n' "${services[@]}" | grep -vx auth)
    log "auth stays on its image: no way back over a migration of Keycloak (docs/betrieb.md §4.2)"
  fi
  log "starting ${services[*]}"
  # A probe swaps images that are already running; recreating makes the swap and the way back real.
  local recreate=()
  [ "${probe:-0}" -eq 0 ] || recreate=(--force-recreate)
  quiet dc up -d --wait --wait-timeout 300 --no-deps "${recreate[@]}" "${services[@]}" || {
    log "a service did not become healthy (last.log)"
    return 1
  }
  health
}

# new_migration FROM TO: 0 when TO brings a migration or another pgstac than FROM, and when that cannot be told (a
# dump too many is better than one too few).
new_migration() {
  local from=$1 to=$2 changed path old new
  changed=$(git_co diff --name-only "$from" "$to" -- "$MIGRATIONS") || return 0
  while IFS= read -r path; do
    [[ $path == "$MIGRATIONS"/*.sql && $path != "$MIGRATIONS"/down/* ]] && return 0
  done <<<"$changed"
  old=$(git_co show "$from:$REQUIREMENTS") || return 0
  new=$(git_co show "$to:$REQUIREMENTS") || return 0
  [ "$(grep -E '^pypgstac' <<<"$old")" != "$(grep -E '^pypgstac' <<<"$new")" ]
}

# dump COMMIT [keycloak]: pg_dump -Fc of the running database into dumps/, or of Keycloak's into dumps/keycloak/. Of
# each kind the last KEEP_DUMPS stay; Keycloak's also no longer than AUTH_DUMP_DAYS. Never uploaded (M6-08).
dump() {
  local commit=$1 kind=${2:-} label="before the migration" folder=$DUMPS size free file partial
  # shellcheck disable=SC2016 # expanded inside the container
  local database='"$POSTGRES_DB"' sized='current_database()'
  if [ "$kind" = keycloak ]; then
    database=keycloak sized="'keycloak'" label="of keycloak before the change of its image" folder=$AUTH_DUMPS
  fi
  size=$(psql_value "SELECT pg_database_size($sized)") || { log "dump: size of the database unknown"; return 1; }
  [[ $size =~ ^[0-9]+$ ]] || { log "dump: size of the database unknown"; return 1; }
  free=$(df -B1 --output=avail "$folder" | tail -n1 | tr -d ' ') || free=""
  [[ $free =~ ^[0-9]+$ ]] || { log "dump: free space unknown"; return 1; }
  if [ "$free" -lt $((size + 5 * 1024 * 1024 * 1024)) ]; then
    log "dump: not enough space (database $((size / 1048576)) MB plus 5 GB wanted, $((free / 1048576)) MB free)"
    return 1
  fi
  file="$folder/$(date -u +%Y%m%dT%H%M%SZ)_$commit.dump"
  partial=$file.partial
  log "dump $label ($((size / 1048576)) MB of data)"
  # shellcheck disable=SC2016 # $POSTGRES_USER is expanded inside the container
  if ! (umask 077 && dc exec -T postgres sh -c 'exec pg_dump -Fc -U "$POSTGRES_USER" -d '"$database" >"$partial" 2>>"$LOG"); then
    rm -f "$partial"
    log "dump: pg_dump failed"
    return 1
  fi
  mv -f "$partial" "$file" || { log "dump: could not name the file"; return 1; }
  find "$DUMPS" -maxdepth 1 -type f -name "*.dump" -print0 | sort -z | head -z -n "-$KEEP_DUMPS" | xargs -0 -r rm -f
  expire_auth_dumps
  log "dump written: $(basename "$file")"
}

# expire_auth_dumps: of Keycloak's dumps, those older than AUTH_DUMP_DAYS by the time in their name go, then all but
# the last KEEP_DUMPS.
expire_auth_dumps() {
  local oldest path name
  oldest=$(date -u -d "$AUTH_DUMP_DAYS days ago" +%Y%m%dT%H%M%SZ)
  for path in "$AUTH_DUMPS"/*.dump; do
    [ -f "$path" ] || continue
    name=$(basename "$path")
    if [[ ! $name =~ ^[0-9]{8}T[0-9]{6}Z_ ]] || [[ ${name%%_*} < $oldest ]]; then rm -f -- "$path"; fi
  done
  find "$AUTH_DUMPS" -maxdepth 1 -type f -name "*.dump" -print0 | sort -z | head -z -n "-$KEEP_DUMPS" |
    xargs -0 -r rm -f
}

# forget REF...: removes images that are neither in the current nor in the previous release (keep).
forget() {
  local ref
  for ref in "$@"; do
    case " ${keep[*]} " in *" $ref "*) continue ;; esac
    docker image rm "$ref" >/dev/null 2>&1 || true
  done
}

# check_secrets REF...: deploy/check-secrets.sh of the checked-out commit, with these images.
check_secrets() {
  use_images "$@"
  bash "$CHECKOUT/deploy/check-secrets.sh" --dir "$SECRETS" --owner "$OWNER"
}

# --- rollback -------------------------------------------------------------------------------------------------------
# To the release before the running one: the same locks; the secrets checked with its images. The database stays the
# same, so its checksums are not checked again.
if [ "$action" = rollback ]; then
  read_state "$STATE/previous.env" || { log "no previous release"; exit 3; }
  prev_commit=$state_commit
  prev_refs=("${state_refs[@]}")
  read_state "$STATE/current.env" || { log "no current release"; exit 3; }
  cur_commit=$state_commit
  cur_refs=("${state_refs[@]}")
  log "rollback to $prev_commit"
  git_co checkout --quiet --detach "$prev_commit" || { log "checkout failed"; exit 1; }
  if ! check_secrets "${prev_refs[@]}"; then
    git_co checkout --quiet --detach "$cur_commit" || true
    log "check-secrets.sh failed; nothing changed"
    exit 1
  fi
  leaving=$cur_commit
  if activate "$prev_commit" "${prev_refs[@]}"; then
    write_state "$STATE/current.env" "$prev_commit" "${prev_refs[@]}"
    write_state "$STATE/previous.env" "$cur_commit" "${cur_refs[@]}"
    record rollback "$prev_commit" ok "${prev_refs[@]}"
    log "rolled back to $prev_commit"
    exit 0
  fi
  log "rollback failed; back to $cur_commit"
  leaving=$prev_commit
  if activate "$cur_commit" "${cur_refs[@]}"; then
    record rollback "$prev_commit" failed-back-on-current
    exit 2
  fi
  record rollback "$prev_commit" failed-way-back-broken
  log "the way back failed too: docs/betrieb.md §4.1"
  exit 3
fi

# --- deploy ---------------------------------------------------------------------------------------------------------
have_current=0
old_previous=()
if read_state "$STATE/current.env"; then
  have_current=1
  cur_commit=$state_commit
  cur_refs=("${state_refs[@]}")
  # Read before the swap: a broken file stops the run while nothing is changed yet.
  if read_state "$STATE/previous.env"; then old_previous=("${state_refs[@]}"); fi
fi
old_head=$(git_co rev-parse HEAD)
if [ "$probe" -eq 1 ]; then
  # Only the running release, so nothing of it may be new: no migration, no dump, nothing to forget.
  [ "$have_current" -eq 1 ] || { log "probe: no running release"; exit 1; }
  if [ "$new_commit" != "$cur_commit" ] || [ "${new_refs[*]}" != "${cur_refs[*]}" ]; then
    log "probe: only with the commit and the images of the running release (status)"
    exit 1
  fi
  log "probe-red: the running release again, then the way back"
fi

# fail_early: nothing swapped; the checkout goes back, and Postgres too if step 5 started a new image of it.
fail_early() {
  log "$1"
  git_co checkout --quiet --detach "$old_head" || true
  if [ "$postgres_started" -eq 1 ] && [ "$have_current" -eq 1 ] && [ "${new_refs[0]}" != "${cur_refs[0]}" ]; then
    use_images "${cur_refs[@]}"
    quiet dc up -d --wait --wait-timeout 300 --no-deps postgres || log "postgres of the running release did not come back"
  fi
  record deploy "$new_commit" failed-before-swap "${new_refs[@]}"
  exit 1
}
postgres_started=0

log "deploy $new_commit"
quiet git_co fetch --quiet origin main || fail_early "git fetch failed"
git_co merge-base --is-ancestor "$new_commit" origin/main 2>/dev/null || fail_early "commit is not on main"
# Only forward from the running release: a re-run of an older CI run on main, or a commit of a merged branch that does
# not contain the running one, would roll changes back. The way back is `rollback`, never a deploy.
if [ "$have_current" -eq 1 ] && ! git_co merge-base --is-ancestor "$cur_commit" "$new_commit" 2>/dev/null; then
  fail_early "commit does not contain the running release; back only with: release.sh rollback"
fi
[ -z "$(git_co status --porcelain --untracked-files=no)" ] || fail_early "the checkout has local changes"
git_co checkout --quiet --detach "$new_commit" || fail_early "checkout failed"

check_secrets "${new_refs[@]}" || fail_early "check-secrets.sh failed"
# Without the chain EARTHX-AUTH Keycloak would reach every public address (KLAERUNGEN B8 I13).
if defines auth && [ ! -f "$AUTH_FIREWALL" ]; then
  fail_early "the firewall of Keycloak is not set: run deploy/setup.sh first (docs/betrieb.md §4.2)"
fi

for ref in "${new_refs[@]}"; do quiet docker pull --quiet "$ref" || fail_early "pull failed: $ref"; done
pulled=(proxy)
if defines auth; then pulled+=(auth); fi
quiet dc pull --quiet "${pulled[@]}" || fail_early "pull failed: ${pulled[*]}"

postgres_started=1
quiet dc up -d --wait --wait-timeout 300 --no-deps postgres || fail_early "postgres did not become healthy (last.log)"
checksums=$(psql_value 'SHOW data_checksums') || fail_early "SHOW data_checksums failed"
if [ "$checksums" != on ]; then
  fail_early "data_checksums is '$checksums', not on: empty the volume and create it anew (adr/0042 §5.2)"
fi
log "data_checksums: on"

schema_newer=0
if [ "$have_current" -eq 1 ] && [ "$probe" -eq 0 ] && new_migration "$cur_commit" "$new_commit"; then
  schema_newer=1
  dump "$new_commit" || fail_early "no dump, no release"
fi

# M6-17a F5: Keycloak migrates its schema on the first start of a new image and never back; its database is dumped
# before, for the way back by hand (docs/betrieb.md §4.2).
expire_auth_dumps
if [ "$have_current" -eq 1 ] && [ "$probe" -eq 0 ] && defines auth; then
  old_auth=$(auth_image "$cur_commit")
  if [ -n "$old_auth" ] && [ "$old_auth" != "$(auth_image "$new_commit")" ]; then
    auth_exists=$(psql_value "SELECT count(*) FROM pg_database WHERE datname = 'keycloak'") ||
      fail_early "the databases cannot be listed"
    if [ "$auth_exists" = 1 ]; then dump "$new_commit" keycloak || fail_early "no dump of keycloak, no new image of Keycloak"; fi
  fi
fi

# M6-17a: the role and the database of Keycloak, and the role's password again after a restore (deploy/auth/db.sh).
if defines auth; then
  log "auth-db"
  quiet dc exec -T postgres bash -s <"$CHECKOUT/deploy/auth/db.sh" || fail_early "the database of Keycloak failed (last.log)"
fi
# M6-17b: the login of the role earthx_identity, and its password again after a restore (deploy/identity/db.sh); before
# the migrations, which leave the role without login.
if [ -f "$CHECKOUT/deploy/identity/db.sh" ]; then
  log "identity-db"
  quiet dc exec -T postgres bash -s <"$CHECKOUT/deploy/identity/db.sh" || fail_early "the role of identity failed (last.log)"
fi

log "pgstac-migrate, catalog-load"
quiet dc run --rm pgstac-migrate || fail_early "pgstac-migrate failed (last.log)"
quiet dc run --rm --no-deps catalog-load || fail_early "catalog-load failed (last.log)"

if [ "$probe" -eq 1 ]; then
  activate "$new_commit" "${new_refs[@]}" || true
  log "probe-red: the health check counts as red"
  if activate "$cur_commit" "${cur_refs[@]}"; then
    record probe-red "$cur_commit" back-on-current "${cur_refs[@]}"
    log "back on $cur_commit"
    exit 2
  fi
  record probe-red "$cur_commit" failed-way-back-broken "${cur_refs[@]}"
  log "the way back failed: docs/betrieb.md §4.1"
  exit 3
fi

if activate "$new_commit" "${new_refs[@]}"; then
  [ "$have_current" -eq 0 ] || write_state "$STATE/previous.env" "$cur_commit" "${cur_refs[@]}"
  write_state "$STATE/current.env" "$new_commit" "${new_refs[@]}"
  record deploy "$new_commit" ok "${new_refs[@]}"
  if [ "${#old_previous[@]}" -gt 0 ]; then
    keep=("${new_refs[@]}" "${cur_refs[@]}")
    forget "${old_previous[@]}"
  fi
  log "rolled out $new_commit"
  exit 0
fi

if [ "$have_current" -eq 0 ]; then
  record deploy "$new_commit" failed-no-way-back "${new_refs[@]}"
  log "first release failed; there is no release to return to: docs/betrieb.md §4.1"
  exit 3
fi
log "back to $cur_commit"
[ "$schema_newer" -eq 0 ] || log "schema newer than the previous release; the dump of this run is in $DUMPS"
leaving=$new_commit
if activate "$cur_commit" "${cur_refs[@]}"; then
  record deploy "$new_commit" failed-rolled-back "${new_refs[@]}"
  # The images of the red release are of no use any more.
  keep=("${cur_refs[@]}" "${old_previous[@]}")
  forget "${new_refs[@]}"
  log "back on $cur_commit"
  exit 2
fi
record deploy "$new_commit" failed-way-back-broken "${new_refs[@]}"
log "the way back failed too: docs/betrieb.md §4.1"
exit 3
