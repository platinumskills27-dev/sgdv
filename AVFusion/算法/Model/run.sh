#!/usr/bin/env bash
set -euo pipefail
export REV=$(cat 算法/环境/source.txt)
export PYTHONPATH="$PWD/源码/$REV" PYTHONDONTWRITEBYTECODE=1
export YOLO_CONFIG_DIR="$PWD/算法/环境/yolo" MPLCONFIGDIR="$PWD/算法/环境/mpl"
export YOLO_OFFLINE=true OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
exec "$HOME"/mingqi_workspace/AB/09_YOLO26/.venv/bin/python -u -m "$@"
