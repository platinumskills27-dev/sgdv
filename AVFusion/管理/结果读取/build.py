import json
from pathlib import Path
base=Path(__file__).resolve().parents[2]
out=base/'管理/assets/runs.js'
rows=[]
for f in sorted((base/'测试验证/结果').glob('*/评估/eval-001/summary.json')):
    summary=json.loads(f.read_text())
    run=f.parents[2]
    meta=json.loads((run/'run.json').read_text())
    preds=[json.loads(l) for l in (run/'ZHEC_346_results.jsonl').read_text().splitlines()]
    errors=[json.loads(l) for l in (f.parent/'frame_errors.jsonl').read_text().splitlines()]
    assert len(preds)==len(errors)==450
    for e,p in zip(errors,preds):
        a=p['aircraft'] or {};g=p['nose_gear'] or {}
        e.update(reasons=p['reasons'],track=p['track_id'],ms=p['processing_ms'],model=a.get('type'),heading=a.get('heading_deg'),
                 video=p['source']['video_frame_id'],lidar=p['source']['lidar_scan_id'],box=a.get('bbox_2d_xyxy_px'),
                 gear=g.get('bbox_2d_xyxy_px'),state3d=p['status'])
    rows.append(dict(s=summary,meta=meta,frames=errors,events=json.loads((f.parent/'events.json').read_text())))
rows.sort(key=lambda x:(x['s']['usage']=='demo',x['s']['group']))
out.write_text('window.RUNS='+json.dumps(rows,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')+';')
print('runs',len(rows))
