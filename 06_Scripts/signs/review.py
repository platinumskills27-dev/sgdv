from pathlib import Path
exec(Path(__file__).with_name('common.py').read_text())
targetdir=images/'review'
targetdir.mkdir(exist_ok=True)
views={}
for name,(p,u) in load('review.json').items():
 x,y,z=p
 if name.startswith('Light'):views[name]=((x+2.4,y-4,1.0),(x,y,.42),34)
 else:views[name]=((x+12*u[1]+u[0]*2,y-12*u[0]+u[1]*2,1.7),(x,y,z*.61),32)
phase=os.getenv('PHASE','before')
if phase=='after':
 for row in csv.DictReader((qa/'neighbors.csv').open(encoding='utf-8-sig')):
  if row['分类'] in ['12','13'] and row['最小净空'] and float(row['最小净空'])<-.03:
   name=row['物体'];p=verts(s.objects[name]);c=center(p)
   u=np.linalg.eigh(np.cov(p[:,:2].T))[1][:,0]
   views[name.replace(' #','_')]=((*(c[:2]+u*13),1.25),(*c[:2],.9),33)

assert Path(bpy.data.filepath)==work/entry
s.timeline_markers.clear()
r=s.render;r.engine='CYCLES';r.resolution_percentage=100;r.resolution_x=640;r.resolution_y=480
r.image_settings.file_format='PNG';r.use_persistent_data=True
r.use_border=False;r.use_sequencer=False;r.use_compositing=False
s.cycles.samples=3;s.cycles.use_denoising=True;s.cycles.max_bounces=2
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
 r.filepath=str(targetdir/(name+'_'+phase+'.png'))
 assert not Path(r.filepath).exists()
 bpy.ops.render.render(write_still=True)
