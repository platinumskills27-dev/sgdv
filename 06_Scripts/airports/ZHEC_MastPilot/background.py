exec(open('06_Scripts/airports/ZHEC_MastPilot/base.py').read())
from bpy_extras.object_utils import world_to_camera_view
work=root/'static'/locked['model'];work.mkdir(parents=True,exist_ok=True)
# A guard band supports the exact raw lens model at the frame edges.
width,height=4352,3200;cx,cy=K[0,2]+128,K[1,2]+100
s.timeline_markers.clear()
cam=bpy.data.objects.new('fixed1200',bpy.data.cameras.new('fixed1200'));s.collection.objects.link(cam);s.camera=cam
cam.data.sensor_fit='HORIZONTAL';cam.data.sensor_width=36;cam.data.lens=36*K[0,0]/width
cam.data.shift_x=(width*.5-cx-.5)/width;cam.data.shift_y=(cy+.5-height*.5)/width;cam.data.clip_end=12000
cam.matrix_world=Matrix(C);r=s.render;r.resolution_percentage=100;r.resolution_x=width;r.resolution_y=height
r.engine='CYCLES'
p=bpy.context.preferences.addons['cycles'].preferences;p.compute_device_type='OPTIX';p.refresh_devices()
for d in p.devices:d.use=d.type=='OPTIX'
s.cycles.device='GPU';s.cycles.samples=32;s.cycles.max_bounces=4;s.cycles.use_denoising=True;s.cycles.denoiser='OPTIX'
bpy.context.view_layer.update()
o=world_to_camera_view(s,cam,Vector(W[:3,3]))
pt=[o.x*width-.5-128,(1-o.y)*height-.5-100]
print('Blender O',pt,flush=True)
assert np.max(abs(np.array(pt)-sensor['projection_test']['expected_rectified_uv_px']))<.04
# Export moving aircraft for depth-tested, per-frame geometry rendering.
g=a.data;g.calc_loop_triangles()
uv=array(g.uv_layers['Livery'].data,'uv',2)
loops=array(g.loop_triangles,'loops',3,'i').ravel()
vert=array(g.loop_triangles,'vertices',3,'i').ravel()
normal=array(g.corner_normals,'vector',3)
mats=array(g.loop_triangles,'material_index',1,'i').ravel()
colors=np.array([next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED').inputs[0].default_value[:] for m in g.materials])
tex=next(n.image for n in g.materials[0].node_tree.nodes if n.type=='TEX_IMAGE')
assert tex.packed_file
(work/'livery.png').write_bytes(tex.packed_file.data)
light=W[:3,:3].T@np.array(s.objects['West light'].matrix_world.to_3x3().col[2])
np.savez(work/'air.npz',vbo=np.column_stack([array(g.vertices,'co',3)[vert],normal[loops],uv[loops],np.repeat(mats,3)]).astype('f'),sun=light,colors=colors)
work=root/'static'/gate;work.mkdir(parents=True,exist_ok=True)
np.save(work/'sun.npy',light)
print('mesh',len(vert),light,tex.size[:],flush=True)
# Cycles computes static radiance and camera depth. The dynamic pass adds the plane and its shadow.
a.hide_render=True
r.use_compositing=True;s.view_layers[0].use_pass_z=True;s.use_nodes=True
tree=s.node_tree;tree.nodes.clear();node=tree.nodes.new('CompositorNodeRLayers')
img=tree.nodes.new('CompositorNodeComposite');tree.links.new(node.outputs['Image'],img.inputs['Image'])
z=tree.nodes.new('CompositorNodeOutputFile');z.base_path=str(work);z.format.file_format='OPEN_EXR';z.format.color_depth='32';z.format.color_mode='RGB';z.file_slots[0].path='depth'
tree.links.new(node.outputs['Depth'],z.inputs[0])
r.image_settings.file_format='PNG';r.image_settings.color_mode='RGB';r.filepath=str(work/'background.png')
bpy.ops.render.render(write_still=True)
d=bpy.data.images.load(str(next(work.glob('depth*.exr'))))
assert tuple(d.size)==(width,height)
ar=np.empty(width*height*4,'f');d.pixels.foreach_get(ar)
dep=ar.reshape(height,width,4)[::-1,:,0].copy()
print('Depth O',dep[2366,1786],np.linalg.norm(C[:3,3]-W[:3,3]),'min/max',dep.min(),dep.max())
np.save(work/'depth.npy',dep)
(work/'complete').touch()
(root/'static'/locked['model']/'complete').touch()
