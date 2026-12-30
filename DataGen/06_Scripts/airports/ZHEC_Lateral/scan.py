import numpy as np, json,ctypes as ct,struct,time,sys
from pathlib import Path
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
import os
qa=Path("/dev/shm/ZHEC_Lateral_20261228")/os.environ["ID"];out=Path("/dev/shm/ZHEC_Lateral_20261228/work")/os.environ["ID"]
z=json.load(open(out/'gt.json'));L=np.array(z['lidar_to_stand'],'f')
O=L[:3,3]  # static tracer ABI requires float32
moving_origin=np.asarray(z['lidar_to_stand'],dtype=np.float64)[:3,3]
poses=np.asarray([a['stand_pose'] for a in z['frames']]+[z['frames'][-1]['stand_pose']],dtype=np.float64)
lib=ct.CDLL(str(Path(__file__).resolve().parent.parent.parent/"pilot/packet.so"));lib.init()
objects,materials,alphas=json.load(open(qa/'scene.json'))
def scene(n):
 g=dict(np.load(qa/(n+'.npz')));s=EmbreeScene();mesh=TriangleMesh(s,g['v'],g['f']);return g,s,mesh
G,bg,mb=scene('fixed');F,fg,mf=scene('moving')
alpha={i:np.load(qa/f'alpha{i}.npy',mmap_mode='r') for i in alphas.values()}
def rho(n):
 if 'Ramp' in n:return .29
 if '186_a.png' in n:return .68
 if '3_a.png' in n:return .48
 if 'Floodlight' in n or 'Aluminium' in n:return .5
 if 'ASP' in n or 'Rubber' in n:return .105
 if 'LINE' in n or 'NUM' in n:return .68
 if 'CONC' in n or 'ROAD' in n:return .29
 if 'T3G' in n:return .09
 if 'JETWAY' in n or 'JWH' in n:return .48
 return .34
Rho=np.array([rho(m) for m in materials],'f')
def incidence(n,r):
 return np.abs(np.einsum('ij,ij->i',n,r))/np.maximum(1e-9,np.linalg.norm(n,axis=1))
def trace(r):
 lib2=ct.CDLL(str((Path(__file__).parent.parent.parent/"blind10b/layered.so").resolve()))
 ptr=np.zeros(len(materials),np.uintp);size=np.zeros((len(materials),2),'i')
 for i,m in alpha.items():ptr[i]=m.ctypes.data;size[i]=m.shape[::-1]
 a=np.ascontiguousarray(O);N=len(r)
 ds=np.empty(N,'f');idx=np.empty(N,'i');inc=np.empty(N,'f')
 arr=[np.ascontiguousarray(G[k]) for k in ['v','f','mat','uv']]
 assert [v.dtype for v in arr]==['float32','int32','int32','float32']
 addr=lambda i:ct.c_void_p(i.ctypes.data)
 lib2.trace(len(G['f']),*map(addr,arr+[size,ptr,a]),N,*map(addr,[r,ds,idx,inc]))
 return ds,idx,Rho[G['mat'][idx]]*inc**.6
angles=np.loadtxt(out/'angles.csv',delimiter=',',skiprows=1);fire=np.loadtxt(out/'fire.csv',delimiter=',',skiprows=2,usecols=(5,6)).T
us=np.tile(fire,(900,1))
firing_fraction=((np.arange(1800)[:,None]/1800)+us*1e-5).ravel()
timefrac=firing_fraction.astype('f')  # keep noise synthesis unchanged
az=np.deg2rad(np.arange(1800)[:,None]*.2+angles[:,2]+us*.0036)
el=np.deg2rad(angles[:,1])
def directions(j):
 e=el+j*.00037;a=az+j*.00028
 return np.ascontiguousarray(np.stack((np.sin(a)*np.cos(e),np.cos(a)*np.cos(e),np.broadcast_to(np.sin(e),a.shape)),2).reshape(-1,3)@L[:3,:3].T,'f')
