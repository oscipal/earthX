#!/usr/bin/env bash
# Rules of the iptables chain DOCKER-USER (M6-05, docs/plans/m6/m6-05-server-einrichten.md §3.4), for IPv4 and IPv6:
#
# - Egress (KLAERUNGEN B8, stage 2 on the network level): a container reaches no private, shared, link-local or
#   metadata address and no multicast, except other containers on Docker's own bridges. The gateway's checks in the
#   code stay; this holds even for a process that bypasses them.
# - Ingress: from outside, a container is reachable only on 80 and 443 (the proxy of M6-04), also when a port is
#   published by mistake.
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
  "$ipt" -w -A DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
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

rules iptables icmp-admin-prohibited "${BLOCKED_V4[@]}"
rules ip6tables icmp6-adm-prohibited "${BLOCKED_V6[@]}"
echo "docker-user: DOCKER-USER set for IPv4 (${#BLOCKED_V4[@]} networks) and IPv6 (${#BLOCKED_V6[@]} networks)"
