def install():
 global dy,D,terminal,mount
 H=float(L[2,3]);dy=float(L[1,3]);D=-float(L[0,3]);foot=np.array([-D-.66,dy,0.])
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
 def part(name,x,z,sizes,cylinder=False):
  if cylinder:bpy.ops.mesh.primitive_cylinder_add(vertices=32,radius=.115,depth=sizes[2])
  else:bpy.ops.mesh.primitive_cube_add(size=1)
  o=bpy.context.object;o.name='VDGS_Mast_'+name
  o.matrix_world=Matrix(W@tr(x,dy,z,0))
  if not cylinder:o.scale=sizes
  o.data.materials.append(mat)
  return o
 part('foot',foot[0],.105,(.86,.86,.27))
 part('pole',foot[0],(H+.20)/2,(1,1,H-.16),True)
 part('arm',foot[0]+.195,H-.03,(.48,.14,.1))
 part('clamp',foot[0],H-.17,(.27,.27,.09))
 bpy.context.view_layer.update()
 print('Mast base',foot.tolist(),found,'sensor',mount)
 return dict(foot_stand_m=foot.tolist(),mount_stand_m=[-D,dy,H],ground_hits=[list(f) for f in found],apron=locked['apron'],marking_face=locked['face'])
mast=install()
ground=mast['ground_hits'][0]
wall=()
back=ray(mount,xyz(W,[-D-2,dy,float(L[2,3])]))
assert back[0].startswith('VDGS_Mast_') and 0.15<back[1]<.75,back
mast['support_hit']=list(back)
print('support',back,'ground',ground)
