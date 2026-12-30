#!/bin/bash
set -euo pipefail
cd ~/mingqi_workspace/VDGS
q=07_QA/Blind10B
p=06_Scripts/blind10b
sha256sum -c "$q"/lock.sha256
python3 -u "$p"/receive.py
python3 "$p"/finalize.py
wellocean 'set -e; cd ~/mingqi_workspace/VDGS; python3 06_Scripts/blind10b/finalize.py remote; df -h .'
wellocean 'cd ~/mingqi_workspace/VDGS && tar cf - 07_QA/Blind10B/??/{rays.csv,secondary.json,precision.json,scene.json,case,clear.log,validate.log,export.log,decode.log}' | tar xf -
tar cf - "$q"/receipts.csv "$q"/??/*.receipt.json | wellocean 'cd ~/mingqi_workspace/VDGS && tar xmf -'
{ sha256sum "$q"/lock.sha256 "$q"/receipts.csv "$q"/??/*.receipt.json "$q"/??/{rays.csv,secondary.json,precision.json,scene.json,case,clear.log,validate.log,export.log,decode.log} 08_Exports/Blind10B/??/*.mp4 08_Exports/Blind10B_GT/{inventory.csv,??/*}; } >"$q"/sync.sha256
tar cf - "$q"/sync.sha256 | wellocean 'set -e; cd ~/mingqi_workspace/VDGS; tar xmf -; sha256sum -c 07_QA/Blind10B/sync.sha256 --quiet'
echo "synced $(wc -l < "$q"/sync.sha256) files"
