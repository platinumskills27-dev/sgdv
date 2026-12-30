import os,json,bpy,numpy as np
from pathlib import Path
s=bpy.context.scene
z=json.loads((Path(os.environ['H'])/'work/01/gt.json').read_text())
a=s.objects[z['source']];W=np.array(z['stand_to_world']);error=0
assert s.render.fps==10 and s.frame_end==900 and s.camera.name=='Dock' and len(bpy.data.images)==218 and all(i.packed_file for i in bpy.data.images)
assert len([o for o in s.objects if o.type=='MESH'])==1660+(4 if z['role']=='cargo' else 0)
for k,f in enumerate(z['frames']):
 s.frame_set(k+1)
 x,y,h=f['stand_pose'];c,t=np.cos(h),np.sin(h)
 M=W@np.array([[c,-t,0,x],[t,c,0,y],[0,0,1,0],[0,0,0,1]])
 error=max(error,float(np.abs(np.array(a.matrix_world)-M).max()))
 L=np.array(z['lidar_to_stand'])
 assert np.linalg.norm(np.linalg.inv(L)[:3,:]@[x,y,0,1]-np.array(f['nosewheel_m']))<1e-6
assert error<0.0003
print('PASS / max matrix delta',error)
if z['role']=='cargo':
 foot=z['mast']['foot_stand_m'];inv=np.linalg.inv(W)
 for part in ['foot','pole','arm','clamp']:
  o=s.objects['VDGS_Mast_'+part]
  xyz=(inv@np.array(o.matrix_world))[:3,3]
  print(part,xyz.tolist(),list(o.dimensions))
  assert abs(xyz[1]-foot[1])<.001 and abs(xyz[0]-foot[0]-(.195 if part=='arm' else 0))<.001
  assert not o.hide_render
 assert abs(z['mount_world'][2]-6)<1e-6 and z['mast']['marking_face']==160
 t,=[v for v in z['stop_lines'] if v['target']]
 assert 'B757-200' in t['labels'].split() and t['id']==2
 assert abs((np.linalg.inv(z['stand_origin_to_world'])@np.array(a.matrix_world))[0,3]-1.304)<.0003
 print('PASS | ZHEC 307 station and sensor support')
