exec(open('06_Scripts/airports/ZHEC_Lateral/base.py').read())
exec(open('06_Scripts/airports/ZHEC_Lateral/ray_geometry.py').read())
V=np.load(qa/'test.npz')['r']
objs,mats,alpha=json.load(open(qa/'scene.json'))
fire=np.loadtxt(out/'fire.csv',delimiter=',',skiprows=2,usecols=(5,6))
events=json.load(open(qa/'secondary.json'))
rows=[r for r in csv.DictReader(open(qa/'rays.csv')) if not
      (r['expected']==r['blender'] and r['error_m'] and abs(float(r['error_m']))<.15)]
outcomes=[]
fixed=moving_mesh=None
for row,(i,name,dist,measurement,hist) in zip(rows,events,strict=True):
 k=int(row['frame'])
 assert (int(row['beam']),row['expected'],row['decoded_m'])==(i,name,measurement)
 if hist and hist[-1][0]==name and hist[-1][2]>=128 and abs(hist[-1][-1]-float(measurement))<.15:continue
 if fixed is None:
  fixed=dict(np.load(qa/'fixed.npz'))
  moving_mesh=dict(np.load(qa/'moving.npz'))
 p=L[:3,3];d=V[i].astype('d')
 src,direction=local_ray(p,d,beam_pose(frames,fire,k,i))
 plane=next(intersections(moving_mesh,src,direction),None)
 results=[]
 for ind,t,weights in intersections(fixed,p,d):
  if plane and plane[1]<t:break
  x,y=weights@fixed['uv'][ind]
  mat_id=int(fixed['mat'][ind]);m=mats[mat_id]
  value=255
  if m in alpha:
   ar=np.load(qa/f'alpha{mat_id}.npy',mmap_mode='r')
   value=int(ar[int((y%1)*ar.shape[0]),int((x%1)*ar.shape[1])])
  results.append([m,t,value,float(x),float(y),objs[fixed['obj'][ind]]])
  if value>=128:break
 if plane and (not results or results[-1][2]<128):
  results.append(['aircraft',plane[1],255,None,None,a.name])
 print(k,i,dist,measurement,results)
 outcomes.append([i,dist,measurement,results])
json.dump(outcomes,open(qa/'precision.json','w'))
