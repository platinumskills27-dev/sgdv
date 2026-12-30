#!/bin/bash
set -eu
for n in "$@";do
 echo stage "$n" "$(date)"
 while ! wellocean 'test "$(df --output=avail -k /dev/shm | tail -1)" -gt 2550000';do sleep 8;done
 python3 stage.py "$n"
 echo cal "$n" "$(date)"
 wellocean "set -eu; cd ~/mingqi_workspace/VDGS/Trial29; d=/dev/shm/trial29/$n; ./cal.sh \$d; python3 -u runner.py \$d"
 echo complete "$n" "$(date)"
done
