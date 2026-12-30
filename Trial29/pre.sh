#!/bin/bash
set -eu
for n in "$@";do
 echo pre "$n" "$(date)"
 while ! wellocean 'test "$(df --output=avail -k /dev/shm | tail -1)" -gt 2350000';do sleep 10;done
 python3 stage.py "$n"
 wellocean "cd ~/mingqi_workspace/VDGS/Calibration/src && OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -Bu - $n" < precal.py
done
