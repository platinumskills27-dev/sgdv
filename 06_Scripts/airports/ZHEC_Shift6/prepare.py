from pathlib import Path
import json,hashlib,numpy as np
p=Path(__file__).resolve().parent
o=p.with_name('ZHEC_MastPilot')
for name in 'donors.py base.py background.py export.py clearance.py render_gpu.py scan.py validate.py inspect_rays.py precision.py certify.py go.sh pipeline.sh run.sh start.sh video.sh worker.sh launch.sh delivery.py audit_data.py network.py share.py mast.py detail.py'.split():
 (p/name).write_text((o/name).read_text().replace('ZHEC_MastPilot','ZHEC_Shift6'))
m=json.loads((o/'mounts.json').read_text())
s=m['346']
for k in ('camera','lidar'):
 T=np.array(s['T_stand_from_'+k])
 T[0,3]-=6
 s['T_stand_from_'+k]=T.tolist()
 s['T_'+k+'_from_stand']=np.linalg.inv(T).tolist()
 s['position_in_stand_m'][k]=T[:3,3].tolist()
s['blender']['T_stand_from_blender_camera'][0][3]-=6
assert np.allclose(np.array(s['T_camera_from_stand'])@np.array(s['T_stand_from_lidar']),s['T_camera_from_lidar'])
v=np.array(s['T_camera_from_stand'])[:3,3];x,y=v[:2]/v[2]
k1,k2,*_=s['camera']['distortion'];d=x*x+y*y
for key,f in [('raw',1+k1*d+k2*d*d),('rectified',1)]:
 s['projection_test']['expected_'+key+'_uv_px']=(np.array(s['camera']['K'])@[x*f,y*f,1])[:2].tolist()
l=json.loads((o/'planned.json').read_text())
l['0001']['sensor_sha256']=hashlib.sha256(json.dumps(s,sort_keys=True).encode()).hexdigest()
for name,obj in [('mounts',m),('planned',l)]:
 (p/(name+'.json')).write_text(json.dumps(obj,ensure_ascii=False))
print(s['position_in_stand_m'],s['projection_test'])
