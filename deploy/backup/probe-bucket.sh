#!/usr/bin/env bash
# Probes of the backup bucket at Scaleway, once after it is set up (M6-08 N1; docs/betrieb.md §10.3 step 9), and of
# the bucket of the WAL archive (M6-23; docs/plans/m6/m6-23-sicherung-wal.md §4.2; docs/betrieb.md §10.6).
#
#   bash probe-bucket.sh [--wal]
#
# With --wal the key is that of the application earthx-wal, which pgBackRest uses: it must also delete without a version
# (expire, which under the lock only sets a delete marker), list and read old versions (--repo-target-time) and upload
# in parts with Content-MD5; deleting a version stays refused.
# Runs in the container of the AWS CLI on Otto's computer (docs/betrieb.md §10.3). Asks for the region, the bucket,
# the key of the application (earthx-backup, with --wal earthx-wal) and Otto's own short-lived key, without echo;
# prints one line per probe, `ok` or `FAIL`, never a key or the bucket. Every write it tries with the application's key
# sends what is there already (the same lock, lifecycle and policy), so a probe that wrongly succeeds changes nothing.
# The probe objects stay under probe/ until the lifecycle removes them after their 30 days.
# Exit 0: every probe as wanted; 1: at least one FAIL; 2: input missing.
set -euo pipefail
case ${1:-} in
  '') APP=earthx-backup WAL=0 ;;
  --wal) APP=earthx-wal WAL=1 ;;
  *) echo 'usage: bash probe-bucket.sh [--wal]' >&2; exit 2 ;;
esac
export AWS_REQUEST_CHECKSUM_CALCULATION=when_required AWS_RESPONSE_CHECKSUM_VALIDATION=when_required AWS_PAGER=""

read -rp 'region (fr-par): ' REGION
read -rp 'bucket: ' BUCKET
read -rsp "key of $APP, access key: " APP_ID; echo
read -rsp "key of $APP, secret key: " APP_SECRET; echo
read -rsp 'your own key, access key: ' OWNER_ID; echo
read -rsp 'your own key, secret key: ' OWNER_SECRET; echo
for value in "$REGION" "$BUCKET" "$APP_ID" "$APP_SECRET" "$OWNER_ID" "$OWNER_SECRET"; do
  [ -n "$value" ] || { echo 'probe: an input is empty' >&2; exit 2; }
done

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
failed=0
ok() { printf 'ok    %s\n' "$1"; }
fail() { printf 'FAIL  %s\n' "$1"; failed=1; }

# as WHO OPERATION ARGS...: the AWS CLI with the key of app or owner; the keys only in the environment of this call.
# Output goes to $work/out, errors to $work/err; neither is printed.
as() {
  local id sk operation=$2
  if [ "$1" = app ]; then id=$APP_ID sk=$APP_SECRET; else id=$OWNER_ID sk=$OWNER_SECRET; fi
  shift 2
  AWS_ACCESS_KEY_ID=$id AWS_SECRET_ACCESS_KEY=$sk AWS_DEFAULT_REGION=$REGION \
    aws --endpoint-url "https://s3.$REGION.scw.cloud" s3api "$operation" --bucket "$BUCKET" "$@" \
    >"$work/out" 2>"$work/err"
}
denied() { grep -qE 'AccessDenied|Forbidden|\(403\)' "$work/err"; }

# expect_denied NAME ARGS...: the application must not be able to do this.
expect_denied() {
  local name=$1
  shift
  if as app "$@"; then fail "$name: allowed for $APP"
  elif denied; then ok "$name: refused for $APP"
  else fail "$name: neither allowed nor refused ($(grep -oE '\([A-Za-z]+\)' "$work/err" | head -n1))"; fi
}

