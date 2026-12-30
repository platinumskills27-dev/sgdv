#!/usr/bin/env bash
# Offline single-case entry. The model source tree is pinned independently of Dispatch.
set -euo pipefail
umask 077
if [[ $# != 1 || "$1" != /* || ! -d "$1" ]]; then
    echo 'usage: infer.sh /absolute/path/to/case' >&2
    exit 2
fi
if [[ ! -s "$1/calibration.json" ]]; then
    echo "missing calibration.json, run cal.sh first" >&2
    exit 2
fi
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
cd /data/AVFusion~
export REV=0e3efe387348a39774459abdeb6328763861eeb6
export PYTHONPATH="$PWD/源码/$REV" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export YOLO_OFFLINE=true YOLO_CONFIG_DIR="$PWD/算法/环境/yolo"
export MPLCONFIGDIR="$PWD/算法/环境/mpl" OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
exec "$PWD/算法/环境/infer-venv/bin/python" -P -u "$here/infer_case.py" "$1"
