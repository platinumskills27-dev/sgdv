from pathlib import Path
exec(Path(__file__).with_name("common.py").read_text())
G=groups();print('counts',Counter((a['kind'],len(a['ids'])) for a in G.values()))
C=[];trees=groundtrees()
V={o.name:verts(o) for o in signs}
for key,a in G.items():
 v=V[a['obj']][a['ids']];c=center(v);C.append(c[:2]);z=v[:,2].min()
 hits=[surface(p[:2],trees) for p in v if p[2]<z+.001]+[surface(c[:2],trees)]
 print('sign',key,a['kind'],*np.round(c[:2],3),round(z,4),sorted(set((round(h,4) if h!=None else -99,n) for h,n in hits)))
C=np.array(C)
N=nearby(C);print('Nearby',len(N),Counter(wf(o) for o,ix,d in N.values()))
for n,(o,ix,d) in N.items():
 w=wf(o);v=verts(evaluated(o));lo=v[:,2].min()
 if w in ['07','12','13','14']:
  p=v[v[:,2]<lo+.005];h,nm=surface(center(p)[:2],trees)
  print('near',n,len(v),round(lo,4),h,nm,np.ptp(v,axis=0).round(1),o.data.users)
 b=tree(o)
 for i in ix:
  key=list(G)[i];a=G[key]
  if a['kind']!='牌面':continue
  v0=V[a['obj']][a['ids']];P=np.vstack([v0,center(v0),(v0+center(v0))*.5])
  small=min((b.find_nearest(p,3)[3] or 0) if b.find_nearest(p,3)[0]!=None else 10 for p in P)
  if small<1.6:print('mount',key,n,round(small,4))
for o in s.objects:
 if wf(o) in ['08','11'] and o.type=='MESH':
  ids=[m.index for m in o.data.polygons if 'JWH' in o.data.materials[m.material_index].name]
  if ids:print('embedded',o.name,len(ids))
