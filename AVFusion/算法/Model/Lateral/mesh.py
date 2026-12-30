"""Export read-only training asset geometry from the two source libraries."""
import bpy,csv,os,numpy as np,json
from pathlib import Path
folder=Path(os.environ['WORK'])
spec=json.loads((folder/'manifest.json').read_bytes())
lib=Path(os.environ['ROOT']).parent/'DataGen/06_Scripts/airports'
donors={r['机型']:r['资产对象'] for r in csv.DictReader((lib/'ZHEC_Lateral/distribution.csv').open(encoding='utf-8-sig'))}
with bpy.data.libraries.load(str(lib/'ZHEC1200/aircraft.blend'),link=False) as (src,dst):
    dst.objects=[donors[k] for k in spec['classes'] if donors[k].startswith('TRAIN_')]
for name in spec['classes']:
    obj=bpy.data.objects[donors[name]]
    assert obj['type']==name
    mesh=obj.data
    mesh.calc_loop_triangles()
    v=np.empty(len(mesh.vertices)*3,'f')
    f=np.empty(len(mesh.loop_triangles)*3,'i')
    m=np.empty(len(mesh.loop_triangles),'i')
    mesh.vertices.foreach_get('co',v)
    mesh.loop_triangles.foreach_get('vertices',f)
    mesh.loop_triangles.foreach_get('material_index',m)
    names=[x.name if x else '-' for x in mesh.materials]
    print(name,donors[name],len(v)//3,names[:10],np.round(v.reshape(-1,3).min(0),3))
    np.savez(folder/(name+'.npz'),v=v.reshape(-1,3),f=f.reshape(-1,3),m=m,names=names,donor=donors[name])
