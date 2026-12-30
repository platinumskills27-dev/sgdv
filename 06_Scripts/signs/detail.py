from pathlib import Path
exec(Path(__file__).with_name("common.py").read_text())
for c in bpy.data.collections:
 if not c.name.startswith('WF'):print('coll',c.name,len(c.objects),[o.name for o in c.objects][:3])
G=groups();V={o.name:verts(o) for o in signs}
C=np.array([center(V[a['obj']][a['ids']])[:2] for a in G.values()])
for o in s.objects:
 if o.name.startswith('GE') or (not wf(o) and o.type=='MESH' and len(o.data.vertices)>0 and max(o.dimensions)>200):
  t=tree(o)
  print('road',o.name,bounds(verts(o)).ravel(),o.hide_render,[m.name for m in o.data.materials][:15])
  for x,y in [(-81.028,2486.683),(-1113.855,-216.813),(34.67,-2667.834),(505.277,619.209)]:
   print('hit',o.name,x,t.ray_cast((x,y,5),(0,0,-1)))
N=nearby(C);trees=groundtrees()
for n,(o,ix,d) in N.items():
 v=verts(evaluated(o));lo=v[:,2].min()
 a,b=bounds(v[:,:2]);d=np.linalg.norm(np.maximum(0,np.maximum(a-C,C-b)),axis=1)
 if d.min()>15:print('skip',n);continue
 h,nm=surface(center(v[v[:,2]<lo+.005])[:2],trees)
 print('typ',n.split(' #')[0],round(lo,4),round(h,4) if h!=None else None,nm)
 if (n.startswith('ApronLight') and ix.size>0):
  for i in ix:
   key=list(G)[i];a=G[key];vv=V[a['obj']][a['ids']]
   if a['kind']=='牌面' and np.linalg.norm(center(v[:,:2])-C[i])<3:
    print('contact',key,n,tree(o).overlap(BVHTree.FromPolygons(vv.tolist(),[list(range(len(vv)))]))[:4],vv.round(3).ravel(),center(v[:,:2]))
