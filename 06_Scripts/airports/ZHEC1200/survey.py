import bpy,numpy as np
s=bpy.context.scene
for model in ['B757-200F','A320-200','A320neo','B737-800','A330-300']:
 a=next(o for o in s.objects if o.get('type')==model)
 print(a.name, list(a.data.uv_layers.keys()),len(a.data.materials),np.round(np.array(a.bound_box).min(axis=0),3),np.round(np.array(a.bound_box).max(axis=0),3), [(m.name,[t.image.name for t in m.node_tree.nodes if t.type=='TEX_IMAGE']) for m in a.data.materials])
for i in range(318,348):
 a=next((o for o in s.objects if o.get('stand')==str(i) and o.name.startswith('EHU ')),None)
 if not a:continue
 print(i,round(min((np.linalg.norm(np.array(a.location)-np.array(o.location)) for o in s.objects if 'jetway' in o.name.lower()),default=10000)),a.name)
