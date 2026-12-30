exec(open('06_Scripts/airports/ZHEC_Lateral/base.py').read())
exec(open('06_Scripts/airports/ZHEC_Lateral/ray_geometry.py').read())
data=np.load(qa/'test.npz');r=data['r'];obj=data['obj'];dist=data['dist']
objs,mats,alpha=json.load(open(qa/'scene.json'))
raw=np.memmap(out/'OT128.pcap',mode='r',dtype='u1',offset=24,shape=(900,900,880))
from collections import Counter
from bpy_extras.object_utils import world_to_camera_view
cam=bpy.data.objects.new('QA',bpy.data.cameras.new('QA'));s.collection.objects.link(cam);cam.data.lens=20;cam.matrix_world=Matrix(C);s.render.resolution_x=1280;s.render.resolution_y=720
fire=np.loadtxt(out/"fire.csv",delimiter=",",skiprows=2,usecols=(5,6))
p=Vector(xyz(W,L[:3,3]));results=[]
groups=[]
for prefix in ['VDGS_Mast_','ZHEC_Jetway/','ZHEC_Stopboard/','mast','EHU ','Ramp','ZHEC_Terminal/','Box/','parkingsign/']:
 choices=[(np.sum((obj==i)&(dist<230)&(dist>=.3)),i) for i,name in enumerate(objs) if name.startswith(prefix)]
 if choices and max(choices)[0]:
  i=max(choices)[1];groups.append((objs[i],(obj==i)&(dist<230)&(dist>=.3)))
for k in [0,150,450,899]:
 move(k);bpy.context.view_layer.update()
 front=np.load(qa/f'moving_hit_{k}.npy')
 assert front.shape==dist.shape and not np.isnan(front).any()
 d=raw[k,:,70:842].copy().reshape(-1,386)[:,2:].reshape(-1,3)[:,:2].copy().view('<u2').ravel()*.004
 for name,mask in groups+[(a.name,d<dist-.25)]:
  ix=np.where(mask&(d>.3)&(d<230)&((name==a.name)|(np.abs(d-dist)<.2)))[0]
  if not len(ix):continue
  for i in rng.choice(ix,min(24,len(ix)),replace=False):
   g=Vector(W[:3,:3]@r[i]);hit,v,n,idx,o,m=s.ray_cast(dg,p,g,distance=230)
   # Keep the original stratified sample, including occluded marking rays.
   # Compare geometric first hits at firing time, before adding range noise.
   expected=a.name if front[i]<dist[i] else objs[obj[i]]
   assert front[i]<dist[i] or obj[i]>=0
   if expected!=name:print('occlusion',k,i,name,expected,float(front[i]),float(dist[i]))
   if expected==a.name:
    pose=beam_pose(frames,fire,k,int(i))
    src,direction=local_ray(L[:3,3],r[i],pose)
    hit,pt,n,idx=a.evaluated_get(dg).ray_cast(Vector(src),Vector(direction),distance=230)
    o=a
    distance=(pt-Vector(src)).length if hit else None
   else:
    distance=(v-p).length if hit else None
   target=p+float(d[i])*g
   pix=pixel(np.linalg.inv(W)[:3,:3]@(np.array(target)-W[:3,3]))
   cn,cd=ray(C[:3,3],target+g*.15)
   results.append([k,int(i),expected,o.name if hit else '-',round(d[i],4),round(distance,4) if hit else None,round(d[i]-distance,4) if hit else None,round(pix[0],1),round(pix[1],1),cn,cd])
with open(qa/'rays.csv','w') as f:
 w=csv.writer(f);w.writerow(['frame','beam','expected','blender','decoded_m','blender_m','error_m','u','v','camera_first','camera_depth_m']);w.writerows(results)
print(Counter((x[2],x[3]) for x in results))
for name in set(x[2] for x in results):
 err=[abs(x[6]) for x in results if x[2]==name and x[3]==name and x[6] is not None]
 if err:print(name,len(err),np.percentile(err,[50,95,100]))
print('max drift',max(abs(x['lateral_m']) for x in frames if x['stand_pose'][0]<meta.get('straight_entry_m',95)),'mount',L[:3,3])
