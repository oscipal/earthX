#!/usr/bin/env bash
# Rolls a release of EarthX out on the server, or back (M6-07; docs/plans/m6/m6-07-deployment.md §3.3).
#
#   release.sh deploy <commit> <postgres> <app> <search> <frontend> | rollback | status
#
# The deploy key of GitHub's workflow may run only this script (command= in authorized_keys of earthx, ForceCommand in
# the SSH drop-in of setup.sh); its words then come in SSH_ORIGINAL_COMMAND and are checked one by one, never
# evaluated. By hand: sudo -u earthx /srv/earthx/betrieb/deploy/release.sh <form>.
#
# deploy: refuses a commit that is not on main or older than the running release; takes the lock of releases and, for the whole run, the shared lock of harvest runs, backups and reboots
# exclusively; checks out <commit> from main, checks the secrets, pulls the four images by digest, starts Postgres and
# checks its data checksums, dumps the database before a new migration (keeps two), runs pgstac-migrate and
# catalog-load once, swaps the long-running services and waits for their health and for /health through the proxy.
# On a failure after the swap it returns to the release that ran before. rollback: to the release before the running
# one. status: both releases.
#
# Exit: 0 rolled out; 1 failed before the swap, nothing changed for the services; 2 failed, back on the release that
# ran before; 3 failed and no way back (or the way back failed): docs/betrieb.md §4; 4 busy (another release, or a
# harvest run or backup still held the shared lock after the wait); 64 wrong words.
#
# Never prints a value of a secret, the domain or an address.
set -euo pipefail

# The places on the server (setup.sh); a test points them elsewhere.
CHECKOUT=${EARTHX_RELEASE_CHECKOUT:-/srv/earthx/betrieb}
STATE=${EARTHX_RELEASE_STATE:-/var/lib/earthx/release}
SECRETS=${EARTHX_RELEASE_SECRETS:-/etc/earthx/secrets}
SHARED_LOCK=${EARTHX_RELEASE_SHARED_LOCK:-/run/lock/earthx.lock}
OWNER=${EARTHX_RELEASE_OWNER:-earthx}
LOCK_WAIT=${EARTHX_RELEASE_LOCK_WAIT:-1800}
HEALTH_WAIT=${EARTHX_RELEASE_HEALTH_WAIT:-120}
SETTINGS=$SECRETS/compose.env
DUMPS=$STATE/dumps
KEEP_DUMPS=2
# The services with `restart: unless-stopped` in compose.prod.yaml; backend/tests/test_deploy_release.py keeps both
# the same. --no-deps on these keeps the one-shot steps from running a second time.
LONG_RUNNING=(postgres api tiler worker harvester proxy)
IMAGES=(postgres app search frontend)
# A change under these paths between two releases is a new migration: a dump before it (adr/0042 §6.2, M5 = 2).
MIGRATIONS=backend/earthx/catalog/migrations
REQUIREMENTS=backend/requirements.txt

