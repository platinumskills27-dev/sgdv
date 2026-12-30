#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
rev=$(git rev-parse HEAD)
git archive HEAD 算法 测试验证/验收配置 测试验证/评估 测试验证/回放 管理 | 算法/Model/host.sh "set -e; mkdir -p 源码/$rev; tar xmf - -C 源码/$rev; echo '$rev' > 算法/环境/source.txt"
