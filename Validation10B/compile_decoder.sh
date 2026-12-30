#!/bin/bash
set -euo pipefail
root="$HOME/mingqi_workspace/VDGS"
cd "$root/Validation10B"
(cd baseline && sha256sum -c --quiet ../baseline.sha256)
mkdir -p eval/src/tests
cp -p baseline/tests/* eval/src/tests/
cp -r baseline/runtime eval/src/
cp -p baseline/{requirements*.txt,AGENTS.md,README.md,ruff.toml} eval/src/
(cd eval/src && sha256sum -c --quiet ../../baseline.sha256)
export HESAI_SDK_DIR="$root/02_Tools/hesai"
g++ --version | head -1
bash eval/src/tests/build.sh
sha256sum eval/src/tests/decode > decoder.sha256
cat decoder.sha256
(cd eval/src && "$root/calibration/.venv/bin/python" -B -c 'from runtime.calibrate import fingerprint; print(fingerprint())') | tee remote-fingerprint.txt
cmp remote-fingerprint.txt fingerprint.txt
