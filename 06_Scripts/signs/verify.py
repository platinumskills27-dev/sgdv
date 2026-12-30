from pathlib import Path
exec(Path(__file__).with_name('common.py').read_text())
assert Path(bpy.data.filepath)==work/entry
assert [Path(bpy.path.abspath(l.filepath)).resolve() for l in bpy.data.libraries]==[work/base]
M=load('mapping.json');T=load('plan.json');B=load('built.json');N=load('near.json')
assert {o.name for o in s.objects if o.name.startswith('SG_')}=={T[k]['structure'] for k in B}
G=groups()
print("REGROUP",len(G),[k for k,a in M.items() if G.get(k,{}).get("ids")!=a["ids"]][:16])
assert all(G[k]['ids']==a['ids'] for k,a in M.items()) and len(G)==len(M)
V={o.name:verts(evaluated(o)) for o in signs}
ground=groundtrees();visual=tree(s.objects['Backdrop terrain'])
rows=[];samples=[];joints=[];issues=[];maxxy=0;maxerr=0;boxes=[]
def joint(name,p,q):
 gap=float(np.linalg.norm(p-q))
 joints.append(dict(组=key,连接=name,X=p[0],Y=p[1],Z=p[2],距离=gap))
 if gap>.001:issues.append([key,name,gap])
def at(name,P,layer=None):
 for x,y,z in P:
  h,n=surface((x,y),layer or ground)
  visualgap=None
  if h==None:
   assert t['check'],(key,name,x,y)
   visualgap=z-surface((x,y),{'visual':visual})[0]
   if visualgap>0:issues.append([key,'裸地',visualgap])
  else:
   g.append(z-h);names.add(n)
  samples.append(dict(组=key,支点=name,X=x,Y=y,Z=z,支撑=n,支撑Z=h,净空=z-h if h!=None else '',仅背景差=visualgap))
def closepoint(P,x):
 # Vertical projection onto the top of a rectangular solid
 p=P[len(P)//2:];q=p[0].copy()
 for i in [1,-1]:
  u=p[i]-p[0];q+=u*np.clip((x-p[0])@u/(u@u),0,1)
 return q
for key,a in M.items():
 t=T[key];v=V[a['obj']];p=v[a['ids']];delta=p-np.array(a['world'])
 maxxy=max(maxxy,float(np.max(np.abs(delta[:,:2]))));maxerr=max(maxerr,float(np.max(abs(delta[:,2]-t['dz']))))
 g=[];names=set();layer=None
 if key in B:
  obj=s.objects[t['structure']]
  assert obj['sign_source']==key and not obj.hide_render
  W=verts(evaluated(obj));solids=defaultdict(list)
  for role,i,n in B[key]:solids[role].append(W[i:i+2*n])
  if 'pad' in t:
   layer={obj.name:tree(obj)}
   at('坡垫底',footprint(solids['坡垫'][0][:4]))
  else:
   for i,P in enumerate(solids['基础']):
    at('柱基'+str(i+1),footprint(P[:4]));boxes.append((key,P[:4,:2]))
    plate=solids['脚板'][i];post=solids['立柱'][i]
    for label,U,L in [('脚板对基础',plate,P),('柱对脚板',post,plate)]+[('螺栓对脚板',r,plate) for r in solids['螺栓'][i*4:i*4+4]]:
     for point in U[:len(U)//2]:joint(label,point,closepoint(L,point))
    q=post[4:].mean(0);u=solids['底梁']+solids['连接臂']
    options=[closepoint(r[::-1],q) for r in u]
    joint('柱顶对梁',q,min(options,key=lambda x:np.linalg.norm(x-q)))
   for r in solids['连接臂']:
    # Lower faces of the connector and beam are coplanar and overlap at the seat.
    beam=solids['底梁'][0]
    u=min(r[:4],key=lambda x:np.linalg.norm(x-closepoint(beam[::-1],x)))
    joint('连接臂对梁',u,closepoint(beam[::-1],u))
   for x in p[p[:,2]<p[:,2].min()+.001]:
    joint('牌底对梁',x,min([closepoint(r,x) for r in solids['底梁']],key=lambda q:np.linalg.norm(q-x)))
   for n in N['obs'].get(key,[]):assert not tree(obj).overlap(tree(s.objects[n])),(key,n)
 if 'mount' in t:
  tris=arr(s.objects[a['obj']].data.loop_triangles,'vertices',3,'i');tri=tris[np.isin(tris[:,0],a['ids'])]
  assert tree(s.objects[t['mount']]).overlap(BVHTree.FromPolygons(v.tolist(),tri.tolist(),all_triangles=True))
  names.add(t['mount'])
 if a['kind']!='牌面':
  for i,P in enumerate(bottom(v,a)):at('底脚'+str(i+1),P,layer)
 if g and max(g)>.001:issues.append([key,max(g)])
 rows.append(dict(组=key,对象=a['obj'],类别=a['kind'],X=t['xyz'][0],Y=t['xyz'][1],原底Z=t['lo'],新底Z=p[:,2].min(),原支撑候选=t['source'],原最小净空=t['min'],原最大净空=t['max'],位移Z=delta[:,2].mean(),操作=t['action'],新增=t['structure'],现支撑='/'.join(sorted(names)),有效地脚点=len(g),新最小净空=min(g,default=''),新最大净空=max(g,default=''),状态='仅背景，地基待核' if t['check'] else '挂装相交' if 'mount' in t else '复核' if max(g,default=0)>.001 else '接地'))
for i,(key,p) in enumerate(boxes):
 for other,q in boxes[:i]:
  if np.max(np.abs(p[0]-q[0]))>1.5:continue
  if all(min(max(p@u),max(q@u))>max(min(p@u),min(q@u)) for u in [p[1]-p[0],p[2]-p[1],q[1]-q[0],q[2]-q[1]]):issues.append([key,other,'基础重叠'])
csvout('groups.csv',rows);csvout('after_samples.csv',samples);csvout('joints.csv',joints)
stats=dict(maxxy=maxxy,maxerr=maxerr,jointmax=max(r['距离'] for r in joints),points=sum(r['净空']!='' for r in samples),joints=len(joints),issues=issues)
save('verification.json',stats)
print('CHECK',str(stats)[:600])
assert not issues and maxxy<.0001 and maxerr<.0001
