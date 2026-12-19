#!/usr/bin/env bash
# One harvest run on the server (M6-10; docs/plans/m6/m6-10-harvest-server.md §3, docs/betrieb.md §14): the Linux
# counterpart of scripts/harvest-cycle.ps1, with the same compose services in the same order.
#
#   harvest-cycle.sh
#
# Started by earthx-harvest.timer as earthx (in the group docker), from the checkout of the operation, so the version
# of the running release runs; it works in the harvest clone only, never in the operation's. The run takes its base
# from the commit of the running release (EARTHX_RELEASE_COMMIT in current.env, R1), so the code of the images and
# the rule files of the clone are the same. It never starts the platform and never builds an image: every step is
# `compose run --rm --no-deps` with the images of the release. After the step Lizenzen the steps read the licences of
# the clone (R2), as the local run reads them from its rebuilt images.
#
# Locks: its own (lauf.lock beside the outputs) against a second run; the shared /run/lock/earthx.lock held shared,
# so no deploy or reboot runs into it while a backup may (N4 = 1). Heartbeat `harvest` (start, ok, fail; M6-09).
# Everything the steps print goes to /var/lib/earthx/ausgaben/<day>_<time>/, never into the repository except
# through the commits of the run. The journal gets the lines of the run only, with addresses and long hex removed.
# A run that ends with exit 0 leaves the empty file `fertig` there; harvest-prune.sh (M6-22) removes folders after the
# deadline and keeps the newest one with it.
#
# Git path (M6-10 PR 2, plan §7; the rules of M5-67): the run closes own pull requests of earlier runs that no run can
# finish, pushes its branch harvest/<day>-<HHMM> with the token of its GitHub App, opens a pull request with the
# changes in licenses/ listed (R8), lets go of the shared lock, waits up to 90 minutes for the required checks and
# merges with a merge commit only when all are green. After an error before the pull request a draft "(failed)" holds
# the files of the run; nothing is merged. Without the App (client ID in compose.env, key S8) no run starts.
#
# Immediate stop (M6-31, docs/betrieb.md §16): while /var/lib/earthx/stopp/harvest is there (`earthx-harvest stop`), the
# run starts no step. It looks after the locks and before and after every step; a step the stop ended exits with 76.
# The run then commits and pushes nothing, drops the half files of its steps in the clone and ends with GESTOPPT.
#
# Exit 0: done (also with nothing new); 1: failed; 2: wrong arguments; 4: a lock stayed held; 5: stopped.
set -euo pipefail
# The trap on ERR also in functions, so an unexpected error names its line (ERR_LINE).
set -o errtrace

CLONE=${EARTHX_HARVEST_CLONE:-/srv/earthx/harvest}
OPERATION=${EARTHX_OPERATION_CLONE:-/srv/earthx/betrieb}
SETTINGS=${EARTHX_SETTINGS:-/etc/earthx/secrets/compose.env}
# For redact: an IPv6 address, written out (8 groups) or shortened with ::, and the domain as a pattern, read once;
# only a name of letters, digits, dots and hyphens.
IPV6='([0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}|([0-9A-Fa-f]{1,4}:)+:([0-9A-Fa-f]{1,4}(:[0-9A-Fa-f]{1,4})*)?|::[0-9A-Fa-f]{1,4}(:[0-9A-Fa-f]{1,4})*'
DOMAIN_RE=""
if [ -r "$SETTINGS" ]; then
  DOMAIN_RE=$(tr -d '\r' <"$SETTINGS" | sed -E -n "s/^EARTHX_DOMAIN=([\"']?)([A-Za-z0-9.-]+)\\1\$/\\2/p" | tail -n1 \
    | sed 's/\./\\./g')
fi
RELEASE=${EARTHX_RELEASE_STATE:-/var/lib/earthx/release/current.env}
OUT_ROOT=${EARTHX_HARVEST_OUT:-/var/lib/earthx/ausgaben}
LOCK=${EARTHX_LOCK:-/run/lock/earthx.lock}
# R4 = 1: as long as the backup waits for a deploy or a reboot.
LOCK_WAIT=${EARTHX_HARVEST_LOCK_WAIT:-7200}
# The exit code of `harvest` for a pause on purpose (EXIT_PAUSED in backend/earthx/discovery/harvest.py): a success.
PAUSE_CODE=75
# The exit code of `harvest` for a run the breaker or a resting host stopped (EXIT_RESTING, QS-4): a pause without report.
RESTING_CODE=77
# The exit code of a step the stop ended (EXIT_STOPPED in backend/earthx/discovery/source_gateway.py), and the file.
STOPPED_CODE=76
STOP_FILE=${EARTHX_HARVEST_STOP:-/var/lib/earthx/stopp/harvest}
# The author of the commits of a run: no person, no address of ours, no identifier of the App.
GIT_NAME="EarthX harvest run"
GIT_EMAIL=harvest-run@earthx.invalid
# The API of GitHub, the key of the App (S8) and how long the run waits for the checks (M5-67: 90 minutes).
API=${EARTHX_GITHUB_API:-"https://api.github.com"}
APP_KEY=${EARTHX_HARVEST_APP_KEY:-/etc/earthx/secrets/github-app/private_key.pem}
CHECK_MINUTES=${EARTHX_HARVEST_CHECK_MINUTES:-90}
CHECK_INTERVAL=${EARTHX_HARVEST_CHECK_INTERVAL:-30}
# The text of a pull request: GitHub refuses more than 65536 characters, so whole lines up to TEXT_BYTES; of the
# changes in licenses/ at most LICENCE_LINES lines.
TEXT_BYTES=${EARTHX_HARVEST_TEXT_BYTES:-60000}
LICENCE_LINES=${EARTHX_HARVEST_LICENCE_LINES:-200}
# The required checks of main: the four of ci.yml, as harvest-cycle.ps1 names them, and the one of harvest-paths.yml.
REQUIRED_CHECKS=(
  'Backend — lint and tests'
  'Frontend — lint, types and tests'
  'Module boundaries (import-linter)'
  'Compose topology'
  'Harvest data paths'
)

usage() { sed -n '5p' "$0" | sed 's/^# *//' >&2; exit 2; }

