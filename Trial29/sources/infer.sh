#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ $# == 1 && $1 =~ ^/dev/shm/trial29/(000[1-9]|0010)$ ]] || { echo 'usage: infer.sh /dev/shm/trial29/0001' >&2; exit 2; }
home=$(cd -- "$(dirname -- "$0")" && pwd -P)
cd /data/AVFusion~
export PYTHONPATH="$home:$home/avf_deps:$PWD/源码/0e3efe387348a39774459abdeb6328763861eeb6"
export PYTHONNOUSERSITE=1 YOLO_OFFLINE=true YOLO_CONFIG_DIR="$home/avf_yolo" MPLCONFIGDIR="$home/avf_mpl"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
unset REDIS_URL VDGS_REDIS_URL
exec "$PWD/算法/环境/infer-venv/bin/python" -B -P -u -m avf29.run "$1"
