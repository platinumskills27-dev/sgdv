"""Derive sampled RGB supervision without persisting source video."""
import cv2, tarfile,io,sys
from .stream import cases,Path,np,MQ,json
from concurrent.futures import ThreadPoolExecutor

from .mq import temporary
def framepair(pair):
    with temporary(pair[0],video=True) as src: return decode(pair,src)

def decode(pair,src):
    key,role=pair
    d=Path('/dev/shm/avfusion-labels')/role/key
    cls=json.loads((d/'meta.json').read_text())['model']
    stage='val' if role=='validation' else role
    v=dict(np.load(d/'visibility.npz'))
    cap=cv2.VideoCapture(str(src),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,1])
    if not cap.isOpened(): raise IOError(key)
    frames=[]
    def jpg(im):
        ok,buf=cv2.imencode('.jpg',im,[cv2.IMWRITE_JPEG_QUALITY,92])
        if not ok: raise ValueError('encode')
        return buf.tobytes()
    current=-1
    for idx in range(0,30,3 if stage=='train' else 6):
        if v['visible_fraction'][idx]<.30: continue
        k=int(v['frame'][idx]); x,y,x2,y2=v['visible_xyxy'][idx]
        w,h=x2-x,y2-y
        if min(w,h)<16:continue
        while current<k:
            if not cap.grab():raise IOError((key,k))
            current+=1
        ok,im=cap.retrieve()
        if not ok or im.shape[:2]!=(720,1280):raise ValueError((key,k))
        name=key.replace('/','-')+'-'+str(k)
        info=f'0 {(x+x2)/2560:.7f} {(y+y2)/1440:.7f} {w/1280:.7f} {h/720:.7f}\n'
        crop=im[max(0,y-h//8):y2+h//8,max(0,x-w//12):x2+w//12]
        # Preserve aspect ratio within a square for classification.
        patch=np.full((224,224,3),114,np.uint8)
        ratio=224/max(crop.shape[:2])
        c=cv2.resize(crop,None,fx=ratio,fy=ratio,interpolation=cv2.INTER_AREA)
        a,b=c.shape[:2];i,j=(224-a)//2,(224-b)//2
        patch[i:i+a,j:j+b]=c
        frames.extend([(f'detect/images/{stage}/{name}.jpg',jpg(cv2.resize(im,(640,360),interpolation=cv2.INTER_AREA))),
                       (f'detect/labels/{stage}/{name}.txt',info.encode()),(f'cls/{stage}/{cls}/{name}.jpg',jpg(patch))])
    cap.release()
    return frames

if __name__=='__main__':
    cv2.setNumThreads(1)
    items=cases()
    with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as tar,ThreadPoolExecutor(5) as pool:
        for i in range(0,len(items),10):
            for rows in pool.map(framepair,items[i:i+10]):
                for name,b in rows:
                    h=tarfile.TarInfo(name);h.size=len(b)
                    tar.addfile(h,io.BytesIO(b))
            print(min(i+10,len(items)),file=sys.stderr,flush=True)
