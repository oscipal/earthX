#!/usr/bin/env bash
# Sends one signal to the external heartbeat service (M6-09; docs/plans/m6/m6-09-ueberwachung.md §5, §7).
#
#   earthx-heartbeat <name> [ok|fail|start|log] [--body <file>]
#
# The address is the one line of $EARTHX_SECRETS_DIR/monitoring/<name>_heartbeat_url (mode 0600, owner earthx);
# empty means off. It goes to curl on stdin (-K -), never on a command line or into the output, as in M6-08. The body
# (at most 10 000 bytes of text, shown in the alarm mail) is the caller's: no value of a secret, no address, no host
# name, no path with identifiers. Installed as /usr/local/sbin/earthx-heartbeat by setup.sh; the watcher (M6-09) and
# the harvest run (M6-10, name `harvest`) use it.
#
# Exit 0: sent, or off (file empty or missing); 1: not sent (bad address, or the service did not answer); 2: wrong
# arguments.
set -euo pipefail

SECRETS=${EARTHX_HEARTBEAT_SECRETS:-/etc/earthx/secrets}
BODY_LIMIT=10000

usage() { sed -n '4p' "$0" | sed 's/^# *//' >&2; exit 2; }
say() { printf 'heartbeat %s: %s\n' "$name" "$*"; }

[ "$#" -ge 1 ] || usage
name=$1
shift
[[ $name =~ ^[a-z][a-z0-9_]*$ ]] || usage
signal=ok
body=""
while [ "$#" -gt 0 ]; do
  case $1 in
    ok | fail | start | log) signal=$1; shift ;;
    --body) [ "$#" -ge 2 ] || usage; body=$2; shift 2 ;;
    *) usage ;;
  esac
done
if [ -n "$body" ] && [ ! -f "$body" ]; then usage; fi

file=$SECRETS/monitoring/${name}_heartbeat_url
if [ ! -f "$file" ]; then
  say "off (no file monitoring/${name}_heartbeat_url)"
  exit 0
fi
url=$(<"$file")
url=${url%$'\n'}
if [ -z "$url" ]; then
  say "off"
  exit 0
fi
# One line of https, nothing curl's config syntax could read differently.
if [[ $url != "https://"?* || $url == *[[:space:]\"\\]* ]]; then
  say "not sent: monitoring/${name}_heartbeat_url is not one line of https"
  exit 1
fi
[ "$signal" = ok ] || url="${url%/}/$signal"

args=(-fsS -o /dev/null --max-time 10 --retry 2 --retry-delay 3 -K -)
if [ -n "$body" ]; then
  limited=$(mktemp)
  trap 'rm -f "$limited"' EXIT
  head -c "$BODY_LIMIT" "$body" >"$limited"
  args+=(--data-binary "@$limited")
fi
if printf 'url = "%s"\n' "$url" | curl "${args[@]}" 2>/dev/null; then
  say "$signal sent"
else
  say "not sent: the service did not answer ($signal)"
  exit 1
fi
