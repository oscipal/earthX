#!/usr/bin/env bash
# Start of Postgres with pgBackRest in the service `postgres` (M6-23; docs/plans/m6/m6-23-sicherung-wal.md §3, §4).
#
#   start.sh postgres [-c setting=value]...
#
# The entrypoint of the service: runs as root before the image's own docker-entrypoint.sh, to which it hands its
# arguments. It writes what pgBackRest needs beyond deploy/pgbackrest/pgbackrest.conf into the tmpfs CONF_DIR, readable
# by the user postgres alone: always the role pgBackRest connects as (POSTGRES_USER), and with EARTHX_WAL_ARCHIVE=on
# repo2 at Scaleway, with the key of the application earthx-wal and the passphrase of the repository (S26, S27) from
# the secret files. No value lands in the environment, in `docker inspect` or on a command line; the output names
# files and settings, never values. With the switch off (the default) there is no repo2 and Postgres archives nothing
# (archive_mode=off in compose.prod.yaml).
set -euo pipefail

SECRETS=${EARTHX_WAL_SECRETS:-/run/secrets/wal}
CONF_DIR=${EARTHX_WAL_CONF_DIR:-/etc/pgbackrest/conf.d}
# The repository's volume and the spool of archive-async; volumes from before this image may belong to root.
DATA_DIRS=${EARTHX_WAL_DATA_DIRS:-/var/lib/pgbackrest /var/spool/pgbackrest}
ENTRYPOINT=${EARTHX_WAL_ENTRYPOINT:-docker-entrypoint.sh}
OWNER=${EARTHX_WAL_OWNER:-postgres}

die() { printf 'postgres start: %s\n' "$*" >&2; exit 1; }

# secret NAME PATTERN WANT: the one line of the file NAME under $SECRETS if it matches PATTERN; stops otherwise. The
# pattern keeps the value to one word, so it cannot add a line to the configuration.
secret() {
  local path=$SECRETS/$1 value
  [ -f "$path" ] || die "wal/$1: missing"
  value=$(<"$path")
  [[ $value =~ $2 ]] || die "wal/$1: want $3"
  printf '%s' "$value"
}

[[ ${POSTGRES_USER-} =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || die "POSTGRES_USER: want a role name"
switch=${EARTHX_WAL_ARCHIVE:-off}
case $switch in
  on | off) ;;
  *) die "EARTHX_WAL_ARCHIVE: want on or off" ;;
esac

umask 077
mkdir -p "$CONF_DIR"
for dir in $DATA_DIRS; do
  mkdir -p "$dir"
  chown "$OWNER:$OWNER" "$dir"
  chmod 0750 "$dir"
done
conf=$CONF_DIR/earthx.conf
printf '[earthx]\npg1-user=%s\n' "$POSTGRES_USER" >"$conf.tmp"

if [ "$switch" = on ]; then
  region=${EARTHX_BACKUP_REGION-}
  bucket=${EARTHX_WAL_BUCKET-}
  [[ $region =~ ^(fr-par|nl-ams|pl-waw)$ ]] || die "EARTHX_BACKUP_REGION: want fr-par, nl-ams or pl-waw"
  [[ $bucket =~ ^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$ ]] || die "EARTHX_WAL_BUCKET: want a bucket name"
  key=$(secret s3_access_key '^[A-Za-z0-9+/=._-]{16,}$' 'one line, 16 or more of A-Z a-z 0-9 + / = . _ -')
  secret_key=$(secret s3_secret_key '^[A-Za-z0-9+/=._-]{16,}$' 'one line, 16 or more of A-Z a-z 0-9 + / = . _ -')
  pass=$(secret cipher_pass '^[A-Za-z0-9+/=]{64,}$' 'one line, 64 or more of A-Z a-z 0-9 + / = (openssl rand -base64 48)')
  # repo2: the bucket with Object Lock (COMPLIANCE, 30 days, W3 = 1), encrypted by pgBackRest (W4 = 1); 4 full backups
  # (W5 = 1). expire deletes without a version ID, which only sets delete markers under the lock (plan §4.3).
  {
    printf '[global]\n'
    printf '%s=%s\n' repo2-type s3 repo2-path /earthx repo2-s3-bucket "$bucket" repo2-s3-region "$region" \
      repo2-s3-endpoint "s3.$region.scw.cloud" repo2-s3-key "$key" repo2-s3-key-secret "$secret_key" \
      repo2-cipher-type aes-256-cbc repo2-cipher-pass "$pass" repo2-retention-full 4 repo2-retention-history 30 \
      repo2-bundle y repo2-block y
  } >>"$conf.tmp"
  unset key secret_key pass
  echo "postgres start: WAL archive on, repo1 and repo2"
else
  echo "postgres start: WAL archive off"
fi
chown "$OWNER:$OWNER" "$CONF_DIR" "$conf.tmp"
chmod 0700 "$CONF_DIR"
mv -f "$conf.tmp" "$conf"

exec "$ENTRYPOINT" "$@"
