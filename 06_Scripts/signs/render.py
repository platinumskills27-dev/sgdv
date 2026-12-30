from pathlib import Path
exec(Path(__file__).with_name('common.py').read_text())
views={'554_back':((420,-640,2),(439,-632,7.8),30),'W108':((-1796,1629,2),(-1798,1641,3),40),'554_front':((455,-628,1.65),(439,-636,3.7),34)}
phase=os.getenv('PHASE','before')
assert Path(bpy.data.filepath)==work/entry
s.timeline_markers.clear()
r=s.render;r.engine='CYCLES';r.resolution_percentage=100;r.resolution_x=1440;r.resolution_y=1080
r.image_settings.file_format='PNG';r.use_persistent_data=True
r.use_border=False;r.use_sequencer=False;r.use_compositing=False
s.cycles.samples=16;s.cycles.use_denoising=True;s.cycles.max_bounces=4
prefs=bpy.context.preferences.addons['cycles'].preferences
if 'CUDA' in [x[0] for x in prefs.get_device_types(bpy.context)]:
 prefs.compute_device_type='CUDA';prefs.get_devices()
 for d in prefs.devices:d.use=d.type=='CUDA'
 if any(d.use for d in prefs.devices):s.cycles.device='GPU'
cam=bpy.data.objects.new('Review',bpy.data.cameras.new('Review'))
s.collection.objects.link(cam);s.camera=cam
cam.data.clip_end=15000;cam.data.sensor_width=36
for name,(loc,target,lens) in views.items():
 if phase=='before' and name=='554_front':continue
 cam.location=loc;cam.rotation_euler=(Vector(target)-cam.location).to_track_quat('-Z','Y').to_euler()
 cam.data.lens=lens
 r.filepath=str(images/(name+'_'+phase+'.png'))
 assert not Path(r.filepath).exists()
 bpy.ops.render.render(write_still=True)
