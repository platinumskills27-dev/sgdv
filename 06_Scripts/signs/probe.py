import bpy,numpy as np
from collections import Counter
s=bpy.context.scene
print(s.name,s.unit_settings.system,s.unit_settings.scale_length,bpy.app.version_string,[(x.filepath,x.is_missing) for x in bpy.data.libraries])
for c in bpy.data.collections:
 if c.name.startswith('WF'):print(c.name,len(c.all_objects),list(Counter(o.name.split(' #')[0] for o in c.all_objects).items())[:20])
for o in s.objects:
 if 'JWH' in o.name or o.type=='MESH' and any('JWH' in m.name for m in o.data.materials if m):
  print(o.name,len(o.data.vertices),len(o.data.edges),len(o.data.polygons),o.data.users, list(o.modifiers),list(o.scale),[m.name for m in o.data.materials],[c.name for c in o.users_collection])
