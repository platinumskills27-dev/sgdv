"""Offline geometry weak labels for raw distorted images, applied only to allowed training IDs."""
import sys,io
import numpy as np
import cv2
from freeze import require,W
sys.path.insert(0,str(W/'pyav'))
import av

def jpeg(im):
    ok,arr=cv2.imencode('.jpg',im,[cv2.IMWRITE_JPEG_QUALITY,93])
    require(ok,'jpeg')
    return arr

def vision(s,pos):
    from prepare import source,place,spec
    cv2.setNumThreads(1)
    a,i,read,g,c,m,L,pose=source(s,pos)
    data=read('Cal','rgb.mp4')
    T=np.linalg.inv(g['camera_to_stand'])
    K=np.array(c['camera']['K'])
    D=np.array(c['camera']['distortion'],dtype=float)
    width,height=c['camera']['image_size']
    dh=round(448*height/width)
    top_pad=(448-dh)//2
    out={}
    with av.open(io.BytesIO(data)) as cap:
        v=cap.streams.video[0]
        require((v.cctx.width,v.cctx.height,v.average_rate,v.frames)==(width,height,10,900),i)
        if width==4096:v.cctx.skip_frame='NONKEY'
        v.cctx.thread_count=1
        for f in cap.decode(v):
            t=f.pts*v.time_base*10
            k=int(t)
            require(t==k and 0<=k<900,i)
            if width==1280 and k%50:continue
            xyz=place(pose[k],m['hull'])@T[:3,:3].T+T[:3,3]
            if xyz[:,2].min()<1:continue
            uv=cv2.projectPoints(xyz,np.zeros(3),np.zeros(3),K,D)[0].reshape(-1,2)
            b=np.r_[uv.min(0),uv.max(0)]
            rect=b.clip(0,[width,height]*2)
            x,y,u,vv=rect.round().astype(int)
            w,h=u-x,vv-y
            if min(w,h)<50 or w*h<.30*np.prod(b[2:]-b[:2]):continue
            im=f.to_ndarray(format='bgr24')
            # Native frame is letterboxed into 448x448 without stretching.
            canvas=np.full((448,448,3),114,'u1')
            canvas[top_pad:top_pad+dh]=cv2.resize(im,(448,dh),interpolation=cv2.INTER_AREA)
            xywh=[(x+u)/(2*width),((y+vv)*.5*dh/height+top_pad)/448,w/width,h*dh/height/448]
            out['d'+str(k)]=jpeg(canvas)
            out['y'+str(k)]=np.asarray(xywh,'f')
            patch=im[max(0,y-h//8):vv+h//8,max(0,x-w//12):u+w//12]
            factor=224/max(patch.shape[:2])
            small=cv2.resize(patch,None,fx=factor,fy=factor,interpolation=cv2.INTER_AREA)
            square=np.full((224,224,3),114,'u1')
            H,B=small.shape[:2];top=(224-H)//2;left=(224-B)//2
            square[top:top+H,left:left+B]=small
            out['c'+str(k)]=jpeg(square)
    require(len(out)>=9,('insufficient visual support',i,len(out)))
    return dict(out,label=spec['classes'].index(a['model']))
