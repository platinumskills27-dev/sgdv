"""Local-only short-camera and plan-view review, sampled from matching sensor windows."""
from pathlib import Path
import base64,sys,json
import cv2,numpy as np
from 测试验证.回放.field_cloud import ROOT,CAL
from 测试验证.评估.p10_outline import measure

dst=ROOT/'outline-001'
pred=[json.loads(s) for s in (ROOT/'ZHEC_346_results.jsonl').read_text().splitlines()]
out=[json.loads(s) for s in (dst/'outline.jsonl').read_text().splitlines()]
check=[json.loads(s) for s in (dst/'roi-check.jsonl').read_text().splitlines()]
assert len(check)==790 and not any(x['boxes'] for x in check)
video=next((Path.home()/'Downloads/20261223_22点').glob('video*/short/sample.mp4'))
cap=cv2.VideoCapture(str(video),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,4])
items=[]
for i in [450,475,500,550,600,700,1000,1300]:
    p=pred[i]
    r=out[i]
    k=r['frame']
    assert r['review']['candidates']==['B767']
    cap.set(1,k)
    ok,im=cap.read()
    assert ok and abs(cap.get(0)-40*k)<1
    thumb=cv2.resize(im,(1280,938),interpolation=cv2.INTER_AREA)
    g=p['nose_gear']['bbox_3d']['center_s_m']
    cloud=np.load(Path(sys.argv[1])/f'{i}.npy')
    _,pts=measure(cloud,g,p['aircraft']['heading_deg'])
    xy=(pts[:,:2]-g[:2])
    grid=np.unique(np.round(xy*10).astype(int),axis=0)
    items.append(dict(sec=k/25,roi=r['roi'],gear=p['nose_gear']['bbox_2d_xyxy_px'],points=grid.tolist(),
                      obs=r['observation'],label=r['original'],pic=base64.b64encode(cv2.imencode('.jpg',thumb)[1]).decode()))
cap.release()
text=Path(__file__).with_suffix('.html').read_text()
(dst/'轮廓复核.html').write_text(text.replace('/*ROWS*/',json.dumps(items)))
