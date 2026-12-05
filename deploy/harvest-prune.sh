#!/usr/bin/env bash
# Retention of the outputs of the harvest run (M6-22; docs/plans/m6/m6-22-frist-harvest-ausgaben.md, docs/betrieb.md §14).
#
#   harvest-prune.sh
#
# Started daily by earthx-harvest-prune.timer as earthx. Removes the folders of finished runs under the outputs
# (/var/lib/earthx/ausgaben) whose day, read from the NAME of the folder, is more than EARTHX_HARVEST_KEEP_DAYS
# (default 90) days back. The newest run that ended with exit 0 (the empty file `fertig`, written by harvest-cycle.sh)
# always stays, however old; runs without it are removable after the deadline like all others.
#
# Only direct subfolders named like a run (<yyyy-mm-dd>_<HHMM>, with -<n> for a second run in the same minute), and
# only real folders: a link is never followed and never removed, other names stay, the lock files stay. The run's own
# lock (lauf.lock, `flock -n`) and the shared /run/lock/earthx.lock (held shared, as a backup or a run holds it) are
# taken first; if either is busy, nothing is removed and the next day catches up (exit 0). The output has counts and
# sizes only, never a name or a path.
#
# Exit 0: done or skipped on purpose; 1: a folder could not be removed or the outputs are unusable; 2: wrong arguments.
set -euo pipefail

OUT_ROOT=${EARTHX_HARVEST_OUT:-/var/lib/earthx/ausgaben}
LOCK=${EARTHX_LOCK:-/run/lock/earthx.lock}
KEEP_DAYS=${EARTHX_HARVEST_KEEP_DAYS:-90}
LOCK_WAIT=${EARTHX_HARVEST_PRUNE_LOCK_WAIT:-600}
RUN_NAME='^([0-9]{4}-[0-9]{2}-[0-9]{2})_[0-9]{4}(-[0-9]+)?$'

say() { printf '%s\n' "$*"; }
size() { numfmt --to=iec-i --suffix=B "$1"; }

[ "$#" -eq 0 ] || { say "Aufruf: harvest-prune.sh (ohne Argumente)" >&2; exit 2; }
[[ $KEEP_DAYS =~ ^[1-9][0-9]{0,4}$ ]] || { say "Frist: EARTHX_HARVEST_KEEP_DAYS ist keine ganze Zahl ab 1." >&2; exit 2; }
[[ $LOCK_WAIT =~ ^[0-9]{1,5}$ ]] || { say "Wartezeit: keine ganze Zahl." >&2; exit 2; }

if [ -L "$OUT_ROOT" ] || [ ! -d "$OUT_ROOT" ]; then
  say "FEHLER: Ordner der Ausgaben fehlt oder ist ein Link; nichts geloescht." >&2
  exit 1
fi
if [ -L "$OUT_ROOT/lauf.lock" ]; then
  say "FEHLER: lauf.lock ist ein Link; nichts geloescht." >&2
  exit 1
fi
[ -f "$LOCK" ] || { say "FEHLER: gemeinsame Sperre fehlt (setup.sh, tmpfiles); nichts geloescht." >&2; exit 1; }

# Never while a run goes on (its own lock), never while a deploy or reboot holds the shared one.
exec 8>>"$OUT_ROOT/lauf.lock"
flock -n 8 || { say "Uebersprungen: ein Lauf laeuft; nichts geloescht."; exit 0; }
exec 9<"$LOCK"
flock -s -w "$LOCK_WAIT" 9 || { say "Uebersprungen: Deploy oder Neustart haelt die Sperre; nichts geloescht."; exit 0; }

today=$(date -u -d "$(date -u +%F)" +%s)
cutoff=$((today - KEEP_DAYS * 86400))

# Real folders of the run pattern, oldest first; `find` without -L never lists a link as a directory.
names=()
while IFS= read -r -d '' path; do
  name=${path##*/}
  if [[ $name =~ $RUN_NAME ]] && [ "$(date -u -d "${BASH_REMATCH[1]}" +%F 2>/dev/null)" = "${BASH_REMATCH[1]}" ]; then
    names+=("$name")
  fi
done < <(find "$OUT_ROOT" -mindepth 1 -maxdepth 1 -type d -print0 | sort -zV)

# The newest successful run stays whatever its age.
keeper=""
for name in "${names[@]}"; do
  if [ -f "$OUT_ROOT/$name/fertig" ] && [ ! -L "$OUT_ROOT/$name/fertig" ]; then keeper=$name; fi
done

removed=0 failed=0 bytes=0 kept=0 protected=0
for name in "${names[@]}"; do
  day=${name:0:10}
  if [ "$(date -u -d "$day" +%s)" -ge "$cutoff" ]; then
    kept=$((kept + 1))
  elif [ "$name" = "$keeper" ]; then
    kept=$((kept + 1))
    protected=1
  else
    dir=$OUT_ROOT/$name
    # Looked at again right before: a name that turned into a link in the meantime is left alone.
    if [ -L "$dir" ] || [ ! -d "$dir" ]; then continue; fi
    one=$(du -sbx -- "$dir" | cut -f1)
    if rm -rf --one-file-system -- "$dir"; then
      removed=$((removed + 1))
      bytes=$((bytes + one))
    else
      failed=$((failed + 1))
    fi
  fi
done

say "Ausgaben: $removed Laeufe geloescht ($(size "$bytes")), $kept bleiben, Frist $KEEP_DAYS Tage."
if [ "$protected" -eq 1 ]; then say "Der juengste erfolgreiche Lauf ist aelter als die Frist und bleibt."; fi
if [ "$failed" -gt 0 ]; then
  say "FEHLER: $failed Laeufe liessen sich nicht loeschen." >&2
  exit 1
fi
