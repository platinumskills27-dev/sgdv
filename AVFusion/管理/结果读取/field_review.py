"""Create a self-contained local review of selected frames with projected lidar estimates."""
from pathlib import Path
import json,base64,cv2,numpy as np
from 测试验证.评估.field_recognition import analyze

root = Path('测试验证/结果/field-1223-short-001')
rows = analyze(root)
pred = [json.loads(l) for l in (root/'ZHEC_346_results.jsonl').read_text().splitlines()]
cal = json.loads((Path.home()/'mingqi_workspace/VDGS/Calibration/src/output/trial/modules_20261225_1154/solved/346/calibration.json').read_text())
C = np.asarray(cal['T_camera_from_stand'])
K,D = np.array(cal['camera']['K']),np.array(cal['camera']['distortion'])
video = next((Path.home()/'Downloads/20261223_22点').glob('video*/short/sample.mp4'))
cap = cv2.VideoCapture(str(video),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,4])
keys = [50,100,175,250,300,325,337,350,383,399,429,450,475,500,525,550,575,600,700,850,950,1000,1200,1400,1477]
pics = []
for i in keys:
    r = rows[i]
    frame = r['video_frame']
    cap.set(1,frame)
    ok,im = cap.read()
    assert ok and abs(cap.get(0)-40*frame)<1
    thumb = cv2.resize(im,(1280,938),interpolation=cv2.INTER_AREA)
    a = pred[i]['aircraft']
    if a:
        q = (C @ np.r_[a['nose_anchor_s_m'],1])[:3]
        if q[2]>0:
            r['nose'] = cv2.projectPoints(q,np.zeros(3),np.zeros(3),K,D)[0].ravel().tolist()
    r['pic'] = base64.b64encode(cv2.imencode('.jpg',thumb,[cv2.IMWRITE_JPEG_QUALITY,88])[1]).decode()
    pics.append(r)
cap.release()
template = Path(__file__).with_name('field_review.html').read_text()
(root/'现场识别复核.html').write_text(template.replace('/*SAMPLES*/',json.dumps(pics)))
