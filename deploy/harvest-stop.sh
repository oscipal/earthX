#!/usr/bin/env bash
# The immediate stop of the harvest (M6-31; docs/plans/m6/m6-31-sofortstopp-sperre.md §2.1, docs/betrieb.md §16).
#
#   earthx-harvest stop | resume | status
#
# Installed by deploy/setup.sh as /usr/local/sbin/earthx-harvest; `stop` and `resume` as root (sudo), since only root
# writes the folder. The stop is the empty file /var/lib/earthx/stopp/harvest, no secret. While it is there:
# harvest-cycle.sh starts no step, the steps of a harvest run and the harvester open no connection to a source (the
# folder is mounted into them read-only, compose.prod.yaml), a request under way ends within about a second, and the
# watcher warns. api, tiler and worker go on (F1 = 1). `status` names the time the stop was set and counts the
# containers of `compose run` of the harvest that still run.
#
# Exit 0: done; 1: failed; 2: wrong arguments.
set -euo pipefail
export LC_ALL=C

STOP_FILE=${EARTHX_HARVEST_STOP:-/var/lib/earthx/stopp/harvest}

usage() { sed -n '4p' "$0" | sed 's/^# *//' >&2; exit 2; }

note() { logger -t earthx-harvest-stop -- "$1" 2>/dev/null || true; }

is_set() { [ -e "$STOP_FILE" ] || [ -L "$STOP_FILE" ]; }

[ "$#" -eq 1 ] || usage
case $1 in
  stop)
    if [ -L "$STOP_FILE" ] || { [ -e "$STOP_FILE" ] && [ ! -f "$STOP_FILE" ]; }; then
      echo "earthx-harvest: $STOP_FILE is no plain file; remove it and set the stop again" >&2
      exit 1
    fi
    if [ -f "$STOP_FILE" ]; then
      echo "Sofortstopp war schon gesetzt (seit $(date -u -r "$STOP_FILE" '+%F %H:%M UTC'))."
      exit 0
    fi
    if ! (umask 022 && : >"$STOP_FILE") 2>/dev/null; then
      echo "earthx-harvest: cannot write $STOP_FILE (as root: sudo earthx-harvest stop; folder from setup.sh)" >&2
      exit 1
    fi
    note 'stop set'
    echo 'Sofortstopp gesetzt: kein neuer Schritt, keine neue Verbindung zu Quellen; laufende Abrufe enden in Sekunden.'
    echo 'Pruefen: earthx-harvest status. Loesen: sudo earthx-harvest resume.'
    ;;
  resume)
    if ! is_set; then
      echo 'Sofortstopp war nicht gesetzt.'
      exit 0
    fi
    if ! rm -f -- "$STOP_FILE" 2>/dev/null || is_set; then
      echo "earthx-harvest: cannot remove $STOP_FILE (as root: sudo earthx-harvest resume)" >&2
      exit 1
    fi
    note 'stop lifted'
    echo 'Sofortstopp geloest. Der naechste Lauf startet mit dem Timer; den ersten danach von Hand beobachten (docs/betrieb.md §16).'
    ;;
  status)
    if is_set; then
      echo "Sofortstopp gesetzt seit $(date -u -r "$STOP_FILE" '+%F %H:%M UTC' 2>/dev/null || echo '?')."
    else
      echo 'Sofortstopp nicht gesetzt.'
    fi
    # Containers of `compose run` (name earthx-<service>-run-<id>) of the harvest steps; the harvester itself is a
    # service, which keeps running and skips its passes.
    if names=$(docker ps --filter name=-run- --format '{{.Names}}' 2>/dev/null); then
      echo "Laufende Schritte eines Harvest-Laufs: $(grep -c '^earthx-harvest[a-z-]*-run-' <<<"$names" || true)"
    else
      echo 'Laufende Schritte eines Harvest-Laufs: nicht lesbar (Docker)'
    fi
    ;;
  *) usage ;;
esac
