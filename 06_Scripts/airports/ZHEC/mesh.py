import bpy,json,os
from pathlib import Path
s=bpy.context.scene
assert s['ICAO']=='ZHEC'
d=Path(os.environ['W'])
meshes={};objs=[]
for o in s.objects:
 if o.type!='MESH' or not o.name.startswith('parkingsign/'):continue
 g=o.data;im=next(n.image for n in g.materials[0].node_tree.nodes if n.type=='TEX_IMAGE')
 objs.append([o.name,g.name,*o.location,o.rotation_euler.z])
 if g.name in meshes:continue
 (d/im.name).write_bytes(im.packed_file.data)
 meshes[g.name]=[im.name,[list(v.co) for v in g.vertices],[[list(t.vertices),[list(g.uv_layers.active.data[l].uv) for l in t.loops]] for t in g.loop_triangles]]
(d/'mesh.json').write_text(json.dumps([objs,meshes]))
for o in s.objects:
 if o.name.startswith('EHU 10'):print(o.name,[tuple(round(x,2) for x in o.bound_box[i]) for i in [0,6]],o.scale[:])