LOG=""
RUN_DIR=""
LAST_OUTPUT=""
STEP=Start
BRANCH=""
# The day and time of the run in the title of its pull request, as harvest-cycle.ps1 has it.
LABEL=""
BASE=""
STAMP=""
# The arguments of the summary after its service; the summary runs at the end, or once after an error.
SUMMARY=()
SUMMARY_DONE=0
# Options of `compose run` that later steps share: the owner of the clone, the folder of the run, the licences.
AS_OWNER=()
RUN_MOUNT=()
LICENCES=()
STARTED=0
MESSAGE=""
TAKT_NOTE=""
ERROR=""
ERR_LINE=""
# own: a run is going on (no heartbeat, that run sends its own); shared: a deploy or reboot held the shared lock.
BUSY=""
STOPPED=0
# 1 once the immediate stop ended the run (exit 5); 1 while finish runs.
HALTED=0
FINISHING=0
# The Git path: the client ID of the App, owner/name of the repository, the login of the App, the token and its age,
# the answers of the API (in a private folder, never logged), the pull request and the commit it was opened with.
APP_CLIENT=""
REPO_PATH=""
BOT=""
AUTH=""
GH_AUTH=""
GH_AUTH_AT=0
PRIVATE=""
API_OUT=""
API_BODY=""
API_STATUS=""
STATE=""
FAILED=""
PR=""
PUSHED=0

# Addresses (IPv4 and IPv6), the domain, host names and long hex (hashes, identifiers) out of a line that goes to
# the journal or a heartbeat. The domain is the value of EARTHX_DOMAIN, whatever its ending (M6-16 E9).
redact() {
  local rules=(-e 's#[A-Za-z][A-Za-z0-9+.-]*://[^[:space:]"]*#<url>#g' -e 's/[0-9A-Fa-f]{16,}/<hex>/g'
    -e 's/\b[0-9]{1,3}(\.[0-9]{1,3}){3}\b/<ip>/g' -e "s/$IPV6/<ip>/g")
  [ -z "$DOMAIN_RE" ] || rules+=(-e "s/$DOMAIN_RE/<domain>/gI")
  rules+=(-e 's/\b[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.(com|org|net|int|gov|edu|eu|de|at|ch|fr|it|nl|be|dk|se|no|fi|es|pl|uk|io|invalid)\b/<host>/g')
  sed -E "${rules[@]}"
}

say() {
  local line
  line=$(printf '%s' "$*" | redact)
  printf '%s\n' "$line"
  if [ -n "$LOG" ]; then printf '%s\n' "$line" >>"$LOG"; fi
}

# throw MESSAGE: ends the run as an error of the current step; the trap on EXIT does the rest.
throw() {
  ERROR=$1
  exit 1
}

# busy own|shared MESSAGE: a lock stayed held; exit 4, which the unit counts as a success.
busy() {
  BUSY=$1
  ERROR=$2
  exit 4
}

# halt_if_stopped: ends the run with exit 5 while the stop is set (any entry at its path, a dangling link too); not
# once the run is ending (finish), whose own steps touch no source.
halt_if_stopped() {
  if [ "$FINISHING" -eq 0 ] && { [ -e "$STOP_FILE" ] || [ -L "$STOP_FILE" ]; }; then
    HALTED=1
    exit 5
  fi
}

# step LABEL CAPTURE CMD...: runs CMD with its output into the log of the run (and into CAPTURE, if not empty), keeps
# it for `reason`, and sets CODE to its exit code. Only exit codes decide whether a step failed. No step starts while
# the stop is set; one the stop ended (exit 76), or one after which it is set, ends the run as stopped.
step() {
  local label=$1 capture=$2
  shift 2
  halt_if_stopped
  printf '== %s\n' "$label" >>"$LOG"
  if "$@" >"$LAST_OUTPUT" 2>&1; then CODE=0; else CODE=$?; fi
  cat "$LAST_OUTPUT" >>"$LOG"
  if [ -n "$capture" ]; then cp "$LAST_OUTPUT" "$capture"; fi
  if [ "$CODE" -eq "$STOPPED_CODE" ]; then
    HALTED=1
    exit 5
  fi
  halt_if_stopped
}

# lines CMD...: the standard output of CMD as its non-empty lines; returns the exit code of CMD. It runs in a command
# substitution, where an exit ends only that: its callers look at the stop before and after.
lines() {
  local out code
  printf '== %s\n' "$*" >>"$LOG"
  if out=$("$@" 2>>"$LOG"); then code=0; else code=$?; fi
  printf '%s\n' "$out" | sed '/^[[:space:]]*$/d'
  return "$code"
}

# The line of the last step that says why it failed: the last line naming a failure, else the last line; containers
# print JSON lines, a plain line wins. Without addresses or long hex.
reason() {
  local plain pick
  plain=$(sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e '/^$/d' "$LAST_OUTPUT" | grep -v '^{' || true)
  [ -n "$plain" ] || plain=$(sed -e '/^[[:space:]]*$/d' "$LAST_OUTPUT")
  [ -n "$plain" ] || return 0
  pick=$(grep -iE '\bfailed\b|traceback|exception' <<<"$plain" | tail -n1 || true)
  [ -n "$pick" ] || pick=$(grep -iE '\b(error|fehler|denied|refused|fatal|invalid|cannot|unable)\b' <<<"$plain" | tail -n1 || true)
  [ -n "$pick" ] || pick=$(tail -n1 <<<"$plain")
  printf ' Grund: %s' "$(printf '%s' "${pick:0:240}" | redact)"
}

# git in the harvest clone, without background maintenance, which would inherit the locks and hold them past the
# end of the run (as in release.sh).
g() { git -C "$CLONE" -c gc.auto=0 -c maintenance.auto=false -c user.name="$GIT_NAME" -c user.email="$GIT_EMAIL" "$@" 8<&- 9<&-; }

# shellcheck disable=SC2317 # called through step and lines, which shellcheck 0.9 does not follow
# Compose of the server (docs/betrieb.md, `dc`) with the harvest clone as the project directory: the same project
# (name: earthx in compose.prod.yaml), the settings and the images of the running release.
dc() {
  docker compose --project-directory "$CLONE" -f "$CLONE/docker-compose.yml" -f "$CLONE/compose.prod.yaml" \
    --env-file "$SETTINGS" --env-file "$RELEASE" --progress quiet "$@" 8<&- 9<&-
}

