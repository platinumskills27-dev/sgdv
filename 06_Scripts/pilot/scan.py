import numpy as np, json,ctypes as ct,struct,time,sys
from pathlib import Path
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
qa=Path('07_QA/Pilot518');out=Path('08_Exports/Pilot_A380_G518')
z=json.load(open(out/'gt.json'));L=np.array(z['lidar_to_stand'],'f')
O=L[:3,3];poses=np.array([a['stand_pose'] for a in z['frames']]+[[0,0,0]],'f')
lib=ct.CDLL(str(Path(__file__).resolve().with_name('packet.so')));lib.init()
objects,materials,alphas=json.load(open(qa/'scene.json'))
def scene(n):
 g=dict(np.load(qa/(n+'.npz')));s=EmbreeScene();mesh=TriangleMesh(s,g['v'],g['f']);return g,s,mesh
G,bg,mb=scene('fixed');F,fg,mf=scene('moving')
alpha={i:np.load(qa/f'alpha{i}.npy',mmap_mode='r') for i in alphas.values()}
def rho(n):
 if 'ASP' in n or 'Rubber' in n:return .105
 if 'LINE' in n or 'NUM' in n:return .68
 if 'CONC' in n or 'ROAD' in n:return .29
 if 'T3G' in n:return .09
 if 'JETWAY' in n or 'JWH' in n:return .48
 return .34
Rho=np.array([rho(m) for m in materials],'f')
def incidence(n,r):
 return np.abs(np.einsum('ij,ij->i',n,r))/np.maximum(1e-9,np.linalg.norm(n,axis=1))
def fixed(r):
 ix=np.arange(len(r));dist=np.full(len(r),999.,'f');off=np.zeros_like(dist);ids=np.full(len(r),-1,'i');power=np.zeros_like(dist)
 for step in range(32):
  if not len(ix):break
  d=r[ix];hit=bg.run(O+d*off[ix,None],d,output=1)
  i=hit['primID'];t=hit['tfar']+off[ix];mat=G['mat'][i];skip=np.zeros(len(ix),bool)
  for m,tex in alpha.items():
   j=np.where((mat==m)&(i>=0))[0]
   if len(j):
    u,v=hit['u'][j],hit['v'][j];uv=np.einsum('ij,ijk->ik',np.stack((1-u-v,u,v),1),G['uv'][i[j]])
    x,y=((uv%1)*tex.shape[::-1]).astype(int).T;skip[j]=tex[y,x]<128
  ids[ix]=i;dist[ix]=t;power[ix]=Rho[mat]*incidence(hit['Ng'],d)**.6
  ix=ix[skip];off[ix]=t[skip]+.0005
 assert not len(ix)
 return dist,ids,power
angles=np.loadtxt(out/'angles.csv',delimiter=',',skiprows=1);fire=np.loadtxt(out/'fire.csv',delimiter=',',skiprows=2,usecols=(5,6)).T
us=np.tile(fire,(900,1))
timefrac=((np.arange(1800)[:,None]/1800)+us*1e-5).ravel().astype('f')
az=np.deg2rad(np.arange(1800)[:,None]*.2+angles[:,2]+us*.0036)
el=np.deg2rad(angles[:,1])
def directions(j):
 e=el+j*.00037;a=az+j*.00028
 return np.ascontiguousarray(np.stack((np.sin(a)*np.cos(e),np.cos(a)*np.cos(e),np.broadcast_to(np.sin(e),a.shape)),2).reshape(-1,3)@L[:3,:3].T,'f')
def moving(k,r):
 x,y,h=(poses[k,:,None]+(poses[k+1]-poses[k])[:,None]*timefrac)
 c,s=np.cos(h),np.sin(h);src=np.empty_like(r);d=np.empty_like(r)
 src[:,0]=(O[0]-x)*c+(O[1]-y)*s;src[:,1]=(O[1]-y)*c-(O[0]-x)*s;src[:,2]=6
 d[:,0]=r[:,0]*c+r[:,1]*s;d[:,1]=r[:,1]*c-r[:,0]*s;d[:,2]=r[:,2]
 hit=fg.run(src,d,output=1);i=hit['primID']
 return hit['tfar'],F['rho'][i]*incidence(hit['Ng'],d)**.6
st=time.time()
rays=[directions(j) for j in (0,-1,1)]
static=[fixed(r) for r in rays]
dist,ids,power=static[0]
obj=np.where(ids>=0,G['obj'][ids],-1)
print('static',time.time()-st,[(o,int((obj==i).sum())) for i,o in enumerate(objects) if (obj==i).sum()>80])
if sys.argv[1]=='0':np.savez(qa/'test.npz',r=rays[0],obj=obj,dist=dist)
raw=np.empty(900*880,'u1')
lo,hi=map(int,sys.argv[1:3])
with open(qa/f'segment{lo:03d}','wb') as file:
 for k in range(lo,hi):
  rng=np.random.default_rng(518000+k)
  ranges=[];returns=[]
  for r,(b,_,p) in zip(rays,static):
   t,q=moving(k,r)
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
