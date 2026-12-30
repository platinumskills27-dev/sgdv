#!/bin/bash
# Only immutable prediction code, interpreter dependencies, ten videos and a lookup table enter the sandbox.
set -euo pipefail
cd "$(dirname "$0")"
run="$PWD"
(cd baseline && sha256sum -c --quiet ../baseline.sha256)
(cd ../calibration && sha256sum -c --quiet ../Validation10/baseline.sha256)
sha256sum -c --quiet predictor.sha256
py="$(dirname "$(dirname "$(readlink -f ../calibration/.venv/bin/python)")")"
libs="$(realpath ../calibration/.venv/lib/python3.12/site-packages)"
opts=(--die-with-parent --new-session --unshare-all --clearenv --setenv LANG C.UTF-8 --setenv OPENBLAS_NUM_THREADS 1 --setenv HOME /tmp --setenv PYTHONPATH /deps --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 --proc /proc --dev /dev --tmpfs /tmp --ro-bind "$py" /python --ro-bind "$libs" /deps --ro-bind "$run/predict.py" /code/predict.py --chdir /code)
for name in calibrate.py vision.py sensors.json stand_library.json fleet30.json; do opts+=(--ro-bind "$run/baseline/$name" "/code/$name"); done
if [[ "${1:-}" == --check ]]; then
 bwrap "${opts[@]}" --dir /rgb /python/bin/python3.12 -B /code/predict.py --check
 exit
fi
data="$(realpath ../08_Exports/Blind10)"
for i in {01..10}; do
 test -s "$data/$i/rgb.mp4"
 opts+=(--ro-bind "$data/$i/rgb.mp4" "/rgb/$i/rgb.mp4")
done
test -s "$data/stands.json"
mkdir predictions
bwrap "${opts[@]}" --ro-bind "$data/stands.json" /stands.json --bind "$run/predictions" /results /python/bin/python3.12 -B /code/predict.py | tee infer.log
(cd predictions && sha256sum inference.json ??/*.json > ../predictions.sha256)
chmod a-w predictions/??/*.json predictions/inference.json predictions.sha256
date -Is > predictions.frozen
sha256sum predictions.sha256
