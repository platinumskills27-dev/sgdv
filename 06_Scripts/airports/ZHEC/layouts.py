import numpy as np,cv2,json,os,math,hashlib
from pathlib import Path
D=Path(os.environ['W'])
objs,meshes=json.loads((D/'mesh.json').read_text())
res=250
images=[]
for i,(key,(fn,v,faces)) in enumerate(meshes.items()):
 v=np.array(v)[:,:2];rgba=cv2.imread(str(D/fn),-1);tex=rgba[:,:,3];col=rgba[:,:,2];lo=v.min(0);sz=np.ceil((v.max(0)-lo)*res).astype(int)
 im=np.zeros(sz,np.uint8);rgb=im.copy()
 for f,u in faces:
  points=(v[f]-lo)[:,::-1]*res
  uv=np.array(u)*1024-.5;uv[:,1]=1023-uv[:,1]
  M=cv2.getAffineTransform(np.float32(uv),np.float32(points))
  mask=cv2.fillConvexPoly(np.zeros_like(im),np.int32(points),255)
  np.maximum(im,cv2.bitwise_and(cv2.warpAffine(tex,M,tuple(sz[::-1]),borderMode=cv2.BORDER_WRAP),mask),out=im)
  np.maximum(rgb,cv2.bitwise_and(cv2.warpAffine(col,M,tuple(sz[::-1]),borderMode=cv2.BORDER_WRAP),mask),out=rgb)
 rgb[im<128]=0;cv2.imwrite(str(D/f"rgb{i}.png"),rgb)
 cv2.imwrite(str(D/f'sign{i}.png'),im)
 img=cv2.resize(im,(int(sz[1]*.45),int(sz[0]*.45)),interpolation=cv2.INTER_AREA)
 images.append(img)
 print(i,key,lo,sz)
for j in range(0,20,5):
 out=np.zeros((max(im.shape[0] for im in images[j:j+5])+50,sum(im.shape[1]+10 for im in images[j:j+5])),np.uint8);x=0
 for k,im in enumerate(images[j:j+5]):
  out[50:50+len(im),x:x+im.shape[1]]=im
  cv2.putText(out,str(j+k),(x,30),0,1,200,2);x+=im.shape[1]+10
 cv2.imwrite(str(D/f'g{j}.png'),out)
def chunks(ids):return np.split(ids,np.where(np.diff(ids)>1)[0]+1)
patches=[]
for i in range(20):
 a=cv2.imread(str(D/f'sign{i}.png'),0);im=cv2.imread(str(D/f'rgb{i}.png'),0)
 rows=chunks(np.where((a[:,40:120]>127).mean(1)>.75)[0])
 print(i,[round(float(r.mean()/res),3) for r in rows])
 tiles=[]
 for r in rows:
  if not len(r):continue
  x=int(r.mean());tile=im[max(0,x-110):x+110,264:]
  tile=cv2.resize(tile,None,fx=.46,fy=.46,interpolation=cv2.INTER_AREA)
  tiles.append(tile)
 if tiles:
  t=np.vstack(tiles);u=np.zeros((len(t)+26,352),np.uint8);u[26:,:t.shape[1]]=t
  cv2.putText(u,str(i),(0,22),0,.65,220,2);patches.append(u)
for j in range(0,20,10):
 p=patches[j:j+10];S=np.zeros((max(len(t)for t in p[:5])+max(len(t)for t in p[5:]),1760),np.uint8)
 for k,u in enumerate(p):
  h=0 if k<5 else max(len(t)for t in p[:5]);x=k%5*352;S[h:h+len(u),x:x+352]=u
 cv2.imwrite(str(D/f'labels{j}.png'),S)
