#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ "$1" =~ ^[0-9]{3}$ ]]
d=/dev/shm/avfusion-replay-$1
.venv/bin/python -B -m 测试验证.回放.stage "$1" | 算法/Model/host.sh "set -e;mkdir -m700 -p $d; tar xmf - -C $d; cd $d; test -s input.json;test ! -e gt.json;du -sh ."
