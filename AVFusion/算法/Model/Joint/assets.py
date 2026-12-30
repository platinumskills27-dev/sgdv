"""Read the exact referenced Blender meshes. Never save the original scene."""
import bpy,os,json,numpy as np,sys
from pathlib import Path
w=Path(os.environ['WORK'])
spec=json.loads((w/'manifest.json').read_bytes())
airport=sys.argv[-1]
assets={x['asset'] for x in spec['train'] if x['airport']==airport and not x['camera']}
for name in sorted(assets):
    mesh=bpy.data.objects[name].data
    mesh.calc_loop_triangles()
    def arr(seq,what,dtype,n):
        v=np.empty(len(seq)*n,dtype)
        seq.foreach_get(what,v)
        return v.reshape(-1,n)
    np.savez(w/'meshes'/(name+'.npz'),v=arr(mesh.vertices,'co','f',3),f=arr(mesh.loop_triangles,'vertices','i',3),
             m=arr(mesh.loop_triangles,'material_index','i',1).ravel(),names=[x.name if x else '-' for x in mesh.materials],donor=name)
    print('mesh',name,len(mesh.vertices))
