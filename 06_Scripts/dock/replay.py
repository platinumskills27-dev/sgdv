"""Blender replay in the open fleet project. Does not save changes."""
import bpy,json,numpy as np,sys
from mathutils import Matrix
from pathlib import Path
s=bpy.context.scene
case=sys.argv[sys.argv.index('--')+1] if '--' in sys.argv else '01'
f=next(Path('08_Exports/Dock30').glob(case+'_*'))
z=json.load(open(f/'gt.json'))
W=np.array(z['stand_to_world']);L=np.array(z['lidar_to_stand'])
for o in s.objects:
 if 'stand' in o or o.name.startswith(('JWH','Jetway','SIM Jetway')):
  o.hide_render=True;o.hide_set(True)
a=s.objects[z['source']];a.hide_set(False);a.hide_render=False
s.timeline_markers.clear();s.frame_start=1;s.frame_end=900;s.render.fps=10;s.render.fps_base=1
s.render.resolution_x=1280;s.render.resolution_y=720;s.render.resolution_percentage=100
cam=bpy.data.objects.new('Dock RGB',bpy.data.cameras.new('Dock RGB'));s.collection.objects.link(cam);s.camera=cam
cam.data.lens=20;cam.data.clip_end=12000
cam.matrix_world=Matrix(W@L@np.linalg.inv(z['lidar_to_camera'])@np.diag([1,-1,-1,1]))
sensor=bpy.data.objects.new('Dock OT128',None);s.collection.objects.link(sensor);sensor.matrix_world=Matrix(W@L)
for it in z['frames']:
 x,y,h=it['stand_pose']
 a.matrix_world=Matrix(W)@Matrix.Translation((x,y,0))@Matrix.Rotation(h,4,'Z')
 for key in ('location','rotation_euler'):a.keyframe_insert(data_path=key,frame=it['frame']+1)
s.frame_set(1)
print('Replay ready',f)
