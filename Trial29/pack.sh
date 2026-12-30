#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="/data/AVFusion~/源码/0e3efe387348a39774459abdeb6328763861eeb6"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
exec ../Calibration/current/.venv/bin/python -u pack.py "$@"
