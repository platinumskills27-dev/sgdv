"""Independent check of the unchanged detection head for all sampled camera frames."""
from pathlib import Path
import json, cv2, hashlib, sys
from ultralytics import YOLO

root = Path('测试验证/结果') / sys.argv[1]
src = Path('/dev/shm/avf-field-1223/sample.mp4')
models = Path('算法/ModelResult')
weight = json.loads((models/'avf-001.json').read_text())['files']['detect.pt']
p = models/weight['path']
assert hashlib.sha256(p.read_bytes()).hexdigest() == weight['sha256']
net = YOLO(str(p))
cap = cv2.VideoCapture(str(src), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS,5])
pos = -1
pred = root/'ZHEC_346_results.jsonl'
assert hashlib.sha256(pred.read_bytes()).hexdigest() == (root/'sealed.sha256').read_text().split()[0]
with (root/'short-check.jsonl').open('x') as out:
    for line in pred.read_text().splitlines():
        entry = json.loads(line)
        idx = entry['source']['video_frame_id']
        while pos < idx:
            if not cap.grab():
                raise RuntimeError(idx)
            pos += 1
        ok,image = cap.retrieve()
        if not ok or idx != pos:
            raise ValueError(idx)
        boxes = net.predict(image,device=0,imgsz=448,conf=.15,verbose=False,save=False)[0].boxes
        out.write(json.dumps(dict(seq=entry['seq'], video_frame_id=idx,
                                  boxes=boxes.data.cpu().tolist()),allow_nan=False)+'\n')
cap.release()
