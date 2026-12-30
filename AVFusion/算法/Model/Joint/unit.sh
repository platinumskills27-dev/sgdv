#!/usr/bin/env bash
set -eu
cd "$(dirname "$(realpath "$0")")"
tag="$1"; shift
exec systemd-run --user --unit="avf-joint-$tag-261230" --property="WorkingDirectory=$PWD" --property="StandardOutput=append:$HOME/.cache/avf-joint-261230/$tag.log" --property=StandardError=inherit --property=Nice=7 --property=Restart=on-failure --property=RestartSec=30 --property=StartLimitBurst=3 --property=StartLimitIntervalSec=1800 "$PWD/env.sh" "$@"