# retention_days KEY VERSION: whole days left on the lock of that version, read with Otto's key.
retention_days() {
  as owner get-object-retention --key "$1" --version-id "$2" --query 'Retention.[Mode,RetainUntilDate]' --output text \
    || return 1
  read -r mode until <"$work/out"
  [ "$mode" = COMPLIANCE ] || return 1
  echo $(( ($(date -u -d "$until" +%s) - $(date -u +%s)) / 86400 ))
}

stamp=$(date -u +%Y%m%dT%H%M%SZ)
key=probe/$stamp.txt
printf 'probe %s\n' "$stamp" >"$work/probe.txt"
# Content-MD5 is the base64 of the binary digest; md5sum prints it in hex.
md5=$(printf '%b' "$(md5sum <"$work/probe.txt" | cut -c1-32 | sed 's/../\\x&/g')" | base64)

# The bucket as Otto set it up.
if as owner get-bucket-versioning && grep -q Enabled "$work/out"; then ok "versioning on"; else fail "versioning on"; fi
if as owner get-object-lock-configuration --query 'ObjectLockConfiguration.Rule.DefaultRetention.[Mode,Days]' \
  --output text && [ "$(tr -s '\t ' ' ' <"$work/out")" = "COMPLIANCE 30" ]; then
  ok "default retention COMPLIANCE 30 days"
else fail "default retention COMPLIANCE 30 days"; fi
if as owner get-object-lock-configuration --query ObjectLockConfiguration --output json; then cp "$work/out" "$work/lock.json"
else fail "read the lock configuration"; fi
if as owner get-bucket-lifecycle-configuration && cp "$work/out" "$work/lifecycle.json" \
  && grep -q NoncurrentVersionExpiration "$work/lifecycle.json" && grep -q ExpiredObjectDeleteMarker "$work/lifecycle.json" \
  && { [ "$WAL" -eq 0 ] || grep -q AbortIncompleteMultipartUpload "$work/lifecycle.json"; }; then
  ok "lifecycle: old versions, orphaned delete markers$([ "$WAL" -eq 0 ] || echo ', incomplete uploads')"
else fail "lifecycle: old versions, orphaned delete markers$([ "$WAL" -eq 0 ] || echo ', incomplete uploads')"; fi
if as owner get-bucket-policy --query Policy --output text; then cp "$work/out" "$work/policy.json"
else fail "read the bucket policy"; fi

# What the backup does: one PUT with Content-MD5, reading back, listing.
if as app put-object --key "$key.nomd5" --body "$work/probe.txt"; then ok "O-S3: a PUT without Content-MD5 is taken"
else ok "O-S3: a PUT without Content-MD5 is refused (rclone always sends it)"; fi
if as app put-object --key "$key" --body "$work/probe.txt" --content-md5 "$md5" --query VersionId --output text; then
  version=$(<"$work/out")
  ok "PUT with Content-MD5 by $APP"
else
  fail "PUT with Content-MD5 by $APP"
  version=""
fi
if as app get-object --key "$key" "$work/back.txt" && [ "$(md5sum <"$work/probe.txt")" = "$(md5sum <"$work/back.txt")" ]; then
  ok "GET by $APP"
else fail "GET by $APP"; fi
if as app list-objects-v2 --prefix probe/ --max-items 5; then ok "LIST by $APP"; else fail "LIST by $APP"; fi
if [ -n "$version" ] && days=$(retention_days "$key" "$version") && [ "$days" -ge 29 ]; then
  ok "the new object is locked in COMPLIANCE for $days days"
else fail "the new object is locked in COMPLIANCE for 29 days or more"; fi

