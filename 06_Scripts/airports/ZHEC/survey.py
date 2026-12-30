import bpy,numpy as np
from mathutils import Vector
s=bpy.context.scene; dg=bpy.context.evaluated_depsgraph_get()
for n in range(101,110):
 a=next(o for o in s.objects if o.get('stand')==str(n) and o.type=='MESH')
 W=a.matrix_world
 def ray(i,j,y):
  p=W@Vector((i,y,6));g=W@Vector((j,y,6))-p
  ok,v,_,_,o,_=s.ray_cast(dg,p,g.normalized(),distance=g.length)
  return (o.name.split('/')[-1][:18],round((W.inverted()@v).x,2)) if ok else '-'
 print(n,' '.join(str(ray(-12,-155,y)) for y in [-4,-2,0,2,4]))
