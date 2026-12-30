"""Offline post-seal evaluation. Only the scorer opens the independent labels."""
import json,sys,hashlib
from pathlib import Path
from collections import Counter
from itertools import groupby
import numpy as np
from 算法.Model.标签.geometry import aircraft,wheels
from 算法.src.识别.融合跟踪.track import family

def stats(v):
    return None if not len(v) else dict(zip(['p50','p95','p99','max'],np.round(np.percentile(v,[50,95,99,100]),4).tolist()))
def evaluate(directory):
    run=json.loads((directory/'run.json').read_text())
    pred=directory/'ZHEC_346_results.jsonl'
    sha=hashlib.sha256(pred.read_bytes()).hexdigest()
    if sha!=(directory/'sealed.sha256').read_text().split()[0]: raise ValueError('INVALID seal')
    r=[json.loads(l) for l in pred.read_text().splitlines()]
    if len(r)!=450 or not all(o['seq']==i and o['t_ms']==200*i and o['frame_ref']==run['frame_ref'] and o['run_id']==run['run_id'] and o['versions']==run['versions'] for i,o in enumerate(r)):raise ValueError('INVALID sequence')
    raw=Path.home()/'MQ/VDGS/ZHEC/GT/ZHEC346_20261224'/run['group']/'gt.json'
    gt=json.loads(raw.read_bytes())
    if gt['stand']!='346' or gt['airport']!='ZHEC' or not gt['origin'].startswith('O first stop') or gt['source']!='EHU 346 | B757-200F':raise ValueError('INVALID GT')
    asset=np.load('/dev/shm/avfusion-p1/zhec.npz')
    g=wheels(asset['v'],asset['f'],asset['m'],asset['materials'])
    obj=aircraft(asset['v'])
    if g['geometry_review']:raise ValueError('axle not verified')
    rows=[]
    for i,o in enumerate(r):
        truth=gt['frames'][2*i]
        if abs(truth['t_s']-i*.2)>1e-6:raise ValueError('time')
        x,y,a=truth['stand_pose']
        R=np.array([[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]])
        point=np.array([x,y])+R@np.asarray(g['axle'][:2])
        nose=np.array([x,y])+R@np.asarray(obj['nose'][:2])
        heading=np.rad2deg(a) % 360-180
        ac=o['aircraft'];ng=o['nose_gear']
        pos=ng['contact']['point_s_m'] if ng else None
        nose_err=float(np.linalg.norm(nose-ac['nose_anchor_s_m'][:2])) if ac else None
        associated=nose_err is not None and nose_err<=10
        angle=abs((ac['heading_deg']-heading+180)%360-180) if associated else None
        label=ac['type']['label'] if ac else 'UNKNOWN'
        err=None if pos is None or not associated else np.array(pos[:2])-point
        rows.append(dict(seq=i,t_ms=o['t_ms'],reference_xy=point.tolist(),predicted=pos,gt_heading=heading,
            nose_error_m=nose_err,associated=associated,heading_error_deg=angle,label=label,gt_type=gt['model'],
            dx_cm=float(err[0]*100) if err is not None else None,dy_cm=float(err[1]*100) if err is not None else None,
            state='WRONG_TARGET' if ac and not associated else 'MISSING' if err is None else 'WITHIN' if np.max(abs(err))<=.05 else 'OVER'))
    events=[]
    for state,it in groupby(rows,lambda z:z['state']):
        grp=list(it)
        if state=='WITHIN':continue
        peak=max(grp,key=lambda a:max(abs(a['dx_cm'] or 0),abs(a['dy_cm'] or 0)))
        events.append(dict(state=state,start=grp[0]['seq'],end=grp[-1]['seq'],peak=peak['seq']))
    valid=[x for x in rows if x['dx_cm'] is not None]
    cnt=Counter(x['state'] for x in rows)
    longest=max((sum(1 for _ in g) for b,g in groupby(rows,lambda x:x['dx_cm'] is None) if b),default=0)
    summary=dict(run=run['run_id'],group=run['group'],usage=run['usage'],total=len(r),valid=len(valid),covered=len(valid)/len(r),
        within=cnt['WITHIN'],over=cnt['OVER'],missing=cnt['MISSING'],unmatched=cnt['WRONG_TARGET'],longest_missing_ms=longest*200,
        x_cm=stats([abs(x['dx_cm']) for x in valid]),y_cm=stats([abs(x['dy_cm']) for x in valid]),
        heading_deg=stats([x['heading_error_deg'] for x in rows if x['associated']]),processing_ms=stats([o['processing_ms'] for o in r]),
        over200=sum(o['processing_ms']>200 for o in r),labels=dict(Counter(x['label'] for x in rows)),
        correct_subtype=sum(x['associated'] and x['label']==gt['model'] for x in rows),
        correct_model=sum(x['associated'] and family(x['label'])==family(gt['model']) for x in rows),
        status='NOT_EVALUATED',strict_check='EXCEEDED' if cnt['OVER'] else 'NO_OBSERVED_EXCEEDANCE',
        basis='nominal road, independent Blender axle projection, 10 m diagnostic nose association gate',
        gt_sha256=hashlib.sha256(raw.read_bytes()).hexdigest(),geometry=obj['geometry_id'],axle_local=g['axle'],prediction_sha256=sha)
    dst=directory/'评估'/'eval-001'
    dst.mkdir(parents=True,exist_ok=False)
    for name,v in [('summary',summary),('events',events)]:
        (dst/(name+'.json')).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False))
    (dst/'frame_errors.jsonl').write_text(''.join(json.dumps(v,allow_nan=False)+'\n' for v in rows))
    print(run['run_id'],len(valid),cnt,summary['x_cm'],summary['y_cm'],summary['labels'])
if __name__=='__main__':evaluate(Path('测试验证/结果')/sys.argv[1])
