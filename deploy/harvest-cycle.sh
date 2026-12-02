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
#
# Without the Git path (M6-10 PR 2) the run ends after its commits: the branch stays in the clone, the clone goes
# back to its base.
#
# Exit 0: done (also with nothing new); 1: failed; 2: wrong arguments; 4: a lock stayed held.
set -euo pipefail
# The trap on ERR also in functions, so an unexpected error names its line (ERR_LINE).
set -o errtrace

CLONE=${EARTHX_HARVEST_CLONE:-/srv/earthx/harvest}
OPERATION=${EARTHX_OPERATION_CLONE:-/srv/earthx/betrieb}
SETTINGS=${EARTHX_SETTINGS:-/etc/earthx/secrets/compose.env}
RELEASE=${EARTHX_RELEASE_STATE:-/var/lib/earthx/release/current.env}
OUT_ROOT=${EARTHX_HARVEST_OUT:-/var/lib/earthx/ausgaben}
LOCK=${EARTHX_LOCK:-/run/lock/earthx.lock}
# R4 = 1: as long as the backup waits for a deploy or a reboot.
LOCK_WAIT=${EARTHX_HARVEST_LOCK_WAIT:-7200}
# The exit code of `harvest` for a pause on purpose (EXIT_PAUSED in backend/earthx/discovery/harvest.py): a success.
PAUSE_CODE=75
# The author of the commits of a run until the Git path names the App (PR 2): no person, no address of ours.
GIT_NAME="EarthX harvest run"
GIT_EMAIL=harvest-run@earthx.invalid

usage() { sed -n '4p' "$0" | sed 's/^# *//' >&2; exit 2; }

LOG=""
RUN_DIR=""
LAST_OUTPUT=""
STEP=Start
BRANCH=""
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

