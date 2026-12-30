import bpy, csv, re, hashlib, numpy as np
from collections import Counter
from pathlib import Path
root=Path(__file__).resolve().parents[1]
qa=root/'07_QA/Ubuntu'
d=bpy.data
s=bpy.context.scene
bpy.ops.file.report_missing_files()
def objects(prefix,kind):
    return {o.name:o for c in d.collections if c.name.startswith(prefix)
            for o in c.all_objects if o.type==kind}
planes=objects('04 | Fleet','MESH')
cams=objects('05 | 81 views','CAMERA')
frames={m.frame:m.camera.name for m in s.timeline_markers if m.camera and 1<=m.frame<=81}
meshes=Counter(o.data.name_full for o in planes.values())
gates={m[1] for n in planes if (m:=re.search(r'_G(\d+)$',n))}
images=[i for i in d.images if i.source=='FILE']
missing=[i.name for i in images if not i.packed_file and not Path(bpy.path.abspath(i.filepath,library=i.library)).is_file()]
lost=[i.name_full for i in d.user_map() if i.is_missing]
libs=[(l.filepath,Path(bpy.path.abspath(l.filepath)).resolve()) for l in d.libraries]
checks=[
(len(planes),81),(len(meshes),27),(set(meshes.values()),{3}),(len(gates),81),
(len(cams),81),(len(frames),81),(set(frames.values())==set(cams)=={'CAM_'+n for n in planes},True),
(any('332 OT128 + RGB' in c.name for c in d.collections),True),
(sum(bool(i.packed_file) for i in images),124),(missing,[]),(lost,[]),
(libs,[('//PEK_332_Cycles.blend',root/'05_Models/PEK_332_Cycles.blend')])]
for actual,expected in checks:
    print('OK' if actual==expected else 'FAIL',actual,'expected',expected,flush=True)
assert all(a==b for a,b in checks)
with (qa/'fleet.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f)
    w.writerow(['机型','飞机对象','机位','相机','帧号','X','Y','Z'])
    for frame,cam in sorted(frames.items()):
        o=planes[cam[4:]]
        w.writerow([o.name.split('_',1)[1].rsplit('_',2)[0],o.name,o.name.rsplit('_',1)[1],cam,frame,*o.matrix_world.translation])
r=s.render
r.engine='CYCLES'
s.cycles.device='CPU'
s.cycles.samples=4
s.cycles.use_adaptive_sampling=False
r.resolution_x,r.resolution_y,r.resolution_percentage=1152,648,100
r.image_settings.file_format='PNG'
seen=set()
for j,g in enumerate([528,335,512],1):
    s.frame_set(24+j)
    s.camera=cams[f'CAM_47_A340-300_{j}_G{g}']
    assert frames[24+j]==s.camera.name
    p=root/f'08_Exports/Ubuntu/A340-300_G{g}.png'
    r.filepath=str(p)
    bpy.ops.render.render(write_still=True)
    im=d.images.load(str(p),check_existing=False)
    assert tuple(im.size)==(1152,648)
    pixels=np.empty(len(im.pixels),dtype=np.float32)
    im.pixels.foreach_get(pixels)
    rgb=pixels.reshape(-1,4)[:,:3]
    h=hashlib.sha256(rgb.tobytes()).hexdigest()
    assert np.std(rgb,axis=0).max()>0 and h not in seen
    seen.add(h)
    print('PASS',p,tuple(im.size),h,flush=True)
    bpy.data.images.remove(im)
