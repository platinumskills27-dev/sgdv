#!/usr/bin/env bash
set -eu
base=/data/AVFusion~
cd "$base/算法/Model/派生标签/joint-261230-v2"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 PYTHONNOUSERSITE=1 PYTHONPATH="$PWD/src" YOLO_OFFLINE=true YOLO_CONFIG_DIR="$PWD/yolo" MPLCONFIGDIR="$PWD/mpl" PYTHONDONTWRITEBYTECODE=1
exec "$base/算法/环境/infer-venv/bin/python" -Bu "$@"
