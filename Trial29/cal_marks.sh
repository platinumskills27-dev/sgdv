#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 1 || ! $1 =~ ^/dev/shm/trial29/(0007|0009)$ ]]; then
    echo "usage: cal_marks.sh /dev/shm/trial29/0007" >&2
    exit 2
fi
root="$HOME/mingqi_workspace/VDGS/Calibration/src"
cd "$root"
unset VDGS_REDIS_URL REDIS_URL NODE_OPTIONS NODE_PATH PYTHONHOME
export PYTHONPATH="$root" PYTHONNOUSERSITE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
exec "$root/.venv/bin/python" -B -P -m algorithm.marks_v2 "$1"
