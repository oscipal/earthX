#!/usr/bin/env bash
# Rules of the iptables chain DOCKER-USER (M6-05, docs/plans/m6/m6-05-server-einrichten.md §3.4), for IPv4 and IPv6:
#
# - Egress (KLAERUNGEN B8, stage 2 on the network level): a container reaches no private, shared, link-local or
#   metadata address and no multicast, except other containers on Docker's own bridges. The gateway's checks in the
#   code stay; this holds even for a process that bypasses them.
# - Ingress: from outside, a container is reachable only on 80 and 443 (the proxy of M6-04), also when a port is
#   published by mistake.
# - Keycloak (M6-17a, KLAERUNGEN B8 I13; docs/plans/m6/m6-17a-idp-betrieb.md §3.4): from its network `auth-out`
#   (bridge br-earthx-kc) only TCP 587 to the addresses of the SMTP relay, before the rules above; everything else
#   from there is logged and rejected. The relay is EARTHX_SMTP_HOST of compose.env, read as text and resolved here;
#   only public IPv4 addresses count. Unset or not resolvable: no allow, so no mail, and the rest stays as it is.
#   While a relay address is allowed, also UDP and TCP 53 to the server's own resolvers (KLAERUNGEN B8, addendum
#   05.12.2026; plan §7a F4), read from the server's configuration as Docker reads it, never from the repository:
#   Keycloak finds the relay by its name through Docker's embedded DNS, which asks them from Keycloak's network.
# - Postgres (M6-23, KLAERUNGEN B8 I16; docs/plans/m6/m6-23-sicherung-wal.md §4.5): from its network `backup-out`
#   (bridge br-earthx-bk), the default route of postgres, only TCP 443 to the addresses of the S3 endpoint of the WAL
#   archive, before the rules above; everything else from there is logged and rejected. The endpoint follows from
#   EARTHX_BACKUP_REGION of compose.env and is allowed only with EARTHX_WAL_ARCHIVE=on; otherwise postgres reaches
#   nothing outside. While an address of it is allowed, also port 53 of the server's resolvers, as for Keycloak.
# - Port 587 from the other containers (M6-17b, KLAERUNGEN B8 I15; docs/plans/m6/m6-17b-konten-backend.md §4.4a): TCP
#   587 from any container network goes only to the same addresses of the relay (chain EARTHX-SMTP); everything else
#   on that port is logged and rejected. Meant for `api`, whose module identity.mailer sends the app's mails; no other
#   container sends mail, and a container's own network cannot tell `api` from its neighbours. Other ports stay as
#   they are.
# - Blocked networks (M6-31, docs/plans/m6/m6-31-sofortstopp-sperre.md §2.3; docs/betrieb.md §16): the IPv4 networks of
#   /etc/earthx/blocked-nets, a file on the server only, never in the repository. Chain EARTHX-NETBLOCK, the first rule
#   of DOCKER-USER for every container, before the one for established connections: a connection under way into such a
#   network ends too. Logged and rejected. One network in CIDR per line, `#` starts a comment; a prefix from /8 to /32
#   without host bits, outside the networks blocked above, at most 256. Any other line is counted and not applied.
#   IPv4 only (F4 = 1): no network of compose.prod.yaml that fetches sources has IPv6 (a test holds it).
#
#   earthx-docker-user            all chains, after every start of Docker (earthx-docker-user.service)
#   earthx-docker-user --relay    only the allows of the relay in EARTHX-AUTH and EARTHX-SMTP and of the backup's
#                                 endpoint in EARTHX-BACKUP, every 15 min (earthx-auth-egress.timer):
#                                 new addresses go in before stale ones go out, so a valid one is never missing.
#   earthx-docker-user --nets     only EARTHX-NETBLOCK from the file, the same way round (earthx-block, after a change)
#   earthx-docker-user --valid NETWORK
#                                 exit 0 if NETWORK may stand in the file, else a reason and exit 1; changes nothing
#
# --relay and the full run write the status file the watcher reads (relay set or not, number of allowed relay addresses
# and resolvers), --nets and the full run another (number of blocked networks and of lines not applied). No output
# names the relay, a resolver, an address or a blocked network, except the reason of --valid on the terminal.
#
# Docker evaluates DOCKER-USER before its own rules and never changes it (docs.docker.com, "Docker with iptables").
# A packet this chain lets through goes on to Docker's rules (RETURN), so Docker's isolation between networks stays.
# Run by earthx-docker-user.service after every start of Docker. It rewrites the chains whole, so a second run gives
# the same rules.
set -euo pipefail

