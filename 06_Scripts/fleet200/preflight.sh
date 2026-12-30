#!/usr/bin/env bash
set -euo pipefail
cd ~/mingqi_workspace/VDGS
umask 077
base=/dev/shm/Fleet200_20261223
test "$(findmnt -no FSTYPE -T "$base")" = tmpfs
for n in "$@"; do
 id=$(printf "%02d" "$n")
 if (( $(df --output=avail -B1 "$base" | tail -1) < 6200000000 )); then echo "Reserved memory for active workers"; break;fi
 if test -f "$base/$id/ready";then continue;fi
 if ! flock -n "$base/$id.lock" nice -n 8 bash 06_Scripts/fleet200/pipeline.sh "$n" prep;then
   echo "$id requires clearance review"
   tail -n 9 "$base/$id/clear.log" "$base/$id/export.log" || true
 fi
done
