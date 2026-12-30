exec(open('06_Scripts/fleet200/base.py').read().split('exec(open(')[0])
exec(open('06_Scripts/fleet200/stand.py').read())
im=bpy.data.images['ZBAA_GE_LINE.PNG']
a=np.empty(4096*4096*4,'f');im.pixels.foreach_get(a);r,g,b,alpha=a.reshape(4096,4096,4)[::-1,2593:2873].transpose(2,0,1)
active=np.flatnonzero(((r>.28)&(g>.12)&(b<.2)&(alpha>.5)).mean(1)>.45)
print('y',[(j[0],j[-1],np.mean(j)) for j in np.split(active,np.where(np.diff(active)>1)[0]+1) if len(j)>6])
for k,face in {'701':86901,'702':86903,'703':86905,'708':86912,'709':86913,'932':64156,'933':63754,'938':62090,'952':65468,'956':59810}.items():
 M=stand_frame(face)
 print(k,end=' ');prev=''
 for x in range(-12,-61,-1):
  p=Vector(xyz(M,[x,1,7]));hits=[]
  for j in range(10):
   ok,v,_,idx,o,_=s.ray_cast(dg,p,Vector((0,0,-1)),distance=10)
   if not ok:break
   hits.append((o.name,o.data.materials[o.data.polygons[idx].material_index].name if o.data.materials else '-'))
   p=v-Vector((0,0,.0006))
  if hits!=prev:print(x,'/'.join(v[0] for v in hits),end=' ');prev=hits
 print()
print(hits)
for o in ['GE01','GE02','GE03','GE04','GE05','GE07','GE08','GE09','GE10']:
 if o in s.objects:print(o,[m.name for m in s.objects[o].data.materials])
