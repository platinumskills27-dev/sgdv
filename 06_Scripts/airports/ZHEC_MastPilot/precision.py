exec(open('06_Scripts/airports/ZHEC_MastPilot/base.py').read())
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc
R=np.load(qa/'test.npz');V=R['r']
objs,mats,alpha=json.load(open(qa/'scene.json'))
data=np.load(qa/'fixed.npz')
v,f,uv,mat=data['v'],data['f'],data['uv'],data['mat']
events=json.load(open(qa/'secondary.json'))
outcomes=[]
for i,name,dist,measurement,hist in events:
 if hist and hist[-1][0]==name and abs(hist[-1][-1]-float(measurement))<.15:continue
 p=L[:3,3];d=V[i].astype('d')
 tri=v[f];lo=np.minimum(p,p+231*d);hi=np.maximum(p,p+231*d)
 ix=np.where(np.all((tri.max(1)>=lo)&(tri.min(1)<=hi),axis=1))[0]
 tri=tri[ix].astype('d');e=tri[:,1]-tri[:,0];h=tri[:,2]-tri[:,0]
 n=np.cross(d,h);den=(n*e).sum(1);valid=np.abs(den)>1e-12;den[~valid]=1
 r=p-tri[:,0];u=(r*n).sum(1)/den;cross=np.cross(r,e);w=cross@d/den;t=(cross*h).sum(1)/den
 results=[]
 for j in np.argsort(t):
  if not valid[j] or min(u[j],w[j],1-u[j]-w[j])<0 or t[j]<0:continue
  ind=ix[j];x,y=np.array([1-u[j]-w[j],u[j],w[j]])@uv[ind];m=mats[mat[ind]]
  value=255
  if m in alpha:
   ar=np.load(qa/f'alpha{mat[ind]}.npy',mmap_mode='r')
   value=int(ar[int((y%1)*ar.shape[0]),int((x%1)*ar.shape[1])])
  results.append([m,round(float(t[j]),5),value,float(x),float(y)])
  if value>=128:break
 print(i,dist,measurement,results)
 outcomes.append([i,dist,measurement,results])
json.dump(outcomes,open(qa/'precision.json','w'))
