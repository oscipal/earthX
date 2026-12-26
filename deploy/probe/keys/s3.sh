#!/usr/bin/env bash
# The S3 fixture of the stack probe with the overlay keys (M5-46; docs/plans/m5/m5-46-gateway-nachweis.md §7): Silo in
# the network of the probe, as data.probe.invalid, without a way out. Runs in the image of Silo, never on the server.
#
#   bash s3.sh setup    the bucket probe-keyed, its check object (1 KiB), the one scene prepare.py wrote (M5-47) and the
#                       two users of the browser steps with the right to read it (read-policy.json)
#   bash s3.sh revoke   the second user goes (step N5): its key is unknown to Silo from now on
#   bash s3.sh renew    the first user gets another secret (M5-47 step K6): its stored key no longer signs right, the
#                       answer of Silo is SignatureDoesNotMatch, as CDSE's for a deleted or expired key
#   bash s3.sh store    the bucket earthx-probe in the second Silo, store.probe.invalid, the object store of api and
#                       worker (M5-48); plain HTTP inside the network of the probe, as the object store of the local stack
#
# The keys of the two users are canaries in the repo, unmistakably no real key (plan §7.1). The root user and password
# of Silo are throwaway values of the start (stack-probe.ps1) and only go from the secret files into the environment of
# mc. mc trusts the certificate of the probe (volume s3-trust in its folder of CAs), nothing else is skipped. Prints
# fixed words only; the image has no sed or grep.
set -euo pipefail

BUCKET=probe-keyed
USERS=(AKIAPROBEGUELTIG0001 AKIAPROBEGUELTIG0002)
SECRETS=(probe-gueltig-secret-0000-0001 probe-gueltig-secret-0000-0002)
RENEWED=probe-gueltig-secret-0000-0011

root() {
  MC_HOST_root="https://$(cat /run/secrets/access_key):$(cat /run/secrets/secret_key)@data.probe.invalid"
  export MC_HOST_root
  for _ in $(seq 1 60); do mc ready root >/dev/null 2>&1 && return 0; sleep 1; done
  echo 'FEHLER s3: Silo antwortet nicht unter data.probe.invalid' >&2
  exit 1
}

setup() {
  root
  mc mb --ignore-existing "root/$BUCKET" >/dev/null
  printf '%01024d' 0 | mc pipe "root/$BUCKET/check.bin" >/dev/null
  mc cp /scene/scene.tif "root/$BUCKET/scenes/probe-keyed-scene.tif" >/dev/null
  mc admin policy create root probe-read /probe/keys/read-policy.json >/dev/null
  for n in 0 1; do
    mc admin user add root "${USERS[$n]}" "${SECRETS[$n]}" >/dev/null
    mc admin policy attach root probe-read --user "${USERS[$n]}" >/dev/null
  done
  echo 'ok s3: Bucket, Pruefobjekt, Szene und zwei Nutzer mit Leserecht'
}

revoke() {
  root
  mc admin user remove root "${USERS[1]}" >/dev/null
  echo 'ok s3: zweiter Nutzer entfernt'
}

renew() {
  root
  mc admin user add root "${USERS[0]}" "$RENEWED" >/dev/null
  echo 'ok s3: erster Nutzer mit neuem Secret'
}

store() {
  MC_HOST_store="http://$(cat /run/secrets/access_key):$(cat /run/secrets/secret_key)@store.probe.invalid:9000"
  export MC_HOST_store
  for _ in $(seq 1 60); do mc ready store >/dev/null 2>&1 && break; sleep 1; done
  if ! mc ready store >/dev/null 2>&1; then
    echo 'FEHLER s3: Silo antwortet nicht unter store.probe.invalid' >&2
    exit 1
  fi
  mc mb --ignore-existing store/earthx-probe >/dev/null
  echo 'ok s3: Bucket des Objektspeichers der Probe'
}

case ${1:-} in
  setup) setup ;;
  revoke) revoke ;;
  renew) renew ;;
  store) store ;;
  *) echo 'usage: s3.sh setup|revoke|renew|store' >&2; exit 2 ;;
esac
