#!/usr/bin/env bash
set -euo pipefail
cd ~/mingqi_workspace/VDGS
grep -Fq "mq.internal:/volume1/MQ $HOME/MQ nfs" /proc/self/mounts
systemd-run --user --unit=vdgs-fleet200 --property=Type=exec --property=Restart=on-failure --property=RestartSec=90 --property=StartLimitIntervalSec=1800 --property=StartLimitBurst=4 --property=StandardOutput=null --property=StandardError=journal --working-directory="$PWD" /usr/bin/env python3 -u "$PWD/06_Scripts/fleet200/batch.py"
