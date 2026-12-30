#!/bin/bash
set -eu
for n in "$@";do
 d=/dev/shm/trial29/$n
 echo "wait $n"
 while ! wellocean "test -s $d/decision.done.json";do sleep 6;done
 echo "pack $n" "$(date)"
 python3 -u publish.py "$n" ui > "logs/pub$n.log" 2>&1
 python3 -u audit.py "$n"
 echo "done $n" "$(date)"
done
