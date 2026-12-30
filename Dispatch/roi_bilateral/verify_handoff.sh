#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
dst=../logs/roi
test ! -e "$dst/finished"
test ! -e "$dst/summary.json"
sha256sum -c pin.sha256
python3 -B collect.py all
wellocean 'cd ~/mingqi_workspace/VDGS/Calibration/src && unset PYTHONPATH VDGS_REDIS_URL && OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 nice -n 19 .venv/bin/python -B -' < postflight.py > "$dst/postflight.json"
head -21 "$dst/postflight.json"
