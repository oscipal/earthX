#!/usr/bin/env bash
# Calls deploy/release.sh on the server over SSH, from the job `deploy` of .github/workflows/release.yml (M6-07;
# docs/plans/m6/m6-07-deployment.md §3.2).
#
#   deploy/ship.sh
#
# Everything comes from the environment, which the job fills from the job `images` and the environment `production`:
#   DEPLOY_SSH_KEY     private key (secret); the server runs only release.sh for it
#   DEPLOY_HOST        address of the server (secret, so GitHub masks it)
#   DEPLOY_KNOWN_HOST  the host key as `earthx-prod <type> <key>`, without an address (variable)
#   RELEASE_COMMIT, IMAGE_POSTGRES, IMAGE_APP, IMAGE_WORKER, IMAGE_SEARCH, IMAGE_FRONTEND
#
# Checks each value with the patterns release.sh uses, writes key and host key to a private temporary directory that
# is removed at the end, never prints a value or the address, and exits with the exit code of release.sh
# (0 rolled out, 1 failed before the swap, 2 back on the release before, 3 no way back, 4 busy, 64 wrong words);
# 255 when ssh itself failed.
set -euo pipefail

ALIAS=earthx-prod
USER_ON_SERVER=earthx

die() { printf 'ship: %s\n' "$*" >&2; exit 64; }

for name in DEPLOY_SSH_KEY DEPLOY_HOST DEPLOY_KNOWN_HOST RELEASE_COMMIT IMAGE_POSTGRES IMAGE_APP IMAGE_WORKER \
  IMAGE_SEARCH IMAGE_FRONTEND; do
  [ -n "${!name:-}" ] || die "$name is missing or empty"
done
[[ $RELEASE_COMMIT =~ ^[0-9a-f]{40}$ ]] || die "RELEASE_COMMIT is not a full commit SHA"
for image in postgres app worker search frontend; do
  name=IMAGE_${image^^}
  [[ ${!name} =~ ^ghcr\.io/[a-z0-9-]+/earthx-$image@sha256:[0-9a-f]{64}$ ]] || die "$name is not a GHCR reference with digest"
done
[[ $DEPLOY_HOST =~ ^[A-Za-z0-9][A-Za-z0-9.:-]*$ ]] || die "DEPLOY_HOST is not a host name or address"
[[ $DEPLOY_KNOWN_HOST =~ ^$ALIAS\ (ssh-ed25519|ecdsa-sha2-nistp256|ssh-rsa)\ [A-Za-z0-9+/=]+$ ]] \
  || die "DEPLOY_KNOWN_HOST is not one line '$ALIAS <type> <key>'"

dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
chmod 0700 "$dir"
(umask 077 && printf '%s\n' "$DEPLOY_SSH_KEY" >"$dir/key" && printf '%s\n' "$DEPLOY_KNOWN_HOST" >"$dir/known_hosts")

status=0
ssh -n -i "$dir/key" -F /dev/null \
  -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$dir/known_hosts" \
  -o GlobalKnownHostsFile=/dev/null -o HostKeyAlias="$ALIAS" -o LogLevel=ERROR -o ConnectTimeout=20 \
  -o ServerAliveInterval=30 -o ServerAliveCountMax=4 \
  "$USER_ON_SERVER@$DEPLOY_HOST" \
  deploy "$RELEASE_COMMIT" "$IMAGE_POSTGRES" "$IMAGE_APP" "$IMAGE_WORKER" "$IMAGE_SEARCH" "$IMAGE_FRONTEND" \
  || status=$?

case $status in
  0) printf 'ship: rolled out\n' ;;
  1) printf 'ship: failed before the swap; the running release is unchanged\n' ;;
  2) printf 'ship: failed; back on the release that ran before\n' ;;
  3) printf 'ship: failed without a way back; docs/betrieb.md §4\n' ;;
  4) printf 'ship: busy (another release, a harvest run or a backup); re-run this job later\n' ;;
  255) printf 'ship: ssh failed or the connection broke; a started release ends on the server: release.sh status\n' ;;
  *) printf 'ship: release.sh ended with %s\n' "$status" ;;
esac
exit "$status"
