"""Execute in Blender background mode. No .blend is modified."""
import bpy,json,numpy as np,sys
from pathlib import Path
root=Path(__file__).resolve().parents[3]
out=Path(sys.argv[sys.argv.index('--')+1])
out.mkdir(mode=0o700,exist_ok=True,parents=True)
assets={r['asset']:r['model'] for line in (root/'测试验证/用例/ZBAA.jsonl').open() if (r:=json.loads(line)).get('asset')}
for name in sorted(assets):
    obj=bpy.data.objects[name]
    mesh=obj.data
    def read(seq,key,n,dtype):
        arr=np.empty(len(seq)*n,dtype)
        seq.foreach_get(key,arr)
        return arr.reshape(-1,n)
    verts=read(mesh.vertices,'co',3,'f')
    triangles=read(mesh.loop_triangles,'vertices',3,'i')
    mat=read(mesh.loop_triangles,'material_index',1,'i').ravel()
    materials=[x.name if x else '' for x in mesh.materials]
    if not len(triangles) or not np.isfinite(verts).all(): raise ValueError(name)
    np.savez_compressed(out/(name+'.npz'),v=verts,f=triangles,m=mat,materials=materials)
    print('AVF',name,len(verts),len(triangles),verts.min(0),verts.max(0),materials[:7])
