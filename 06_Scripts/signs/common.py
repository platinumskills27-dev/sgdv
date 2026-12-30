import bpy,numpy as np,math,json,csv,sys,os,hashlib
from pathlib import Path
from collections import defaultdict,Counter
from mathutils import Vector,Matrix
from mathutils.bvhtree import BVHTree
s=bpy.context.scene
dg=bpy.context.evaluated_depsgraph_get()
def arr(seq,k,n,t='f'):
 a=np.empty(len(seq)*n,dtype=t);seq.foreach_get(k,a);return a.reshape(-1,n)
def verts(o):
 m=np.array(o.matrix_world)
 return arr(o.data.vertices,'co',3)@m[:3,:3].T+m[:3,3]
def bounds(a):return np.array([a.min(0),a.max(0)])
def center(a):return bounds(a).mean(0)
def uf(n):
 p=list(range(n))
 def root(i):
  while p[i]!=i:
   p[i]=p[p[i]];i=p[i]
  return i
 def link(i,j):p[root(j)]=root(i)
 def components():
  d=defaultdict(list)
  for i in range(n):d[root(i)].append(i)
  return list(d.values())
 return link,components
def parts(o,v):
 link,components=uf(len(v))
 for i,j in arr(o.data.edges,'vertices',2,'i').tolist():link(i,j)
 small=components()
 cells={}
 for i,(x,y) in enumerate(np.floor(v[:,:2]/1.6).astype(int).tolist()):
  if (x,y) in cells:link(i,cells[x,y]);continue
  for a in range(x-1,x+2):
   for b in range(y-1,y+2):
    if (a,b) in cells:link(i,cells[a,b])
  cells[x,y]=i
 return small,components()
signs=sorted([o for o in s.objects if o.name.startswith('JWH')],key=lambda o:o.name)
def groups():
 result={}
 for o in signs:
  assert not o.modifiers and o.data.users==1
  v=verts(o);small,coarse=parts(o,v);final=[]
  roots={i:j for j in small for i in j}
  for ids in coarse:
   z=v[ids,2].min();ss=set(ids);parts0=[j for j in small if j[0] in ss]
   if len(ids)<=8 and all(len(j)>=4 for j in parts0):final.extend(parts0);continue
   if np.ptp(v[ids,2])<3.5 and len(ids)>8:
    bases=[j for j in parts0 if np.ptp(v[j,:2],0).max()>2 and np.ptp(v[j,2])<.5 and v[j,2].min()<z+.24]
    if len(bases)>1:
     xy=np.array([center(v[j])[:2] for j in bases]);sub=[[] for j in bases]
     for j in parts0:sub[np.linalg.norm(xy-center(v[j])[:2],axis=1).argmin()].extend(j)
     final.extend(sub);continue
   final.append(ids)
  g=np.full(len(v),-1,int)
  for k,ids in enumerate(sorted(final,key=min)):
   assert np.all(g[ids]==-1)
   g[ids]=k
   kind='牌面' if len(ids)<=8 else '牌架' if np.ptp(v[ids,2])>3.05 else '设备箱'
   result[f'{o.name}-{k+1:03d}']=dict(obj=o.name,ids=sorted(ids),kind=kind,components=[roots[i] for i in ids if roots[i][0]==i])
  assert (g>=0).all() and not np.ptp(g[arr(o.data.loop_triangles,'vertices',3,'i')],axis=1).any()
 return result
def wf(o):return next((c.name[3:5] for c in o.users_collection if c.name.startswith('WF ')),None)
def evaluated(o):return o.evaluated_get(dg)
def tree(o):
 a=evaluated(o);v=verts(a);f=arr(a.data.loop_triangles,'vertices',3,'i')
 return BVHTree.FromPolygons(v.tolist(),f.tolist(),all_triangles=True)
def groundtrees():
 return {o.name:tree(o) for o in s.objects if o.type=='MESH' and (wf(o) in ['01','02','08','09','10','11'] or o.name.startswith('Vip_Lou'))}
def surface(xy,trees,top=1):
 hits=[]
 for name,b in trees.items():
  h,n,i,d=b.ray_cast((*xy,top),(0,0,-1),max(2,top+2))
  if h is not None and abs(n.z)>.5:hits.append((h.z,name))
 return max(hits,default=(None,'?'))
def nearby(C):
 ret={}
 for o in s.objects:
  w=wf(o)
  if o.type!='MESH' or w not in ['07','12','13','14','17','10','08','09','11'] or o.hide_render:continue
  m=np.array(o.matrix_world);bb=np.array(o.bound_box)@m[:3,:3].T+m[:3,3]
  a,b=bounds(bb[:,:2]);d=np.linalg.norm(np.maximum(0,np.maximum(a-C,C-b)),axis=1)
  if d.min()<=15:ret[o.name]=(o,np.where(d<=15)[0],float(d.min()))
 return ret
version=os.environ.get("SIGNS_SUFFIX","")
root=Path.cwd()
qa=root/'07_QA'/('signs'+version)
if os.getenv('CHECK_DIR'):qa=Path(os.environ['CHECK_DIR'])
images=root/'08_Exports'/('Signs'+version)
work=root/'05_Models'/('Signs'+version)
base='PEK_332_Cycles.blend'
entry='PEK_Fleet_81.blend'
def save(name,data):
 (qa/name).write_text(json.dumps(data,ensure_ascii=False,default=lambda a:a.tolist(),allow_nan=False),encoding='utf8')
def load(name):return json.loads((qa/name).read_text(encoding='utf8'))
def csvout(name,rows):
 with (qa/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def footprint(P):
 c=P.mean(0);d=P-c
 P=P[np.argsort(np.arctan2(d[:,1],d[:,0]))]
 return np.vstack([P,(P+np.roll(P,1,axis=0))/2,c])
def bottom(v,a):
 lo=min(v[a['ids'],2])
 for ix in a['components']:
  p=v[ix];p=p[p[:,2]<lo+.001]
  if len(p):yield footprint(p)
def dist(C,P):
 a,b=bounds(P[:,:2]);return np.linalg.norm(np.maximum(0,np.maximum(a-C,C-b)),axis=1)
def orth(u):return np.array([-u[1],u[0]])
def rectangle(c,u,w,d):
 return c+np.array([[-w,-d],[w,-d],[w,d],[-w,d]])@np.array([u,orth(u)])/2
def panel(v,a):
 lo=min(v[a['ids'],2]);ids={i for i in a['ids'] if v[i,2]<lo+.001}
 edges=[(i,j) for i,j in arr(s.objects[a['obj']].data.edges,'vertices',2,'i').tolist() if i in ids and j in ids]
 deg=Counter(i for e in edges for i in e)
 beams=[];legs=[]
 for i,j in edges:
  p,q=v[i,:2],v[j,:2];length=np.linalg.norm(q-p);u=(q-p)/length
  beams.append(((p+q)*.5,u,length))
  for k,pt,dir in [(i,p,1),(j,q,-1)]:
   if deg[k]==1:legs.append((pt+dir*u*min(length*.23,.40),u))
 assert len(legs)==2
 return beams,legs
