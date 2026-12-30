from pathlib import Path
exec(Path(__file__).with_name('common.py').read_text())
import re
target=work/base
assert re.fullmatch('(_v[0-9]+)?',version)
assert target.resolve()==Path(bpy.data.filepath).resolve()==target and target.parent.parent==root/'05_Models'
assert target.stat().st_nlink==1 and not bpy.data.libraries
assert not any(o.name.startswith('SG_') for o in bpy.data.objects),'已有支架，拒绝重复操作'
assert hashlib.sha256(target.read_bytes()).hexdigest()==next(x.split()[0] for x in (qa/'source.sha256').read_text().splitlines() if x.endswith('/'+base))
coll=bpy.data.collections['WF 06 Stand signs']
M=load('mapping.json');T=load('plan.json')
assert {a['obj'] for a in M.values()}=={o.name for o in signs} and set(T)==set(M)
assert all(not o.library and not o.data.library and o.name in coll.objects and o.data.users==1 and not o.modifiers and not o.data.shape_keys for o in signs)
ground=groundtrees()
print('BASE',s.name,len(signs),sorted(ground),flush=True)
materials=[]
for name,color,metal,rough in [('Galvanized',(.34,.39,.43),.62,.39),('Concrete',(.38,.36,.32),0,.87),('Anchor',(.14,.16,.18),.72,.31)]:
 m=bpy.data.materials.new('SG | '+name);m.use_nodes=True;m.diffuse_color=(*color,1)
 shader=m.node_tree.nodes.get('Principled BSDF')
 for k,value in [('Base Color',(*color,1)),('Metallic',metal),('Roughness',rough)]:shader.inputs[k].default_value=value
 materials.append(m)
def prism(name,q,z0,z1,mat):
 i=len(V);n=len(q);assert z1>z0
 parts.append([name,i,n])
 for z in (z0,z1):V.extend((x,y,z) for x,y in q)
 F.extend([list(reversed(range(i,i+n))),list(range(i+n,i+2*n))])
 for j in range(n):
  a=i+j;b=i+(j+1)%n;F.append([a,b,b+n,a+n])
 matids.extend([mat]*(2+n))
def box(name,c,u,w,d,z0,z1,mat=0):prism(name,rectangle(c,u,w,d),z0,z1,mat)
built={};moved={}
for o in signs:
 W=verts(o);loc=arr(o.data.vertices,'co',3);changed=False
 for key,t in T.items():
  a=M[key]
  if a['obj']!=o.name:continue
  ids=a['ids'];assert np.max(np.abs(W[ids]-a['world']))<.00001,key
  if t['dz']:
   loc[ids]+=np.array(o.matrix_world.inverted().to_3x3())@[0,0,t['dz']]
   changed=True
  if not t['structure']:continue
  V=[];F=[];parts=[];matids=[];z=t['lo']+t['dz']
  if 'pad' in t:
   c,u,w,d,h=t['pad'];box('坡垫',np.array(c),np.array(u),w,d,h,z,1)
  else:
   for c,u,l in t['beams']:box('底梁',np.array(c),np.array(u),l,.132,z-.10,z)
   for pos,axis in t['legs']:
    c=np.array(pos);u=np.array(axis);w,d=t['size']
    q=rectangle(c,u,w,d);H=[surface(x,ground)[0] for x in footprint(q)]
    if t['check']:
     # A buried footing extends below the visible soil. Its load bearing horizon is unknown.
     vis=tree(s.objects['Backdrop terrain']) if 'Backdrop terrain' in s.objects else None
     ref=surface(c,{'visual':vis})[0] if vis else None
     if ref is None:ref=load('visual.json')[key]
     h=ref-.23;top=ref+.135
    else:
     assert None not in H;h=min(H)-.0002;top=max(H)+.135
    prism('基础',q,h,top,1)
    pw,pd=min(.29,w-.046),min(.32,d-.046)
    box('脚板',c,u,pw,pd,top,top+.024,2)
    for xy in rectangle(c,u,pw-.062,pd-.062):
     ang=np.arange(6)*math.pi/3
     prism('螺栓',xy+.017*np.stack([np.cos(ang),np.sin(ang)],1),top+.024,top+.049,2)
    box('立柱',c,u,.115,.115,top+.024,z-.10)
    if len(t['beams'])==1:
     a0=np.array(t['beams'][0][0]);off=(c-a0)@orth(u)
     if abs(off)>.001:box('连接臂',c-orth(u)*off/2,u,.115,abs(off)+.115,z-.10,z-.015)
  origin=np.array([*t['xyz'][:2],z]);mesh=bpy.data.meshes.new(t['structure']);mesh.from_pydata((np.array(V)-origin).tolist(),[],F)
  for m in materials:mesh.materials.append(m)
  mesh.polygons.foreach_set('material_index',np.array(matids,'i'));mesh.update()
  obj=bpy.data.objects.new(t['structure'],mesh);obj.location=origin;coll.objects.link(obj)
  obj['sign_source']=key;obj['purpose']='仿真补建';obj['review_ground']=t['check']
  built[key]=parts
 if changed:o.data.vertices.foreach_set('co',loc.ravel());o.data.update()
save('built.json',built)
bpy.context.view_layer.update()
for key,names in load('near.json')['obs'].items():
 if key in built:
  b=tree(s.objects[T[key]['structure']])
  for name in names:
   if name in s.objects:assert not b.overlap(tree(s.objects[name])),(key,name)
bpy.context.preferences.filepaths.save_version=0
print('BUILT',len(built),flush=True)
if not os.getenv('SIGNS_DRY'):
 assert bpy.ops.wm.save_as_mainfile(filepath=str(target),compress=True,relative_remap=False)=={'FINISHED'}
