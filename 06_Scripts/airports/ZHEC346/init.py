import json,os,hashlib,math,sys
from pathlib import Path
from route import paths,np,r
from stand_paths import STAND_LIBRARY,MODELS
p=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
sensor=json.loads((p/'handoff.json').read_text())
assert sensor['airport']=='ZHEC' and sensor['stand']=='346'
L=np.array(sensor['T_stand_from_lidar']);T=np.array(sensor['T_camera_from_lidar'])
assert np.allclose(L@np.linalg.inv(T),sensor['T_stand_from_camera'],atol=1e-9)
assert np.allclose(L[:3,:3].T@L[:3,:3],np.eye(3))
C=T@np.linalg.inv(L);x,y=C[:2,3]/C[2,3]
K=np.array(sensor['camera']['K']);k1,k2,*_=sensor['camera']['distortion'];u=x*x+y*y
for field,f in [('raw',1+k1*u+k2*u*u),('rectified',1)]:
 uv=(K@[x*f,y*f,1])[:2]
 assert np.max(abs(uv-sensor['projection_test']['expected_'+field+'_uv_px']))<.001
 print(field,uv)
db=json.loads(STAND_LIBRARY.read_bytes());j=db['stands']['346']
layout=db['layouts'][j['layout_id']]
assert 'B757-200' in layout['stop_lines'][1]['aircraft']
plan={}
for n in range(1,251):
 line=38 if n%2 else 44
 nodes=paths['Ramp 3 Line '+str(line)]
 plan[f'{n:03d}']=dict(airport='ZHEC',role='cargo',stand='346',apron=3,face=j['face'],model='B757-200F',source='EHU 346 | B757-200F',target_bar=2,seed=261224600+n,layout=layout,placement=r,turn=[[v.tolist() for v in node] for node in nodes],route=line,sensor_sha256=sha(p/'handoff.json'))
for root,start,end in [(Path(os.environ['D']),1,50),(Path(os.environ['M']),51,250)]:
 assert not any((root/k/os.environ['B']).exists() for k in ['Reg','GT','Cal'])
for root,start,end in [(Path(os.environ['D']),1,50),(Path(os.environ['M']),51,250)]:
 for k in ['Reg','Cal','GT']:(root/k/os.environ['B']).mkdir()
 q=root/'Reg'/os.environ['B']/'QA';q.mkdir()
 (q/'locked.json').write_text(json.dumps({i:z for i,z in plan.items() if start<=int(i)<=end},ensure_ascii=False,indent=2))
 (q/'lock.sha256').write_text(sha(q/'locked.json')+'  locked.json\n')
 (q/'scene.sha256').write_text(sha(MODELS/'ZHEC.blend')+'  05_Models/ZHEC/ZHEC.blend\n')
 (q/'stand-input.sha256').write_text(sha(STAND_LIBRARY)+'  stand_library.json\n')
 (root/'GT'/os.environ['B']/'handoff.json').write_bytes((p/'handoff.json').read_bytes())
 print(root,len(json.loads((q/'locked.json').read_text())),sha(q/'locked.json'))
