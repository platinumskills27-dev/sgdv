from pathlib import Path
exec(Path(__file__).with_name('common.py').read_text())
G=groups();V={o.name:verts(o) for o in signs}
C=np.array([center(V[a['obj']][a['ids']])[:2] for a in G.values()])
N=nearby(C);trees=groundtrees()
rows=[];points=[];mount={};review={};obs={};seen=set();large=[]
for n,(o,ix,_) in N.items():
 w=wf(o);a=evaluated(o);v=verts(a);D=dist(C,v)
 if D.min()>15:continue
 b=tree(o)
 for i in np.where(D<=15)[0]:
  key=list(G)[i];e=G[key]
  if e['kind']!='牌面':continue
  p=V[e['obj']][e['ids']]
  orig=np.array(e['ids']);tri=arr(s.objects[e['obj']].data.loop_triangles,'vertices',3,'i')
  tri=tri[np.isin(tri[:,0],orig)]
  face=BVHTree.FromPolygons(V[e['obj']].tolist(),tri.tolist(),all_triangles=True)
  near=min(b.find_nearest(x)[3] for x in np.vstack([p,center(p),(p+center(p))*.5]))
  if b.overlap(face) or near<.001:mount[key]=n
  if near<2:obs.setdefault(key,[]).append(n)
 link,comp=uf(len(v))
 for i,j in arr(a.data.edges,'vertices',2,'i').tolist():link(i,j)
 parts0=comp();samples=[];pieces=0
 if w in ['07','12','13','14']:
  for j in parts0:
   p=v[j];z=p[:,2].min()
   if z>.075:continue
   low=p[p[:,2]<z+.001]
   samples.extend(footprint(low));pieces+=1
  if o.data.name not in seen:
   print('contact',n,len(parts0),pieces,sorted(Counter(round(min(v[j,2]),3) for j in parts0 if min(v[j,2])<.32).items())[:18]);seen.add(o.data.name)
 else:
  for j in parts0:
   if len(j)<2:continue
   p=v[j];d=dist(C,p)
   if d.min()<=15:
    pieces+=1
    large.append(dict(物体=n,首顶点=min(j),距离=d.min(),最近组=list(G)[d.argmin()],最低Z=p[:,2].min(),最高Z=p[:,2].max()))
 P=np.array(samples);g=[];names=set();miss=0
 for x,y,z in samples:
  h,name=surface((x,y),trees);names.add(name)
  if h is None:miss+=1
  else:g.append(z-h)
  points.append(dict(物体=n,X=x,Y=y,Z=z,支撑=name,面高=h,净空=z-h if h!=None else ''))
 flag='保留建筑或附属构件' if not samples else '廊桥固定基脚及轮组' if w=='07' else '原位接地'
 if miss or (g and max(g)>.01):
  flag='复核';review[n]=center(P).tolist()
 if samples or w in ['07','12','13','14']:
  if not samples:print('NO BASE',n)
 rows.append(dict(物体=n,分类=w,最近组=list(G)[D.argmin()],距离=D.min(),X=center(v)[0],Y=center(v)[1],最低Z=v[:,2].min(),连通件=len(parts0),检查部件=pieces,采样=len(samples),无面=miss,支撑='/'.join(sorted(names)),最小净空=min(g,default=''),最大净空=max(g,default=''),位移=0,状态=flag))
print('RESULT',len(rows),Counter(i['分类'] for i in rows),mount,obs,review)
after=os.getenv('PHASE')=='after'
if after:
 assert load('near.json')==dict(mount=mount,obs=obs,review=review)
else:save('near.json',dict(mount=mount,obs=obs,review=review))
suffix='_after' if after else ''
csvout('neighbors'+suffix+'.csv',rows);csvout('neighbor_samples'+suffix+'.csv',points);csvout('structures'+suffix+'.csv',large)
