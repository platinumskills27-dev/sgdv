import bpy,numpy as np,csv
s=bpy.context.scene
rows=list(csv.reader(open('07_QA/Ubuntu/fleet.csv')))[1:]
stands={r[2][1:]:s.objects[r[1]] for r in rows}
o=s.objects['GE05'];g=o.data
def ar(seq,att,n,t='f'):
 a=np.empty(len(seq)*n,t);seq.foreach_get(att,a);return a.reshape(-1,n)
verts=ar(g.vertices,'co',3)@np.array(o.matrix_world)[:3,:3].T+np.array(o.matrix_world)[:3,3]
uv=ar(g.uv_layers.active.data,'uv',2).reshape(-1,3,2)
ix=ar(g.loops,'vertex_index',1,'i').reshape(-1,3)
cent=verts[ix].mean(1)
for k in '518 403 408 521 531 515 528 335 512 507 401 529 336 331 513 308 210'.split():
 a=stands[k];m=np.array(a.matrix_world.inverted());v=(cent-np.array(a.location))@m[:3,:3].T
 print(k,a['bar'],[(round(v[i,0],1),round(v[i,1],1),round(float(uv[i,:,0].min()),4),round(float(uv[i,:,0].max()),4)) for i in np.where((abs(v[:,0])<13)&(v[:,1]>1.95)&(v[:,1]<4)&(uv[:,:,0].min(1)>.78))[0]])
