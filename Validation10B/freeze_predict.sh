#!/bin/bash
# Only immutable prediction code, interpreter dependencies, ten videos and a lookup table enter the sandbox.
set -euo pipefail
cd "$(dirname "$0")"
run="$PWD"
(cd baseline && sha256sum -c --quiet ../baseline.sha256)
(cd previous && sha256sum -c --quiet ../previous.sha256)
sha256sum -c --quiet predictor.sha256
py="$(dirname "$(dirname "$(readlink -f ../calibration/.venv/bin/python)")")"
libs="$(realpath ../calibration/.venv/lib/python3.12/site-packages)"
opts=(--die-with-parent --new-session --unshare-all --clearenv --setenv LANG C.UTF-8 --setenv OPENBLAS_NUM_THREADS 1 --setenv HOME /tmp --setenv PYTHONPATH /deps --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 --proc /proc --dev /dev --tmpfs /tmp --ro-bind "$py" /python --ro-bind "$libs" /deps --ro-bind "$run/predict.py" /code/predict.py --chdir /code)
run_inference() {
 local version=$1 dataset=$2 out=$3 fp=$4
 local args=("${opts[@]}")
 for name in calibrate.py vision.py sensors.json stand_library.json fleet30.json; do args+=(--ro-bind "$run/$version/$name" "/code/$name"); done
 if [[ "$dataset" == --check ]]; then
  bwrap "${args[@]}" --dir /rgb /python/bin/python3.12 -B /code/predict.py "$fp" --check
  return
 fi
 local data
 data="$(realpath "../08_Exports/$dataset")"
 for i in {01..10}; do
  test -s "$data/$i/rgb.mp4"
  args+=(--ro-bind "$data/$i/rgb.mp4" "/rgb/$i/rgb.mp4")
 done
 test -s "$data/stands.json"
 mkdir "$out"
 bwrap "${args[@]}" --ro-bind "$data/stands.json" /stands.json --bind "$run/$out" /results /python/bin/python3.12 -B /code/predict.py "$fp" | tee "$out.log"
 (cd "$out" && find . -name '*.json' -type f -print0 | sort -z | xargs -0 sha256sum > "../$out.sha256")
 find "$out" -name '*.json' -type f -exec chmod a-w {} +
 chmod a-w "$out.sha256"
 date -Ins > "$out.frozen"
 sha256sum "$out.sha256"
}
newfp=$(cat fingerprint.txt)
oldfp=941de980f699d50967535023a1b6cf8202b52ffeee77df79d6a91287809c1085
case "${1:-}" in
 --check)
  run_inference baseline/runtime --check null "$newfp"
  run_inference previous --check null "$oldfp";;
 --history)
  run_inference baseline/runtime Blind10 history "$newfp";;
 "")
  sha256sum -c --quiet protocol.sha256 plan.sha256
  test ! -e predictions && test ! -e control || exit 2
  run_inference baseline/runtime Blind10B predictions "$newfp"
  run_inference previous Blind10B control "$oldfp"
  date -Ins > sealed_at.txt;;
 *) exit 2;;
esac
