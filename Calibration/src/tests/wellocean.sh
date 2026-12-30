#!/usr/bin/env bash
# Run from the local Git worktree. The wellocean command already selects the SSH host.
set -euo pipefail
if [[ ${1:-} == --transport && ${2:-} == wellocean && ${3:-} == rsync ]]; then
    shift 2
    exec wellocean "$@"
fi
if [[ $# != 1 || ( $1 != sync && $1 != test ) ]]; then
    echo "Usage: bash tests/wellocean.sh {sync|test}" >&2
    exit 2
fi
cd "$(dirname "$0")/.."
# Include new code before commit. Never mirror the repository, data or environments.
git ls-files --cached --others --exclude-standard -z -- \
    .shellcheckrc AGENTS.md README.md requirements.txt requirements-lock.txt ruff.toml \
    algorithm management tests output/README.md |
    while IFS= read -r -d '' path; do
        if [[ -f "$path" && ! -L "$path" ]]; then
            printf '%s\0' "$path"
        fi
    done |
    rsync -pc --from0 --files-from=- --delay-updates \
        -e 'bash tests/wellocean.sh --transport' ./ wellocean:mingqi_workspace/VDGS/Calibration/src/

if [[ $1 == test ]]; then
    wellocean 'set -eu
        cd "$HOME/mingqi_workspace/VDGS/Calibration/src"
        unset VDGS_REDIS_URL PYTHONPATH
        export PATH="$PWD/.venv/bin:$PATH" REDIS_SERVER="$PWD/.venv/bin/redis-server"
        export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
        hostname
        exec .venv/bin/python -B -m unittest discover -s tests -v'
fi
