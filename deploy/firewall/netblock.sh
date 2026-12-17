#!/usr/bin/env bash
# Block an IPv4 network for every container (M6-31; docs/plans/m6/m6-31-sofortstopp-sperre.md §2.3, docs/betrieb.md
# §16).
#
#   earthx-block add NETWORK | remove NETWORK | list
#
# Installed by deploy/setup.sh as /usr/local/sbin/earthx-block; run as root (sudo). `add` and `remove` change
# /etc/earthx/blocked-nets, the list of blocked networks on the server only (never in the repository), and bring the
# chain EARTHX-NETBLOCK to it at once (earthx-docker-user --nets); after every start of Docker, earthx-docker-user sets
# it from the file anew. NETWORK is IPv4 in CIDR, /8 to /32, without host bits. `list` shows the file and how many
# networks the chain holds. The terminal shows networks; the journal gets counts only.
#
# Exit 0: done; 1: failed; 2: wrong arguments.
set -euo pipefail
export LC_ALL=C

NETS_FILE=${EARTHX_BLOCKED_NETS:-/etc/earthx/blocked-nets}
NETS_STATUS=${EARTHX_NETBLOCK_STATUS:-/run/earthx-netblock}
DOCKER_USER=${EARTHX_DOCKER_USER:-/usr/local/sbin/earthx-docker-user}

usage() { sed -n '5p' "$0" | sed 's/^# *//' >&2; exit 2; }

note() { logger -t earthx-block -- "$1" 2>/dev/null || true; }

# listed: the networks of the file, one per line, without comments and spaces.
listed() {
  [ -r "$NETS_FILE" ] || return 0
  sed -e 's/#.*//' -e 's/[[:space:]]//g' -e '/^$/d' "$NETS_FILE"
}

# rewrite: the file without the lines that name NETWORK, written whole; mode 0644, owner kept by mv over it.
rewrite_without() {
  local net=$1 tmp
  tmp=$(mktemp "$NETS_FILE.XXXXXX")
  awk -v net="$net" '{ line = $0; sub(/#.*/, "", line); gsub(/[[:space:]]/, "", line); if (line != net) print }' \
    "$NETS_FILE" >"$tmp"
  chmod 0644 "$tmp"
  mv -f "$tmp" "$NETS_FILE"
}

# apply: the chain to the file now; without the chain (Docker not started yet) the next start of Docker sets it.
apply() {
  if ! "$DOCKER_USER" --nets >/dev/null; then
    echo "earthx-block: the file is changed, the chain not (is Docker running? sudo systemctl restart earthx-docker-user)" >&2
    exit 1
  fi
}

if [ -L "$NETS_FILE" ] || { [ -e "$NETS_FILE" ] && [ ! -f "$NETS_FILE" ]; }; then
  echo "earthx-block: $NETS_FILE is no plain file" >&2
  exit 1
fi

case ${1-} in
  add)
    [ "$#" -eq 2 ] || usage
    net=$2
    if ! problem=$("$DOCKER_USER" --valid "$net" 2>&1); then
      echo "earthx-block: $net: $problem" >&2
      exit 1
    fi
    if listed | grep -qxF -- "$net"; then
      echo "$net steht schon in der Liste."
    else
      if [ ! -e "$NETS_FILE" ]; then
        (umask 022 && printf '# Blocked networks, one per line (earthx-block, docs/betrieb.md §16). Never in the repository.\n' >"$NETS_FILE")
      fi
      printf '%s # %s\n' "$net" "$(date -u +%F)" >>"$NETS_FILE"
    fi
    apply
    note "network added; $(listed | wc -l) in the file"
    echo "$net gesperrt fuer alle Container (auch laufende Verbindungen). Loesen: sudo earthx-block remove $net"
    ;;
  remove)
    [ "$#" -eq 2 ] || usage
    net=$2
    if ! listed | grep -qxF -- "$net"; then
      echo "earthx-block: $net steht nicht in der Liste (earthx-block list)" >&2
      exit 1
    fi
    rewrite_without "$net"
    apply
    note "network removed; $(listed | wc -l) in the file"
    echo "$net nicht mehr gesperrt."
    ;;
  list)
    [ "$#" -eq 1 ] || usage
    nets=$(listed)
    if [ -n "$nets" ]; then printf '%s\n' "$nets"; else echo 'Keine Netze in der Liste.'; fi
    if [ -r "$NETS_STATUS" ]; then
      echo "Kette: $(sed -n 's/^nets=\([0-9]*\)$/\1/p' "$NETS_STATUS") gesperrt, $(sed -n 's/^invalid=\([0-9]*\)$/\1/p' "$NETS_STATUS") Zeilen nicht angewendet."
    else
      echo 'Kette: kein Stand (earthx-docker-user lief noch nicht).'
    fi
    ;;
  *) usage ;;
esac
