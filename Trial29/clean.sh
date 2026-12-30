#!/bin/bash
set -eu
for n in "$@";do
 [[ $n =~ ^00(0[1-9]|10)$ ]] && test -s "logs/$n.json"
 wellocean "cd /dev/shm/trial29/$n && test -f input.ready && test -s decision.done.json && grep -q t29-$n case.json && sha256sum -c inputs.sha256 --quiet && rm input.ready OT128.pcap"
done
