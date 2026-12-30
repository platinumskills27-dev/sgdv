from common import *
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
import ctypes as ct,struct
lib=ct.CDLL(str(Path(__file__).with_name('packets.so').resolve()));lib.init()
def scene(path):
 mesh=np.load(path);s=EmbreeScene();m=TriangleMesh(s,mesh['v'],mesh['f']);return s,m
def ray(s,o,d):
 return s.run(np.broadcast_to(o,d.shape).copy().astype('f'),np.ascontiguousarray(d,'f'),query='DISTANCE')
bg,bm=scene(root/'static.npz')
el=np.interp(np.arange(128),[0,3,11,23,87,103,115,123,127],[15,10.5,6,3,-5,-9,-13,-19,-25])
with open(root/'angles.csv','w') as file:
 print('Laser id,Elevation,Azimuth',file=file)
 for i,e in enumerate(el):print(f'{i+1},{e:.6f},0',file=file)
az=np.radians(np.arange(1800)*.2)[:,None];e=np.radians(el)
d=np.stack([np.sin(az)*np.cos(e),np.cos(az)*np.cos(e),np.broadcast_to(np.sin(e),(1800,128))],2).reshape(-1,3).astype('f')
for f,z in jobs():
 if (f/'OT128.pcap').exists():continue
 st=time.time();print(f)
 rng=np.random.default_rng(z['seed']);L=np.array(z['lidar_to_stand']);W=np.array(z['stand_to_world'])@L
 base=ray(bg,W[:3,3],d@W[:3,:3].T)
 a,am=scene(f/'plane.npz');ds=(d@L[:3,:3].T).astype('f')
 mask=(ds[:,0]>.32)&(ds[:,2]>-.2)&(ds[:,2]<.48)
 dr=ds[mask];orig=L[:3,3]
 raw=np.zeros(919*900,'u1');im=np.empty((720,1280,3),'u1')
 enc=encoder(f/'lidar.tmp.mp4')
 with open(f/'scan.tmp','wb') as file:
  file.write(struct.pack('<IHHIIII',0xa1b2c3d4,2,4,0,0,65535,1))
  bias=0.
  for item in z['frames']:
   k=item['frame'];x,y,h=item['stand_pose'];R=rot(h)
   r=ray(a,(orig-[x,y,0])@R,dr@R)
   dist=base.copy();dist[mask]=np.minimum(dist[mask],r)
   bias=.9*bias+rng.normal(0,.003)
   dist+=rng.standard_normal(len(dist),dtype='f')*.018+bias
   raw.fill(0)
   lib.scan(*[ct.c_void_p(b.ctypes.data) for b in [raw,im,dist,d]],k,ct.c_float(-.032))
   if k in [0,450,899]:
    print(k,round(time.time()-st,2),np.sum(r<base[mask]),np.sum(dist<230))
    Image.fromarray(im).save(f/f'pc{k}.png')
   file.write(raw);enc.stdin.write(im)
 enc.stdin.close();assert enc.wait()==0
 assert (f/'scan.tmp').stat().st_size==24+919*810000
 (f/'lidar.tmp.mp4').rename(f/'lidar.mp4');(f/'scan.tmp').rename(f/'OT128.pcap')
