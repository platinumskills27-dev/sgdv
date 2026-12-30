#!/usr/bin/env bash
# One GPU worker. Require a successful predecessor and the same immutable data domain.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
trap 'echo "ERROR line $LINENO" >&2' ERR
wait_done() {
    local name="$1" target="$2" limit=$((SECONDS+$3))
    until [[ -s "$target" ]]; do
        if (( SECONDS >= limit )); then echo "timeout waiting for $name" >&2; exit 2; fi
        sleep 15
    done
    echo "completed $name"
}
echo waiting-for-body
wait_done body ../../Centerpoint/整机/runs/joint-261230-v2-body/final.pt 14210
if [[ ! -s ../../Centerpoint/鼻轮/runs/joint-261230-v2-gear/final.pt ]]; then
    ./remote.sh gear_stage.py
fi
echo waiting-for-training-images
until [[ $(find vision -name '*.npz' -type f |wc -l) -ge 1421 ]]; do
    if (( SECONDS>21600 )); then echo "image transfer timeout"; exit 3; fi
    sleep 30
done
for stage in detect classify; do
    ./remote.sh yolo_stage.py "$stage"
done
echo COMPLETE
