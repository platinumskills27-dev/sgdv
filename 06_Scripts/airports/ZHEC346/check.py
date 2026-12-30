import bpy
s=bpy.context.scene
a=s.objects['EHU 346 | B757-200F']
print(a.name,a.matrix_world,a.dimensions,a.data.uv_layers.keys(),len(a.data.loop_triangles))
for m in a.data.materials:
 print(m.name,[(n.type,n.image.name if n.type=='TEX_IMAGE' else list(n.inputs[0].default_value) if n.type=='BSDF_PRINCIPLED' else None) for n in m.node_tree.nodes])
for o in s.objects:
 if o.type=='LIGHT':print(o.name,o.data.type,o.data.energy,list(o.matrix_world.to_3x3().col[2]))
print(s.view_settings.view_transform,s.view_settings.exposure)
