from geometry import *
import random
B='ZHEC1200_20261225'
db=json.load(open('Calibration/src/management/airports/ZHEC/Reg/StandLibrary/stand_library.json'))
assert hashlib.sha256(Path('Calibration/src/management/airports/ZHEC/Reg/StandLibrary/stand_library.json').read_bytes()).hexdigest()=='b19c4083858c27b206255474f71bfc57fbe0b6d0c6d37e70c12e10f4f029346b'
ref=json.loads((D.parent/'ZHEC346/handoff.json').read_bytes())
models={'B757-200F':(2,'B757-200'),'B737-800':(3,'B737-700/800/900'),'A320-200':(3,'A320'),'A320neo':(3,'A320')}
fleet=list(csv.DictReader(open(Path.home()/'Documents/Blender/Assets/ZHEC/ZHEC_stands.csv',encoding='utf-8-sig')))
def sensor(gate):
 rnd=random.Random(2612250000+int(gate))
 t=np.array(ref['T_camera_from_lidar'])
 z=rnd.uniform(4.76,5.47);distance=rnd.uniform(9.6,10.4)
 pitch=math.radians(rnd.uniform(10,12));c,s=np.cos(pitch),np.sin(pitch)
 C=np.eye(4);C[:3,:3]=[[0,-s,c],[-1,0,0],[0,-c,-s]]
 L=C@t;L[:3,3]=[-distance,0,z]
 C=L@np.linalg.inv(t)
 assert 4.76<=C[2,3]<=5.56 and np.allclose(np.linalg.inv(C)@L,t)
 xyz=np.linalg.inv(C)[:3,3];x,y=xyz[:2]/xyz[2]
 camera=ref['camera'];k1,k2,*_=camera['distortion'];u=x*x+y*y
 def pix(f):return (np.array(camera['K'])@[x*f,y*f,1])[:2].tolist()
 sensor={k:ref[k] for k in ['airport','lidar','camera','rectified_camera','translation_unit','T_camera_from_lidar','coordinate_convention']}
 sensor.update(stand=gate,installation_seed=2612250000+int(gate),T_stand_from_camera=C.tolist(),T_camera_from_stand=np.linalg.inv(C).tolist(),T_stand_from_lidar=L.tolist(),T_lidar_from_stand=np.linalg.inv(L).tolist(),position_in_stand_m={'camera':C[:3,3].tolist(),'lidar':L[:3,3].tolist()},blender={'T_stand_from_blender_camera':(C@np.diag([1,-1,-1,1])).tolist()},projection_test={'expected_raw_uv_px':pix(1+k1*u+k2*u*u),'expected_rectified_uv_px':pix(1)},status='simulated')
 return sensor
# All new airframes are selected by the printed family/variant stop labels.
narrow=['346','318','337','343','319','321','322','323','325','326','327','328','338','339','340','341','342','344','345','347']
large=['333','348','313','314']
extra=['A330-300','A340-300','A340-600','B747-400','B777-200ER','B777-300','B777-300ER']
models.update({'A319':(3,'A319')})
def wide_turn(g,side):
 # Reconstruct the tangent quarter turn from XP12 apron centerline and taxiway intersections.
 # The bulb paint on 333/348 outlines a turn pad, not a nosewheel path.
 numbers={'333':[1,9],'348':[33,34],'313':[118,115],'314':[123,129]}
 k=numbers[g][int(side>0)]
 p=placements[g];c,s=math.cos(p['theta']),math.sin(p['theta']);t=np.array([[c,s],[-s,c]])
 local=[t@(rot.T@node[0]+r['xy']-p['xy']) for node in paths['Ramp 3 Line '+str(k)]]
 x=max(q[0] for q in local) if g in ('333','348') else min(local,key=lambda q:abs(q[0]-98.1))[0]
 assert 97<x<133
 radius=42.0 if g in ('333','348') else 39.0
 arc=[]
 for a in np.linspace(0,math.pi/2,4):
  pt=np.array([x-radius+radius*math.cos(a),side*radius*(1-math.sin(a))])
  handle=pt+4/3*math.tan(math.pi/24)*radius*np.array([-math.sin(a),-side*math.cos(a)])
  arc.append([pt.tolist(),handle.tolist()])
 return k,[arc[0],arc[1],arc[2],[arc[2][0]],arc[2],[arc[3][0],arc[3][1]]]
def plan():
 gates=narrow+large
 mounts={g:sensor(g) for g in gates}
 routes_by_gate={g:routes(g) for g in narrow}
 cases={}
 for epoch in range(100):
  for j,model in enumerate(list(models)+extra):
   idx=len(cases)+1
   if model in models:
    g=narrow[(epoch+j)%20]
    bar,label=models[model]
    assert len(routes_by_gate[g])==2
    route,turn=routes_by_gate[g][(j+epoch//20)%2]
    method='XP12 Bezier'
   else:
    g=large[(epoch+j)%(4 if model in extra[:2] else 2)]
    bar=1
    if g in large[2:]:label=model
    elif model.startswith('A340'):label='A340-300/400/500/600'
    elif model.startswith('B777'):label='B777-200/300'
    elif model=='A330-300':label='A330-200/300'
    else:label=model
    side=1 if (epoch//(4 if model in extra[:2] else 2)+j)%2 else -1
    # North-side arrivals conflict with the parked aircraft on stands 311 and 312.
    route,turn=wide_turn(g,-1 if g=="313" else side)
    method='simulated tangent arc at XP12 apron intersection'
   rec=db['stands'][g];layout=db['layouts'][rec['layout_id']]
   assert label in layout['stop_lines'][bar-1]['aircraft'].split()
   plane=next(d for d in fleet if d['stand']==g)
   donor=next((d['object_name'] for d in fleet if d['aircraft']==model),'TRAIN_'+model)
   assert abs(turn[0][0][1])>29 and abs(turn[-1][0][1])<.2
   cases[f'{idx:04d}']=dict(airport='ZHEC',role='cargo',aircraft_role='freighter' if model.endswith('F') else 'passenger',stand=g,apron=3,face=rec['face'],model=model,source='EHU '+g+' | '+model,host=plane['object_name'],donor=donor,target_bar=bar,match_label=label,seed=261225000+idx,layout=layout,placement=placements[g],turn=turn,route=route,route_method=method,sensor_sha256=hashlib.sha256(json.dumps(mounts[g],sort_keys=True).encode()).hexdigest())
 assert len(cases)==1200 and len(set(d['seed'] for d in cases.values()))==1200
 assert collections.Counter(v['model'] for v in cases.values())==dict.fromkeys(list(models)+extra,100)
 assert len(set((v['stand'],v['model']) for v in cases.values()))==118
 return cases,mounts
if __name__=='__main__':
 cases,mounts=plan()
 for k,d in [('planned.json',cases),('mounts.json',mounts)]:
  data=json.dumps(d,sort_keys=True).encode()
  if (D/k).exists():assert (D/k).read_bytes()==data
  else:(D/k).write_bytes(data)
  print(k,len(d),hashlib.sha256(data).hexdigest())
 print(collections.Counter(c['model'] for c in cases.values()))
 with (D/'distribution.csv').open('w',encoding='utf-8-sig') as f:
  w=csv.writer(f);w.writerow(['机型','机位','数量','停位线序号','匹配标线','资产对象','进场路径'])
  for model in list(models)+extra:
   for gate in mounts:
    rows=[z for z in cases.values() if z['model']==model and z['stand']==gate]
    if rows:
     a=rows[0];w.writerow([model,gate,len(rows),a['target_bar'],a['match_label'],a['donor'],a['route_method']])
