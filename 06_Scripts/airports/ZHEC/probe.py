import bpy,collections,os,pathlib,json
s=bpy.context.scene
D=pathlib.Path('/tmp/zhec_work')
signs=[o for o in s.objects if o.name.startswith('parkingsign')]
seen=set()
for o in signs+[bpy.data.objects[n] for n in ['Ramp00','ZHEC_Terminal/ZHEC_Terminal.obj','Stand indicators/Stand101.obj']]:
 if o.data.name in seen:continue
 seen.add(o.data.name)
 print(o.data.name,len(o.data.vertices),[round(x,2) for x in o.dimensions],tuple(round(x,3) for x in o.location),round(o.rotation_euler.z,4))
 for m in o.data.materials:
  for n in m.node_tree.nodes:
   if n.type=='TEX_IMAGE':
    i=n.image
    print(' ',i.name,list(i.size))
    if o in signs:(D/i.name).write_bytes(i.packed_file.data)
print('signs',len(signs));print(collections.Counter(o.name.split('/')[0] for o in bpy.data.collections['04 | Indicators and markings'].objects).most_common(15))
print('mods',collections.Counter(m.type for o in s.objects for m in o.modifiers))
print('tris',sum(len(o.data.loop_triangles) for o in s.objects if o.type=='MESH'))
