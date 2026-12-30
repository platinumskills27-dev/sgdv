#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
q=07_QA/Ubuntu
grep '  05_Models/' "$q/files.sha256" | sha256sum -c -
trap 'grep "  05_Models/" "$q/files.sha256" | sha256sum -c - | tee "$q/post.log"' EXIT
02_Tools/blender-4.5.18-linux-x64/blender --background --factory-startup --disable-autoexec "$PWD/05_Models/PEK_Fleet_81.blend" --python-exit-code 2 --python "$PWD/06_Scripts/verify_scene.py" 2>&1 | tee "$q/blender.log"
