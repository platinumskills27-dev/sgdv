"""Validate both decoded videos and every return, and retain a contact sheet for QA."""
from pathlib import Path
import sys, json, csv
import numpy as np
import cv2
p=Path(sys.argv[1])
q=p/'Reg'/'QA'
v=json.loads((p/'Reg'/'verified.json').read_text())
details={}
cols=[]
for name in ('rgb','lidar'):
 video=cv2.VideoCapture(str(p/'Cal'/(name+'.mp4')))
 assert video.isOpened() and video.get(cv2.CAP_PROP_FPS)==10
 assert video.get(cv2.CAP_PROP_FRAME_COUNT)==900
 imgs=[]
 for k in [0,150,450,899]:
  video.set(cv2.CAP_PROP_POS_FRAMES,k)
  ok,im=video.read()
  assert ok and im.shape==((3000,4096,3) if name=='rgb' else (720,1280,3)) and im.std()>1
  imgs.append(cv2.copyMakeBorder(cv2.resize(im,(368,270),interpolation=cv2.INTER_AREA),0,0,56,56,cv2.BORDER_CONSTANT) if name=='rgb' else cv2.resize(im,(480,270),interpolation=cv2.INTER_AREA))
 video.release()
 assert not np.array_equal(imgs[0],imgs[-1])
 cols.append(np.vstack(imgs))
assert cv2.imwrite(str(q/'stages.jpg'),np.hstack(cols),[cv2.IMWRITE_JPEG_QUALITY,93])
raw=np.memmap(p/'Reg'/'OT128.pcap',mode='r',dtype='u1',offset=24,shape=(900,900,880))
points=0;mn=65536;mx=0;peak=0
for i in range(0,900,20):
 b=raw[i:i+20].reshape(-1,880)
 assert (b[:,58:70]==[238,255,1,4,0,0,128,2,1,4,2,1]).all()
 assert (b[:,856:861]==[16,2,51,88,2]).all()
 assert (b[:,871]==66).all()
 assert (b[:,863:867].copy().view('>u4').ravel()==b[:,:4].copy().view('<u4').ravel()).all()
 assert (b[:,867:871]==b[:,4:8]).all()
 assert np.array_equal(b[:,872:876].copy().view('<u4').ravel(),np.arange(i*900,(i+20)*900))
 a=b[:,70:842].reshape(-1,386)[:,2:].reshape(-1,3)
 d=a[:,0].astype('uint16')+(a[:,1].astype('uint16')<<8)
 valid=d>0
 points+=int(valid.sum())
 assert (a[~valid,2]==0).all()
 mn=min(mn,int(np.min(d,where=valid,initial=65535)))
 mx=max(mx,int(d.max()))
 peak=max(peak,int(a[:,2].max()))
assert points==v['points'] and mn>=75 and mx<=57500 and 0<peak<=255
with (q/'rays.csv').open() as f:rays=list(csv.DictReader(f))
good=[r for r in rays if r['blender']==r['expected'] and r['error_m'] and abs(float(r['error_m']))<.15]
assert len(good)+v['rechecked']==len(rays)
errs=np.array([abs(float(r['error_m'])) for r in good])
details.update(packets=810000,beams=207360000,returns=points,no_return=207360000-points,nearest_m=.004*mn,farthest_m=.004*mx,peak_reflectivity=peak,first_pass=len(good),first_pass_abs_m_p50_p95_max=np.percentile(errs,[50,95,100]).tolist(),alpha_review=v['rechecked'],video_frame_checks=[0,150,450,899])
(q/'checks.json').write_text(json.dumps(details,indent=2))
print(details,flush=True)
