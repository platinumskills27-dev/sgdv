from pathlib import Path
exec(Path(__file__).with_name('common.py').read_text())
phase=os.getenv('PHASE','before')
assert Path(bpy.data.filepath)==work/entry
libs={i.filepath:str(Path(bpy.path.abspath(i.filepath)).resolve()) for i in bpy.data.libraries}
assert libs=={'//'+base:str(work/base)}
bpy.ops.file.report_missing_files()
d=bpy.data
def fingerprint(o):
 mesh=o.data;h=hashlib.sha256()
 if not o.name.startswith('JWH'):h.update(arr(mesh.vertices,'co',3).tobytes())
 h.update(arr(mesh.loops,'vertex_index',1,'i').tobytes())
 h.update(arr(mesh.polygons,'material_index',1,'i').tobytes())
 for uv in mesh.uv_layers:h.update(arr(uv.data,'uv',2).tobytes())
 return [h.hexdigest(),[m.name if m else None for m in mesh.materials]]
st=dict(version=bpy.app.version_string,units=[s.unit_settings.system,s.unit_settings.scale_length],libs=libs,
 fleet={o.name:o.name.rsplit('_',1)[-1] for c in d.collections if c.name.startswith('04 | Fleet') for o in c.all_objects if o.type=='MESH'},
 cameras={o.name:[o.data.lens,o.data.sensor_width,o.data.clip_start,o.data.clip_end] for o in s.objects if o.type=='CAMERA'},
 matrices={o.name:np.array(o.matrix_world).tolist() for o in s.objects if not o.name.startswith('SG_')},
 markers=sorted((m.name,m.frame,m.camera.name if m.camera else '') for m in s.timeline_markers),
 missing=sorted([i.name_full for i in d.user_map() if i.is_missing]+[i.name for i in d.images if i.source=='FILE' and not i.packed_file and not Path(bpy.path.abspath(i.filepath,library=i.library)).is_file()]),
 meshes={o.data.name_full:fingerprint(o) for o in {o.data:o for o in s.objects if o.type=='MESH' and not o.name.startswith('SG_')}.values()},
 packed=sum(bool(i.packed_file) for i in d.images if i.source=='FILE'))
save('state_'+phase+'.json',st)
print('state',len(st['fleet']),len(st['cameras']),len(st['markers']),st['missing'],st['libs'])
if phase=='after':
 pre=load('state_before.json');post=load('state_after.json')
 for k in pre:
  if pre[k]!=post[k]:print('DIFF',k)
 assert pre==post
