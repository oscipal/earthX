#!/bin/sh
# The probe only (M6-37, docs/plans/m6/m6-37-operator-reset.md §5): in the container `proxy` of the project
# earthx-auth-probe, after op-mail.sh. One line per mail to op@probe.invalid, oldest first: whether it was read in
# Mailpit, and where its link leads. The link of an admin's mail is opened, which uses nothing up. That of "Forgot
# password?" is only named by its kind: every time it is opened counts as a failed sign-in and would lock the account.
# Then the address of the newest mail of the admin, alone on its page; exit 1 when its link does not lead to the page
# with the actions, twice. Prints no link of a mail.
set -u

ORIGIN=http://localhost:18080
MAILPIT=http://mailpit:8025
# Basic Auth probe/probe, the throwaway value of the probe (compose.probe.yaml).
BASIC='Authorization: Basic cHJvYmU6cHJvYmU='
WORK=$(mktemp -d)
trap 'rm -rf -- "$WORK"' EXIT

# page ID: where the link of the mail leads. busybox writes no body on an error, so there the status has to do.
page() {
  url=$(wget -q -T 20 -O - "$MAILPIT/view/$1.txt" | grep -o "$ORIGIN/auth/[^ ]*action-token[^ ]*" | head -n 1 | tr -d '\r')
  kind=$(printf '%s==' "${url##*key=}" | cut -d. -f2 | tr '_-' '/+' | base64 -d 2>/dev/null | grep -o '"typ":"[^"]*"')
  if [ "$kind" != '"typ":"execute-actions"' ]; then
    echo 'Reset, fuer Operatoren gesperrt (nicht geoeffnet)'
    return
  fi
  wget -S -q -T 20 -O "$WORK/body" --header "$BASIC" "$url" 2>"$WORK/headers"
  status=$(sed -n 's/^  HTTP\/[0-9.]* \([0-9][0-9][0-9]\).*/\1/p' "$WORK/headers" | tail -n 1)
  case $status in
    200) if grep -q kc-info-message "$WORK/body"; then echo 'Seite mit den Aktionen'; else echo 'andere Seite (200)'; fi ;;
    400) echo 'abgelaufen oder schon benutzt (400)' ;;
    *) echo "Status ${status:-keiner}" ;;
  esac
}

wget -q -T 20 -O - "$MAILPIT/api/v1/search?query=to:op%40probe.invalid&limit=50" | sed 's/{"ID":/\n&/g' \
  | sed -n 's/^{"ID":"\([^"]*\)".*"Read":\([a-z]*\).*"Subject":"\([^"]*\)","Created":"[^T]*T\([0-9:]*\).*/\1 \2 \4 \3/p' \
  | sed -n '1!G;h;$p' >"$WORK/mails"
newest=
while read -r id read time subject; do
  case $read in true) read=gelesen ;; *) read=ungelesen ;; esac
  printf 'Mail    %s UTC "%s" (%s): %s\n' "$time" "$subject" "$read" "$(page "$id")"
  if [ "$subject" = 'Update Your Account' ]; then newest=$id; fi
done <"$WORK/mails"

if [ -z "$newest" ] || [ "$(page "$newest")" != 'Seite mit den Aktionen' ]; then
  printf 'FEHLER  der Link der neuesten Mail des Admins fuehrt nicht zur Seite mit den Aktionen\n'
  exit 1
fi
printf 'ok      der Link der neuesten Mail fuehrt zur Seite mit den Aktionen, auch beim zweiten Oeffnen\n'
printf 'Mail fuer E14: http://localhost:18025/view/%s.html\n' "$newest"
