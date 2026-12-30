#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
export ROOT="$(cd ../../.. && pwd -P)"
export WORK="$HOME/.cache/avf-lateral-261230"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONPATH="$ROOT" PYTHONDONTWRITEBYTECODE=1
if [[ "$1" == prepare.py && "$2" == vision ]]; then export THREADS=2; fi
exec "$ROOT/.venv/bin/python" -Bu "$@"