heartbeat() { earthx-heartbeat harvest "$@" >>"${LOG:-/dev/null}" 2>&1 8<&- 9<&- || say "Herzschlag $1 nicht gesendet."; }

# release_commit: EARTHX_RELEASE_COMMIT of current.env, read as text (never sourced), as release.sh writes it.
release_commit() {
  sed -n 's/^EARTHX_RELEASE_COMMIT=\([0-9a-f]\{40\}\)$/\1/p' "$RELEASE" | tail -n1
}

commit() {
  local message=$1
  shift
  g add -- "$@" >>"$LOG" 2>&1
  if [ -n "$(g diff --cached --name-only)" ]; then
    g commit -q -m "$message" >>"$LOG" 2>&1 || throw "Git: Commit gescheitert ($message)."
  fi
}

# branch_taken NAME: whether a branch of this name exists in the clone or on origin.
branch_taken() {
  g rev-parse --verify --quiet "refs/heads/$1" >/dev/null || g ls-remote --exit-code --heads origin "$1" >/dev/null 2>&1
}

# --- Git path (M6-10 PR 2; plan §7) ------------------------------------------------------------------------------
# The GitHub App of the harvest run: a JWT signed with its key (S8) gets a token for this repository only, with
# contents and pull_requests to write, valid 1 h. Neither the token, the JWT nor the client ID goes on a command line
# or into a log: curl reads header and address from stdin, git gets the token from a credential helper for github.com
# only that reads the environment of its own process. The name of the repository and the login of the App, both
# public, appear as arguments of jq. The answers of the API stay in a private file of the run and go nowhere else.

# api METHOD PATH [BODY_FILE]: the answer into $API_OUT, the HTTP status into API_STATUS; with the JWT or the token
# in AUTH.
api() {
  local method=$1 path=$2 body=${3:-}
  API_STATUS=$(
    {
      printf 'url = "%s%s"\n' "$API" "$path"
      printf 'header = "Authorization: Bearer %s"\n' "$AUTH"
      printf 'header = "Accept: application/vnd.github+json"\n'
      printf 'header = "X-GitHub-Api-Version: 2022-11-28"\n'
      printf 'request = "%s"\n' "$method"
      if [ -n "$body" ]; then
        printf 'header = "Content-Type: application/json"\n'
        printf 'data-binary = "@%s"\n' "$body"
      fi
    } | curl -sS --max-time 60 -o "$API_OUT" -w '%{http_code}' -K - 2>>"$LOG" 8<&- 9<&-
  ) || API_STATUS=000
}

b64url() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }

# app_jwt: AUTH = a JWT of the App, 9 minutes valid (GitHub allows 10), issued a minute back against clock skew.
app_jwt() {
  local now header payload signature
  now=$(date +%s)
  header=$(printf '{"alg":"RS256","typ":"JWT"}' | b64url)
  payload=$(printf '{"iat":%s,"exp":%s,"iss":"%s"}' "$((now - 60))" "$((now + 540))" "$APP_CLIENT" | b64url)
  signature=$(printf '%s.%s' "$header" "$payload" | openssl dgst -sha256 -binary -sign "$APP_KEY" 2>>"$LOG" | b64url) \
    || throw "Git: der Schluessel der App laesst sich nicht nutzen."
  AUTH=$header.$payload.$signature
}

# app_token sets AUTH to the token of the installation and renews it when it is older than 45 minutes.
app_token() {
  local now installation
  now=$(date +%s)
  if [ -n "$GH_AUTH" ] && [ $((now - GH_AUTH_AT)) -lt 2700 ]; then
    AUTH=$GH_AUTH
    return 0
  fi
  app_jwt
  if [ -z "$BOT" ]; then
    api GET /app
    [ "$API_STATUS" = 200 ] || throw "Git: die App laesst sich nicht anmelden (HTTP $API_STATUS)."
    BOT="$(jq -r '.slug // empty' "$API_OUT")[bot]"
  fi
  api GET "/repos/$REPO_PATH/installation"
  [ "$API_STATUS" = 200 ] || throw "Git: die App ist fuer dieses Repo nicht installiert (HTTP $API_STATUS)."
  installation=$(jq -r '.id // empty' "$API_OUT")
  [[ $installation =~ ^[0-9]+$ ]] || throw 'Git: Antwort zur Installation der App unlesbar.'
  jq -n --arg repo "${REPO_PATH#*/}" \
    '{repositories: [$repo], permissions: {contents: "write", pull_requests: "write"}}' >"$API_BODY"
  api POST "/app/installations/$installation/access_tokens" "$API_BODY"
  [ "$API_STATUS" = 201 ] || throw "Git: kein Token der App (HTTP $API_STATUS)."
  GH_AUTH=$(jq -r '.token // empty' "$API_OUT")
  : >"$API_OUT"
  [ -n "$GH_AUTH" ] || throw 'Git: Antwort mit dem Token unlesbar.'
  GH_AUTH_AT=$now
  AUTH=$GH_AUTH
}

# push: the branch to origin with the token of the App, which only the helper's environment holds. The helper answers
# for https://github.com only; the empty helper before it drops every other, so no other host gets the token.
push() {
  app_token
  (
    export EARTHX_GIT_AUTH=$GH_AUTH
    # shellcheck disable=SC2016 # expanded by the helper's shell, not here
    g -c credential.helper= \
      -c 'credential.https://github.com/.helper=!f() { test "$1" = get && printf "%s=%s\n" username x-access-token password "$EARTHX_GIT_AUTH"; }; f' \
      push -q origin "$BRANCH"
  ) >>"$LOG" 2>&1
}

