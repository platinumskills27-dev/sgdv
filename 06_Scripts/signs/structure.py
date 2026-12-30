from pathlib import Path
exec(Path(__file__).with_name("common.py").read_text())
for o in s.objects:
 if wf(o) not in ['08','11'] or o.type!='MESH':continue
 a=evaluated(o);v=verts(a);tris=a.data.loop_triangles
 fi=arr(tris,'vertices',3,'i');mask=np.array(['JWH' in a.data.materials[f.material_index].name for f in tris])
 if not mask.any():continue
 b=BVHTree.FromPolygons(v.tolist(),fi[~mask].tolist(),all_triangles=True)
 link,comp=uf(len(v))
 for i,j,k in fi[mask]:link(i,j);link(j,k)
 cc=[x for x in comp() if len(x)>1]
 print('building',o.name,len(cc),Counter(map(len,cc)))
 for ix in cc:
  p=v[ix];pts=np.vstack([p,center(p),(p+center(p))*.5])
  print('attach',o.name,min(ix),*center(p).round(3),*np.ptp(p,0).round(3),round(min(b.find_nearest(z)[3] for z in pts),4))
for o in s.objects:
 if wf(o) not in ['07','12','13','14','17'] or o.type!='MESH' or '#' in o.name:continue
 v=verts(o);link,comp=uf(len(v))
 for i,j in arr(o.data.edges,'vertices',2,'i').tolist():link(i,j)
 m=comp()
 print('lower',o.name,Counter(round(min(v[ix,2]),3) for ix in m if min(v[ix,2])<.45).most_common(16))
