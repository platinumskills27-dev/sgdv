"""Controlled visual comparison. Same camera frames, network and threshold, smaller region."""
import json,hashlib
from pathlib import Path
from ultralytics import YOLO
import cv2
root=Path('/dev/shm/avf-outline-001')
video=root/'sample.mp4'
with video.open('rb') as fh:
    assert hashlib.file_digest(fh,'sha256').hexdigest()=='f380c03ab3ebee0e029dc785a99fdd1b0b4ac33a45c690fc92863e951428e3d7'
weights=Path('算法/ModelResult')
info=json.loads((weights/'avf-001.json').read_text())['files']['detect.pt']
pt=weights/info['path']
assert hashlib.sha256(pt.read_bytes()).hexdigest()==info['sha256']
net=YOLO(str(pt))
cap=cv2.VideoCapture(str(video),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,5])
pos=-1
with (root/'roi-check.jsonl').open('x') as output:
    for line in (root/'outline.jsonl').read_text().splitlines():
        entry=json.loads(line)
        if not (entry['review'] and entry['roi']):continue
        i=entry['frame']
        if pos<0:cap.set(1,i);pos=i-1
        while pos<i:
            if not cap.grab():raise ValueError(i)
            pos+=1
        ok,im=cap.retrieve()
        if not ok or abs(cap.get(0)-40*i)>1:raise ValueError(i)
        x,y,u,v=entry['roi']
        det=net.predict(im[y:v,x:u],device=0,imgsz=448,conf=.15,verbose=False,save=False)[0]
        boxes=det.boxes.data.cpu().numpy()
        boxes[:,:4]+=[x,y,x,y]
        output.write(json.dumps(dict(seq=entry['seq'],frame=i,boxes=boxes.tolist()))+'\n')
cap.release()
