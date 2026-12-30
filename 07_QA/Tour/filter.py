import time,os,functools
import cv2 as c,numpy as np
c.setNumThreads(3)
grid=np.indices((720,1280),np.float32)[::-1].transpose(1,2,0).copy()
@functools.lru_cache(maxsize=16)
def read(i):
 a=c.imread(f'07_QA/Tour/frames/{i:04}.jpg')
 b=c.resize(c.cvtColor(a,c.COLOR_BGR2GRAY),(480,270),interpolation=c.INTER_AREA)
 return a,c.GaussianBlur(b,(5,5),1)
def clean(i):
 a,b=read(i)
 out=a.astype(np.float32)*1.5
 first=(i-1)//80*80+1
 start=max(first,min(i-3,first+73))
 for j in range(start,start+7):
  if j==i:continue
  u,v=read(j)
  f=c.calcOpticalFlowFarneback(b,v,None,.5,3,19,3,5,1.2,0)
  out+=c.remap(u,grid+c.resize(f,(1280,720))*(1280/480),None,c.INTER_LINEAR,borderMode=c.BORDER_REPLICATE)
 out=(out/7.5).astype(np.uint8)
 return c.bilateralFilter(out,7,48,2)
for i in range(1,641):
 path=f'07_QA/Tour/clean/{i:04}.jpg'
 if os.path.exists(path):continue
 end=min((i-1)//80*80+80,i+6)
 while not os.path.exists(f'07_QA/Tour/frames/{end:04}.jpg'):time.sleep(.5)
 time.sleep(.04)
 assert c.imwrite(path,clean(i),[c.IMWRITE_JPEG_QUALITY,96])
