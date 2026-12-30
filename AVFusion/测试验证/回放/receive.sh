#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ "$1" =~ ^[a-zA-Z0-9-]+$ ]]
d="测试验证/结果/$1"
mkdir -p "$d"
算法/Model/host.sh "cd '$d' && sha256sum -c sealed.sha256 >/dev/null && tar cf - run.json sealed.sha256 ZHEC_346_results.jsonl" | tar xmf - -C "$d"
(cd "$d"; sha256sum -c sealed.sha256)
