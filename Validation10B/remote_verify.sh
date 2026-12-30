#!/bin/bash
# Read the sealed results, decode each PCAP on its original host and run the frozen verifier.
set -euo pipefail
root="$HOME/mingqi_workspace/VDGS"
cd "$root/Validation10B"
sha256sum -c --quiet protocol.sha256 plan.sha256 verifier.sha256 decoder.sha256
(cd eval/src && sha256sum -c --quiet ../../baseline.sha256)
(cd predictions && sha256sum -c --quiet ../predictions.sha256)
test -s predictions.frozen && test -s control.frozen && test -s sealed_at.txt || exit 2
date -Ins > verification.start
mkdir -p eval/src/tests/{cache,logs} eval/08_Exports/Fleet30 eval/07_QA
mkdir eval/src/tests/results
ln -sT "$root/07_QA/Blind10B" eval/07_QA/Fleet30
for case in {01..10}; do
 dst="eval/08_Exports/Fleet30/$case"
 mkdir -p "$dst" "eval/src/tests/results/$case"
 for f in rgb.mp4 lidar.mp4 OT128.pcap; do ln -sT "$root/08_Exports/Blind10B/$case/$f" "$dst/$f"; done
 for f in gt.json lines.csv verified.json SHA256SUMS angles.csv fire.csv; do ln -sT "$root/08_Exports/Blind10B_GT/$case/$f" "$dst/$f"; done
 for f in extrinsics.json repeatability.json; do
  if test -s "predictions/$case/$f"; then
   cp -p "predictions/$case/$f" "eval/src/tests/results/$case/"
   cmp "predictions/$case/$f" "eval/src/tests/results/$case/$f"
  fi
 done
done
cd eval/src
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export pythonbin="$root/calibration/.venv/bin/python"
printf "%s\n" {01..10} | xargs -P 4 -n1 bash -c '
case=$1
(
 set -e
 bash tests/decode.sh "$case"
 "$pythonbin" -B -m tests.validate "$case"
) >"tests/logs/$case.log" 2>&1
rc=$?
echo "$rc" > "tests/logs/$case.exit"
echo "scene $case validation process exit code $rc"
tail -n 3 "tests/logs/$case.log"
' bash
cd ../..
(cd predictions && sha256sum -c --quiet ../predictions.sha256)
(cd eval/src && sha256sum -c --quiet ../../baseline.sha256)
sha256sum -c --quiet decoder.sha256
date -Ins > verification.end
