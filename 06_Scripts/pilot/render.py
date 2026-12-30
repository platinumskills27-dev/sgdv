exec(open('06_Scripts/pilot/base.py').read())
json.dump(meta,open(out/'gt.json','w'))
s.timeline_markers.clear()
cam=bpy.data.objects.new('Dock',bpy.data.cameras.new('Dock'));s.collection.objects.link(cam);s.camera=cam
cam.data.lens=20;cam.data.clip_end=12000
r=s.render;r.engine='CYCLES';r.use_persistent_data=True
p=bpy.context.preferences.addons['cycles'].preferences;p.compute_device_type='OPTIX';p.refresh_devices()
for d in p.devices:d.use=d.type=='OPTIX'
s.cycles.device='GPU';s.cycles.samples=8;s.cycles.max_bounces=3;s.cycles.use_denoising=True
r.resolution_percentage=100;r.resolution_x=1280;r.resolution_y=720;r.image_settings.file_format='PNG'
s.cycles.samples=4;s.cycles.use_denoising=True;s.cycles.denoiser='OPTIX'
s.cycles.use_adaptive_sampling=False
r.resolution_percentage=100;r.resolution_x=1280;r.resolution_y=720;r.image_settings.file_format='JPEG';r.image_settings.quality=97
cam.matrix_world=Matrix(C)
r.fps=10;r.fps_base=1;s.frame_start=1;s.frame_end=900
for k in range(900):
 move(k)
 for key in ('location','rotation_euler'):a.keyframe_insert(data_path=key,frame=k+1)
cache=Path('07_QA/Pilot518/frames').resolve();cache.mkdir(parents=True,exist_ok=True)
r.filepath=str(cache)+'/';r.use_overwrite=False
if os.getenv('TEST'):
 for k in [900,1,450,451]:
  s.frame_set(k);r.filepath=str(cache/f'{k:04d}.jpg');bpy.ops.render.render(write_still=True)
else:bpy.ops.render.render(animation=True)
