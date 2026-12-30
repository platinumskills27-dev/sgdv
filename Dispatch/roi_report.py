"""Check the additional full-frame review against the actual 94 prepared inputs."""
import io
import json
import time
from contextlib import closing
from pathlib import Path
from dispatch import logs, ssh
from inputs import Share
from notify import send
from publish import run,digest,entries

roi=logs/'roi'
ids=set(json.loads((logs/'roi_ids.json').read_text()))
assert len(ids)==94
while not ((roi/'finished').is_file() and (roi/'summary.json').is_file()):
    time.sleep(30)
summary=(roi/'summary.json').read_bytes()
json.loads(summary)
p=Path('ZBAA')/'Reg'/run/'review'/'roi-summary.json'
with closing(Share()) as conn:
    conn.put(p,io.BytesIO(summary),digest(summary),replace=True)
result=ssh('cd /dev/shm/vdgs-e2e && for d in [0-9][0-9][0-9][0-9]; do if test -s "$d/calibration.json"; then echo "$d"; fi; done')
calibrated=ids & (set(map(int,result.split()))|{r['n'] for r in entries()})
send('roi-review',f'北京完整画面专项复核结束\n94 组已完成复核。新增获得可用于仿真预览的标定结果 {len(calibrated)} 组，未取得可用标定结果 {94-len(calibrated)} 组。未通过的样本不进入推理。按实际出片序号继续抽样。\n专项记录在 MQ/VDGS/{p} 。')
