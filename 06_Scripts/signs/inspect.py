from pathlib import Path
exec(Path(__file__).with_name("common.py").read_text())
np.set_printoptions(suppress=True,precision=3)
for o in signs:
 v=verts(o);small,groups=parts(o,v)
 print(o.name,Counter(map(len,small)),Counter(map(len,groups)),np.round(np.unique(v[:,2].round(2))[:15],2))
 for n in sorted(set(map(len,groups))):
  idx=next(i for i in groups if len(i)==n);a=v[idx]
  print(' ',n,'bbox',bounds(a).ravel(),'bottom',len(a[a[:,2]<a[:,2].min()+.005]))
  if o.name in ['JWH17','JWH18','JWH19','JWH20']:
   for j in [j for j in small if j[0] in idx]:
    print('   ',len(j),bounds(v[j]-a.min(0)).ravel())
  else:print(a)
