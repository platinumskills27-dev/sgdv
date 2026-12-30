"""Plan a rigid lateral shift for the ZHEC cargo-apron installation, once per stand."""
from pathlib import Path
from copy import deepcopy
import hashlib, json, random, csv
import numpy as np

HERE = Path(__file__).resolve().parent
SOURCE = HERE.with_name('ZHEC1200')
LIMIT_M = 3.0
BACK_M = 6.0

def place(original, lateral_m=None):
    s = deepcopy(original)
    # Independent stream, so no change to the existing aircraft or installation draws.
    if lateral_m is None:
        lateral_m = random.Random(f"ZHEC/mast-y/{s['installation_seed']}").uniform(-LIMIT_M, LIMIT_M)
    if not -LIMIT_M <= lateral_m <= LIMIT_M:
        raise ValueError('Mast centre must be within 3 m of the stand centreline')
    L = np.array(s['T_stand_from_lidar'])
    delta = np.array([-BACK_M, lateral_m - L[1,3], 0.0])
    for instrument in ('lidar','camera'):
        pose = np.array(s['T_stand_from_'+instrument])
        pose[:3,3] += delta
        s['T_stand_from_'+instrument] = pose.tolist()
        s['T_'+instrument+'_from_stand'] = np.linalg.inv(pose).tolist()
        s['position_in_stand_m'][instrument] = pose[:3,3].tolist()
    s['blender']['T_stand_from_blender_camera'] = (pose @ np.diag([1,-1,-1,1])).tolist()
    tc = np.array(s['T_camera_from_stand'])
    assert np.allclose(tc @ np.array(s['T_stand_from_lidar']),s['T_camera_from_lidar'],atol=1e-10,rtol=0)
    v = tc[:3,3]
    x,y = v[:2]/v[2]
    k1,k2,*_ = s['camera']['distortion']
    d = x*x+y*y
    for key,f in [('raw',1+k1*d+k2*d*d),('rectified',1)]:
        s['projection_test']['expected_'+key+'_uv_px'] = (np.array(s['camera']['K'])@[x*f,y*f,1])[:2].tolist()
    s['mast_lateral_m'] = float(lateral_m)
    return s

def plan(forced=None):
    cases = json.loads((SOURCE/'planned.json').read_text())
    original = json.loads((SOURCE/'mounts.json').read_text())
    mounts = {g:place(s,forced) for g,s in original.items()}
    keys = {g:hashlib.sha256(json.dumps(m,sort_keys=True).encode()).hexdigest() for g,m in mounts.items()}
    for case in cases.values():
        case['sensor_sha256'] = keys[case['stand']]
    return cases,mounts

if __name__=='__main__':
    cases,mounts = plan()
    for name,obj in [('planned',cases),('mounts',mounts)]:
        path=HERE/(name+'.json')
        raw=json.dumps(obj,sort_keys=True).encode()
        if path.exists() and path.read_bytes()!=raw:
            raise RuntimeError(f'Existing plan differs: {path}')
        if not path.exists(): path.write_bytes(raw)
    with (HERE/'offsets.csv').open('w',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow(['机位','立杆横向偏移_m_朝飞机左正右负','雷达距首线纵向_m','离地高度_m','安装种子'])
        for g,m in mounts.items():
            x,y,z=m['position_in_stand_m']['lidar']
            w.writerow([g,round(y,6),round(-x,6),round(z,6),m['installation_seed']])
