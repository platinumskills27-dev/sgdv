#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")/.."
[[ -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]] || { echo '需要桌面环境'; exit 1; }
exec 02_Tools/blender-4.5.18-linux-x64/blender --factory-startup --disable-autoexec "$PWD/05_Models/PEK_Fleet_81.blend"
