import bpy,json,numpy as np
from mathutils import Vector
from pathlib import Path
s=bpy.context.scene;dg=bpy.context.evaluated_depsgraph_get()
for f in sorted(Path('08_Exports/Dock30').glob('*/gt.json')):
 z=json.load(open(f));W=np.array(z['stand_to_world']);p=Vector((W@np.array(z['lidar_to_stand']))[:3,3]);out=set()
 for x in [0,90]:
  for y in [-10,0,10]:
   for h in [0,5,13]:
    d=Vector((W@[x,y,h,1])[:3])-p
    hit,q,n,i,o,m=s.ray_cast(dg,p,d.normalized(),distance=d.length-.3)
    if hit and o.library:out.add(o.name)
 print(f.parent.name,out)