BLOCKED_V4=(
  0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12 192.0.0.0/24 192.168.0.0/16
  198.18.0.0/15 224.0.0.0/4 240.0.0.0/4
)
# The same for IPv6 (M6-04 L2): the IPv6 forms of IPv4 addresses (compatible, mapped, NAT64, 6to4), the IETF protocol
# assignments with Teredo and benchmarking, discard-only, unique local (with AWS's metadata address), link-local, the
# old site-local and multicast. `::/96` holds `::` and the loopback `::1`.
BLOCKED_V6=(
  ::/96 ::ffff:0:0/96 64:ff9b::/96 64:ff9b:1::/48 100::/64 2001::/23 2002::/16 fc00::/7 fe80::/10 fec0::/10 ff00::/8
)
BRIDGES=(docker0 br-+)
INBOUND=(tcp:80 tcp:443 udp:443)
AUTH_BRIDGE=br-earthx-kc
AUTH_PORT=587
SMTP_CHAIN=EARTHX-SMTP
BACKUP_BRIDGE=br-earthx-bk
BACKUP_CHAIN=EARTHX-BACKUP
BACKUP_PORT=443
DNS_PORT=53
SETTINGS=${EARTHX_AUTH_SETTINGS:-/etc/earthx/secrets/compose.env}
STATUS=${EARTHX_AUTH_STATUS:-/run/earthx-auth-egress}
RESOLV=${EARTHX_AUTH_RESOLV:-/etc/resolv.conf}
RESOLV_UPSTREAM=${EARTHX_AUTH_RESOLV_UPSTREAM:-/run/systemd/resolve/resolv.conf}
NET_CHAIN=EARTHX-NETBLOCK
NETS_FILE=${EARTHX_BLOCKED_NETS:-/etc/earthx/blocked-nets}
NETS_STATUS=${EARTHX_NETBLOCK_STATUS:-/run/earthx-netblock}
MAX_NETS=256

# in_v4 ADDRESS NETWORK...: whether the dotted IPv4 ADDRESS lies in one of the networks.
in_v4() {
  local a b c d n net base bits
  IFS=. read -r a b c d <<<"$1"
  n=$(((a << 24) | (b << 16) | (c << 8) | d))
  shift
  for net in "$@"; do
    base=${net%/*}
    bits=${net#*/}
    IFS=. read -r a b c d <<<"$base"
    if [ $(((((a << 24) | (b << 16) | (c << 8) | d) ^ n) >> (32 - bits))) -eq 0 ]; then return 0; fi
  done
  return 1
}

