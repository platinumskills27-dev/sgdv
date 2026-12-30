def install():
 global dy,D,terminal,mount
 H=float(L[2,3]);dy=float(L[1,3]);D=-float(L[0,3]);foot=np.array([-D-1.20,dy,0.])
 found=[]
 for ux,uy in [(0.,0.),(.48,.48),(-.48,.48),(.48,-.48),(-.48,-.48)]:
  pt=foot+[ux,uy,0]
  ob,l=ray(xyz(W,pt+[0,0,7]),xyz(W,pt-[0,0,.35]))
  print("ground hits",ob,l)
  assert ob.startswith("Ramp") and abs(7-l)<.06,(ob,l)
  found.append((ob,l))
 mount=xyz(W,[-D,dy,H])
 terminal='ZHEC Cargo Apron 3'
 mat=bpy.data.materials.new('VDGS Galvanised steel')
 mat.use_nodes=True
 bs=mat.node_tree.nodes.get('Principled BSDF')
 bs.inputs['Base Color'].default_value=(.34,.39,.42,1);bs.inputs['Metallic'].default_value=.48
 def part(name,center,size,radius=0,rot=None,material=mat):
  if radius:bpy.ops.mesh.primitive_cylinder_add(vertices=48,radius=radius,depth=size)
  else:bpy.ops.mesh.primitive_cube_add(size=1)
  ob=bpy.context.object;ob.name='VDGS_Mast_'+name
  T0=tr(*center,0)
  if rot is not None:T0[:3,:3]=rot
  ob.matrix_world=Matrix(W@T0)
  if not radius:ob.scale=size
  ob.data.materials.append(material)
  return ob
 def rod(name,a,b,r):
  v=b-a
  part(name,(a+b)/2,np.linalg.norm(v),r,np.array(Vector(v).to_track_quat('Z','Y').to_matrix()))
 def paint(name,rgb):
  m=mat.copy();m.name=name
  m.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(*rgb,1)
  return m
 enamel=paint('Sensor enamel',(.82,.87,.9))
 dark=paint('Lens housing',(.023,.035,.045))
 P=L[:3,3];x=foot[0];h=H-.37
 part('foot',(x,dy,.105),(.86,.86,.27))
 part('pole',(x,dy,(H-.14+.18)/2),H-.14-.18,.115)
 part('cap',(x,dy,H-.14),.02,.122)
 part('clamp',(x,dy,h),(.26,.22,.19))
 part('arm',P+[-.56,0,-.37],(1.28,.14,.12))
 rod('brace',P+[-1.13,0,-1.06],P+[-.23,0,-.42],.038)
 part('plate',P+[0,0,-.3],(.16,.16,.02))
 part('post',P+[-.017,.004,-.192],.201,.032)
 # Approximate opaque components, leaving the optical scan aperture clear.
 R=L[:3,:3];cam=np.array(sensor['T_stand_from_camera'])
 part('scanner_base',P-.082*R[:,2],.054,.059,R,enamel)
 part('scanner_ring',P-.055*R[:,2],.009,.060,R,dark)
 part('scanner_lid',P+.054*R[:,2],.022,.059,R,enamel)
 part('camera',cam[:3,3]-.044*cam[:3,2],(.039,.039,.064),rot=cam[:3,:3],material=enamel)
 part('lens',cam[:3,3]-.008*cam[:3,2],.015,.016,cam[:3,:3],dark)
 rod('bridge',P+.059*R[:,2],cam[:3,3]-.045*cam[:3,2]-.020*cam[:3,1],.009)
 for i in range(4):
  part('anchor'+str(i),(x+(.29 if i%2 else -.29),dy+(.29 if i>1 else -.29),.25),.034,.026)
 bpy.context.view_layer.update()
 # Test the actual lowered beam, plus a clear horizontal line above it.
 arm_probe=xyz(W,P+[-.67,0,-.32])
 back=ray(mount,arm_probe)
 assert back[0]=='VDGS_Mast_arm' and .15<back[1]<.75,back
 horizontal=ray(mount,xyz(W,P+[-2,0,0]))
 assert horizontal[0]=='-',horizontal
 print('Mast base',foot.tolist(),found,'sensor',mount,'support',back,'horizon',horizontal)
 return dict(foot_stand_m=foot.tolist(),mount_stand_m=P.tolist(),ground_hits=[list(t) for t in found],apron=locked['apron'],marking_face=locked['face'],support_hit=list(back),arm_probe_world_m=arm_probe,horizontal_rear_2m=list(horizontal),rear_offset_m=1.20,arm_center_below_m=.37,design='low cantilever V2, simplified housings and open optical window')
mast=install()
assert -3.0 <= dy <= 3.0 and dy == sensor["mast_lateral_m"] == mast["foot_stand_m"][1]
mast["lateral_m"] = dy
ground=mast['ground_hits'][0]
wall=()
