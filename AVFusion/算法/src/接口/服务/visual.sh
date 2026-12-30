#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ $# == 1 && "$1" == /* && -d "$1" ]] || { echo 'usage: visual.sh /absolute/path/to/case' >&2; exit 2; }
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
cd /data/AVFusion~
unset PYTHONPATH VDGS_REDIS_URL
export YOLO_OFFLINE=true YOLO_CONFIG_DIR="$PWD/算法/环境/yolo"
export MPLCONFIGDIR="$PWD/算法/环境/mpl" OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
exec "$PWD/算法/环境/infer-venv/bin/python" -I -B -u "$here/visual_case.py" "$1"
