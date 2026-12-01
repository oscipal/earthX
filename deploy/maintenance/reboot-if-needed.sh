#!/usr/bin/env bash
# Reboot after an update that needs it, but never during a harvest run (M6-10) or a backup (M6-08)
# (M6-05, plan §4 J3; docs/betrieb.md §3). Run by earthx-reboot.timer once a day.
#
# The shared lock /run/lock/earthx.lock: a harvest run and a backup each hold it shared (`flock -s`) while they
# run, so they do not block each other. This script takes it exclusively without waiting; while anyone holds it,
# it skips and the timer tries again the next day at the same time. It keeps the lock until the reboot, so no run
# starts in between.
set -euo pipefail
LOCK=${EARTHX_LOCK:-/run/lock/earthx.lock}
FLAG=${EARTHX_REBOOT_FLAG:-/run/reboot-required}

[ -e "$FLAG" ] || { echo 'reboot: not needed'; exit 0; }
exec 9>>"$LOCK"
if ! flock -n -x 9; then
  logger -t earthx-reboot -p daemon.notice -- 'reboot postponed to tomorrow: harvest run or backup holds the lock'
  echo 'reboot: postponed, lock held'
  exit 0
fi
logger -t earthx-reboot -p daemon.notice -- 'reboot after update'
echo 'reboot: now'
${EARTHX_REBOOT_COMMAND:-systemctl reboot}
