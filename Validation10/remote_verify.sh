#!/bin/bash
# Called on wellocean after all predictions have been sealed. The original data and Fleet30 are read-only inputs.
set -euo pipefail
root="$HOME/mingqi_workspace/VDGS"
cd "$root/Validation10"
sha256sum -c --quiet protocol.sha256
sha256sum -c --quiet plan.sha256
sha256sum -c --quiet verifier.sha256
(cd baseline && sha256sum -c --quiet ../baseline.sha256)
(cd predictions && sha256sum -c --quiet ../predictions.sha256)
test -s predictions.frozen
date -Is > verification.start
mkdir -p eval/calibration/{results,cache,logs} eval/08_Exports/Fleet30 eval/07_QA
for name in decode.cpp decode.sh validate.py evaluate.py limits.json; do
 cmp "baseline/$name" "$root/calibration/$name"
 cp -n "baseline/$name" eval/calibration/
 cmp "baseline/$name" "eval/calibration/$name"
done
ln -sfnT "$root/calibration/decode" eval/calibration/decode
sha256sum eval/calibration/decode > decoder.sha256
ln -sfnT "$root/07_QA/Blind10" eval/07_QA/Fleet30
for case in {01..10}; do
 dst="eval/08_Exports/Fleet30/$case"
 mkdir -p "$dst" "eval/calibration/results/$case"
 for f in rgb.mp4 lidar.mp4 OT128.pcap; do ln -sfnT "$root/08_Exports/Blind10/$case/$f" "$dst/$f"; done
 for f in gt.json lines.csv verified.json SHA256SUMS angles.csv fire.csv; do ln -sfnT "$root/08_Exports/Blind10_GT/$case/$f" "$dst/$f"; done
 for f in extrinsics.json repeatability.json; do
  if test -s "predictions/$case/$f"; then
   cp -n "predictions/$case/$f" "eval/calibration/results/$case/"
   cmp "predictions/$case/$f" "eval/calibration/results/$case/$f"
  fi
 done
done
cd eval/calibration
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export pythonbin="$root/calibration/.venv/bin/python"
printf "%s\n" {01..10} | xargs -P 4 -n1 bash -c '
case=$1
(
 set -e
 bash decode.sh "$case"
 "$pythonbin" validate.py "$case"
) >"logs/$case.log" 2>&1
rc=$?
echo "$rc" > "logs/$case.exit"
echo "scene $case validation process exit code $rc"
tail -n 3 "logs/$case.log"
' bash
cd ../..
(cd predictions && sha256sum -c --quiet ../predictions.sha256)
date -Is > verification.end
