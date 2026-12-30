exec(open('06_Scripts/airports/ZHEC_MastPilot/base.py').read())
move(0)
# Draw the transmitting window only for the external installation view.
bpy.ops.mesh.primitive_cylinder_add(vertices=96,radius=.057,depth=.096)
glass=bpy.context.object;glass.matrix_world=Matrix(W@L)
mat=bpy.data.materials.new('Optical window - exterior view');mat.use_nodes=True
bs=mat.node_tree.nodes['Principled BSDF']
bs.inputs['Base Color'].default_value=(.008,.035,.046,1)
bs.inputs['Roughness'].default_value=.15
bs.inputs['Metallic'].default_value=.45
glass.data.materials.append(mat)
def pt(x):return Vector(xyz(W,L[:3,3]+np.array(x)))
s.timeline_markers.clear()
cam=bpy.data.objects.new('External',bpy.data.cameras.new('External'));s.collection.objects.link(cam);s.camera=cam
cam.location=pt([.61,2.76,.67]);target=pt([-.57,0,-.406]);cam.rotation_euler=(target-cam.location).to_track_quat('-Z','Y').to_euler()
cam.data.lens=63;cam.data.clip_start=.025;cam.data.clip_end=1500
cam.data.dof.use_dof=True;cam.data.dof.focus_distance=(target-cam.location).length;cam.data.dof.aperture_fstop=12
s.render.engine='CYCLES';s.cycles.device='CPU';s.cycles.samples=10;s.cycles.max_bounces=3;s.cycles.use_denoising=True
s.render.resolution_percentage=100;s.render.resolution_x=1400;s.render.resolution_y=960
s.render.image_settings.file_format='PNG';s.render.filepath=str(root/'support.png');s.render.use_compositing=False
bpy.ops.render.render(write_still=True)
