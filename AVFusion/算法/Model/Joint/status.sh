#!/usr/bin/env bash
# Read-only. Run on westwell to check the exact submitted experiment.
set -eu
cd "$(dirname "$(realpath "$0")")"
cd "$HOME/.cache/avf-joint-261230"
if [[ -f STOPPED.json ]]; then echo "此轮已停止。下列进度为停止前记录。"; fi
for mode in lidar vision; do
    count=$(find "$mode" -name '*.npz' -type f | wc -l)
    printf '%-8s 已提取 %s/1421 · 已上传 %s/1421\n' "$mode" "$count" "$(cat "$mode.sent" 2>/dev/null || echo 0)"
done
tail -n 3 watch.log
wellocean 'cd /data/AVFusion~/算法/Model/派生标签/joint-261230-v2 && python3 -' <<'PY'
import json
from pathlib import Path
import subprocess
for name in ['body','next']:
    print(name,subprocess.run(['systemctl','--user','is-active','avf-joint-'+name+'-261230'],capture_output=True,text=True).stdout.strip())
    p=Path(name+'.log')
    if p.exists():print(*p.read_text().splitlines()[-2:],sep='\n')
for task in ['body','gear','detect','classify']:
    s=Path('status-'+task+'.json')
    if s.exists():
        q=json.loads(s.read_bytes())
        print(task,round(100*q['done']/q['total'],2),'%',q['message'])
    else:print(task,'未开始')
PY
