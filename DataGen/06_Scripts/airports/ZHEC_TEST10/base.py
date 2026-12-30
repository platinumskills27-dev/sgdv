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
case=os.environ['ID'];root=Path(os.environ.get('RUNROOT','/dev/shm/ZHEC_TEST10_20261228'))
locked=json.loads((root/'locked.json').read_text())[case]
qa=root/case;out=root/'work'/case;qa.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
gate=locked['stand'];attempt=0;seed=locked['seed'];cargo=locked['role']=='cargo'
import hashlib
a=s.objects[locked['host']]
exec(open('06_Scripts/airports/ZHEC_TEST10/donors.py').read())
donor=aircraft(locked['donor'])
assert a['stand']==gate and donor['type']==locked['model'] and cargo
a.data=donor.data;a.name=locked['source'];a['type']=locked['model']
assert a.name==locked['source']
bpy.context.view_layer.update()
sensor=json.loads((root/'mounts.json').read_bytes())[gate]
assert sensor['stand']==gate and sensor['airport']=='ZHEC'
assert hashlib.sha256(json.dumps(sensor,sort_keys=True).encode()).hexdigest()==locked['sensor_sha256']
r=locked['placement'];lines=locked['layout']['stop_lines']
assert s.objects[r['object']].data.name==r['mesh'] and len(lines) in (3,4)
bar=locked['target_bar']-1;offset=lines[bar]['x_m']
assert locked['match_label'] in lines[bar]['aircraft'].split()
W=tr(*r['xy'],0,r['theta'])
assert np.linalg.norm(np.array(a.location)-W[:3,3])<.12 and np.max(np.abs(np.array(a.matrix_world)[:3,:3]-W[:3,:3]))<.001
L=np.array(sensor['T_stand_from_lidar']);B=np.array(sensor['T_lidar_from_stand'])
C=W@np.array(sensor['blender']['T_stand_from_blender_camera'])
Tc=np.array(sensor['T_camera_from_stand'])
assert np.array_equal(T,sensor['T_camera_from_lidar']) and np.allclose(T@B,Tc,atol=1e-9)
K=np.array(sensor['camera']['K']);k1,k2,*_=sensor['camera']['distortion']
def pixel(p):
 q=Tc[:3,:3]@p+Tc[:3,3];x,y=q[:2]/q[2]
 d=x*x+y*y;f=1+k1*d+k2*d*d
 return (K@[x*f,y*f,1])[:2] if q[2]>0 else np.array([-1.,-1.])
assert max(abs(pixel(np.zeros(3))-sensor['projection_test']['expected_raw_uv_px']))<.001
exec(open('06_Scripts/airports/ZHEC_TEST10/mast.py').read())
rng=np.random.default_rng(seed)
amp=rng.uniform(1.3,2);phase=rng.uniform(0,6.28);wave=rng.uniform(16,22);exponent=rng.uniform(1.52,1.72)
nodes=locked['turn']
u=np.linspace(0,1,2001)[:,None]
def bez(a,b,c,d):return ((1-u)**3*a+3*(1-u)**2*u*b+3*(1-u)*u**2*c+u**3*d)[:-1]
p0,h0=map(np.array,nodes[0]);p1,h1=map(np.array,nodes[1]);p2,h2=map(np.array,nodes[2]);_,h3=map(np.array,nodes[4]);p3=np.array(nodes[5][0])
p3[1]=0
curve=np.vstack([bez(p0,h0,2*p1-h1,p1),bez(p1,h1,2*p2-h2,p2),bez(p2,h3,2*p3-np.array(nodes[5][1]) if len(nodes[5])==2 else p3+[5,0],p3),p3,[offset,0]])[::-1]
arc=np.r_[0,np.cumsum(np.linalg.norm(np.diff(curve,axis=0),axis=1))]
straight=p3[0];length=arc[-1]
def path(t):
 d=length*max(0,1-t/86)**exponent
 x,y=[np.interp(d,arc,c) for c in curve.T]
 if d<straight-offset:y+=amp*np.sin(d/wave+phase)*np.sin(np.pi*d/(straight-offset))**2
 return np.array([x,y])
frames=[]
for k in range(901):
 t=k/10;x,y=path(t);u,v=path(t-.001)-path(t+.001);h=math.atan2(v,u) if t<86 else 0.
 A=B@tr(x,y,0,h)
 frames.append(dict(frame=k,t_s=t,nosewheel_m=A[:3,3].tolist(),heading_deg=math.degrees(math.atan2(-A[1,0],-A[0,0])),stand_pose=[x,y,h],lateral_m=y))
stops=[dict(id=line['id'],labels=line['aircraft'],target=i==bar,ends=[xyz(B,[line['x_m'],y,.015]) for y in line['y_range_m']]) for i,line in enumerate(lines)]
meta=dict(airport='ZHEC',role=locked['aircraft_role'],apron_type='cargo',model=a['type'],source=a.name,stand=gate,terminal=terminal,gear='nosewheel at origin; nose along -X',seed=seed,stand_to_world=W.tolist(),lidar_to_stand=L.tolist(),lidar_to_camera=T.tolist(),camera_to_stand=sensor['T_stand_from_camera'],K=K.tolist(),camera=sensor['camera'],sensor_sha256=locked['sensor_sha256'],centerline=[xyz(B,[x,0,.015]) for x in (0,straight)],stop_lines=stops,frames=frames[:900],support='mast',ground_hit=list(ground),label_basis=lines[bar]['aircraft'],straight_entry_m=straight,origin='O first stop T, X out, Y left, Z up',path_source=locked['route_method']+' · XP12 Ramp 3 Line '+str(locked['route']),aircraft_asset=locked['donor'],mount_world=mount,mast=mast)
def move(k):
 x,y,h=frames[k]['stand_pose'];a.matrix_world=Matrix(W@tr(x,y,0,h))

meta.update(dataset_split="TEST",batch="ZHEC_TEST10_20261228",case_id=case)
