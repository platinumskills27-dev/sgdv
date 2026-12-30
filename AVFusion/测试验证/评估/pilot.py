"""Development diagnostics only. Input restricted to train. Outputs in AVFusion diagnostic folder."""
import csv, json, os, hashlib, sys
from pathlib import Path
from collections import defaultdict
import numpy as np
from 算法.src.接口.输入.ot128 import ScanReader

ROOT=Path(__file__).resolve().parents[2]
CASES=ROOT/'测试验证/用例'
MQ=Path.home()/'MQ/VDGS/ZBAA'
OUT=Path(os.environ.get('AVF_DIAG','/dev/shm/avfusion-p1'))
OUT.mkdir(mode=0o700,exist_ok=True)
def samples():
    s=(CASES/'split-1b4b9ecd8487.json').read_bytes()
    if not hashlib.sha256(s).hexdigest().startswith('1b4b9ecd8487'): raise ValueError('split modified')
    split=json.loads(s)
    selected={}
    for line in (CASES/'ZBAA.jsonl').read_text().splitlines():
        r=json.loads(line)
        key=r['key']
        if key.startswith('ZBAA/Fleet200_') and split[key]=='train':
            selected.setdefault(r['model'],Path(key.split('/',1)[1]))
    if len(selected)!=13: raise ValueError('sample count')
    return list(selected.values())

def check_ray(rel):
    folder=MQ/'Reg'/rel
    r=ScanReader(folder)
    ref=defaultdict(list)
    with (folder/'QA/rays.csv').open() as f:
        for row in csv.DictReader(f): ref[int(row['frame'])].append(row)
    errors=[]
    for k,rows in ref.items():
        dist,_=r.ranges(k)
        errors.extend(abs(float(dist[int(x['beam'])])-float(x['decoded_m'])) for x in rows)
    if max(errors)>.0001 or len(ref)!=4 or not 0<=r.dt.min()<=r.dt.max()<.1: raise ValueError(rel)
    with (folder/'QA/decode.log').open() as f:
        for line in f:
            v=line.split()
            if len(v)==3 and v[0].isdigit() and int(v[1])!=np.count_nonzero(r.ranges(int(v[0]))[0]):
                raise ValueError((rel,line))
    return dict(case=str(rel),rays=len(errors),max_m=max(errors),start_us=r.origin)

def truth(rel):
    gt=json.loads((MQ/'GT'/rel/'gt.json').read_bytes())
    L=np.array(gt['lidar_to_stand'])
    c=np.array(gt['centerline'][0])@L[:3,:3].T+L[:3,3]
    offset=-c[0]
    poses=np.array([f['stand_pose'] for f in gt['frames']])
    ref=np.array([f['nosewheel_m'] for f in gt['frames']])@L[:3,:3].T+L[:3,3]
    delta=np.max(abs(ref-np.c_[poses[:,:2],np.zeros(len(ref))]))
    if delta>1e-5 or abs(c[1])>1e-5: raise ValueError((rel,delta,c))
    L[0,3]+=offset
    poses[:,0]+=offset
    return dict(model=gt['model'],stand=gt['stand'],key=str(rel),offset=offset,raw_check=delta),L,poses

def mapping(rel):
    import cv2
    sys.path.insert(0,str(Path.home()/'mingqi_workspace/VDGS/Calibration/src'))
    from algorithm.runtime.calibrate import estimate
    cv2.setNumThreads(1)
    stand=json.loads((MQ/'Reg'/rel.parent/'stands.json').read_text())[rel.name]
    try:
        return estimate(MQ/'Cal'/rel/'rgb.mp4',stand=stand,airport='ZBAA')
    except ValueError as e:
        return dict(error=str(e))

if __name__=='__main__':
    action=sys.argv[1]
    for rel in samples():
        if action=='ray': result=check_ray(rel)
        elif action=='truth': result=truth(rel)[0]
        elif action=='mapping': result=mapping(rel)
        else: raise ValueError(action)
        (OUT/f'{action}-{rel.name}.json').write_text(json.dumps(result,ensure_ascii=False))
        print(rel.name,str(result)[:140],flush=True)
