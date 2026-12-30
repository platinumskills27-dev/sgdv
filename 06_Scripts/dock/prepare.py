import bpy,numpy as np,csv,os,json,math
from mathutils import Vector,Matrix
from pathlib import Path
s=bpy.context.scene
rows=list(csv.reader(open('07_QA/Ubuntu/fleet.csv')))[1:]
stands={r[2][1:]:s.objects[r[1]] for r in rows}
fleet=[r for j in range(15) for r in (rows[12+j],rows[42+j])]
gates='518 336 403 335 408 331 521 513 531 518 515 308 528 507 335 401 512 529 521 515 531 521 515 531 528 528 335 512 512 403'.split()
out=Path('08_Exports/Dock30');out.mkdir(exist_ok=True,parents=True)
T=np.array([[-.99814135,.03475572,.05005880,.15063101],[-.05019714,-.00311889,-.99873446,.06903865],[-.03455561,-.99939097,.00485773,.00835834],[0,0,0,1]])
bars=np.array([80.5,869.5,1701.5,2548.5,3256.5,3972])*12.71/4080
names=['A350-900 B777-300','A340-200/300/500 A330-300 B787-9 A380-800 B747-8 B747-400 B767-400','B777-200 B787-8 MD11','A330-200 B767-300 DC10','A300 A310 B757 B767-200','A321 A320 A319 A318 B737-900/800/700']
def array(seq,key,n,dtype='f'):
 a=np.empty(len(seq)*n,dtype);seq.foreach_get(key,a);return a.reshape(-1,n)
def mesh(o):
 g=o.data
 return array(g.vertices,'co',3),array(g.loop_triangles,'vertices',3,'i')
def tr(x,y,z,theta):
 c,d=np.cos(theta),np.sin(theta)
 return np.array([[c,-d,0,x],[d,c,0,y],[0,0,1,z],[0,0,0,1.]])
def xyz(M,p):return (M[:3,:3]@p+M[:3,3]).tolist()
def path(t):
 u=max(0,1-t/86);dist=155*u**1.62
 h=max(0,(dist-95)/42)
 x=min(dist,95)+42*np.sin(h)
 y=side*42*(1-np.cos(h))+amp*np.sin(dist/19+phase)*np.sin(np.pi*min(dist,95)/95)**2
 return np.array([x,y])
for o in stands.values():o.hide_render=True
s.timeline_markers.clear()
cam=bpy.data.objects.new('Dock',bpy.data.cameras.new('Dock'));s.collection.objects.link(cam);s.camera=cam
cam.data.lens=20;cam.data.clip_end=12000
dg=bpy.context.evaluated_depsgraph_get()
if not (out/'static.npz').exists():
 vs=[];fs=[];n=0
 for o in s.objects:
  if not o.library or o.type!='MESH' or o.hide_render or o.name.startswith(('GE0','GE10','GP','JWH','Jetway','SIM Jetway')):continue
  v,f=mesh(o);m=np.array(o.matrix_world,dtype='f')
  vs.append(v@m[:3,:3].T+m[:3,3]);fs.append(f+n);n+=len(v)
 vs.append(np.array([[-6000,-6000,.0562],[6000,-6000,.0562],[6000,6000,.0562],[-6000,6000,.0562]],'f'));fs.append(n+np.array([[0,1,2],[0,2,3]],'i'))
 np.savez(out/'static.npz',v=np.vstack(vs),f=np.vstack(fs))
for j,(row,gate) in enumerate(zip(fleet,gates)):
 a=stands[row[2][1:]];base=stands[gate];W=np.array(base.matrix_world);bar=a['bar']
 folder=out/f'{j+1:02}_{row[0]}_G{gate}';folder.mkdir(exist_ok=True)
 W=W@tr(bars[bar-1]-bars[base['bar']-1],0,0,0)
 rng=np.random.default_rng(2300+j);side=rng.choice([-1,1]);phase=rng.uniform(0,6.28);amp=rng.uniform(1.2,2)
 for attempt in range(100):
  dy=rng.uniform(-4,4);origin=Vector(xyz(W,[-16,dy,6]));direction=Vector(-W[:3,0])
  hit,p,n,idx,o,m=s.ray_cast(dg,origin,direction,distance=75)
  if hit and o.name.startswith('T3'):
   D=(origin-p).length+15.6
   if not s.ray_cast(dg,Vector(xyz(W,[-D,dy,6])),Vector(W[:3,0]),distance=D-15)[0]:break
 else:raise RuntimeError(gate)
 L=tr(-D,dy,6,np.pi/2+np.arctan2(-dy,D)+rng.uniform(-.025,.025))
 B=np.linalg.inv(L);C=W@L@np.linalg.inv(T)@np.diag([1,-1,-1,1])
 lines=[]
 for i,x in enumerate(bars-bars[bar-1]):
  lines.append(dict(id=i+1,labels=names[i],target=i+1==bar,ends=[xyz(B,[x,y,.02]) for y in ([-1.52,1.52] if not i else [0,1.52])]))
 frames=[]
 for k in range(900):
  t=k/10;x,y=path(t);u,v=path(t-.01)-path(t+.01);ang=math.atan2(v,u) if t<86 else 0
  A=B@tr(x,y,0,ang)
  frames.append(dict(frame=k,t_s=t,nosewheel_m=A[:3,3].tolist(),heading_deg=math.degrees(math.atan2(-A[1,0],-A[0,0])),stand_pose=[x,y,ang]))
 meta=dict(model=row[0],source=row[1],stand=gate,terminal=o.name,gear=a['gear'],seed=2300+j,stand_to_world=W.tolist(),lidar_to_stand=L.tolist(),lidar_to_camera=T.tolist(),K=[[1280*20/36,0,640],[0,1280*20/36,360],[0,0,1]],centerline=[xyz(B,[x,0,.02]) for x in (-bars[bar-1]+bars[0],95)],stop_lines=lines,frames=frames)
 json.dump(meta,open(folder/'gt.json','w'))
 v,f=mesh(a);np.savez(folder/'plane.npz',v=v,f=f)
 print(folder,round(D,1),round(dy,2),len(f),flush=True)
