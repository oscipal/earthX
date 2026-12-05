#!/usr/bin/env bash
# Retention of the dumps before migrations (M6-16 E6, L8 = 1; docs/plans/m6/m6-16-logs-ohne-kennungen.md §3.6,
# docs/betrieb.md §4.1).
#
#   dump-prune.sh
#
# Started daily by earthx-harvest-prune.service (the timer of M6-22, no unit of its own) as earthx, which owns the
# dumps release.sh writes. A dump is a whole copy of the database, so it lives at most EARTHX_DUMP_KEEP_DAYS (default
# 14) days, read from the time in its NAME, and at most the newest two stay; release.sh keeps two as well when it
# writes one. A part left over by a failed dump (`.partial`) goes by the same deadline.
#
# Only regular files in the folder of the dumps with the names release.sh gives them; a link is never followed and
# never removed, other names stay. No lock: release.sh writes a new dump, which is never past the deadline, and both
# only ever remove. The output has counts and sizes only, never the name of a dump; each line names the folder by its
# last part (`keycloak`), the folder `dumps` of release.sh by the one it lies in (`release`), as the unit calls the
# script once for each.
#
# Exit 0: done; 1: a dump could not be removed or the folder is unusable; 2: wrong arguments.
set -euo pipefail

DUMPS=${EARTHX_DUMPS:-/var/lib/earthx/release/dumps}
KEEP_DAYS=${EARTHX_DUMP_KEEP_DAYS:-14}
KEEP_COUNT=2
DUMP_NAME='^([0-9]{8})T([0-9]{2})([0-9]{2})([0-9]{2})Z_[0-9a-f]{7,40}\.dump(\.partial)?$'
FOLDER=${DUMPS%/}
FOLDER=${FOLDER##*/}
if [ "$FOLDER" = dumps ]; then
  FOLDER=${DUMPS%/}
  FOLDER=${FOLDER%/*}
  FOLDER=${FOLDER##*/}
fi

say() { printf '%s\n' "$*"; }
size() { numfmt --to=iec-i --suffix=B "$1"; }

[ "$#" -eq 0 ] || { say "Aufruf: dump-prune.sh (ohne Argumente)" >&2; exit 2; }
[[ $KEEP_DAYS =~ ^[1-9][0-9]{0,3}$ ]] || { say "Frist: EARTHX_DUMP_KEEP_DAYS ist keine ganze Zahl ab 1." >&2; exit 2; }

if [ ! -e "$DUMPS" ]; then
  say "Dumps ($FOLDER): Ordner fehlt, nichts zu tun."
  exit 0
fi
if [ -L "$DUMPS" ] || [ ! -d "$DUMPS" ]; then
  say "FEHLER ($FOLDER): Ordner der Dumps ist ein Link oder kein Ordner; nichts geloescht." >&2
  exit 1
fi

cutoff=$(( $(date -u +%s) - KEEP_DAYS * 86400 ))

# Names of real files in the form of release.sh, sorted by their time (the name starts with it), newest last.
names=()
while IFS= read -r -d '' path; do
  name=${path##*/}
  [[ $name =~ $DUMP_NAME ]] && names+=("$name")
done < <(find "$DUMPS" -mindepth 1 -maxdepth 1 -type f -print0 | sort -z)

whole=()
for name in "${names[@]}"; do
  [[ $name == *.partial ]] || whole+=("$name")
done

removed=0 failed=0 bytes=0 kept=0
for name in "${names[@]}"; do
  [[ $name =~ $DUMP_NAME ]]
  stamp="${BASH_REMATCH[1]} ${BASH_REMATCH[2]}:${BASH_REMATCH[3]}:${BASH_REMATCH[4]}"
  if ! made=$(date -u -d "$stamp" +%s 2>/dev/null); then
    kept=$((kept + 1))
    continue
  fi
  newer=0
  for other in "${whole[@]}"; do
    [[ $other > $name ]] && newer=$((newer + 1))
  done
  if [ "$made" -ge "$cutoff" ] && { [[ $name == *.partial ]] || [ "$newer" -lt "$KEEP_COUNT" ]; }; then
    kept=$((kept + 1))
    continue
  fi
  file=$DUMPS/$name
  # Looked at again right before: a name that turned into a link in the meantime is left alone.
  if [ -L "$file" ] || [ ! -f "$file" ]; then continue; fi
  one=$(stat -c '%s' -- "$file")
  if rm -f -- "$file"; then
    removed=$((removed + 1))
    bytes=$((bytes + one))
  else
    failed=$((failed + 1))
  fi
done

say "Dumps ($FOLDER): $removed geloescht ($(size "$bytes")), $kept bleiben, Frist $KEEP_DAYS Tage, hoechstens $KEEP_COUNT."
if [ "$failed" -gt 0 ]; then
  say "FEHLER ($FOLDER): $failed Dumps liessen sich nicht loeschen." >&2
  exit 1
fi
