from pathlib import Path
import json,sys,hashlib,csv
import cv2,numpy as np
from 算法.src.接口.输入.ot128 import ScanReader
from 算法.src.识别.engine import Engine

def source(key,bundle='avf-001'):
    path=Path('/dev/shm/avfusion-replay-'+key)
    read=lambda name:json.loads((path/name).read_text())
    inputs=read('input.json')
    if set(inputs)!={'OT128.pcap','rgb.mp4','frames.csv','angles.csv','fire.csv','extrinsics.json','camera.json'}:raise ValueError('source')
    for n,h in inputs.items():
        with (path/n).open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=h:raise ValueError(n)
    r=ScanReader(path)
    cal=read('extrinsics.json')
    if cal['airport']!='ZHEC' or cal['stand']!='346' or str(cal['group'])!=key:raise ValueError('calibration id')
    if cal['camera_sha256']!=inputs['camera.json']:raise ValueError('camera')
    with (path/'frames.csv').open() as f:
        times=[int(x['sweep_start_us']) for x in csv.DictReader(f)]
    if times!=[r.origin+i*100000 for i in range(900)]:raise ValueError('time index')
    cam=read('camera.json')['camera']
    eng=Engine('算法/ModelResult',cal,cam,bundle=bundle)
    cap=cv2.VideoCapture(str(path/'rgb.mp4'),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,3])
    if not cap.isOpened() or abs(cap.get(cv2.CAP_PROP_FPS)-10)>.001:raise ValueError('camera clock')
    return inputs,r,cap,eng

if __name__=='__main__':
    inputs,r,cap,eng=source(sys.argv[1])
    print('checked source and weights',flush=True)
    assert eng.run(0,None,None)['status']=='INPUT_INVALID'
    for i in (0,1,2,3,4,5,6,7):
        ok,im=cap.read()
        if i%2:
            x=eng.run((i+1)/10,r.scan(i),im)
            print(i,x['status'],x['reasons'],x['track_id'])
    cap.release()
