import bpy,numpy as np,csv,os,json,math
from mathutils import Vector,Matrix
from pathlib import Path
s=bpy.context.scene
T=np.array([[-.99814135,.03475572,.05005880,.15063101],[-.05019714,-.00311889,-.99873446,.06903865],[-.03455561,-.99939097,.00485773,.00835834],[0,0,0,1]])
def array(seq,key,n,dtype='f'):
 a=np.empty(len(seq)*n,dtype);seq.foreach_get(key,a);return a.reshape(-1,n)
def mesh(o):
 g=o.data
 return array(g.vertices,'co',3),array(g.loop_triangles,'vertices',3,'i')
def tr(x,y,z,theta):
 c,d=np.cos(theta),np.sin(theta)
 return np.array([[c,-d,0,x],[d,c,0,y],[0,0,1,z],[0,0,0,1.]])
def xyz(M,p):return (M[:3,:3]@p+M[:3,3]).tolist()
dg=bpy.context.evaluated_depsgraph_get()
def ray(start,end):
 d=Vector(end)-Vector(start)
 hit,q,n,i,o,m=s.ray_cast(dg,Vector(start),d.normalized(),distance=d.length)
 return (o.name,round((q-Vector(start)).length,3)) if hit else ('-',0)
assert s['ICAO']=='ZHEC' and len([x for x in s.objects if x.type=='MESH'])==1660
assert all(not x.hide_render and not x.modifiers for x in s.objects if x.type=='MESH')
case=os.environ['ID'];root=Path(os.environ.get('RUNROOT','/dev/shm/ZHEC_BATCH'))
locked=json.loads((root/'locked.json').read_text())[case]
qa=root/case;out=root/'work'/case;qa.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
gate=locked['stand'];attempt=0;seed=locked['seed'];cargo=locked['role']=='cargo'
a=s.objects[locked['source']]
assert (gate,locked['model'],cargo) in [('105','A320-200',False),('307','B757-200F',True)] and a['stand']==gate and a['type']==locked['model']
r=locked['placement'];lines=locked['layout']['stop_lines']
assert s.objects[r['object']].data.name==r['mesh'] and len(lines)==3
bar=locked['target_bar']-1;offset=lines[bar]['x_m']
assert ('B757-200' if cargo else 'A320') in lines[bar]['aircraft'].split()
W0=tr(*r['xy'],0,r['theta']);W=W0@tr(offset,0,0,0)
assert (np.linalg.norm(np.array(a.location)-W0[:3,3])<.12 and np.max(np.abs(np.array(a.matrix_world)[:3,:3]-W[:3,:3]))<.001)
rng=np.random.default_rng(seed)
if cargo:
 exec(open('06_Scripts/airports/ZHEC/mast.py').read())
else:
 for dy in rng.uniform(-4,4,120):
  terminal,d=ray(xyz(W,[-16,dy,6]),xyz(W,[-95,dy,6]))
  if terminal!='ZHEC_Terminal/ZHEC_Terminal.obj':continue
  D=d+15.5;mount=xyz(W,[-D,dy,6])
  sight=[ray(mount,xyz(W,[-13,0,h])) for h in [1.5,4.8,6.]]
  if all(o=='-' for o,_ in sight):break
 else:raise RuntimeError('no clear mounting location')
 wall=ray(mount,xyz(W,[-D-2,dy,6]))
 ground=ray(mount,xyz(W,[-D,dy,-2]))
 assert wall[0]==terminal and abs(wall[1]-.5)<.01
 print('sensor',D,dy,wall,ground,sight,flush=True)
L=tr(-D,dy,6,np.pi/2+np.arctan2(-dy,D)+rng.uniform(-.015,.015))
B=np.linalg.inv(L);C=W@L@np.linalg.inv(T)@np.diag([1,-1,-1,1])
amp=rng.uniform(1.3,2);phase=rng.uniform(0,6.28);wave=rng.uniform(16,22)
# XP12 Gate 1 Line 3, including the two handles around the repeated anchor
nodes=locked['turn']
def pair(k):return np.array(nodes[k])-np.array([offset,0])
u=np.linspace(0,1,2001)[:,None]
def bez(a,b,c,d):return ((1-u)**3*a+3*(1-u)**2*u*b+3*(1-u)*u**2*c+u**3*d)[:-1]
if cargo:
 p3,h0=pair(0);p1,h1=pair(1);p2,h2=pair(2);_,h3=pair(4);p0=pair(5)[0]
 h0[1]-=p3[1];p3[1]=0
 # Ramp 3 Line 160 is stored outward. Travel it in reverse.
 approach=bez(p2,h3,p0+[0,-5.0],p0)
 curve=np.vstack([[0,0],bez(p3,h0,2*p1-h1,p1),bez(p1,h1,2*p2-h2,p2),approach,p0])
else:
 p0,h0=pair(0);p1,h1=pair(1);p2,h2=pair(2);_,h3=pair(4);p3=pair(5)[0];p3[1]=0
 curve=np.vstack([bez(p0,h0,2*p1-h1,p1),bez(p1,h1,2*p2-h2,p2),bez(p2,h3,p3+[3,0],p3),p3,[0,0]])[::-1]
arc=np.r_[0,np.cumsum(np.linalg.norm(np.diff(curve,axis=0),axis=1))]
straight=p3[0];length=arc[-1]
def path(t):
 d=length*max(0,1-t/86)**1.57
 x,y=[np.interp(d,arc,c) for c in curve.T]
 if d<straight:y+=amp*np.sin(d/wave+phase)*np.sin(np.pi*d/straight)**2
 return np.array([x,y])
frames=[]
for k in range(901):
 t=k/10;x,y=path(t);u,v=path(t-.001)-path(t+.001);h=math.atan2(v,u) if t<86 else 0.
 A=B@tr(x,y,0,h)
 frames.append(dict(frame=k,t_s=t,nosewheel_m=A[:3,3].tolist(),heading_deg=math.degrees(math.atan2(-A[1,0],-A[0,0])),stand_pose=[x,y,h],lateral_m=y))
stops=[dict(id=line['id'],labels=line['aircraft'],target=i==bar,ends=[xyz(B,[line['x_m']-offset,y,.015]) for y in line['y_range_m']]) for i,line in enumerate(lines)]
meta=dict(airport='ZHEC',role=locked['role'],model=a['type'],source=a.name,stand=gate,terminal=terminal,gear='nosewheel at object origin, nose along local -X',seed=seed,stand_to_world=W.tolist(),lidar_to_stand=L.tolist(),lidar_to_camera=T.tolist(),K=[[1280*20/36,0,640],[0,1280*20/36,360],[0,0,1]],distortion_assumed=[0]*5,centerline=[xyz(B,[x,0,.015]) for x in (-offset,straight)],stop_lines=stops,frames=frames[:900],support='mast' if cargo else 'terminal_wall',wall_hit=list(wall),ground_hit=list(ground),label_basis=lines[bar]['aircraft'],straight_entry_m=straight,origin='target bar; X out, Y left, Z up',stand_origin_to_world=W0.tolist(),path_source='XP12 Ramp 3 Line 160 + 154' if cargo else 'XP12 Gate 1 Line 3',mount_world=mount)
if cargo:meta['mast']=mast
def move(k):
 x,y,h=frames[k]['stand_pose'];a.matrix_world=Matrix(W@tr(x,y,0,h))
