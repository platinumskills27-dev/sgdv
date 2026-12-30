#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 1 || $1 != /* ]]; then
    echo "Usage: recover.sh /absolute/rejected-case" >&2
    exit 3
fi
root="$HOME/mingqi_workspace/VDGS"
unset VDGS_REDIS_URL PYTHONHOME
export PYTHONPATH="$root/Calibration/src:$root/Dispatch" PYTHONNOUSERSITE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
exec "$root/Calibration/src/.venv/bin/python" -B -P "$root/Dispatch/recover.py" "$1"
