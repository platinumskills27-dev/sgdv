#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
exec ../Calibration/src/.venv/bin/python -EBs decide.py "$@"
