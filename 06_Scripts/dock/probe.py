import bpy,numpy as np,csv
from mathutils import Vector
s=bpy.context.scene
rows=list(csv.reader(open('07_QA/Ubuntu/fleet.csv')))[1:]
for row in rows:
 if not row[0].startswith(('A','B')):continue
 a=s.objects[row[1]]
 orig=a.matrix_world@Vector((0,0,6))
 d=a.matrix_world.to_3x3()@Vector((-1,0,0))
 r=[]
 for i in range(6):
  hit,p,n,idx,o,m=s.ray_cast(bpy.context.evaluated_depsgraph_get(),orig,d,distance=120)
  if not hit:break
  r.append((o.name,round((p-a.location).length)))
  orig=p+d*.2
 print(row[0],row[2],a['bar'],a['actual_label'],r[:4])
