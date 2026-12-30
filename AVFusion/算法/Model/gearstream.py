from .stream import send,cases,io,np,Path,json,ScanReader
from .mq import temporary
from 算法.src.识别.预处理.local import crop,bins
windows={}
for i in range(3):
    windows.update(json.loads(Path(f'/dev/shm/avfusion-p1/{i}.json').read_text()))

def extract(pair):
    key,role=pair
    data={}
    with np.load(Path('/dev/shm/avfusion-labels')/role/key/'labels.npz') as g:
        L=g['T_stand_from_lidar'].astype('f')
    ids=list(range(19,899,60 if role=='train' else 120))
    with temporary(key,scans=ids) as folder:
        reader=ScanReader(folder)
        for i in ids:
            x,refl,t,_=reader.scan(i)
            pred=windows[role+'/'+key+'/'+str(i)]
            q=x@L[:3,:3].T+L[:3,3]
            points,_,_=crop(q,refl,t-.1*i,pred)
            data[f'v{i}']=bins(points)
            data[f'p{i}']=pred
    b=io.BytesIO()
    np.savez_compressed(b,**data)
    return role+'/'+key+'/samples.npz',b.getvalue()
if __name__=='__main__':send(cases(),extract)
