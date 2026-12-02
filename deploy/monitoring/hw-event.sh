#!/usr/bin/env bash
# Events of the RAID (mdadm, PROGRAM in mdadm.conf) and of the disks (smartd, -M exec) into the journal with the tag
# earthx-hw (M6-05, plan §3.7). earthx-watch (M6-09) reports each as critical until `earthx-watch ack hw`.
# mdadm passes the event, the array and maybe the member as arguments; smartd passes nothing and sets SMARTD_*.
set -u
if [ "$#" -gt 0 ]; then
  message="raid $*"
else
  message="disk ${SMARTD_DEVICE:-?} ${SMARTD_FAILTYPE:-?}: ${SMARTD_MESSAGE:-}"
fi
logger -t earthx-hw -p daemon.alert -- "$message"