log() {
  printf 'release: %s\n' "$*"
  logger -t earthx-release -- "$*" 2>/dev/null || true
}
usage() {
  printf 'usage: release.sh deploy <commit> <postgres> <app> <search> <frontend> | rollback | status\n' >&2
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
[ "${#words[@]}" -gt 0 ] || usage

is_commit() { [[ $1 =~ ^[0-9a-f]{40}$ ]]; }
# is_ref NAME REF: a GHCR reference of earthx-NAME with digest; the owner is in BASH_REMATCH[1].
is_ref() { [[ $2 =~ ^ghcr\.io/([a-z0-9-]+)/earthx-$1@sha256:[0-9a-f]{64}$ ]]; }

action=${words[0]}
case $action in
  deploy)
    [ "${#words[@]}" -eq 6 ] || usage
    is_commit "${words[1]}" || usage
    owner=""
    for i in 0 1 2 3; do
      # Over SSH each image in its own place. By hand any of the four in any place: the red release of the acceptance
      # puts the frontend image where the app belongs (docs/betrieb.md §10.1, step 22; M7 = 1).
      name=${IMAGES[i]}
      [ "$by_ssh" -eq 1 ] || name="(postgres|app|search|frontend)"
      is_ref "$name" "${words[i + 2]}" || usage
      [ -z "$owner" ] || [ "$owner" = "${BASH_REMATCH[1]}" ] || usage
      owner=${BASH_REMATCH[1]}
    done
    new_commit=${words[1]}
    new_refs=("${words[@]:2:4}")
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
  local file=$1 name value i
  state_commit=""
  state_refs=("" "" "" "")
  [ -f "$file" ] || return 1
  while IFS= read -r line || [ -n "$line" ]; do
    [[ $line =~ ^([A-Z_]+)=(.*)$ ]] || continue
    name=${BASH_REMATCH[1]}
    value=${BASH_REMATCH[2]}
    if [ "$name" = EARTHX_RELEASE_COMMIT ]; then state_commit=$value; continue; fi
    for i in 0 1 2 3; do
      [ "$name" = "EARTHX_IMAGE_${IMAGES[i]^^}" ] && state_refs[i]=$value
    done
  done <"$file"
  is_commit "$state_commit" || { log "$file: no valid commit"; exit 3; }
  for i in 0 1 2 3; do
    is_ref "${IMAGES[i]}" "${state_refs[i]}" || { log "$file: no valid ${IMAGES[i]} image"; exit 3; }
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
    for i in 0 1 2 3; do printf 'EARTHX_IMAGE_%s=%s\n' "${IMAGES[i]^^}" "${refs[i]}"; done
  } >"$tmp"
  chmod 0640 "$tmp"
  mv -f "$tmp" "$file"
}

history() { printf '%s %s %s %s\n' "$(date -u +%FT%TZ)" "$1" "$2" "$3" >>"$STATE/history.log"; }

if [ "$action" = status ]; then
  for which in current previous; do
    if read_state "$STATE/$which.env"; then
      printf '%-8s %s\n' "$which" "$state_commit"
      for i in 0 1 2 3; do printf '         %s\n' "${state_refs[i]}"; done
    else
      printf '%-8s none\n' "$which"
    fi
  done
  [ -f "$STATE/current.env" ] || printf 'no release yet\n'
  exit 0
fi

# --- output and locks: held until this script ends -----------------------------------------------------------------
mkdir -p "$STATE" "$DUMPS"
# A deploy that has begun ends on its own, also when the SSH connection of the workflow breaks: hangups are ignored, and
# all output goes through tee, which keeps writing last.log when the connection is gone (-p: no stop on a closed pipe).
trap '' HUP
exec > >(tee -p "$STATE/last.log") 2>&1
exec 8>"$STATE/lock"
flock -n 8 || { log "busy: another release runs"; exit 4; }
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
  export EARTHX_IMAGE_POSTGRES=$1 EARTHX_IMAGE_APP=$2 EARTHX_IMAGE_SEARCH=$3 EARTHX_IMAGE_FRONTEND=$4
}

dc() {
  docker compose --project-directory "$CHECKOUT" -f "$CHECKOUT/docker-compose.yml" -f "$CHECKOUT/compose.prod.yaml" \
    --env-file "$SETTINGS" "$@"
}

# psql_value SQL: one value from the database, over the container's local socket (no password).
psql_value() {
  # shellcheck disable=SC2016 # expanded inside the container
  dc exec -T postgres sh -c 'psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "$1"' sh "$1"
}

git_co() { git -C "$CHECKOUT" "$@"; }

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

# activate COMMIT REF...: this release's checkout and images, the long-running services swapped, then health.
activate() {
  local commit=$1
  shift
  git_co checkout --quiet --detach "$commit" || return 1
  use_images "$@"
  log "starting ${LONG_RUNNING[*]}"
  dc up -d --wait --wait-timeout 300 --no-deps "${LONG_RUNNING[@]}" || { log "a service did not become healthy"; return 1; }
  health
}

