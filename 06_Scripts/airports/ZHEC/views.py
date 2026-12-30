import json,cv2,os,numpy as np,sys,functools
from pathlib import Path
from stand_paths import MODELS, STAND_DIR

D=Path(os.environ['W'])/'apron'
L=Path(os.environ.get('L') or STAND_DIR)
(L/'StandViews').mkdir(exist_ok=True)
pos=json.loads((MODELS/'placements.json').read_text())
db=json.loads((L/'stand_library.json').read_text())
objs=[]
for name,src,v,f in json.loads((D/'ground.json').read_text()):
 v=np.array(v);objs.append((name,src,v,f,v.min(0),v.max(0)))
objs.sort(key=lambda o:o[4][2])
@functools.lru_cache(36)
def texture(n):
 im=cv2.imread(str(D/n),-1)
 return cv2.cvtColor(im,cv2.COLOR_BGR2BGRA) if im.shape[2]==3 else im
def view(p,theta,span,size):
 w,h=size;sc=w/span
 c,s=np.cos(theta),np.sin(theta);rot=np.array([[c,s],[s,-c]])*sc
 result=np.full((h,w,3),68,np.uint8)
 for name,fn,v,f,low,hi in objs:
  if np.any(low[:2]>p+span*.7) or np.any(hi[:2]<p-span*.7):continue
  vs=(v[:,:2]-p)@rot+[w/2,h/2]
  if np.any(vs.min(0)>[w,h]) or np.any(vs.max(0)<0):continue
  tex=texture(fn)
  for face,uv in f:
   pts=vs[face]
   x,y=np.maximum(0,np.floor(pts.min(0)).astype(int))
   xx,yy=np.minimum([w,h],np.ceil(pts.max(0)).astype(int)+1)
   if xx<=x or yy<=y:continue
   pts=pts-[x,y]
   a=np.array(uv);a[:,1]=1-a[:,1];a=a*[tex.shape[1],tex.shape[0]]-.5
   M=cv2.getAffineTransform(np.float32(a),np.float32(pts))
   part=cv2.warpAffine(tex,M,(int(xx-x),int(yy-y)),borderMode=cv2.BORDER_WRAP)
   mask=cv2.fillConvexPoly(np.zeros(part.shape[:2],np.uint8),np.int32(np.round(pts)),255)
   dest=result[y:yy,x:xx]
   cv2.copyTo(part[:,:,:3],cv2.bitwise_and(mask,part[:,:,3]),dest)
 return result
for g,rec in pos.items():
 if sys.argv[1:] and g not in sys.argv[1:]:continue
 p=np.array(rec['xy']);t=rec['theta'];c,s=np.cos(t),np.sin(t);along=np.array([c,s]);lat=np.array([-s,c])
 lines=db['layouts'][db['stands'][g]['layout_id']]['stop_lines']
 end=lines[-1]['x_m'];span=max(6.7,end+1.35)
 out=np.full((480,854,3),(45,35,25),np.uint8)
 out[38:234]=view(p+along*49,t,128,(854,196))
 out[238:]=view(p+along*end*.5+lat*0.95,t,max(14,span),(854,242))
 cv2.putText(out,f'ZHEC   /   {g}     +X  >',(13,26),0,.63,(240,238,225),1,cv2.LINE_AA)
 cv2.putText(out,f'{len(lines)} STOPS   /   {rec["texture"]}',(550,25),0,.55,(112,215,243),1,cv2.LINE_AA)
 assert cv2.imwrite(str(L/'StandViews'/f'{g}.png'),out)
