#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
mountpoint -q "$HOME/MQ"
f="$HOME/MQ/VDGS/ZBAA/Reg/Fleet200_20261223/108/OT128.pcap"
[ "$(head -c 7920024 "$f" | sha256sum)" = "$(head -c 7920024 "$f" | wellocean 'sha256sum')" ]
算法/Model/host.sh 'bash -s' < 算法/Model/preflight.sh
