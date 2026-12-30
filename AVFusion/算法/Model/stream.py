"""Read MQ in place. Stream only derived features to the training host."""
from pathlib import Path
import io,sys,tarfile,os
from concurrent.futures import ThreadPoolExecutor
from 测试验证.评估.pilot import MQ,CASES,np,json,hashlib,ScanReader
from 算法.src.识别.预处理.bev import voxelize

def cases():
    raw=(CASES/'split-1b4b9ecd8487.json').read_bytes()
    if not hashlib.sha256(raw).hexdigest().startswith('1b4b9ecd8487'):raise ValueError('manifest')
    split=json.loads(raw)
    items=[]
    for k,v in split.items():
        if v not in ('train','validation'): continue
        if not k.startswith('ZBAA/') or 'Blind' in k or '..' in k: raise ValueError(k)
        items.append((k[5:],v))
    return items

def extract(pair):
    key,role=pair
    r=ScanReader(MQ/'Reg'/key)
    geo=Path('/dev/shm/avfusion-labels')/role/key/'labels.npz'
    with np.load(geo) as labels:
        L=labels['T_stand_from_lidar'].astype('f')
    data={}
    for i in range(19,899,60 if role=='train' else 120):
        x,refl,t,ids=r.scan(i)
        q=x@L[:3,:3].T+L[:3,3]
        data[f'v{i}']=voxelize(q)
    b=io.BytesIO()
    np.savez_compressed(b,**data)
    return role+'/'+key+'/samples.npz',b.getvalue()

def send(items,fun):
    with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as tar, ThreadPoolExecutor(4) as pool:
        for n in range(0,len(items),8):
            for name,data in pool.map(fun,items[n:n+8]):
                h=tarfile.TarInfo(name);h.size=len(data)
                tar.addfile(h,io.BytesIO(data))
            print('cases',min(n+8,len(items)),file=sys.stderr,flush=True)

if __name__=='__main__':
    send(cases(),extract)