# check_state SHA: STATE = pass, pending or fail for the required checks of SHA; FAILED = the names that failed
# (not cancelled or skipped), as Get-CheckState in harvest-cycle.ps1. Only a success counts, and only runs of GitHub
# Actions (another app could name a check alike). A refusal of the API (401, 403, 404) is "unreadable": waiting would
# not change it. R12 = 2 expects the check runs of the public repository to be readable; R12 = 1 is the way back.
check_state() {
  local name conclusion line
  STATE=pass
  FAILED=""
  app_token
  api GET "/repos/$REPO_PATH/commits/$1/check-runs?per_page=100"
  case $API_STATUS in
    200) ;;
    401 | 403 | 404)
      STATE=unreadable
      return 0
      ;;
    *)
      STATE=pending
      return 0
      ;;
  esac
  for name in "${REQUIRED_CHECKS[@]}"; do
    conclusion=$(jq -r --arg name "$name" \
      '[.check_runs[] | select(.name == $name and .app.slug == "github-actions") | if .status == "completed" then .conclusion else "pending" end] | .[]' \
      "$API_OUT" 2>>"$LOG") || conclusion=pending
    if [ -z "$conclusion" ]; then
      [ "$STATE" = fail ] || STATE=pending
      continue
    fi
    while read -r line; do
      case $line in
        success) ;;
        pending) [ "$STATE" = fail ] || STATE=pending ;;
        failure | timed_out | startup_failure | action_required)
          STATE=fail
          FAILED+="${FAILED:+, }${name//—/-}"
          ;;
        *) STATE=fail ;;
      esac
    done <<<"$conclusion"
  done
}

# close_earlier: own pull requests of earlier runs that no run can finish, as Close-EarlierRuns in harvest-cycle.ps1:
# a draft of a failed run, or one with a failed required check. Each gets a comment, is closed, its branch deleted.
# Only pull requests of the App on its own branches harvest/<day>…, titled "Harvest run …". Nothing here stops a run.
close_earlier() {
  local number ref sha draft title why closed=()
  app_token
  api GET "/repos/$REPO_PATH/pulls?state=open&per_page=100"
  if [ "$API_STATUS" != 200 ]; then
    say "Fruehere Laeufe: Liste der PRs nicht lesbar (HTTP $API_STATUS)."
    return 0
  fi
  if ! jq -r --arg bot "$BOT" --arg repo "$REPO_PATH" '.[]
    | select(.user.login == $bot and .head.repo.full_name == $repo
        and (.head.ref | test("^harvest/[0-9]{4}-[0-9]{2}-[0-9]{2}(-[0-9]+)*$")) and (.title | startswith("Harvest run ")))
    | [.number, .head.ref, .head.sha, .draft, .title] | @tsv' "$API_OUT" >"$PRIVATE/earlier.tsv" 2>>"$LOG"; then
    say 'Fruehere Laeufe: Liste der PRs nicht lesbar.'
    return 0
  fi
  while IFS=$'\t' read -r number ref sha draft title; do
    [[ $number =~ ^[0-9]+$ && $sha =~ ^[0-9a-f]{40}$ ]] || continue
    why=""
    if [ "$draft" = true ] && [[ $title == *'(failed)' ]]; then
      why='Dieser Lauf ist gescheitert.'
    else
      check_state "$sha"
      if [ "$STATE" = fail ] && [ -n "$FAILED" ]; then why="Pflicht-Check rot: $FAILED."; fi
    fi
    [ -n "$why" ] || continue
    jq -n --arg body "Geschlossen vom naechsten Harvest-Lauf. $why Ein neuer Lauf macht die Dateien aus dem aktuellen main neu; dieser PR wird nicht mehr gebraucht. Der Branch wird geloescht." \
      '{body: $body}' >"$API_BODY"
    api POST "/repos/$REPO_PATH/issues/$number/comments" "$API_BODY"
    printf '{"state":"closed"}' >"$API_BODY"
    api PATCH "/repos/$REPO_PATH/pulls/$number" "$API_BODY"
    [ "$API_STATUS" = 200 ] || continue
    closed+=("$number")
    api DELETE "/repos/$REPO_PATH/git/refs/heads/$ref"
  done <"$PRIVATE/earlier.tsv"
  if [ "${#closed[@]}" -gt 0 ]; then
    say "PRs frueherer Laeufe geschlossen (gescheitert oder Pflicht-Check rot): $(IFS=,; printf '%s' "${closed[*]}" | sed 's/,/, /g')."
  fi
}

