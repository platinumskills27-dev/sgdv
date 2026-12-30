#!/bin/bash
set -euo pipefail
umask 077
root="$HOME/mingqi_workspace/VDGS"
unset VDGS_REDIS_URL PYTHONHOME
export PYTHONPATH="$root/Calibration/src:$root/Dispatch:$root/Dispatch/roi_bilateral" PYTHONNOUSERSITE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
cd "$root/Dispatch/roi_bilateral"
sha256sum --check --quiet pin.sha256
test "$(stat -f -c %T /dev/shm)" = tmpfs
exec nice -n 19 "$root/Calibration/src/.venv/bin/python" -B -P "$PWD/roi_run.py" "$@"
