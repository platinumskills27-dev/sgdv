import bpy
seen=set()
for c in bpy.data.collections:
 if not c.name.startswith('04 | Fleet'):continue
 for o in c.all_objects:
  if o.type!='MESH' or o.data in seen:continue
  seen.add(o.data)
  ms=[slot.material for slot in o.material_slots if slot.material]
  print('MAT',o.name,len(o.data.uv_layers),len(ms),[(m.name,n.image.name if n.image else None) for m in ms if m.node_tree for n in m.node_tree.nodes if n.type=='TEX_IMAGE'],[m.name for m in ms] if 'A380' in o.name else '')
