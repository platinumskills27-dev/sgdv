"""Append packed aircraft objects into Blender memory only, never a second airport."""
from pathlib import Path
def aircraft(name):
 if not name.startswith('TRAIN_'):return bpy.context.scene.objects[name]
 if name not in bpy.data.objects:
  lib=Path('06_Scripts/airports/ZHEC1200/aircraft.blend').resolve()
  with bpy.data.libraries.load(str(lib),link=False) as (src,dst):
   assert name in src.objects
   dst.objects=[name]
 obj=bpy.data.objects[name]
 assert not obj.users_collection and not obj.library and not obj.data.library
 return obj
