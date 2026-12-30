"""Prepare split-scoped geometry. GT is read only here for supervised labels."""
from pathlib import Path
import json,hashlib,sys,os
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from 测试验证.评估.pilot import MQ,CASES,truth

root=Path('/dev/shm/avfusion-labels')
G=json.load(open('/dev/shm/avfusion-assets/geometry.json'))
split=json.loads((CASES/'split-1b4b9ecd8487.json').read_bytes())
def one(row):
    key=row['key']
    role=split[key]
    if role not in {'train','validation','test'} or not key.startswith('ZBAA/') or '/Blind' in key: raise ValueError(key)
    rel=Path(key[5:])
    path=MQ/'GT'/rel/'gt.json'
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=row['gt']: raise ValueError(key)
    gt=json.loads(raw)
    meta,L,pose=truth(rel)
    model=G[row['asset']]
    out=root/role/rel
    out.mkdir(parents=True,exist_ok=True)
    c,s=np.cos(pose[:,2]),np.sin(pose[:,2])
    t=np.c_[pose[:,:2],np.zeros(len(pose))]
    R=np.zeros((len(c),3,3))
    R[:,0,0]=R[:,1,1]=c; R[:,1,0]=s; R[:,0,1]=-s; R[:,2,2]=1
    def place(local): return R@np.asarray(local)+t
    C=np.array(gt['lidar_to_camera'])@np.linalg.inv(L)
    K=np.array(gt['K'])
    if np.any(gt['distortion_assumed']): raise ValueError('pinhole only')
    H=K@C[:3,:3]
    hull=np.array(model['hull'],dtype=np.float32).T
    assert np.allclose(R[::100]@R[::100].transpose(0,2,1),np.eye(3))
    px=[]
    for i in range(0,len(c),32):
        z=((H@R[i:i+32]).astype('f')@hull)+(t[i:i+32]@H.T+K@C[:3,3])[:,:,None].astype('f')
        if z[:,2].min()<=0: raise ValueError((key,'camera depth'))
        uv=z[:,:2]/z[:,2:]
        px.append(np.c_[uv.min(2),uv.max(2)])
    full=np.vstack(px)
    clip=np.clip(full,[0]*4,[1280,720,1280,720])
    if not np.isfinite(full).all(): raise ValueError('projection')
    W=np.array(gt['stand_to_world'])
    W[:3,3]-=W[:3,0]*meta['offset']
    np.savez_compressed(out/'labels.npz',t_s=np.arange(len(c))*.1,
        body=place(model['body']['center']),size=model['body']['size'],heading=(pose[:,2]%(2*np.pi))-np.pi,
        nose=place(model['nose']),gear=place(model['gear']['center']),gear_size=model['gear']['size'],
        left=place(model['centers'][0]),right=place(model['centers'][1]),axle=place(model['axle']),
        nominal_contact=place(model['projection_nominal']),axle_valid=not model['geometry_review'],
        full_projection=full,clipped_projection=clip,frame_translation=t,rotation=R,
        T_stand_from_lidar=L,T_camera_from_stand=C,T_world_from_stand=W,K=K)
    meta.update(key=key,role=role,asset=row['asset'],source_sha256=row['gt'],geometry_id=model['geometry_id'],
                schedule=gt.get('schedule'),version='geo-v1',projection='WEAK',gear=gt.get('gear'))
    (out/'meta.json').write_text(json.dumps(meta))
    return key

if __name__=='__main__':
    rows=[r for r in map(json.loads,(CASES/'ZBAA.jsonl').read_text().splitlines()) if r.get('asset')]
    if 'probe' in sys.argv: rows=[r for r in rows if r['key'].endswith('/108')]
    with ThreadPoolExecutor(4) as pool:
        for i,key in enumerate(pool.map(one,rows),1):
            if i%50==0 or i==len(rows):print(i,key,flush=True)
