import bpy,numpy as np,csv,os,json,math
from mathutils import Vector,Matrix
from pathlib import Path
s=bpy.context.scene
rows=list(csv.reader(open('07_QA/Ubuntu/fleet.csv')))[1:]
stands={r[2][1:]:s.objects[r[1]] for r in rows}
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
 u=max(0,1-t/86);dist=length*u**exponent
 h=max(0,(dist-straight)/radius)
 x=min(dist,straight)+radius*np.sin(h)
 y=side*radius*(1-np.cos(h))+amp*np.sin(dist/wave+phase)*np.sin(np.pi*min(dist,straight)/straight)**2
 return np.array([x,y])
dg=bpy.context.evaluated_depsgraph_get()
def ray(start,end):
 d=Vector(end)-Vector(start)
 hit,q,n,i,o,m=s.ray_cast(dg,Vector(start),d.normalized(),distance=d.length)
 return (o.name,round((q-Vector(start)).length,3)) if hit else ('-',0)
exec(open('06_Scripts/fleet100/cases.py').read())
a=stands[src];parked=stands.get(gate)
cargo=locked['role']=='cargo'
stop_layout=locked['layout']['stop_lines']
bars=np.array([x['x_m'] for x in stop_layout])
names=[x['aircraft'] for x in stop_layout]
bar=locked['target_bar']-1 if cargo else int(a['bar'])-1
assert 0<=bar<len(bars),(src,bar)
rng=np.random.default_rng(seed)
if cargo:
 assert parked is None or parked==a
 exec(open('06_Scripts/fleet100/stand.py').read())
 W=stand_frame(locked['face'])@tr(bars[bar],0,0,0)
 W[2,3]=.0568 if gate.startswith('7') else .0562
 schedule=dict(from_gate='G'+src,to='G'+gate,initially_free=parked is None)
 a.matrix_world=Matrix(W)
 bpy.context.view_layer.update()
 exec(open('06_Scripts/fleet100/mast.py').read())
 mast=install()
else:
 W=np.array(parked.matrix_world)@tr(bars[bar]-bars[parked['bar']-1],0,0,0)
 schedule=None
 if src!=gate:
  schedule=dict(relocated=parked.name,to='G'+src,from_gate='G'+gate)
  parked.matrix_world=a.matrix_world.copy()
  a.matrix_world=Matrix(W)
  bpy.context.view_layer.update()
 occluded=None
 for dy in rng.uniform(-4,4,120):
  terminal,d=ray(xyz(W,[-16,dy,6]),xyz(W,[-95,dy,6]))
  if terminal not in ('T3E','T3C','T3D'):continue
  D=d+15.5
  if D<25:continue
  mount=xyz(W,[-D,dy,6])
  sight=[ray(mount,xyz(W,[-13,0,h])) for h in [1.5,4.8,6.]]
  if all(obj=='-' for obj,dist in sight):break
  if occluded is None and all(obj=='-' or (obj.startswith('JWH') and dist>1.) for obj,dist in sight):
   occluded=(dy,terminal,D,mount,sight)
 else:
  if occluded is None:raise RuntimeError('No usable terminal mount')
  dy,terminal,D,mount,sight=occluded
  print('Retained natural stand sign occlusion',dy,D,sight)
L=tr(-D,dy,6,np.pi/2+np.arctan2(-dy,D)+rng.uniform(-.015,.015))
B=np.linalg.inv(L);C=W@L@np.linalg.inv(T)@np.diag([1,-1,-1,1])
amp=rng.uniform(1.3,2);phase=rng.uniform(0,6.28);side=locked["side"]
length,exponent,radius,wave=rng.uniform([151,1.52,41,16],[157,1.72,45,22])
straight=95
if cargo and gate in ('952','956'):
 # Keep the turn on the inside of the apron lighting line. Keep arc length, radius and seed.
 straight=73
 length-=22
frames=[]
for k in range(901):
 t=k/10;x,y=path(t);u,v=path(t-.001)-path(t+.001);h=math.atan2(v,u) if t<86 else 0.
 A=B@tr(x,y,0,h)
 frames.append(dict(frame=k,t_s=t,nosewheel_m=A[:3,3].tolist(),heading_deg=math.degrees(math.atan2(-A[1,0],-A[0,0])),stand_pose=[x,y,h],lateral_m=y))
lines=[dict(id=i+1,labels=names[i],target=i==bar,ends=[xyz(B,[x,y,.02]) for y in ([-1.52,1.52] if not i else [0,1.52])]) for i,x in enumerate(bars-bars[bar])]
meta=dict(role=locked['role'],model=a.name.split('_')[1],schedule=schedule,base_gate='G'+src,source=a.name,stand='G'+gate,terminal=terminal,gear=a['gear'],seed=seed,stand_to_world=W.tolist(),lidar_to_stand=L.tolist(),lidar_to_camera=T.tolist(),K=[[1280*20/36,0,640],[0,1280*20/36,360],[0,0,1]],distortion_assumed=[0]*5,centerline=[xyz(B,[x,0,.02]) for x in (bars[0]-bars[bar],95)],stop_lines=lines,frames=frames[:900])
meta['support']='mast' if cargo else 'terminal_wall'
if cargo:meta['mast']=mast
meta['label_basis']=names[bar]
if straight!=95:meta['straight_entry_m']=straight
def move(k):
 x,y,h=frames[k]['stand_pose'];a.matrix_world=Matrix(W@tr(x,y,0,h))
