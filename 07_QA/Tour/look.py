import bpy,mathutils
a=[]
for o in bpy.context.scene.objects:
 if o.type!='MESH' or o.hide_render:continue
 b=list(zip(*[o.matrix_world@mathutils.Vector(v) for v in o.bound_box]))
 x,y,z=[sum(i)/8 for i in b]
 w,h,t=[max(i)-min(i) for i in b]
 if t>12 and max(w,h)>60:a.append((int(w*h),o.name,*map(round,(x,y,z,w,h,t))))
for i in sorted(a,reverse=True)[:70]:print(i)
print(bpy.context.scene.world)
