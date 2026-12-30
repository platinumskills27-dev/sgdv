"""Read-only geometry and projection check. No rendering and no sample output."""
import bpy,numpy as np,json
from mathutils import Vector
from pathlib import Path
folder=Path('06_Scripts/airports/ZHEC_Lateral')
db=json.loads((folder/'planned.json').read_bytes());mounts=json.loads((folder/'mounts.json').read_bytes())
s=bpy.context.scene
assert s['ICAO']=='ZHEC'
exec((folder/'donors.py').read_text())
sites={v['stand']:v for v in db.values()}
combos={(v['stand'],v['model']):k for k,v in db.items()}
assert len(combos)==118 and len(sites)==24
for i in combos.values():
 spec=db[i]
 a=s.objects[spec['host']];d=aircraft(spec['donor'])
 assert a['stand']==spec['stand'] and d['type']==spec['model'] and len(d.data.materials)==6
 assert d.data.uv_layers['Livery'] and d.data.materials[0].node_tree
 assert next(n.image for n in d.data.materials[0].node_tree.nodes if n.type=='TEX_IMAGE').packed_file
 assert abs(min(x[2] for x in d.bound_box))<.001
 a.hide_set(True)
bpy.context.view_layer.update()
dg=bpy.context.evaluated_depsgraph_get()
def cast(p,t):
 v=Vector(t)-Vector(p);hit,q,_,_,o,_=s.ray_cast(dg,Vector(p),v.normalized(),distance=v.length)
 return (o.name,(q-Vector(p)).length) if hit else ('-',0)
for spec in sites.values():
 gate=spec['stand'];r=spec['placement'];m=mounts[gate]
 L=np.array(m['T_stand_from_lidar']);C=np.array(m['T_stand_from_camera']);k=np.array(m['camera']['K'])
 c,t=np.cos(r['theta']),np.sin(r['theta']);W=np.array([[c,-t,0,r['xy'][0]],[t,c,0,r['xy'][1]],[0,0,1,0],[0,0,0,1]])
 def world(v):return (W@[*v,1])[:3]
 assert min(np.linalg.norm(W[:3,3]-np.array(o.location)) for o in s.objects if 'jetway' in o.name.lower())>150
 x,y,h=L[:3,3];hits=[cast(world([x-1.20+i,y+j,7]),world([x-1.20+i,y+j,-.35])) for i,j in [(0,0),(.48,.48),(-.48,.48),(.48,-.48),(-.48,-.48)]]
 blocked=[]
 for pt in [[row['x_m'],v,.015] for row in spec['layout']['stop_lines'] for v in [*row['y_range_m'],0]]+[[i,0,.015] for i in range(5,61,5)]:
  q=np.linalg.inv(C)@[*pt,1];u,v=q[:2]/q[2];k1,k2,*_=m['camera']['distortion'];s2=u*u+v*v;f=1+s2*(k1+s2*k2);a,b,_=k@[u*f,v*f,1]
  assert 32<a<4064 and 32<b<2968 and q[2]>0,(a,b)
  for P in (L,C):
   end=world(pt);start=world(P[:3,3]);name,dist=cast(start,end)
   if name!='-' and dist<np.linalg.norm(start-end)-.15:blocked.append((name,round(dist,2)))
 print('site',gate,'height',round(h,3),'range',round(-x,3),'occlusion',blocked[:2], 'ground',[(o,d) for o,d in hits if not o.startswith('Ramp') or abs(d-7)>=.06][:1])
 assert not blocked and all(o.startswith("Ramp") and abs(d-7)<.06 for o,d in hits)
for spec in sites.values():s.objects[spec['host']].hide_set(False)
bpy.context.view_layer.update()
import tempfile,os
# Run the actual installation code only, up to the point before any trajectory simulation.
with tempfile.TemporaryDirectory() as wd:
 root=Path(wd);os.environ['RUNROOT']=wd
 for name,dest in [('planned.json','locked.json'),('mounts.json','mounts.json')]:
  (root/dest).write_bytes((folder/name).read_bytes())
 setup=(folder/'base.py').read_text().split('rng=np.random.default_rng')[0]
 subset=list(combos.values())[int(os.getenv('PART','0'))::int(os.getenv('PARTS','1'))]
 for i in subset:
  spec=db[i]
  a=s.objects[spec['host']];name=a.name;original=a.data;ac=a['type'];os.environ['ID']=i
  x={}
  exec(setup,x)
  assert x['mast']['support_hit'][0]=='VDGS_Mast_arm'
  verts=x['array'](a.data.vertices,'co',3)
  contact=verts[(verts[:,0]<2)&(verts[:,2]<.04)]
  assert len(contact)>0 and abs(contact[:,0].mean())<.15 and abs(contact[:,1].mean())<.20, (spec['model'],contact.mean(0))
  reach=float(verts[:,0].min())+x['offset']-x['L'][0,3]
  assert reach>2
  print('fit',spec['stand'],spec['model'],'nose_margin_m',round(reach,2),'span_m',round(float(np.ptp(verts[:,1])),2),flush=True)
  for o in list(s.objects):
   if o.name.startswith('VDGS_Mast_'):bpy.data.objects.remove(o,do_unlink=True)
  a.name=name;a.data=original;a['type']=ac
  bpy.context.view_layer.update()
 print('INSTALLATION_CHECK_OK' if len(subset)==len(combos) else 'PART_CHECK_OK',len(subset))
