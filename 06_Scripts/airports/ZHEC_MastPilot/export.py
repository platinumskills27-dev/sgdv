exec(open('06_Scripts/airports/ZHEC_MastPilot/base.py').read())
(qa/"params.json").write_text(json.dumps(meta))
qa.mkdir(exist_ok=True,parents=True)
mats=[];alphas={};objs=[];vs=[];fs=[];ms=[];oset=[];uvs=[];off=0
inv=np.linalg.inv(W);origin=L[:3,3]
for inst in dg.object_instances:
 o=inst.object
 if o.type!='MESH' or o.hide_render:continue
 M=inv@np.array(inst.matrix_world)
 b=np.array(o.bound_box)@M[:3,:3].T+M[:3,3]-origin
 if (b.min(0)>235).any() or (b.max(0)<-235).any():continue
 g=o.data;v,f=mesh(o)
 if not len(f):continue
 idx=array(g.loop_triangles,'material_index',1,'i').ravel()
 if o.original==a:
  np.savez(qa/'moving.npz',v=v,f=f,rho=np.array([.73,.51,.14,.4,.08,.56],'f')[np.minimum(idx,5)]);continue
 v=v@M[:3,:3].T+M[:3,3]
 sel=((v[f].min(1)<origin+235)&(v[f].max(1)>origin-235)).all(1)
 if not sel.any():continue
 f=f[sel];idx=idx[sel];uv=np.zeros((len(f),3,2),'f')
 if g.uv_layers.active:
  uv=array(g.uv_layers.active.data,'uv',2)[array(g.loop_triangles,'loops',3,'i')[sel]]
 mapping=[]
 for mat in g.materials:
  key=mat.name if mat else 'default'
  if key not in mats:
   mats.append(key)
   if mat and mat.use_nodes:
    for link in mat.node_tree.links:
     if link.to_socket.name=='Alpha' and link.from_node.type=='TEX_IMAGE':
      im=link.from_node.image
      if not im:continue
      w,h=im.size;arr=np.empty(w*h*4,'f');im.pixels.foreach_get(arr)
      alpha=(arr.reshape(h,w,4)[:,:,3]*255).astype('u1')
      if alpha.min()<128:
       alphas[key]=len(mats)-1;np.save(qa/f'alpha{len(mats)-1}.npy',alpha)
      del arr
  mapping.append(mats.index(key))
 if not mapping:
  if 'default' not in mats:mats.append('default')
  mapping=[mats.index('default')]
 objs.append(o.name);oset.append(np.full(len(f),len(objs)-1,'i'));vs.append(v.astype('f'));fs.append(f+off);off+=len(v);ms.append(np.array(mapping,'i')[np.minimum(idx,len(mapping)-1)]);uvs.append(uv)
np.savez(qa/'fixed.npz',v=np.vstack(vs),f=np.vstack(fs),uv=np.vstack(uvs),mat=np.concatenate(ms),obj=np.concatenate(oset))
json.dump([objs,mats,alphas],open(qa/'scene.json','w'))
print('geometry',len(objs),len(mats),len(alphas),sum(map(len,fs)),flush=True)
for k in [0,180,450,899]:
 move(k);bpy.context.view_layer.update()
 print(k,ray(xyz(W,origin),xyz(W,[0,0,2])))
