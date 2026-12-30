"""Evaluate the geometry branch independently of the frozen detector and gear results."""
from pathlib import Path
from collections import Counter
import json,sys
import numpy as np
from 测试验证.回放.field_cloud import CAL,ROOT,digest
from 测试验证.评估.p10_outline import measure, project_roi, History

def run(src, dst):
    cal=json.loads((CAL/'calibration.json').read_text())
    meta=json.loads((ROOT/'run.json').read_text())
    assert json.loads((src/'checked.json').read_text())==meta['scans']
    pred=ROOT/'ZHEC_346_results.jsonl'
    assert digest(pred)==(ROOT/'sealed.sha256').read_text().split()[0]
    a=[json.loads(l) for l in pred.read_text().splitlines()]
    h=History()
    result=[]
    for i,o in enumerate(a):
        g=(o['nose_gear'] or {}).get('bbox_3d')
        obs=roi=None
        if g:
            m=measure(np.load(src/f'{i}.npy'),g['center_s_m'],o['aircraft']['heading_deg'])
            if m:
                obs,pts=m
                roi=project_roi(pts,cal)
        check=h.check(i,o['track_id'],obs)
        label=o['aircraft']['type']['label'] if o['aircraft'] else None
        result.append(dict(seq=i,frame=o['source']['video_frame_id'],original=label,
                           observation=obs,review=check,roi=roi))
    good=[r for r in result if r['review']]
    stats=dict(prediction_sha256=digest(pred),total=len(a),measured=sum(bool(r['observation']) for r in result),
               checked=len(good),first=good[0]['frame']/25 if good else None,
               candidates=Counter(','.join(r['review']['candidates']) for r in good),
               original=Counter(r['original'] for r in good),
               unverified_b777=sum(r['original']=='B777' and not r['review'] for r in result))
    for k in ('span_m','visible_length_m','nacelle_spacing_m'):
        vals=[r['observation'][k] for r in good if r['observation'][k] is not None]
        stats[k]=dict(n=len(vals),p05_p50_p95=np.percentile(vals,[5,50,95]).round(3).tolist() if vals else None)
    areas=[(x2-x1)*(y2-y1)/(4096*3000) for x1,y1,x2,y2 in [r['roi'] for r in good if r['roi']]]
    stats['roi_fraction_p05_p50_p95']=np.percentile(areas,[5,50,95]).round(4).tolist() if areas else None
    dst.mkdir(exist_ok=True)
    (dst/'outline.jsonl').write_text(''.join(json.dumps(r,allow_nan=False)+'\n' for r in result))
    (dst/'stats.json').write_text(json.dumps(stats,indent=2))
    print(json.dumps(stats))
if __name__=='__main__':run(Path(sys.argv[1]),Path(sys.argv[2]))
