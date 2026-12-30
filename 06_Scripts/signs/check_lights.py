from pathlib import Path
exec(Path(__file__).with_name("common.py").read_text())
exec(Path(__file__).with_name('common.py').read_text())
N=load('near.json');T=load('plan.json')
for key,obs in N['obs'].items():
 if not key.startswith('JWH01') or 'legs' not in T[key]:continue
 o=s.objects[obs[0]];b=tree(o);p,u,l=T[key]['beams'][0];p=np.array(p);u=np.array(u)
 v=verts(o);v=v[v[:,2]<1];v[:,:2]=(v[:,:2]-p)@np.stack([u,orth(u)]).T
 print(key,bounds(v),np.unique(v[:,2].round(3))[:18])
 for j in [0,.2,-.2,.4,-.4,.65,-.65]:
  print(j,[round(b.find_nearest((*(p+i*u+j*orth(u)),.14))[3],2) for i in np.arange(-.8,.81,.2)])
