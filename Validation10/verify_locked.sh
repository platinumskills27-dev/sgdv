#!/bin/bash
# Local driver. Supply sealed predictions and unchanged verification programs only.
set -euo pipefail
cd "$(dirname "$0")"
test -s predictions.frozen
sha256sum -c --quiet protocol.sha256
sha256sum -c --quiet plan.sha256
sha256sum -c --quiet verifier.sha256
(cd predictions && sha256sum -c --quiet ../predictions.sha256)
tar -cf - predictions predictions.frozen predictions.sha256 protocol.md protocol.sha256 plan.sha256 baseline baseline.sha256 predictor.sha256 remote_verify.sh verify_locked.sh verifier.sha256 | wellocean 'set -e; cd ~/mingqi_workspace/VDGS; mkdir -p Validation10; tar -xf - -C Validation10; bash Validation10/remote_verify.sh' | tee verify.log
mkdir -p scored
wellocean 'cd ~/mingqi_workspace/VDGS/Validation10 && tar -cf - decoder.sha256 verification.start verification.end eval/calibration/logs eval/calibration/results eval/calibration/cache/??/decode.log eval/calibration/cache/??/hash' | tar -xf - -C scored
(cd scored/eval/calibration/results && grep -v '  inference.json$' ../../../../predictions.sha256 | sha256sum -c --quiet)
(cd predictions && sha256sum -c --quiet ../predictions.sha256)
(cd ../calibration && sha256sum -c --quiet ../Validation10/baseline.sha256)
date -Is > verification.done