# setting NAME: NAME of compose.env, read as text, never run; empty when unset.
setting() {
  local line value=''
  if [ -r "$SETTINGS" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
      line=${line%$'\r'}
      if [[ $line =~ ^$1=(.*)$ ]]; then value=${BASH_REMATCH[1]}; fi
    done <"$SETTINGS"
  fi
  if [[ $value =~ ^\"(.*)\"$ || $value =~ ^\'(.*)\'$ ]]; then value=${BASH_REMATCH[1]}; fi
  printf '%s' "$value"
}

# backup_host: the S3 endpoint of the WAL archive at Scaleway, from the region; empty while the archive is off.
backup_host() {
  local region
  [ "$(setting EARTHX_WAL_ARCHIVE)" = on ] || return 0
  region=$(setting EARTHX_BACKUP_REGION)
  if [[ ! $region =~ ^(fr-par|nl-ams|pl-waw)$ ]]; then
    echo "docker-user: EARTHX_BACKUP_REGION is not fr-par, nl-ams or pl-waw; no backup endpoint allowed" >&2
    return 0
  fi
  printf 's3.%s.scw.cloud' "$region"
}

# public_addresses HOST NAME: the public IPv4 addresses of HOST, one per line; nothing for an empty host or no host name.
# NAME is the setting it comes from, for the messages. Exit 3 when the name does not resolve at all, so a refresh can
# keep what it has.
public_addresses() {
  local host=$1 name=$2 address answer
  [ -n "$host" ] || return 0
  if [[ ! $host =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]]; then
    echo "docker-user: $name is no host name; nothing allowed" >&2
    return 0
  fi
  if ! answer=$(getent ahostsv4 "$host" 2>/dev/null) || [ -z "$answer" ]; then
    echo "docker-user: $name did not resolve" >&2
    return 3
  fi
  while read -r address _; do
    if [[ ! $address =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then continue; fi
    if in_v4 "$address" "${BLOCKED_V4[@]}"; then
      echo "docker-user: $name resolves to a blocked address; not allowed" >&2
    else
      echo "$address"
    fi
  done <<<"$answer" | sort -u
}

# nameservers FILE: the addresses of its `nameserver` lines; nothing for a file that cannot be read.
nameservers() {
  if [ -r "$1" ]; then sed -n 's/^[[:space:]]*nameserver[[:space:]]\{1,\}\([^[:space:]#;]*\).*$/\1/p' "$1"; fi
}

# resolver_addresses: the server's resolvers as Docker hands them on to a container's embedded DNS: those of
# /etc/resolv.conf or, behind the local stub of systemd-resolved (127.0.0.53), those of systemd-resolved itself. Public
# IPv4 addresses only (auth-out has no IPv6), one per line.
resolver_addresses() {
  local servers address
  servers=$(nameservers "$RESOLV")
  if grep -qxF 127.0.0.53 <<<"$servers" && [ -r "$RESOLV_UPSTREAM" ]; then servers=$(nameservers "$RESOLV_UPSTREAM"); fi
  while read -r address; do
    if [[ ! $address =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then continue; fi
    if in_v4 "$address" "${BLOCKED_V4[@]}"; then
      echo "docker-user: a resolver of the server has a blocked address; not allowed" >&2
    else
      echo "$address"
    fi
  done <<<"$servers" | sort -u
}

# net_problem NETWORK: why NETWORK may not stand in the file of blocked networks; nothing if it may.
net_problem() {
  local net=$1 a b c d bits n mask
  if [[ ! $net =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})/([0-9]{1,2})$ ]]; then
    echo 'no IPv4 network in CIDR (a.b.c.d/n)'
    return
  fi
  a=$((10#${BASH_REMATCH[1]})) b=$((10#${BASH_REMATCH[2]})) c=$((10#${BASH_REMATCH[3]})) d=$((10#${BASH_REMATCH[4]}))
  bits=$((10#${BASH_REMATCH[5]}))
  if [ "$a" -gt 255 ] || [ "$b" -gt 255 ] || [ "$c" -gt 255 ] || [ "$d" -gt 255 ]; then
    echo 'a part of the address is above 255'
    return
  fi
  if [ "$bits" -lt 8 ] || [ "$bits" -gt 32 ]; then
    echo 'the prefix lies outside /8 to /32 (for everything: earthx-harvest stop)'
    return
  fi
  n=$(((a << 24) | (b << 16) | (c << 8) | d))
  mask=$(((0xFFFFFFFF << (32 - bits)) & 0xFFFFFFFF))
  if [ $((n & mask)) -ne "$n" ]; then
    n=$((n & mask))
    echo "host bits are set; the network is $((n >> 24)).$(((n >> 16) & 255)).$(((n >> 8) & 255)).$((n & 255))/$bits"
    return
  fi
  if [ "$net" != "$a.$b.$c.$d/$bits" ]; then
    echo "write it as $a.$b.$c.$d/$bits"
    return
  fi
  if in_v4 "$a.$b.$c.$d" "${BLOCKED_V4[@]}"; then
    echo 'a private or reserved network, blocked for every container anyway'
  fi
}

# read_nets: NETS = the networks of the file that apply, in its order without repeats; INVALID = the lines that do not
# (and those past MAX_NETS). A missing file blocks nothing.
read_nets() {
  local line
  NETS=()
  INVALID=0
  [ -r "$NETS_FILE" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    line=${line%%#*}
    line=${line//$'\r'/}
    line=${line//[[:space:]]/}
    [ -n "$line" ] || continue
    if [ -n "$(net_problem "$line")" ] || [ "${#NETS[@]}" -ge "$MAX_NETS" ]; then
      INVALID=$((INVALID + 1))
    elif ! printf '%s\n' "${NETS[@]}" | grep -qxF -- "$line"; then
      NETS+=("$line")
    fi
  done <"$NETS_FILE"
}

# write_status FILE TEXT: replaces FILE whole with TEXT; only a regular file or none, never a device or a link.
write_status() {
  if [ -L "$1" ] || { [ -e "$1" ] && [ ! -f "$1" ]; }; then
    echo "docker-user: the status file is no regular file; not written" >&2
    return 1
  fi
  printf '%s' "$2" >"$1.tmp"
  chmod 0644 "$1.tmp"
  mv -f "$1.tmp" "$1"
}

# net_blocks: brings EARTHX-NETBLOCK to the networks of the file, new ones first, then the stale ones out, and writes
# the status file.
net_blocks() {
  local current net
  read_nets
  current=$(iptables -w -S "$NET_CHAIN" | sed -n "s|^-A $NET_CHAIN -d \([0-9./]*\) -j $NET_CHAIN-REJECT\$|\1|p")
  for net in "${NETS[@]}"; do
    if ! grep -qxF -- "$net" <<<"$current"; then iptables -w -I "$NET_CHAIN" 1 -d "$net" -j "$NET_CHAIN-REJECT"; fi
  done
  while read -r net; do
    if [ -n "$net" ] && ! printf '%s\n' "${NETS[@]}" | grep -qxF -- "$net"; then
      iptables -w -D "$NET_CHAIN" -d "$net" -j "$NET_CHAIN-REJECT"
    fi
  done <<<"$current"
  write_status "$NETS_STATUS" "nets=${#NETS[@]}"$'\n'"invalid=$INVALID"$'\n'
  echo "docker-user: $NET_CHAIN blocks ${#NETS[@]} networks; $INVALID lines of the file not applied"
}

# net_rules: the chains of the blocked networks, IPv4 only; the networks themselves come from net_blocks.
net_rules() {
  local chain
  for chain in "$NET_CHAIN" "$NET_CHAIN-REJECT"; do
    iptables -w -n -L "$chain" >/dev/null 2>&1 || iptables -w -N "$chain"
  done
  iptables -w -F "$NET_CHAIN-REJECT"
  iptables -w -A "$NET_CHAIN-REJECT" -m limit --limit 6/min -j LOG --log-prefix 'earthx-netblock: '
  iptables -w -A "$NET_CHAIN-REJECT" -j REJECT --reject-with icmp-admin-prohibited
  iptables -w -F "$NET_CHAIN"
}

# allows_of CHAIN: the allows at the top of the IPv4 CHAIN, one "address protocol port" per line.
allows_of() {
  iptables -w -S "$1" |
    sed -n "s|^-A $1 -d \\([0-9.]*\\)/32 -p \\([a-z]*\\) -m [a-z]* --dport \\([0-9]*\\) -j RETURN\$|\\1 \\2 \\3|p"
}

# set_allows CHAIN WANTED: brings the allows at the top of the IPv4 CHAIN to WANTED (lines "address protocol port");
# new ones first, then the stale ones out, so a valid one is never missing.
set_allows() {
  local chain=$1 wanted=$2 current address proto port
  current=$(allows_of "$chain")
  while read -r address proto port; do
    if [ -n "$address" ] && ! grep -qxF "$address $proto $port" <<<"$current"; then
      iptables -w -I "$chain" 1 -d "$address" -p "$proto" --dport "$port" -j RETURN
    fi
  done <<<"$wanted"
  while read -r address proto port; do
    if [ -n "$address" ] && ! grep -qxF "$address $proto $port" <<<"$wanted"; then
      iptables -w -D "$chain" -d "$address" -p "$proto" --dport "$port" -j RETURN
    fi
  done <<<"$current"
}

# auth_allows: brings the allows of EARTHX-AUTH to TCP 587 of the relay's addresses and, while one of them is allowed,
# UDP and TCP 53 of the server's resolvers; those of EARTHX-SMTP to TCP 587 of the same addresses. Writes the status
# file.
auth_allows() {
  local host relays resolvers='' wanted='' smtp='' current address allowed dns state=unset resolved=0
  host=$(setting EARTHX_SMTP_HOST)
  current=$(allows_of EARTHX-AUTH)
  relays=$(public_addresses "$host" EARTHX_SMTP_HOST) || resolved=$?
  # A name that does not resolve for a moment keeps the allows it had; a wrong or emptied setting drops them.
  if [ "$resolved" = 3 ] && grep -q " tcp $AUTH_PORT\$" <<<"$current"; then
    echo "docker-user: the allows of the last answer stay" >&2
    relays=$(sed -n "s/ tcp $AUTH_PORT\$//p" <<<"$current")
  fi
  if [ -n "$relays" ]; then resolvers=$(resolver_addresses); fi
  for address in $relays; do smtp+="$address tcp $AUTH_PORT"$'\n'; done
  wanted=$smtp
  for address in $resolvers; do wanted+="$address udp $DNS_PORT"$'\n'"$address tcp $DNS_PORT"$'\n'; done
  set_allows EARTHX-AUTH "$wanted"
  set_allows "$SMTP_CHAIN" "$smtp"
  allowed=$(grep -c . <<<"$relays" || true)
  dns=$(grep -c . <<<"$resolvers" || true)
  if [ -n "$host" ]; then state='set'; fi
  write_status "$STATUS" "relay=$state"$'\n'"allowed=$allowed"$'\n'"resolvers=$dns"$'\n'

  echo "docker-user: EARTHX-AUTH allows $allowed relay addresses on port $AUTH_PORT" \
    "and $dns resolvers on port $DNS_PORT, $SMTP_CHAIN the same relay addresses (relay $state)"
}

# backup_allows: brings the allows of EARTHX-BACKUP to TCP 443 of the backup endpoint's addresses and, while one of them
# is allowed, UDP and TCP 53 of the server's resolvers, the same way as auth_allows.
backup_allows() {
  local host endpoints resolvers='' wanted='' current address resolved=0
  host=$(backup_host)
  current=$(allows_of "$BACKUP_CHAIN")
  endpoints=$(public_addresses "$host" 'the backup endpoint') || resolved=$?
  if [ "$resolved" = 3 ] && grep -q " tcp $BACKUP_PORT\$" <<<"$current"; then
    echo "docker-user: the allows of the last answer stay" >&2
    endpoints=$(sed -n "s/ tcp $BACKUP_PORT\$//p" <<<"$current")
  fi
  if [ -n "$endpoints" ]; then resolvers=$(resolver_addresses); fi
  for address in $endpoints; do wanted+="$address tcp $BACKUP_PORT"$'\n'; done
  for address in $resolvers; do wanted+="$address udp $DNS_PORT"$'\n'"$address tcp $DNS_PORT"$'\n'; done
  set_allows "$BACKUP_CHAIN" "$wanted"
  echo "docker-user: $BACKUP_CHAIN allows $(grep -c . <<<"$endpoints" || true) addresses of the backup endpoint on" \
    "port $BACKUP_PORT and $(grep -c . <<<"$resolvers" || true) resolvers on port $DNS_PORT"
}

# smtp_rules IPT REJECT: the chain for port 587 from the other container networks; for IPv6 it rejects all (the
# relay's allows are IPv4 only).
smtp_rules() {
  local ipt=$1 reject=$2 chain
  for chain in "$SMTP_CHAIN" "$SMTP_CHAIN-BLOCKED"; do
    "$ipt" -w -n -L "$chain" >/dev/null 2>&1 || "$ipt" -w -N "$chain"
  done
  "$ipt" -w -F "$SMTP_CHAIN-BLOCKED"
  "$ipt" -w -A "$SMTP_CHAIN-BLOCKED" -m limit --limit 6/min -j LOG --log-prefix 'earthx-smtp-blocked: '
  "$ipt" -w -A "$SMTP_CHAIN-BLOCKED" -j REJECT --reject-with "$reject"
  "$ipt" -w -F "$SMTP_CHAIN"
  "$ipt" -w -A "$SMTP_CHAIN" -j "$SMTP_CHAIN-BLOCKED"
}

# outlet_rules IPT REJECT CHAIN PREFIX: the chain of a network with one way out (Keycloak's auth-out, the backup-out of
# postgres): its allows come from auth_allows or backup_allows, the rest is logged with PREFIX and rejected. For IPv6
# it rejects all (neither network has IPv6).
outlet_rules() {
  local ipt=$1 reject=$2 chain=$3 prefix=$4 name
  for name in "$chain" "$chain-BLOCKED"; do
    "$ipt" -w -n -L "$name" >/dev/null 2>&1 || "$ipt" -w -N "$name"
  done
  "$ipt" -w -F "$chain-BLOCKED"
  "$ipt" -w -A "$chain-BLOCKED" -m limit --limit 6/min -j LOG --log-prefix "$prefix"
  "$ipt" -w -A "$chain-BLOCKED" -j REJECT --reject-with "$reject"
  "$ipt" -w -F "$chain"
  "$ipt" -w -A "$chain" -j "$chain-BLOCKED"
}

rules() {   # $1 iptables or ip6tables, $2 the ICMP type of the reject, then the blocked networks
  local ipt=$1 reject=$2 chain net bridge port
  shift 2
  for chain in DOCKER-USER EARTHX-EGRESS EARTHX-BLOCKED; do
    "$ipt" -w -n -L "$chain" >/dev/null 2>&1 || "$ipt" -w -N "$chain"
  done

  "$ipt" -w -F EARTHX-BLOCKED
  "$ipt" -w -A EARTHX-BLOCKED -m limit --limit 6/min -j LOG --log-prefix 'earthx-egress-blocked: '
  "$ipt" -w -A EARTHX-BLOCKED -j REJECT --reject-with "$reject"

  "$ipt" -w -F EARTHX-EGRESS
  for bridge in "${BRIDGES[@]}"; do
    "$ipt" -w -A EARTHX-EGRESS -o "$bridge" -j RETURN
  done
  for net in "$@"; do
    "$ipt" -w -A EARTHX-EGRESS -d "$net" -j EARTHX-BLOCKED
  done

  "$ipt" -w -F DOCKER-USER
  # M6-31: the blocked networks first, before the established connections, so a connection under way ends too.
  if [ "$ipt" = iptables ]; then
    for bridge in "${BRIDGES[@]}"; do
      "$ipt" -w -A DOCKER-USER -i "$bridge" -j "$NET_CHAIN"
    done
  fi
  "$ipt" -w -A DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
  "$ipt" -w -A DOCKER-USER -i "$AUTH_BRIDGE" -j EARTHX-AUTH
  "$ipt" -w -A DOCKER-USER -i "$BACKUP_BRIDGE" -j "$BACKUP_CHAIN"
  for bridge in "${BRIDGES[@]}"; do
    "$ipt" -w -A DOCKER-USER -i "$bridge" -p tcp --dport "$AUTH_PORT" -j "$SMTP_CHAIN"
  done
  for bridge in "${BRIDGES[@]}"; do
    "$ipt" -w -A DOCKER-USER -i "$bridge" -j EARTHX-EGRESS
    "$ipt" -w -A DOCKER-USER -i "$bridge" -j RETURN
  done
  for port in "${INBOUND[@]}"; do
    "$ipt" -w -A DOCKER-USER -p "${port%%:*}" -m conntrack --ctorigdstport "${port#*:}" -j RETURN
  done
  "$ipt" -w -A DOCKER-USER -j DROP

  # Without Docker's jump the chain is never evaluated: Docker runs with another firewall backend (nftables has no
  # DOCKER-USER) or with iptables switched off. Then the rules above protect nothing, so say so and fail.
  if ! "$ipt" -w -C FORWARD -j DOCKER-USER 2>/dev/null; then
    echo "docker-user: FORWARD does not jump to DOCKER-USER in $ipt; is Docker running with its iptables backend?" >&2
    return 1
  fi
}

case ${1-} in
  '') ;;
  --relay)
    for chain in EARTHX-AUTH "$SMTP_CHAIN" "$BACKUP_CHAIN"; do
      if ! iptables -w -n -L "$chain" >/dev/null 2>&1; then
        echo "docker-user: $chain is missing; earthx-docker-user.service sets the chains after the start of Docker" >&2
        exit 1
      fi
    done
    auth_allows
    backup_allows
    exit 0
    ;;
  --nets)
    if ! iptables -w -n -L "$NET_CHAIN" >/dev/null 2>&1; then
      echo "docker-user: $NET_CHAIN is missing; earthx-docker-user.service sets it after the start of Docker" >&2
      exit 1
    fi
    net_blocks
    exit 0
    ;;
  --valid)
    [ "$#" -eq 2 ] || { echo "usage: earthx-docker-user --valid NETWORK" >&2; exit 2; }
    problem=$(net_problem "$2")
    if [ -n "$problem" ]; then echo "$problem" >&2; exit 1; fi
    exit 0
    ;;
  *) echo "usage: earthx-docker-user [--relay | --nets | --valid NETWORK]" >&2; exit 2 ;;
esac

net_rules
outlet_rules iptables icmp-admin-prohibited EARTHX-AUTH 'earthx-auth-blocked: '
outlet_rules ip6tables icmp6-adm-prohibited EARTHX-AUTH 'earthx-auth-blocked: '
outlet_rules iptables icmp-admin-prohibited "$BACKUP_CHAIN" 'earthx-backup-blocked: '
outlet_rules ip6tables icmp6-adm-prohibited "$BACKUP_CHAIN" 'earthx-backup-blocked: '
smtp_rules iptables icmp-admin-prohibited
smtp_rules ip6tables icmp6-adm-prohibited
rules iptables icmp-admin-prohibited "${BLOCKED_V4[@]}"
rules ip6tables icmp6-adm-prohibited "${BLOCKED_V6[@]}"
auth_allows
backup_allows
net_blocks
echo "docker-user: DOCKER-USER set for IPv4 (${#BLOCKED_V4[@]} networks) and IPv6 (${#BLOCKED_V6[@]} networks)"
