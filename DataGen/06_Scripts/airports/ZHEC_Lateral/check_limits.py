"""Check both endpoints independently of the one draw per stand. Read-only."""
import bpy,math,json,sys
from mathutils import Vector
from pathlib import Path
import numpy as np
folder=Path('06_Scripts/airports/ZHEC_Lateral')
sys.path.insert(0,str(folder.resolve()))
from plan import plan,place,SOURCE,LIMIT_M
import hashlib
cases=json.loads((folder/'planned.json').read_text())
mounts=json.loads((folder/'mounts.json').read_text())
for c in cases.values():
 assert c['sensor_sha256']==hashlib.sha256(json.dumps(mounts[c['stand']],sort_keys=True).encode()).hexdigest()
old=json.loads((SOURCE/'planned.json').read_text())
original=json.loads((SOURCE/'mounts.json').read_text())
for i,c in cases.items():
 assert c==dict(old[i],sensor_sha256=c['sensor_sha256'])
for y in (-3.001,3.001,float('nan')):
 try:place(original['346'],y)
 except ValueError:pass
 else:raise AssertionError(y)
s=bpy.context.scene
sites={v['stand']:v for v in cases.values()}
assert len(sites)==24
for v in sites.values():s.objects[v['host']].hide_set(True)
bpy.context.view_layer.update()
dg=bpy.context.evaluated_depsgraph_get()
def cast(a,b):
 vec=Vector(b)-Vector(a)
 hit,q,_,_,o,_=s.ray_cast(dg,Vector(a),vec.normalized(),distance=vec.length)
 return (o.name,(q-Vector(a)).length) if hit else ('-',0)
for g,c in sites.items():
 r=c['placement'];cos,sin=math.cos(r['theta']),math.sin(r['theta'])
 W=np.array([[cos,-sin,0,r['xy'][0]],[sin,cos,0,r['xy'][1]],[0,0,1,0],[0,0,0,1]])
 def world(p):return (W@[*p,1])[:3]
 for dy in [-LIMIT_M,LIMIT_M,mounts[g]['mast_lateral_m']]:
  if dy == mounts[g]['mast_lateral_m']:
   m=mounts[g]
   derived=place(original[g])
   for k in ['T_stand_from_lidar','T_stand_from_camera','T_camera_from_lidar']:
    assert m[k]==derived[k]
   assert m['mast_lateral_m']==derived['mast_lateral_m']
  else:
   m=place(original[g],dy)
  L=np.array(m['T_stand_from_lidar']);C=np.array(m['T_stand_from_camera'])
  assert np.allclose(np.linalg.inv(C)@L,m['T_camera_from_lidar'],atol=1e-10,rtol=0)
  assert np.array_equal(L[:3,:3],np.array(original[g]['T_stand_from_lidar'])[:3,:3])
  x,y,z=L[:3,3];assert y==dy
  for u,v in [(0,0),(.48,.48),(.48,-.48),(-.48,.48),(-.48,-.48)]:
   a,b=x-1.20+u,y+v
   name,d=cast(world([a,b,7]),world([a,b,-.35]))
   assert name.startswith('Ramp') and abs(d-7)<.06,(g,dy,name,d)
  # Probe the volume occupied by the vertical pole and the low cantilever.
  for u in np.linspace(-1.2,0,13):
   for v in [-.10,0,.10]:
    a,b=x+u,y+v
    name,d=cast(world([a,b,z+.12]),world([a,b,.10 if u<-1.09 else z-1.1]))
    assert name=='-',(g,dy,u,v,name,d)
  pts=[[r['x_m'],t,.015] for r in c['layout']['stop_lines'] for t in [*r['y_range_m'],0]]+[[i,0,.015] for i in range(0,61,5)]
  pixels=[]
  for pt in pts:
   q=np.linalg.inv(C)@[*pt,1];u,v=q[:2]/q[2]
   k1,k2,*_=m['camera']['distortion'];d=u*u+v*v;f=1+d*(k1+d*k2)
   px,py,_=np.array(m['camera']['K'])@[u*f,v*f,1]
   assert q[2]>0 and 32<px<4064 and 32<py<2968,(g,dy,px,py)
   pixels.append((px,py))
   for A in (L,C):
    a,b=world(A[:3,3]),world(pt)
    name,d=cast(a,b)
    assert name=='-' or d>=np.linalg.norm(b-a)-.15,(g,dy,pt,name,d)
  print('clear',g,dy,len(pts),'pixels',np.round(np.min(pixels,0)),np.round(np.max(pixels,0)),flush=True)
print('LIMITS_OK',len(sites)*3)
