#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
.venv/bin/python -B -m 管理.结果读取.build
exec .venv/bin/python -B -m 管理.结果读取.serve
