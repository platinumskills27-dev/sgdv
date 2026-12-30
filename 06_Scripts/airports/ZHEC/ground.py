import bpy,os,json
from pathlib import Path
D=Path(os.environ['W'])/'apron'
D.mkdir(exist_ok=True)
ground=[]
for o in bpy.context.scene.objects:
 if not o.name.startswith(('Ramp','Stand indicators/','parkingsign/','ZHEC_Vehicle Lines/')):continue
 g=o.data
 if not g.uv_layers.active:continue
 imgs=[]
 for mat in g.materials:
  for n in mat.node_tree.nodes:
   if n.type=='TEX_IMAGE':
    p=D/n.image.name
    imgs.append(p.name)
    if not p.exists():p.write_bytes(n.image.packed_file.data)
 if len(imgs)!=1:continue
 v=[list(o.matrix_world@a.co) for a in g.vertices]
 ground.append((o.name,imgs[0],v,[[list(t.vertices),[list(g.uv_layers.active.data[l].uv) for l in t.loops]] for t in g.loop_triangles]))
(D/'ground.json').write_text(json.dumps(ground))
print(len(ground),sum(len(g[-1]) for g in ground))