# new_migration FROM TO: 0 when TO brings a migration or another pgstac than FROM.
new_migration() {
  local from=$1 to=$2 path
  while IFS= read -r path; do
    [[ $path == "$MIGRATIONS"/*.sql && $path != "$MIGRATIONS"/down/* ]] && return 0
  done < <(git_co diff --name-only "$from" "$to" -- "$MIGRATIONS")
  [ "$(git_co show "$from:$REQUIREMENTS" | grep -E '^pypgstac')" != "$(git_co show "$to:$REQUIREMENTS" | grep -E '^pypgstac')" ]
}

# dump COMMIT: pg_dump -Fc of the running database into dumps/, the last KEEP_DUMPS kept. Never uploaded (M6-08).
dump() {
  local commit=$1 size free file partial
  size=$(psql_value 'SELECT pg_database_size(current_database())') || { log "dump: size of the database unknown"; return 1; }
  [[ $size =~ ^[0-9]+$ ]] || { log "dump: size of the database unknown"; return 1; }
  free=$(df -B1 --output=avail "$DUMPS" | tail -n1 | tr -d ' ') || free=""
  [[ $free =~ ^[0-9]+$ ]] || { log "dump: free space unknown"; return 1; }
  if [ "$free" -lt $((size + 5 * 1024 * 1024 * 1024)) ]; then
    log "dump: not enough space (database $((size / 1048576)) MB plus 5 GB wanted, $((free / 1048576)) MB free)"
    return 1
  fi
  file="$DUMPS/$(date -u +%Y%m%dT%H%M%SZ)_$commit.dump"
  partial=$file.partial
  log "dump before the migration ($((size / 1048576)) MB of data)"
  # shellcheck disable=SC2016 # expanded inside the container
  if ! (umask 077 && dc exec -T postgres sh -c 'exec pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >"$partial"); then
    rm -f "$partial"
    log "dump: pg_dump failed"
    return 1
  fi
  mv -f "$partial" "$file"
  find "$DUMPS" -maxdepth 1 -name "*.dump" -print0 | sort -z | head -z -n "-$KEEP_DUMPS" | xargs -0 -r rm -f
  log "dump written: $(basename "$file")"
}

# forget REF...: removes images of an older release that is neither the current nor the previous one.
forget() {
  local ref
  for ref in "$@"; do
    case " ${keep[*]} " in *" $ref "*) continue ;; esac
    docker image rm "$ref" >/dev/null 2>&1 || true
  done
}

# --- rollback -------------------------------------------------------------------------------------------------------
if [ "$action" = rollback ]; then
  read_state "$STATE/previous.env" || { log "no previous release"; exit 3; }
  prev_commit=$state_commit
  prev_refs=("${state_refs[@]}")
  read_state "$STATE/current.env" || { log "no current release"; exit 3; }
  cur_commit=$state_commit
  cur_refs=("${state_refs[@]}")
  log "rollback to $prev_commit"
  if activate "$prev_commit" "${prev_refs[@]}"; then
    write_state "$STATE/current.env" "$prev_commit" "${prev_refs[@]}"
    write_state "$STATE/previous.env" "$cur_commit" "${cur_refs[@]}"
    history rollback "$prev_commit" ok
    log "rolled back to $prev_commit"
    exit 0
  fi
  log "rollback failed; back to $cur_commit"
  if activate "$cur_commit" "${cur_refs[@]}"; then history rollback "$prev_commit" failed; exit 2; fi
  history rollback "$prev_commit" broken
  log "the way back failed too: docs/betrieb.md §4"
  exit 3
fi

# --- deploy ---------------------------------------------------------------------------------------------------------
have_current=0
if read_state "$STATE/current.env"; then
  have_current=1
  cur_commit=$state_commit
  cur_refs=("${state_refs[@]}")
fi
old_head=$(git_co rev-parse HEAD)

# fail_early: nothing swapped; the checkout goes back, and Postgres too if step 5 started a new image of it.
fail_early() {
  log "$1"
  git_co checkout --quiet --detach "$old_head" || true
  if [ "$postgres_started" -eq 1 ] && [ "$have_current" -eq 1 ] && [ "${new_refs[0]}" != "${cur_refs[0]}" ]; then
    use_images "${cur_refs[@]}"
    dc up -d --wait --wait-timeout 300 --no-deps postgres || log "postgres of the running release did not come back"
  fi
  history deploy "$new_commit" "failed-before-swap"
  exit 1
}
postgres_started=0

log "deploy $new_commit"
git_co fetch --quiet origin main || fail_early "git fetch failed"
git_co merge-base --is-ancestor "$new_commit" origin/main 2>/dev/null || fail_early "commit is not on main"
# A re-run of an older CI run on main would roll an older commit out; the way back is `rollback`, never a deploy.
if [ "$have_current" -eq 1 ] && [ "$new_commit" != "$cur_commit" ] \
  && git_co merge-base --is-ancestor "$new_commit" "$cur_commit" 2>/dev/null; then
  fail_early "commit is older than the running release; back only with: release.sh rollback"
fi
[ -z "$(git_co status --porcelain --untracked-files=no)" ] || fail_early "the checkout has local changes"
git_co checkout --quiet --detach "$new_commit" || fail_early "checkout failed"

use_images "${new_refs[@]}"
bash "$CHECKOUT/deploy/check-secrets.sh" --dir "$SECRETS" --owner "$OWNER" || fail_early "check-secrets.sh failed"

for ref in "${new_refs[@]}"; do docker pull --quiet "$ref" >/dev/null || fail_early "pull failed: $ref"; done
dc pull --quiet proxy || fail_early "pull of the proxy failed"

postgres_started=1
dc up -d --wait --wait-timeout 300 --no-deps postgres || fail_early "postgres did not become healthy"
checksums=$(psql_value 'SHOW data_checksums') || fail_early "SHOW data_checksums failed"
if [ "$checksums" != on ]; then
  fail_early "data_checksums is '$checksums', not on: empty the volume and create it anew (adr/0042 §5.2)"
fi
log "data_checksums: on"

schema_newer=0
if [ "$have_current" -eq 1 ] && new_migration "$cur_commit" "$new_commit"; then
  schema_newer=1
  dump "$new_commit" || fail_early "no dump, no release"
fi

dc run --rm pgstac-migrate || fail_early "pgstac-migrate failed"
dc run --rm --no-deps catalog-load || fail_early "catalog-load failed"

if activate "$new_commit" "${new_refs[@]}"; then
  if [ "$have_current" -eq 1 ]; then
    old_previous=()
    read_state "$STATE/previous.env" && old_previous=("${state_refs[@]}")
    write_state "$STATE/previous.env" "$cur_commit" "${cur_refs[@]}"
  fi
  write_state "$STATE/current.env" "$new_commit" "${new_refs[@]}"
  history deploy "$new_commit" ok
  if [ "$have_current" -eq 1 ] && [ "${#old_previous[@]}" -gt 0 ]; then
    keep=("${new_refs[@]}" "${cur_refs[@]}")
    forget "${old_previous[@]}"
  fi
  log "rolled out $new_commit"
  exit 0
fi

if [ "$have_current" -eq 0 ]; then
  history deploy "$new_commit" "failed-no-way-back"
  log "first release failed; there is no release to return to: docs/betrieb.md §4"
  exit 3
fi
log "back to $cur_commit"
[ "$schema_newer" -eq 0 ] || log "schema newer than the previous release; the dump of this run is in $DUMPS"
if activate "$cur_commit" "${cur_refs[@]}"; then
  history deploy "$new_commit" "failed-rolled-back"
  log "back on $cur_commit"
  exit 2
fi
history deploy "$new_commit" "failed-way-back-broken"
log "the way back failed too: docs/betrieb.md §4"
exit 3
