#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
test -s sealed_at.txt
test -s predictions.frozen
test -s control.frozen
sha256sum -c --quiet protocol.sha256 plan.sha256 verifier.sha256 predictor.sha256
(cd baseline && sha256sum -c --quiet ../baseline.sha256)
(cd predictions && sha256sum -c --quiet ../predictions.sha256)
(cd control && sha256sum -c --quiet ../control.sha256)
date -Ins > verification.sent
tar -cf - predictions predictions.frozen predictions.sha256 control.frozen control.sha256 sealed_at.txt protocol.md protocol.sha256 plan.sha256 baseline.sha256 predictor.sha256 head.txt remote_verify.sh verify_locked.sh verifier.sha256 | wellocean 'set -e; cd ~/mingqi_workspace/VDGS; tar --touch -xf - -C Validation10B; bash Validation10B/remote_verify.sh' | tee verify.log
mkdir -p scored rays
wellocean 'cd ~/mingqi_workspace/VDGS/Validation10B && tar -cf - decoder.sha256 verification.start verification.end eval/src/tests/logs eval/src/tests/results eval/src/tests/cache/??/decode.log eval/src/tests/cache/??/hash' | tar -xf - -C scored
wellocean 'cd ~/mingqi_workspace/VDGS/07_QA/Blind10B && tar -cf - ??/rays.csv' | tar -xf - -C rays
(cd scored/eval/src/tests/results && grep -E '  \./[0-9]{2}/' ../../../../../predictions.sha256 | sha256sum -c --quiet)
(cd predictions && sha256sum -c --quiet ../predictions.sha256)
(cd control && sha256sum -c --quiet ../control.sha256)
(cd baseline && sha256sum -c --quiet ../baseline.sha256)
date -Ins > verification.done
