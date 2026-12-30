"""Diagnostic only. No AV or decision input or outputs."""
import base64
import json,numpy as np,sys,cv2 as cv
from pathlib import Path
from 算法.src.接口.输入.ot128 import ScanReader
d=Path('/dev/shm/trial29/0001')
a=json.loads((d/'calibration_run/crossbars/18/fit.json').read_bytes())
T=np.array([[0,-1,0,0],[1,0,0,0],[0,0,1,0],[0,0,0,1]])@a['T_stand_from_lidar']
c=json.loads((d/'camera.json').read_bytes());cam=dict(K=c['camera']['K'],D=c['camera']['distortion'],T=(np.array(c['T_camera_from_lidar'])@np.linalg.inv(T)).tolist())
D=d
prefix=open('pack.py').read();exec(prefix[prefix.index('def b64'):prefix.index('def rows')]+prefix[prefix.index('scan='):prefix.index('def box3')])
cap=cv.VideoCapture(str(d/'rgb.mp4'));k=689;cap.set(1,k+1);ok,img=cap.read();assert ok
g=dict(id='probe',count=1,start=0,step=1,stand='346',batch='TEST',plan='调试',cam=cam,lines=[['S'+str(x['id']),x['x_m']] for x in a['stop_lines']],goal='S2')
q,count=cloud(k)
f=dict(scan=1,ms=69000,video=691,skew=0,meta={},jpg=jpg(cv.resize(img,(1024,750))),q=q,focus=24,guide={'lidar_scan_id':1,'screen':{'symbol':'NONE','template':'WAIT'}})
print(json.dumps([g,f]))
