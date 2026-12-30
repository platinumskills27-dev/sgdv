#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ $# == 1 && $1 =~ ^/dev/shm/trial29/00(0[1-9]|10)$ ]] || { echo "usage: load.sh /dev/shm/trial29/NNNN" >&2; exit 2; }
cd "$(dirname "$(realpath "$0")")"
unset PYTHONPATH PYTHONHOME VDGS_REDIS_URL REDIS_URL
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONNOUSERSITE=1
cd LoadScene
exec ../../Calibration/src/.venv/bin/python -Bu -m load_scene.trial29 "$1"
