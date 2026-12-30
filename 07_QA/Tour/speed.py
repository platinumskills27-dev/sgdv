import bpy,math,os
from mathutils import Vector
from pathlib import Path
s=bpy.context.scene
r=s.render
p=bpy.context.preferences.addons['cycles'].preferences
p.compute_device_type='CUDA'
p.refresh_devices()
for d in p.devices:
 print(d.name,d.type,flush=True)
 d.use=d.type=='CUDA'
s.cycles.device='GPU'
r.engine='CYCLES'
r.use_persistent_data=True
s.cycles.samples=1
s.cycles.max_bounces=2
s.cycles.use_denoising=False
s.cycles.denoiser='OPTIX'
s.cycles.use_adaptive_sampling=False
r.resolution_percentage=100
r.image_settings.file_format='JPEG'
r.image_settings.quality=95
cam=bpy.data.objects.new('Tour',bpy.data.cameras.new('Tour'))
s.collection.objects.link(cam)
s.timeline_markers.clear()
s.camera=cam
cam.data.clip_end=15000
cam.data.lens=36
shots=[(-1249,364,10,420,180,-115,36),(-665,177,12,940,470,5,32),(1050,-2860,14,740,395,-115,38),(1048,-2245,20,1230,765,-15,34),(912,-1286,14,735,480,32,30),(798,-318,22,1190,740,155,37),(915,359,44,230,65,60,48),(-1019,316,49,255,80,125,45)]
test=os.getenv('TEST')
r.resolution_x,r.resolution_y=(640,360) if test else (1280,720)
N=80
for i,(x,y,z,rad,height,start,arc) in enumerate(shots):
 for j in range(N):
  t=j/(N-1)
  a=math.radians(start+t*arc)
  target=Vector((x,y,z))
  cam.location=target+Vector((math.cos(a)*rad,math.sin(a)*rad,height))*(1.12-.21*t)
  cam.rotation_euler=(target-cam.location).to_track_quat('-Z','Y').to_euler()
  for prop in ['location','rotation_euler']:
   cam.keyframe_insert(data_path=prop,frame=i*N+j+1)
s.frame_start=int(os.getenv('START',1))
s.frame_end=int(os.getenv('END',len(shots)*N))
s.frame_set(s.frame_start)
r.fps=20
r.use_overwrite=False
r.filepath=str(Path('07_QA/Tour/speed').resolve())+'/'
bpy.ops.render.render(animation=True)
