def stand_frame(face):
 geo=s.objects['GE05']
 t=geo.data.loop_triangles[face]
 uv=np.array([geo.data.uv_layers.active.data[i].uv[:] for i in t.loops])*[4096,-4096]+[0,4096]
 v=np.array([geo.matrix_world@geo.data.vertices[i].co for i in t.vertices])
 assert abs(uv[:,0].min()-1973)<1 and abs(uv[:,0].max()-3026)<1
 mat=np.linalg.solve(np.c_[uv,np.ones(3)],v)
 axis=mat[1]/np.linalg.norm(mat[1])
 hd=np.arctan2(axis[1],axis[0])
 start=np.array([2499.5,80.5,1])@mat
 return tr(*start,hd)
