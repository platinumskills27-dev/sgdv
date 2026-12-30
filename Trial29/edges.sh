#!/bin/bash
set -eu
for n in "$@"; do
 echo "$n" "$(date)"
 while ! wellocean 'test "$(df --output=avail -k /dev/shm | tail -1)" -gt 2440000';do sleep 8;done
 python3 stage.py "$n"
 wellocean "set -e; cd ~/mingqi_workspace/VDGS/Trial29; d=/dev/shm/trial29/$n; ./cal.sh \$d || test \$? = 3; ./cal_edges.sh \$d; ./pack.sh \$d --calcheck" || echo "review failed $n"
done
