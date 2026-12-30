#!/usr/bin/env bash
# Single-case, offline dispatch. Never load a configured publication URL.
set -euo pipefail
if [[ $# -ne 1 || $1 != /* ]]; then
    echo 'Usage: cal.sh /absolute/case/directory' >&2
    exit 2
fi
root="$HOME/mingqi_workspace/VDGS"
unset VDGS_REDIS_URL PYTHONHOME
export PYTHONPATH="$root/Calibration/src:$root/Dispatch" PYTHONNOUSERSITE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
exec "$root/Calibration/src/.venv/bin/python" -B -P "$root/Dispatch/cal_case.py" "$1"