if [ "$WAL" -eq 1 ]; then
  # pgBackRest uploads a large file in parts, each with Content-MD5 (plan §4.2).
  if as app create-multipart-upload --key "$key.parts" --query UploadId --output text && upload=$(<"$work/out") \
    && as app upload-part --key "$key.parts" --upload-id "$upload" --part-number 1 --body "$work/probe.txt" \
      --content-md5 "$md5" --query ETag --output json \
    && printf '{"Parts": [{"ETag": %s, "PartNumber": 1}]}' "$(<"$work/out")" >"$work/parts.json" \
    && as app complete-multipart-upload --key "$key.parts" --upload-id "$upload" --multipart-upload "file://$work/parts.json"
  then ok "upload in parts with Content-MD5 by $APP"; else fail "upload in parts with Content-MD5 by $APP"; fi
  # expire: a DELETE without a version only sets a delete marker; the locked version stays readable.
  if [ -n "$version" ] && as app delete-object --key "$key"; then
    if as app get-object --key "$key" "$work/gone.txt"; then fail "DELETE without a version: the object is still current"
    elif as app get-object --key "$key" --version-id "$version" "$work/back.txt" \
      && [ "$(md5sum <"$work/probe.txt")" = "$(md5sum <"$work/back.txt")" ]; then
      ok "DELETE without a version by $APP sets a delete marker; the old version is readable"
    else fail "DELETE without a version: the old version is not readable"; fi
  else fail "DELETE without a version by $APP"; fi
  if as app list-object-versions --prefix probe/ --max-items 5; then ok "LIST of versions by $APP"
  else fail "LIST of versions by $APP"; fi
else
  # What the key must not do. Each write sends what is there already.
  expect_denied "DELETE (delete marker)" delete-object --key "$key"
fi
[ -z "$version" ] || expect_denied "DELETE of the version" delete-object --key "$key" --version-id "$version"
[ -z "$version" ] || expect_denied "shorter retention" put-object-retention --key "$key" --version-id "$version" \
  --retention "Mode=COMPLIANCE,RetainUntilDate=$(date -u -d '+1 day' +%Y-%m-%dT%H:%M:%SZ)"
[ -z "$version" ] || expect_denied "legal hold" put-object-legal-hold --key "$key" --version-id "$version" \
  --legal-hold Status=OFF
expect_denied "lock configuration" put-object-lock-configuration --object-lock-configuration "file://$work/lock.json"
[ ! -s "$work/lifecycle.json" ] || expect_denied "lifecycle" put-bucket-lifecycle-configuration \
  --lifecycle-configuration "file://$work/lifecycle.json"
[ ! -s "$work/policy.json" ] || expect_denied "bucket policy" put-bucket-policy --policy "file://$work/policy.json"
expect_denied "versioning" put-bucket-versioning --versioning-configuration Status=Enabled

# A shorter lock in the header of a PUT is refused or ignored: the object keeps the default.
short=$(date -u -d '+1 day' +%Y-%m-%dT%H:%M:%SZ)
if as app put-object --key "$key.short" --body "$work/probe.txt" --content-md5 "$md5" --object-lock-mode COMPLIANCE \
  --object-lock-retain-until-date "$short" --query VersionId --output text; then
  short_version=$(<"$work/out")
  if days=$(retention_days "$key.short" "$short_version") && [ "$days" -ge 29 ]; then
    ok "a shorter lock in the header is ignored ($days days)"
  else fail "a shorter lock in the header took effect"; fi
elif denied; then ok "a shorter lock in the header is refused"
else fail "a PUT with a lock in the header neither taken nor refused"; fi

# COMPLIANCE: not even Otto deletes a locked version (O-S1).
if [ -n "$version" ]; then
  if as owner delete-object --key "$key" --version-id "$version"; then fail "O-S1: the owner deleted a locked version"
  else ok "O-S1: the owner cannot delete a locked version"; fi
  if as owner delete-object --key "$key" --version-id "$version" --bypass-governance-retention; then
    fail "O-S1: the owner deleted a locked version with bypass"
  else ok "O-S1: no bypass in COMPLIANCE"; fi
fi

unset APP_ID APP_SECRET OWNER_ID OWNER_SECRET
if [ "$failed" -eq 0 ]; then echo 'probe: all as wanted'; else echo 'probe: at least one FAIL'; exit 1; fi