# Compute the per-beam transform once for all three sub-rays. Round only
# the finished aircraft-local origins/directions for Embree.
from functools import lru_cache
@lru_cache(maxsize=1)
def aircraft_transform(k):
 x,y,h=poses[k,:,None]+(poses[k+1]-poses[k])[:,None]*firing_fraction
 c,s=np.cos(h),np.sin(h)
 src=np.empty((len(firing_fraction),3),dtype=np.float32)
 dx=moving_origin[0]-x;dy=moving_origin[1]-y
 src[:,0]=dx*c+dy*s;src[:,1]=dy*c-dx*s;src[:,2]=moving_origin[2]
 return c,s,src
def moving(k,r):
 c,s,src=aircraft_transform(k)
 d=np.empty_like(r)
 d[:,0]=r[:,0]*c+r[:,1]*s;d[:,1]=r[:,1]*c-r[:,0]*s;d[:,2]=r[:,2]
 hit=fg.run(src,d,output=1);i=hit['primID']
 return hit['tfar'],F['rho'][i]*incidence(hit['Ng'],d)**.6
st=time.time()
rays=[directions(j) for j in (0,-1,1)]
# Save the noiseless dynamic first hit independently of the measured range.
# The audit path can reconstruct this cache for an existing capture without
# repacking the PCAP or drawing any new measurement noise.
qa_frames=(0,150,450,899)
if sys.argv[1]=='audit':
 for k in qa_frames:
  np.save(qa/f'moving_hit_{k}.npy',moving(k,rays[0])[0])
 sys.exit(0)
if sys.argv[1]=='cache':
 ds,ii,po=trace(np.vstack(rays))
 old=qa/'test.npz'
 if old.exists():
  before=np.load(old)['dist'];after=ds[:len(before)]
  different=(np.abs(before-after)>.1)&((before<=230)|(after<=230))
  print("changed",different.sum(),"front",np.sum(different.reshape(-1,128)[670:1130]))
 np.savez(qa/'layer.npz',ds=ds,ii=ii,po=po)
 sys.exit(0)
cache=np.load(qa/'layer.npz')
static=list(zip(*[np.split(cache[key],3) for key in ['ds','ii','po']]))
dist,ids,power=static[0]
obj=np.where(ids>=0,G['obj'][ids],-1)
print('static',time.time()-st,[(o,int((obj==i).sum())) for i,o in enumerate(objects) if (obj==i).sum()>80])
if sys.argv[1]=='0':np.savez(qa/'test.npz',r=rays[0],obj=obj,dist=dist)
raw=np.empty(900*880,'u1')
lo,hi=map(int,sys.argv[1:3])
with open(qa/f'segment{lo:03d}','wb') as file:
 for k in range(lo,hi):
  rng=np.random.default_rng(z["seed"]*1000+k)
  ranges=[];returns=[]
  for r,(b,_,p) in zip(rays,static):
   t,q=moving(k,r)
   if k in qa_frames and not ranges:np.save(qa/f'moving_hit_{k}.npy',t)
   ranges.append(np.minimum(t,b));returns.append(np.where(t<b,q,p))
  d=ranges[0];signal=returns[0]*.6
  for dis,p in zip(ranges[1:],returns[1:]):signal+=.2*p*(np.abs(dis-d)<.1)
  ok=(d>=.3)&(d<=230)
  atten=signal/(1+(np.minimum(d,231)/120)**2)
  strength=atten*(1+.045*rng.standard_normal(len(d),dtype='f'))
  ok&=strength>.012
  refl=np.clip((signal*.8+strength*.2)*220,1,255).astype('u1')
  noise=.006+.006/np.sqrt(.06+atten)
  bias=.003*np.sin((k+timefrac)*.73)+.0018*np.sin((k+timefrac)*3.7)
  measure=np.where(ok,d+noise*rng.standard_normal(len(d),dtype='f')+bias,0).astype('f')
  raw.fill(0);lib.pack(*[ct.c_void_p(i.ctypes.data) for i in (raw,refl,measure)],k);file.write(raw)
  if k%50==0 or k==hi-1:print(k,time.time()-st,int(ok.sum()),int((d<dist).sum()))