# Addresses, host names and long hex (hashes, identifiers) out of a line that goes to the journal or a heartbeat.
redact() {
  sed -E -e 's#[A-Za-z][A-Za-z0-9+.-]*://[^[:space:]"]*#<url>#g' -e 's/[0-9A-Fa-f]{16,}/<hex>/g' \
    -e 's/\b[0-9]{1,3}(\.[0-9]{1,3}){3}\b/<ip>/g' \
    -e 's/\b[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.(com|org|net|int|gov|edu|eu|de|at|ch|fr|it|nl|be|dk|se|no|fi|es|pl|uk|io|invalid)\b/<host>/g'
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

# step LABEL CAPTURE CMD...: runs CMD with its output into the log of the run (and into CAPTURE, if not empty), keeps
# it for `reason`, and sets CODE to its exit code. Only exit codes decide whether a step failed.
step() {
  local label=$1 capture=$2
  shift 2
  printf '== %s\n' "$label" >>"$LOG"
  if "$@" >"$LAST_OUTPUT" 2>&1; then CODE=0; else CODE=$?; fi
  cat "$LAST_OUTPUT" >>"$LOG"
  if [ -n "$capture" ]; then cp "$LAST_OUTPUT" "$capture"; fi
}

# lines CMD...: the standard output of CMD as its non-empty lines; returns the exit code of CMD.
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

# The end of every run, from the trap on EXIT: heartbeat, error files, back to the base, the last line.
# shellcheck disable=SC2317 # called by the trap
finish() {
  local code=$? text
  trap - EXIT
  set +e
  # A trap on a signal runs inside the redirection of the step it interrupted: back to the journal.
  exec 1>&6 2>&7
  if [ "$code" -eq 0 ]; then
    [ "$STARTED" -eq 0 ] || heartbeat ok
  elif [ "$code" -eq 4 ] && [ -n "$BUSY" ]; then
    MESSAGE="BELEGT: $ERROR"
    if [ "$BUSY" = shared ]; then
      printf 'BELEGT in %s, Lauf %s\n' "$STEP" "$STAMP" >"$RUN_DIR/herzschlag.txt"
      heartbeat fail --body "$RUN_DIR/herzschlag.txt"
    fi
  else
    # An unexpected command that ended with 4 is an error, not a busy lock the unit would count as a success.
    [ "$code" -ne 4 ] || code=1
    text=${ERROR:-"unerwarteter Fehler in Zeile ${ERR_LINE:-?}"}
    [[ $text =~ ^[A-Za-z]+: ]] || text="$STEP: $text"
    MESSAGE="FEHLER in $text"
    if [ -z "$RUN_DIR" ]; then
      heartbeat fail
    else
      MESSAGE+=" Details: $RUN_DIR"
      printf '%s\n' "$text" | redact >"$RUN_DIR/lauf-fehler.txt"
      # Stopped by systemd (time out, stop): no new container and no commit, the stop allows no more.
      if [ -n "$BRANCH" ] && [ "$STOPPED" -eq 0 ]; then
        # The files of the run once, on the branch; it stays in the clone (the draft PR comes with the Git path).
        if [ "${#SUMMARY[@]}" -gt 0 ] && [ "$SUMMARY_DONE" -eq 0 ]; then
          step 'summary after error' '' dc run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" "${LICENCES[@]}" \
            "${SUMMARY[@]}"
        fi
        (commit "Add the files of the failed harvest run ${STAMP%_*}" docs/harvest backend/catalog/approvals \
          backend/catalog/licenses backend/catalog/candidates backend/catalog/source_candidates)
      fi
      printf 'FEHLER in %s (Exit %s), Lauf %s\n' "${text%%:*}" "$code" "$STAMP" >"$RUN_DIR/herzschlag.txt"
      heartbeat fail --body "$RUN_DIR/herzschlag.txt"
    fi
  fi
  # Back to the base, so the next run finds a clean clone; a branch with commits stays, an empty one goes.
  if [ -n "$BASE" ] && g switch -q --detach "$BASE" >>"${LOG:-/dev/null}" 2>&1; then
    if [ -n "$BRANCH" ] && [ "$code" -ne 0 ]; then
      if [ "$(g rev-list --count "$BASE..$BRANCH" 2>/dev/null)" = 0 ]; then
        g branch -q -D "$BRANCH" >>"${LOG:-/dev/null}" 2>&1
      else
        MESSAGE+=" Branch $BRANCH liegt im Klon."
      fi
    fi
  elif [ -n "$BASE" ]; then
    MESSAGE+=" Der Klon bleibt auf ${BRANCH:-seinem Stand} (docs/betrieb.md §14)."
  fi
  if [ -n "$LAST_OUTPUT" ]; then rm -f "$LAST_OUTPUT"; fi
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
  local -a sources=() listing=() harvested=() registers=() kept=() check=() display=() propose=() decide=()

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
  for tool in git docker flock earthx-heartbeat; do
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

  STEP=Branch
  BRANCH=harvest/$day-$(date -u +%H%M)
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
    else
      line="Der Harvest endete mit Fehler (Exit-Code $CODE).$(reason)"
      printf '%s: %s\n' "$source" "$line" >>"$RUN_DIR/quellen-fehler.txt"
      say "Ernte $source gescheitert: $line"
    fi
  done

  STEP=Lizenzen
  # M5-21: a register of catalogues has no report, grants or candidates.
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
  SUMMARY_DONE=1
  step summary '' dc run --rm --no-deps "${AS_OWNER[@]}" "${RUN_MOUNT[@]}" "${LICENCES[@]}" "${SUMMARY[@]}"
  [ "$CODE" -eq 0 ] || throw "Laufdateien: Die Laufdateien lassen sich nicht schreiben.$(reason)"

  STEP=Git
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
  else
    MESSAGE="FERTIG ohne Push (Git-Weg folgt mit M6-10 PR 2): Branch $BRANCH liegt im Klon. $(tr -d '\n' <"$RUN_DIR/ergebnis.txt" 2>/dev/null || true)"
  fi
}

main "$@"; exit "$?"
