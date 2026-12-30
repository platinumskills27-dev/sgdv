exec(open('06_Scripts/fleet100/base.py').read())
data=np.load(qa/'test.npz');r=data['r'];obj=data['obj'];dist=data['dist']
objs,mats,alpha=json.load(open(qa/'scene.json'))
raw=np.memmap(out/'OT128.pcap',mode='r',dtype='u1',offset=24,shape=(900,900,880))
from collections import Counter
from bpy_extras.object_utils import world_to_camera_view
cam=bpy.data.objects.new('QA',bpy.data.cameras.new('QA'));s.collection.objects.link(cam);cam.data.lens=20;cam.matrix_world=Matrix(C);s.render.resolution_x=1280;s.render.resolution_y=720
fire=np.loadtxt(out/"fire.csv",delimiter=",",skiprows=2,usecols=(5,6))
p=Vector(xyz(W,L[:3,3]));results=[]
groups=[]
for prefix in (['JWH','Jetway','GS','VDGS_Mast_','ApronLight','GE01','GE09'] if cargo else ['JWH','Jetway','GS']):
 choices=[(np.sum((obj==i)&(dist<230)&(dist>=.3)),i) for i,name in enumerate(objs) if name.startswith(prefix)]
 if prefix=="Jetway" and not any(x[0] for x in choices):choices=[(np.sum((obj==i)&(dist<230)&(dist>=.3)),i) for i,name in enumerate(objs) if "Jetway" in name]
 if choices and max(choices)[0]:
  i=max(choices)[1];groups.append((objs[i],(obj==i)&(dist<230)&(dist>=.3)))
for k in [0,150,450,899]:
 move(k);bpy.context.view_layer.update()
 d=raw[k,:,70:842].copy().reshape(-1,386)[:,2:].reshape(-1,3)[:,:2].copy().view('<u2').ravel()*.004
 for name,mask in groups+[(a.name,d<dist-.25)]:
  ix=np.where(mask&(d>.3)&(d<230)&((name==a.name)|(np.abs(d-dist)<.2)))[0]
  if not len(ix):continue
  for i in rng.choice(ix,min(12,len(ix)),replace=False):
   g=Vector(W[:3,:3]@r[i]);hit,v,n,idx,o,m=s.ray_cast(dg,p,g,distance=230)
   if name==a.name:
    frac=(i//128)/1800+fire[i%128,(i//128)%2]*1e-5
    x,y,h=(1-frac)*np.array(frames[k]['stand_pose'])+frac*np.array(frames[k+1]['stand_pose'])
    M=Matrix(W@tr(x,y,0,h));inv=M.inverted()
    hit,v,n,idx=a.evaluated_get(dg).ray_cast(inv@p,inv.to_3x3()@g,distance=230)
    o=a;v=M@v
   target=p+float(d[i])*g
   pix=world_to_camera_view(s,cam,target)
   cn,cd=ray(C[:3,3],target+g*.15)
   results.append([k,int(i),name,o.name if hit else '-',round(d[i],4),round((v-p).length,4) if hit else None,round(d[i]-(v-p).length,4) if hit else None,round(pix.x*1280,1),round((1-pix.y)*720,1),cn,cd])
with open(qa/'rays.csv','w') as f:
 w=csv.writer(f);w.writerow(['frame','beam','expected','blender','decoded_m','blender_m','error_m','u','v','camera_first','camera_depth_m']);w.writerows(results)
print(Counter((x[2],x[3]) for x in results))
for name in set(x[2] for x in results):
 err=[abs(x[6]) for x in results if x[2]==name and x[3]==name]
 if err:print(name,len(err),np.percentile(err,[50,95,100]))
print('max drift',max(abs(x['lateral_m']) for x in frames if x['stand_pose'][0]<meta.get('straight_entry_m',95)),'mount',L[:3,3])
