exec(open('06_Scripts/airports/ZHEC_Lateral/base.py').read())
exec(open('06_Scripts/airports/ZHEC_Lateral/ray_geometry.py').read())
R=np.load(qa/'test.npz');V=R['r'];dist=R['dist']
objs,mats,alpha=json.load(open(qa/'scene.json'))
from mathutils.interpolate import poly_3d_calc
from functools import lru_cache
@lru_cache(None)
def tex(key):
 return np.load(qa/f'alpha{alpha[key]}.npy',mmap_mode='r')
def cast(p,g):
 cursor=p;hist=[]
 for j in range(24):
  hit,v,n,idx,o,m=s.ray_cast(dg,cursor,g,distance=231)
  if not hit:break
  obj=o.evaluated_get(dg);mesh=obj.data;face=mesh.polygons[idx]
  mat=mesh.materials[face.material_index].name if mesh.materials else '-'
  value=255
  if mat in alpha and mesh.uv_layers.active:
   weights=poly_3d_calc([mesh.vertices[k].co for k in face.vertices],m.inverted()@v)
   u,w=np.array(weights)@np.array([mesh.uv_layers.active.data[k].uv for k in face.loop_indices])
   ar=tex(mat);value=int(ar[int((w%1)*ar.shape[0]),int((u%1)*ar.shape[1])])
  hist.append([o.name,mat,value,round((v-p).length,4)])
  if value>=128:break
  cursor=v+.0007*g
 return hist
p=Vector(xyz(W,L[:3,3]))
fire=np.loadtxt(out/'fire.csv',delimiter=',',skiprows=2,usecols=(5,6))
events=[]
for row in csv.DictReader(open(qa/'rays.csv')):
 if row['expected']==row['blender'] and abs(float(row['error_m']))<.15:continue
 k=int(row['frame']);i=int(row['beam']);pose=beam_pose(frames,fire,k,i)
 a.matrix_world=Matrix(W@tr(pose[0],pose[1],0,pose[2]))
 bpy.context.view_layer.update()
 hist=cast(p,Vector(W[:3,:3]@V[i]))
 reference=min(float(dist[i]),float(np.load(qa/f'moving_hit_{k}.npy',mmap_mode='r')[i]))
 print(k,i,row['expected'],reference,row['decoded_m'],hist)
 events.append([i,row['expected'],reference,row['decoded_m'],hist])
json.dump(events,open(qa/'secondary.json','w'))
