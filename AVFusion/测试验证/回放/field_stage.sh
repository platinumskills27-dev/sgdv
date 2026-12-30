#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
src="$HOME/Downloads/20261223_22点"
cal="$HOME/mingqi_workspace/VDGS/Calibration/src"
dest=/dev/shm/avf-field-1223
video=$(realpath "$src"/video*/short)
pcap=$(realpath "$src"/field*/capture*)
tar cf - -C "$video" sample.mp4 frames.jsonl -C "$cal/output/trial/modules_20261225_1154/solved/346" calibration.json run.json -C "$cal" algorithm/{__init__,common,lidar}.py algorithm/ot128 -C "$pcap" acquisition.json $(cd "$pcap";printf '%s\n' raw-*.pcap) | zstd -1 -T4 -q | 算法/Model/host.sh "set -eo pipefail; mkdir -m 700 $dest; cd $dest; zstd -dq | tar xmf -; du -sh ."