# licence_changes: every line the run adds to or removes from backend/catalog/licenses/, for the text of the pull
# request (R8 = 1, Otto: so that he sees them); the check "Harvest data paths" refuses everything but new lines. At
# most LICENCE_LINES lines and a count of the rest: a rewritten file would pass the limit of GitHub for the text.
licence_changes() {
  local diff
  diff=$(g diff -U0 --no-color --no-ext-diff "$BASE" "$BRANCH" -- backend/catalog/licenses) || return 0
  [ -n "$diff" ] || return 0
  # shellcheck disable=SC2016 # backticks of Markdown
  printf '\n## Änderungen in `licenses/` (M6-10, R8)\n\n'
  awk -v max="$LICENCE_LINES" '
    /^--- a\// { file = substr($0, 7) }
    /^\+\+\+ b\// { file = substr($0, 7) }
    /^(---|\+\+\+) / { sub(/^backend\/catalog\/licenses\//, "", file); next }
    /^[+-]/ {
      line = substr($0, 2)
      if (line ~ /^[[:space:]]*(#|$)/) next
      gsub(/`/, "\047", line)
      if (length(line) > 160) line = substr(line, 1, 157) "..."
      if (++n > max) next
      printf "- `%s` %s `%s`\n", file, (substr($0, 1, 1) == "+" ? "neu:" : "entfernt:"), line
    }
    END { if (n > max) printf "- ... und %d weitere Zeilen; alle im Diff des PR unter `backend/catalog/licenses/`.\n", n - max }
  ' <<<"$diff"
}

# open_pr TITLE DRAFT: a pull request of BRANCH with pr-body.md and the changes in licenses/; PR = its number.
open_pr() {
  local title=$1 draft=$2
  # GitHub takes at most 65536 characters; whole lines up to TEXT_BYTES, then a note.
  { cat "$RUN_DIR/pr-body.md" 2>/dev/null; licence_changes; } | LC_ALL=C awk -v max="$TEXT_BYTES" '
    { n += length($0) + 1; if (n > max) { cut = 1; exit } print }
    END { if (cut) print "\n... gekuerzt; der ganze Text steht in pr-body.md im Ordner des Laufs auf dem Server." }
  ' >"$RUN_DIR/pr-text.md"
  app_token
  jq -n --arg title "$title" --arg head "$BRANCH" --rawfile body "$RUN_DIR/pr-text.md" --argjson draft "$draft" \
    '{title: $title, head: $head, base: "main", body: $body, draft: $draft}' >"$API_BODY"
  api POST "/repos/$REPO_PATH/pulls" "$API_BODY"
  [ "$API_STATUS" = 201 ] || return 1
  PR=$(jq -r '.number // empty' "$API_OUT")
  [[ $PR =~ ^[0-9]+$ ]]
}

# The end of every run, from the trap on EXIT: heartbeat, error files, back to the base, the last line.
# shellcheck disable=SC2317 # called by the trap
finish() {
  local code=$? text
  trap - EXIT
  set +e
  FINISHING=1
  # A trap on a signal runs inside the redirection of the step it interrupted: back to the journal.
  exec 1>&6 2>&7
  if [ "$code" -eq 0 ]; then
    # The mark of a finished run for harvest-prune.sh (M6-22): the newest folder with it is never removed.
    if [ -n "$RUN_DIR" ]; then : >"$RUN_DIR/fertig"; fi
    [ "$STARTED" -eq 0 ] || heartbeat ok
  elif [ "$code" -eq 5 ] && [ "$HALTED" -eq 1 ]; then
    # F2 = 1 (M6-31): no commit, no push, no pull request; the half files of the steps go, the next run makes them anew.
    MESSAGE="GESTOPPT: Sofortstopp gesetzt, Lauf in $STEP beendet (earthx-harvest status)."
    if [ -n "$BRANCH" ] && [ "$PUSHED" -eq 0 ]; then
      g reset -q --hard >>"$LOG" 2>&1
      g clean -fdq -- backend/catalog docs/harvest >>"$LOG" 2>&1
    fi
    if [ -n "$RUN_DIR" ]; then
      printf 'GESTOPPT in %s, Lauf %s\n' "$STEP" "$STAMP" >"$RUN_DIR/herzschlag.txt"
      heartbeat fail --body "$RUN_DIR/herzschlag.txt"
    fi
  elif [ "$code" -eq 4 ] && [ -n "$BUSY" ]; then
    MESSAGE="BELEGT: $ERROR"
    if [ "$BUSY" = shared ]; then
      printf 'BELEGT in %s, Lauf %s\n' "$STEP" "$STAMP" >"$RUN_DIR/herzschlag.txt"
      heartbeat fail --body "$RUN_DIR/herzschlag.txt"
    fi
  else
    # An unexpected command that ended with 4 or 5 is an error, not a busy lock or a stop the unit counts as a success.
    if [ "$code" -eq 4 ] || [ "$code" -eq 5 ]; then code=1; fi
    text=${ERROR:-"unerwarteter Fehler in Zeile ${ERR_LINE:-?}"}
    [[ $text =~ ^[A-Za-z]+: ]] || text="$STEP: $text"
    MESSAGE="FEHLER in $text"
    if [ -z "$RUN_DIR" ]; then
      heartbeat fail
    else
      MESSAGE+=" Details: $RUN_DIR"
      printf '%s\n' "$text" | redact >"$RUN_DIR/lauf-fehler.txt"
      # Stopped by systemd (time out, stop): no new container, no commit and no push, the stop allows no more. After
      # the pull request (steps PR, Checks, Merge) it stays as it is; the next run closes it if no run can finish it.
      if [ -n "$BRANCH" ] && [ "$STOPPED" -eq 0 ] && [ "$PUSHED" -eq 0 ]; then
        # F10 = 1 (M5-67): the files of the run once, on the branch, in a draft pull request; nothing is merged.
        if [ "${#SUMMARY[@]}" -gt 0 ] && [ "$SUMMARY_DONE" -eq 0 ]; then
          step 'summary after error' '' dc run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" "${LICENCES[@]}" \
            "${SUMMARY[@]}"
        fi
        (commit "Add the files of the failed harvest run ${STAMP%_*}" docs/harvest backend/catalog/approvals \
          backend/catalog/licenses backend/catalog/candidates backend/catalog/source_candidates)
        if [ "$(g rev-list --count "$BASE..$BRANCH" 2>/dev/null)" != 0 ] && [ -n "$REPO_PATH" ]; then
          if (push) && PUSHED=1 && (open_pr "Harvest run $LABEL (failed)" true); then
            MESSAGE+=" Branch $BRANCH mit Draft-PR."
          elif [ "$PUSHED" -eq 1 ]; then
            MESSAGE+=" Branch $BRANCH liegt ohne PR da."
          fi
        fi
      fi
      printf 'FEHLER in %s (Exit %s), Lauf %s\n' "${text%%:*}" "$code" "$STAMP" >"$RUN_DIR/herzschlag.txt"
      heartbeat fail --body "$RUN_DIR/herzschlag.txt"
    fi
  fi
  # Back to the base, so the next run finds a clean clone. A pushed branch lives on origin and goes here, an empty one
  # too; one with commits that never left the clone stays.
  if [ -n "$BASE" ] && g switch -q --detach "$BASE" >>"${LOG:-/dev/null}" 2>&1; then
    if [ -n "$BRANCH" ]; then
      if [ "$PUSHED" -eq 1 ] || [ "$(g rev-list --count "$BASE..$BRANCH" 2>/dev/null)" = 0 ]; then
        g branch -q -D "$BRANCH" >>"${LOG:-/dev/null}" 2>&1
      elif [ "$code" -ne 0 ]; then
        MESSAGE+=" Branch $BRANCH liegt lokal."
      fi
    fi
  elif [ -n "$BASE" ]; then
    MESSAGE+=" Der Klon bleibt auf ${BRANCH:-seinem Stand} (docs/betrieb.md §14)."
  fi
  if [ -n "$LAST_OUTPUT" ]; then rm -f "$LAST_OUTPUT"; fi
  if [ -n "$PRIVATE" ]; then rm -rf "$PRIVATE"; fi
  if [ -n "$MESSAGE" ]; then say "$MESSAGE$TAKT_NOTE"; fi
  exit "$code"
}

main() {
  [ "$#" -eq 0 ] || usage
  exec 6>&1 7>&2
  trap 'ERR_LINE=$LINENO' ERR
  trap finish EXIT
  trap 'STOPPED=1; ERROR="Abbruch durch ein Signal (Stopp oder Zeitlimit der Unit)."; exit 143' TERM INT
  local day code line source new files out tool trial=0 ahead
  local -a sources=() listing=() harvested=() resting=() registers=() kept=() check=() display=() propose=() decide=()

  # --- locks ------------------------------------------------------------------------------------------------------
  [ -d "$OUT_ROOT" ] || throw "Start: Ordner der Ausgaben $OUT_ROOT fehlt (setup.sh)."
  exec 8>>"$OUT_ROOT/lauf.lock"
  flock -n 8 || busy own "Ein Lauf laeuft schon."
  day=$(date -u +%F)
  STAMP=$(date -u +%F_%H%M)
  # A second run in the same minute (after a quick error) gets its own folder, so no file mixes two runs.
  local stamp=$STAMP n=2
  while [ -e "$OUT_ROOT/$STAMP" ]; do
    STAMP=$stamp-$n
    n=$((n + 1))
  done
  RUN_DIR=$OUT_ROOT/$STAMP
  # The run of the guard against the pattern of a scan (M6-30 §2.9): compose hands it to every step.
  export EARTHX_HARVEST_RUN=$STAMP
  mkdir -p "$RUN_DIR"
  LOG=$RUN_DIR/protokoll.txt
  LAST_OUTPUT=$(mktemp)
  say "Harvest-Lauf $STAMP, Ausgaben in $RUN_DIR"
  STEP=Sperre
  [ -f "$LOCK" ] || throw "Sperre: $LOCK fehlt (setup.sh, tmpfiles)."
  exec 9<"$LOCK"
  flock -s -w "$LOCK_WAIT" 9 || busy shared "Ein Deploy oder Neustart haelt $LOCK seit ${LOCK_WAIT}s."
  STARTED=1
  heartbeat start

  # --- checks -----------------------------------------------------------------------------------------------------
  STEP=Pruefen
  halt_if_stopped
  for tool in git docker flock earthx-heartbeat curl jq openssl; do
    command -v "$tool" >/dev/null || throw "Pruefen: $tool fehlt (setup.sh)."
  done
  [ -d "$CLONE/.git" ] || throw "Pruefen: $CLONE ist kein Klon."
  if [ -d "$OPERATION" ] && [ "$(cd "$CLONE" && pwd -P)" = "$(cd "$OPERATION" && pwd -P)" ]; then
    throw "Pruefen: $CLONE ist der Klon des Betriebs; der Lauf wechselt Branches und laeuft nur im Klon harvest."
  fi
  out=$(g status --porcelain) || throw "Pruefen: git status im Klon gescheitert."
  [ -z "$out" ] || throw "Pruefen: Im Klon sind ungesicherte Aenderungen."
  [ -f "$SETTINGS" ] || throw "Pruefen: Einstellungen $SETTINGS fehlen (docs/betrieb.md §9)."
  [ -f "$RELEASE" ] || throw "Pruefen: kein Release ($RELEASE fehlt); erst deployen (M6-07)."
  # The Git path: without its App no run starts, so nothing is harvested before the go-live (docs/betrieb.md §10.5).
  # Read as check-secrets.sh reads it: a CR at the end and one pair of quotes around the value do not count.
  APP_CLIENT=$(tr -d '\r' <"$SETTINGS" | sed -E -n "s/^EARTHX_HARVEST_APP_CLIENT_ID=([\"']?)([A-Za-z0-9.]*)\\1\$/\\2/p" | tail -n1)
  if [ -z "$APP_CLIENT" ] || [ ! -s "$APP_KEY" ]; then
    throw "Pruefen: die GitHub-App des Laufs ist nicht eingerichtet (docs/betrieb.md §10.5)."
  fi
  [ -r "$APP_KEY" ] || throw 'Pruefen: der Schluessel der App ist nicht lesbar (S8).'
  # owner/name from the address of origin as it is configured; https only, the token goes over https.
  out=$(g config --get remote.origin.url) || throw 'Pruefen: der Klon hat kein origin.'
  REPO_PATH=$(sed -E -n 's#^https:[/][/]github[.]com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)$#\1#p' <<<"$out")
  REPO_PATH=${REPO_PATH%.git}
  [[ $REPO_PATH =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || throw 'Pruefen: origin ist kein Repo auf GitHub (https).'
  PRIVATE=$(mktemp -d)
  API_OUT=$PRIVATE/answer.json
  API_BODY=$PRIVATE/request.json
  BASE=$(release_commit)
  [ -n "$BASE" ] || throw "Pruefen: $RELEASE nennt keinen Commit."
  step 'git fetch' '' g fetch -q origin main
  [ "$CODE" -eq 0 ] || throw "Pruefen: main laesst sich nicht holen.$(reason)"
  if ! g merge-base --is-ancestor "$BASE" FETCH_HEAD >>"$LOG" 2>&1; then
    BASE=""
    throw "Pruefen: der Commit des Release liegt nicht auf main."
  fi
  step 'switch to the release' '' g switch -q --detach "$BASE"
  [ "$CODE" -eq 0 ] || throw "Pruefen: der Commit des Release laesst sich nicht auschecken.$(reason)"

  STEP=Plattform
  step 'compose ps' '' dc ps --status running --quiet postgres
  [ "$CODE" -eq 0 ] || throw "Plattform: docker compose ps gescheitert.$(reason)"
  grep -qE '^[0-9a-f]{12,}$' "$LAST_OUTPUT" || throw "Plattform: postgres laeuft nicht."
  # Writing steps run as the owner of the clone, as harvest-cycle.ps1 does on Linux; root-owned files would stop the
  # next git switch. The folder of the run is /lauf in the container, not /run as in harvest-cycle.ps1: on the server
  # every step mounts /run/secrets/pgpass, and Docker would make that mount point as root in the folder of the run.
  AS_OWNER=(--user "$(id -u):$(id -g)")
  RUN_MOUNT=(-v "$RUN_DIR:/lauf")

  STEP=Takt
  say 'Takt: Health-Check und faellige materialize ...'
  step takt "$RUN_DIR/takt.txt" dc run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" 'harvest-tick' --json /lauf/takt.json
  code=$CODE
  line=$(grep '^schedule:' "$LAST_OUTPUT" | tail -n1 || true)
  if [ -n "$line" ]; then say "Takt: $line"; fi
  if [ "$code" -ne 0 ]; then
    printf 'Der Takt endete mit Fehler (Exit-Code %s).%s\n' "$code" "$(reason)" >"$RUN_DIR/takt-fehler.txt"
    TAKT_NOTE=' Takt mit Fehler (takt.txt).'
    say "Takt mit Fehler (Exit-Code $code), der Lauf geht weiter.$(reason)"
  fi

  STEP=Aufraeumen
  close_earlier

  STEP=Branch
  line=$(date -u +%H%M)
  LABEL="$day ${line:0:2}:${line:2}"
  BRANCH=harvest/$day-$line
  local base_name=$BRANCH number=2
  while branch_taken "$BRANCH"; do
    BRANCH=$base_name-$number
    number=$((number + 1))
  done
  step 'git switch -c' '' g switch -q -c "$BRANCH"
  if [ "$CODE" -ne 0 ]; then
    BRANCH=""
    throw "Branch: laesst sich nicht anlegen.$(reason)"
  fi
  if ! compgen -G "$CLONE/docs/harvest/laeufe/*/" >/dev/null; then
    trial=1
    say 'Probelauf (erster Lauf): nichts wird verborgen, nichts freigegeben.'
  fi
  SUMMARY=('harvest-cycle' 'summary' --run /lauf --harvest /harvest --approvals /approvals --day "$day")
  if [ "$trial" -eq 1 ]; then SUMMARY+=(--trial); fi

  STEP=Ernten
  halt_if_stopped
  out=$(lines dc run --rm --no-deps 'harvest-cycle' 'sources') || out=""
  [ -n "$out" ] || throw 'Ernten: keine freigegebene Quelle gefunden.'
  mapfile -t sources <<<"$out"
  for source in "${sources[@]}"; do
    [[ $source =~ ^[a-z0-9][a-z0-9_-]*$ ]] || throw "Ernten: unerwarteter Name einer Quelle."
    say "Ernte $source ..."
    step "harvest $source" "$RUN_DIR/harvest-$source.txt" dc run --rm --no-deps 'harvest' "$source"
    if [ "$CODE" -eq 0 ]; then
      harvested+=("$source")
    elif [ "$CODE" -eq "$PAUSE_CODE" ]; then
      # A pause on purpose keeps its place: a success with a note in the report.
      harvested+=("$source")
      printf '%s\n' "$source" >>"$RUN_DIR/quellen-pause.txt"
      say "Hinweis: $source hat planmaessig pausiert, der naechste Lauf setzt fort."
    elif [ "$CODE" -eq "$RESTING_CODE" ]; then
      # The host rests: a pause without report, so no stack and no entry changes in this run (QS-4).
      resting+=("$source")
      printf '%s\n' "$source" >>"$RUN_DIR/quellen-pause.txt"
      say "Hinweis: Der Host von $source ruht, der naechste Lauf setzt fort; kein Bericht in diesem Lauf."
    else
      line="Der Harvest endete mit Fehler (Exit-Code $CODE).$(reason)"
      printf '%s: %s\n' "$source" "$line" >>"$RUN_DIR/quellen-fehler.txt"
      say "Ernte $source gescheitert: $line"
    fi
  done

  STEP=Lizenzen
  # M5-21: a register of catalogues has no report, grants or candidates.
  halt_if_stopped
  out=$(lines dc run --rm --no-deps 'harvest-cycle' 'sources' --listing) \
    || throw 'Lizenzen: Liste der Quellen mit gelisteten Eintraegen nicht lesbar.'
  if [ -n "$out" ]; then mapfile -t listing <<<"$out"; fi
  for source in "${harvested[@]}"; do
    if printf '%s\n' "${listing[@]}" | grep -qxF -- "$source"; then continue; fi
    registers+=("$source")
  done
  kept=()
  for source in "${harvested[@]}"; do
    if printf '%s\n' "${listing[@]}" | grep -qxF -- "$source"; then kept+=("$source"); fi
  done
  harvested=("${kept[@]}")
  kept=()
  step spellings '' dc run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" 'harvest-spellings' --json /lauf/spellings.json
  [ "$CODE" -eq 0 ] || throw "Lizenzen: Schreibweisen gescheitert.$(reason)"
  if [ "${#listing[@]}" -gt 0 ]; then
    step grants '' dc run --rm --no-deps "${AS_OWNER[@]}" 'harvest-grants' "${listing[@]}"
    [ "$CODE" -eq 0 ] || throw "Lizenzen: Freigaben je Herausgeber gescheitert.$(reason)"
  fi
  # R2 = 1: where the local run rebuilds its images, the next steps read the licences of the clone.
  LICENCES=(-v "$CLONE/backend/catalog/licenses:/app/catalog/licenses:ro")

  STEP=Bericht
  for source in "${listing[@]}"; do
    if printf '%s\n' "${resting[@]}" | grep -qxF -- "$source"; then
      say "Bericht $source uebersprungen: Der Host ruhte, der naechste Lauf setzt fort."
      continue
    fi
    if ! printf '%s\n' "${harvested[@]}" | grep -qxF -- "$source"; then
      say "Bericht $source uebersprungen: Ernte gescheitert (siehe oben), der Bericht entfaellt in diesem Lauf."
      continue
    fi
    say "Bericht $source ..."
    step "report $source" '' dc run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" "${LICENCES[@]}" 'harvest-report' \
      "$source" --json "/lauf/report-$source.json"
    [ "$CODE" -eq 0 ] || throw "Bericht: Der Bericht von $source ist gescheitert.$(reason)"
    step "classify $source" "$RUN_DIR/classify-$source.txt" dc run --rm --no-deps "${AS_OWNER[@]}" "${LICENCES[@]}" \
      'harvest-report' "$source" --classify
  done

  STEP=Linkpruefung
  say 'Linkpruefung ...'
  check=(run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" "${LICENCES[@]}" 'harvest-linkcheck' --json /lauf/linkcheck.json)
  if [ "$trial" -eq 1 ]; then check+=(--dry-run); fi
  step linkcheck '' dc "${check[@]}"
  if [ "$CODE" -ne 0 ]; then
    printf 'Die Linkpruefung ist gescheitert (protokoll.txt).' >"$RUN_DIR/linkpruefung-fehler.txt"
  fi

  STEP=Anzeige
  # adr/0039 A2: like the link check, the run goes on where it fails.
  say 'Anzeige-Pruefung ...'
  display=(run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" "${LICENCES[@]}" 'harvest-display' --json /lauf/display.json
    --day "$day")
  if [ "$trial" -eq 1 ]; then display+=(--dry-run); fi
  step display '' dc "${display[@]}"
  if [ "$CODE" -ne 0 ]; then
    printf 'Die Anzeige-Pruefung ist gescheitert (protokoll.txt).' >"$RUN_DIR/anzeige-fehler.txt"
  fi

  STEP=Kandidaten
  say 'Kandidaten des vollen Wegs ...'
  propose=(run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" "${LICENCES[@]}" 'harvest-propose' --json /lauf/propose.json
    --day "$day")
  if [ "$trial" -eq 1 ]; then propose+=(--trial); fi
  if [ "${#harvested[@]}" -gt 0 ]; then
    step propose '' dc "${propose[@]}" "${harvested[@]}"
    if [ "$CODE" -ne 0 ]; then
      printf 'Die Kandidaten sind gescheitert.%s' "$(reason)" >"$RUN_DIR/kandidaten-fehler.txt"
    fi
  fi

  STEP=Register
  if [ "${#registers[@]}" -gt 0 ]; then
    say 'Quellen-Kandidaten aus den Registern ...'
    step registers '' dc run --rm --no-deps "${AS_OWNER[@]}" "${LICENCES[@]}" 'harvest-registers'
    if [ "$CODE" -ne 0 ]; then
      printf 'Die Quellen-Kandidaten sind gescheitert.%s' "$(reason)" >"$RUN_DIR/register-fehler.txt"
    fi
  fi

  STEP=Freigabe
  new=$(g status --porcelain -- backend/catalog/approvals) || throw 'Freigabe: git status gescheitert.'
  # The display way decides its own file (step Anzeige); only the files of the listed way go to decide.
  files=$(printf '%s\n' "$new" | sed -n 's/^...//p' | grep '\.yaml$' | grep -v 'approvals/display/' | xargs -r -n1 basename || true)
  decide=(run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" "${LICENCES[@]}" 'harvest-cycle' 'decide' --run /lauf
    --approvals /approvals --day "$day")
  if [ "$trial" -eq 1 ]; then decide+=(--trial); fi
  if [ -n "$files" ]; then mapfile -t kept <<<"$files"; fi
  step decide '' dc "${decide[@]}" "${kept[@]}"
  [ "$CODE" -eq 0 ] || throw "Freigabe: Die Freigabe nach Regeln ist gescheitert.$(reason)"

  STEP=Laufdateien
  # The open pull requests of harvest runs, for the findings of the run (M5-67); optional for the summary.
  app_token
  api GET "/repos/$REPO_PATH/pulls?state=open&per_page=100"
  if [ "$API_STATUS" != 200 ] \
    || ! jq -r '.[] | select(.head.ref | startswith("harvest/")) | .number' "$API_OUT" >"$RUN_DIR/offene-prs.txt" 2>>"$LOG" \
    || [ ! -s "$RUN_DIR/offene-prs.txt" ]; then
    rm -f "$RUN_DIR/offene-prs.txt"
  fi
  SUMMARY_DONE=1
  step summary '' dc run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" "${LICENCES[@]}" "${SUMMARY[@]}"
  [ "$CODE" -eq 0 ] || throw "Laufdateien: Die Laufdateien lassen sich nicht schreiben.$(reason)"

  STEP=Git
  halt_if_stopped
  commit "Grant licences to new publishers and add licence spellings, harvest run $day" backend/catalog/licenses
  commit "Add the approval files of the harvest run $day" backend/catalog/approvals
  commit "Add candidates for full entries, harvest run $day" backend/catalog/candidates
  commit "Add source candidates from the registers, harvest run $day" backend/catalog/source_candidates
  commit "Add the files of the harvest run $day and update the harvest findings" docs/harvest
  ahead=$(g rev-list --count "$BASE..$BRANCH") || throw 'Git: Zahl der Commits nicht lesbar.'
  if [ "$ahead" -eq 0 ]; then
    g switch -q --detach "$BASE" >>"$LOG" 2>&1
    g branch -D "$BRANCH" >>"$LOG" 2>&1
    BRANCH=""
    MESSAGE='FERTIG: nichts Neues, kein PR.'
    return 0
  fi
  push || throw 'Git: Push gescheitert (Grund in protokoll.txt).'
  PUSHED=1

  STEP=PR
  local title="Harvest run $LABEL" head
  if [ "$trial" -eq 1 ]; then title+=' (trial)'; fi
  open_pr "$title" false || throw "PR: anlegen gescheitert (HTTP $API_STATUS). Branch $BRANCH ist gepusht."
  head=$(g rev-parse "$BRANCH")
  # R4 = 1: the compose steps and the push are done; a deploy may come while the checks run.
  flock -u 9
  exec 9<&-

  STEP=Checks
  say "PR $PR offen, warte auf die Pflicht-Checks (hoechstens $CHECK_MINUTES min) ..."
  local until=$(($(date +%s) + CHECK_MINUTES * 60))
  while :; do
    sleep "$CHECK_INTERVAL"
    check_state "$head"
    if [ "$STATE" != pending ] || [ "$(date +%s)" -ge "$until" ]; then break; fi
  done
  if [ "$STATE" = unreadable ]; then
    throw "Checks: nicht lesbar (HTTP $API_STATUS, Recht der App?). PR $PR bleibt offen, nichts gemergt."
  fi
  [ "$STATE" = pass ] || throw "Checks: nicht gruen ($STATE). PR $PR bleibt offen, nichts gemergt."

  STEP=Merge
  # A merge commit (M5-67), of exactly the head the checks passed; never squash, rebase, force or an admin bypass.
  app_token
  jq -n --arg sha "$head" '{merge_method: "merge", sha: $sha}' >"$API_BODY"
  api PUT "/repos/$REPO_PATH/pulls/$PR/merge" "$API_BODY"
  [ "$API_STATUS" = 200 ] || throw "Merge: abgelehnt (HTTP $API_STATUS, Branch-Schutz?). PR $PR bleibt offen."
  api DELETE "/repos/$REPO_PATH/git/refs/heads/$BRANCH"
  MESSAGE="FERTIG: PR $PR gemergt. $(tr -d '\n' <"$RUN_DIR/ergebnis.txt" 2>/dev/null || true)"
}

main "$@"; exit "$?"
