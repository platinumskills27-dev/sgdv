from pathlib import Path
exec(Path(__file__).with_name('common.py').read_text())
assert Path(bpy.data.filepath)==work/entry
G=groups();N=load('near.json');V={o.name:verts(o) for o in signs}
trees=groundtrees()
review={};mapping={};plan={};rows=[]
def free(c,u,obs,z,radius):
 # Horizontal scans at the foundation, plate and column elevations
 for b in obs:
  if b.find_nearest((*c,.13))[3]<radius:return False
  for h in np.arange(.2,z,.1):
   if b.find_nearest((*c,h))[3]<.105:return False
 return True
for key,a in G.items():
 v=V[a['obj']];p=v[a['ids']];lo=p[:,2].min();c=center(p)
 mapping[key]={**a,'world':p}
 t=dict(dz=0,action='保留',structure='',check=False)
 if a['kind']=='牌面':
  beams,legs=panel(v,a)
  foots=[np.column_stack((footprint(rectangle(x,u,.44,.48)),np.full(9,lo))) for x,u in legs]
  if key in N['mount']:
   t.update(action='原灯杆挂装',mount=N['mount'][key])
  else:
   obs=[tree(s.objects[n]) for n in N['obs'].get(key,[])]
   size=[.44,.48]
   for j,(x,u) in enumerate(legs):
    for other,info in G.items():
     if info['obj']!=a['obj'] or other==key:continue
     if np.linalg.norm(v[info['ids'],:2]-x,axis=1).min()<.41:
      legs[j]=(x+.25*(beams[0][0]-x)/np.linalg.norm(beams[0][0]-x),u)
   if obs:
    for j,(x,u) in enumerate(legs):
     cand=[x+u*dx for dx in [0,.12,-.12,.21,-.21,.32,-.32,.42,-.42,.52,-.52]]
     cand=[y for y in cand if min(np.linalg.norm(y-legs[1-j][0]),1)>.65 and any(abs((y-b)@u)<l*.5-.14 and abs((y-b)@orth(u))<.001 for b,_,l in beams)]
     valid=next((y for y in cand if free(y,u,obs,lo,.345)),None)
     if valid is None:
      size=[.285,.285]
      valid=next((y+dy*orth(u) for dy in [0,-.1,.1,-.2,.2,-.3,.3,-.4,.4,-.5,.5] for y in cand if free(y+dy*orth(u),u,obs,lo,.223)),None)
     if valid is None:print('tight',key,x)
     else:legs[j]=(valid,u)
   t['size']=size
   foots=[np.column_stack((footprint(rectangle(x,u,*size)),np.full(9,lo))) for x,u in legs]
   t.update(action='补双柱',structure='SG_'+key,legs=legs,beams=beams)
 else:foots=list(bottom(v,a))
 g=[];names=set()
 for j,P in enumerate(foots):
  for x,y,z in P:
   h,name=surface((x,y),trees);names.add(name)
   if h is None:t['check']=True
   else:g.append(z-h)
   rows.append(dict(组=key,脚=j,X=x,Y=y,Z=z,支撑=name,面高=h,净空=z-h if h!=None else ''))
 if t['check']:
  assert a['kind']=='牌面'
  review[key]=[c.tolist(),beams[0][1]]
 if a['kind']!='牌面':
  if np.ptp(g)>.01:
   # Fit a level plinth over slope. Use the longest bottom edge as axis.
   q=p[p[:,2]<lo+.001,:2]
   d=max((r[1,:2]-r[0,:2] for r in foots),key=np.linalg.norm)
   u=d/np.linalg.norm(d);R=np.stack([u,orth(u)])
   q=q@R.T;b=center(q)@R;w,l=np.ptp(q,0)+.08
   sample=[surface(b+i*u+j*orth(u),trees)[0] for i in np.linspace(-w/2,w/2,31) for j in np.linspace(-l/2,l/2,41)]
   t.update(action='下降并补坡垫',structure='SG_'+key,pad=[b,u,w,l,min(sample)-.012],dz=max(sample)+.018-lo)
  elif min(g)>.001 or max(g)<-.01:
   t.update(action='整组下降' if min(g)>0 else '平台抬升',dz=-min(g)-.00005)
   if np.ptp(g)>.00095:t['dz']=-max(g)-.00004
 t.update(xyz=c,lo=lo,source='/'.join(sorted(names)),min=min(g,default=None),max=max(g,default=None))
 plan[key]=t
for name,c in N['review'].items():review['Light_'+name.split('#')[-1]]=[c,[1,0]]
print('PLAN',len(G),Counter(a['kind'] for a in G.values()),Counter(t['action'] for t in plan.values()),list(review))
save('mapping.json',mapping);save('plan.json',plan);save('review.json',review);csvout('before_samples.csv',rows)
