"""For independent evaluation only. Use the actual airport aircraft, unmodified."""
import bpy,numpy as np,sys
obj=bpy.context.scene.objects['EHU 346 | B757-200F']
def arr(src,key,n,typ):
    buf=np.empty(len(src)*n,typ)
    src.foreach_get(key,buf)
    return buf.reshape(-1,n)
m=obj.data
np.savez('/dev/shm/avfusion-p1/zhec.npz',v=arr(m.vertices,'co',3,'f'),f=arr(m.loop_triangles,'vertices',3,'i'),
         m=arr(m.loop_triangles,'material_index',1,'i').ravel(),materials=[x.name for x in m.materials])
print([x.name for x in m.materials])
