import bpy
d=bpy.data
print([c.name for c in d.collections if '332' in c.name or c.name.startswith(('04','05'))])
for c in d.collections:
 if c.name.startswith(('04 | Fleet','05 | 81 views')):print([(o.name,o.data.name if o.data else '') for o in list(c.all_objects)[:4]])
print([(l.filepath,l.is_missing) for l in d.libraries])
print([(m.frame,m.camera.name if m.camera else '') for m in list(bpy.context.scene.timeline_markers)[:3]])
