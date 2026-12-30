"""In-memory static route clearance check. Does not record an episode."""
from pathlib import Path
import bpy, json, math, numpy as np
from mathutils.bvhtree import BVHTree
from collections import Counter
folder=Path('06_Scripts/airports/ZHEC1200')
exec((folder/'donors.py').read_text())
base=(folder/'base.py').read_text()
exec(base[:base.index('dg=bpy.context')])
db=json.loads((folder/'planned.json').read_bytes())
routes={(v['stand'],v['model'],v['route']):v for v in db.values()}
mounts=json.loads((folder/'mounts.json').read_bytes())
cache={}
def sweep(gate):
 spec=next(v for v in db.values() if v['stand']==gate)
 r=spec['placement']
 inv=np.linalg.inv(tr(*r['xy'],0,r['theta']))
 triangles=[];groups=[];names=[]
 for ob in s.objects:
  if ob.type!='MESH' or ob.name==spec['host'] or ob.hide_render:continue
  M=inv@np.array(ob.matrix_world)
  b=np.array(ob.bound_box)@M[:3,:3].T+M[:3,3]
  if (b.max(0)<[-18,-145,.09]).any() or (b.min(0)>[220,145,25]).any():continue
  v,f=mesh(ob);u=(v@M[:3,:3].T+M[:3,3])[f]
  use=((u.max(1)>[-18,-145,.09])&(u.min(1)<[220,145,25])).all(1)
  if use.any():
   groups.append(np.full(int(use.sum()),len(names),'i'));names.append(ob.name);triangles.append(u[use])
 tri=np.vstack(triangles);obj=np.concatenate(groups)
 lo=tri.min(1);hi=tri.max(1)
 # Reject distant mesh blocks before the exact per-triangle bounding box test.
 ids=np.arange(0,len(lo),256)
 blo=np.minimum.reduceat(lo,ids,axis=0);bhi=np.maximum.reduceat(hi,ids,axis=0)
 chunks=np.arange(256)
 for (g,model,line),locked in routes.items():
  if g!=gate:continue
  a=aircraft(locked['donor'])
  if model not in cache:
   v,f=mesh(a);cache[model]=(BVHTree.FromPolygons(v.tolist(),f.tolist(),all_triangles=True),np.array(a.bound_box))
  plane,bounds=cache[model]
  offset=locked['layout']['stop_lines'][locked['target_bar']-1]['x_m']
  # Continuous geometry sampled every 0.75 m along turn and straight, with drift envelope.
  ns={'locked':locked,'offset':offset,'np':np}
  exec(base[base.index("nodes=locked['turn']"):base.index('def path(t)')],ns)
  hits=Counter();distance=ns['length']
  xs,ys=ns['curve'].T
  for d in np.linspace(distance,0,int(distance/.75)+1):
   x,y=(np.interp(d,ns['arc'],w) for w in (xs,ys))
   dx,dy=(np.interp(d+.05,ns['arc'],w)-np.interp(d-.05,ns['arc'],w) for w in (xs,ys))
   h=math.atan2(dy,dx)
   margin=2 if x<ns['straight'] else 0
   c,sn=math.cos(h),math.sin(h)
   rot=np.array([[c,-sn,0],[sn,c,0],[0,0,1]])
   b=bounds@rot.T+[x,y,0]
   lower=b.min(0)-[0,margin,0];upper=b.max(0)+[0,margin,0]
   starts=ids[((bhi>lower)&(blo<upper)).all(1)]
   if not len(starts):continue
   ix=(starts[:,None]+chunks).ravel()
   ix=ix[ix<len(lo)]
   j=ix[((hi[ix]>lower)&(lo[ix]<upper)).all(1)]
   if len(j):
    for shift in ([0,margin,-margin] if margin else [0]):
     u=(tri[j].reshape(-1,3)-[x,y+shift,0])@rot
     fixed=BVHTree.FromPolygons(u.tolist(),np.arange(len(u)).reshape(-1,3).tolist(),all_triangles=True)
     for name in set(names[obj[j[t]]] for _,t in plane.overlap(fixed)):hits[name]+=1
  print('clearance',gate,model,line,dict(hits),flush=True)
for g in ['333','348','313','314']+[g for g in mounts if g not in ['333','348','313','314']]:sweep(g)
