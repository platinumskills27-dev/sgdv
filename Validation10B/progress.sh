#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"/..
date -Is
python3 - <<'PY'
from pathlib import Path
import json
base=Path('07_QA/Blind10B')
out=Path('08_Exports/Blind10B')
videos=[f for f in out.glob('??/rgb.mp4') if (f.parent/'lidar.mp4').exists()]
receipts=[json.loads(f.read_text()) for f in base.glob('??/*.receipt.json')]
print(len(videos),'complete local pairs,',len({r['data']['message_id'] for r in receipts if r.get('ok') and r['data']['chat_id']==__import__('os').environ['VDGS_FEISHU_CHAT_ID']}),'video receipts')
PY
wellocean 'cd ~/mingqi_workspace/VDGS
for item in ready rgb.ok layer.ok; do
 echo "$item $(find 07_QA/Blind10B -mindepth 2 -maxdepth 2 -name "$item" | wc -l)"
done
echo "RGB frames $(find 07_QA/Blind10B/??/frames -name "*.jpg" 2>/dev/null | wc -l)"
echo "published $(find 08_Exports/Blind10B -name rgb.mp4|wc -l)"
tail -2 07_QA/Blind10B/rgb.log; tail -2 07_QA/Blind10B/layer.log
df -h . |tail -1'
