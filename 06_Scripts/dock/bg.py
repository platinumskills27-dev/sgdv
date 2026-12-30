import bpy,os,json,numpy as np
from mathutils import Matrix
from pathlib import Path
s=bpy.context.scene
for o in s.objects:
 if 'stand' in o or o.name.startswith(('JWH','Jetway','SIM Jetway')):o.hide_render=True
s.timeline_markers.clear()
cam=bpy.data.objects.new('Dock',bpy.data.cameras.new('Dock'));s.collection.objects.link(cam);s.camera=cam
cam.data.lens=20;cam.data.clip_end=12000
r=s.render;r.engine='CYCLES';r.use_persistent_data=True
p=bpy.context.preferences.addons['cycles'].preferences;p.compute_device_type='OPTIX';p.refresh_devices()
for d in p.devices:d.use=d.type=='OPTIX'
s.cycles.device='GPU';s.cycles.samples=8;s.cycles.max_bounces=3;s.cycles.use_denoising=True
r.resolution_percentage=100;r.resolution_x=1280;r.resolution_y=720;r.image_settings.file_format='PNG'
for folder in sorted(Path('08_Exports/Dock30').glob('*_*')):
 if (folder/'plate.png').exists():continue
 z=json.load(open(folder/'gt.json'));a=s.objects[z['source']]
 print('MAT',a.name,[(m.name,tuple(m.diffuse_color)) for m in a.data.materials],flush=True)
 g=a.data;idx=np.empty(len(g.loop_triangles),'i');g.loop_triangles.foreach_get('material_index',idx)
 np.save(folder/'idx.npy',idx)
 cam.matrix_world=Matrix(np.array(z['stand_to_world'])@z['lidar_to_stand']@np.linalg.inv(z['lidar_to_camera'])@np.diag([1,-1,-1,1]))
 r.filepath=str(folder.resolve()/'plate.png');bpy.ops.render.render(write_still=True)
