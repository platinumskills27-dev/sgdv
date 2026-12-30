#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
tag=$1
case "$tag" in
    body) argv=("$PWD/remote.sh" trainer.py body) ;;
    next) argv=("$PWD/next.sh") ;;
    *) exit 2 ;;
esac
exec systemd-run --user --unit="avf-joint-$tag-261230" --property="WorkingDirectory=$PWD" --property="StandardOutput=append:$PWD/$tag.log" --property=StandardError=inherit --property=Nice=7 --property=Restart=on-failure --property=RestartSec=45 --property=StartLimitBurst=3 --property=StartLimitIntervalSec=1800 "${argv[@]}"
