exec(open('06_Scripts/pilot/base.py').read())
from mathutils.bvhtree import BVHTree
from collections import Counter
qa=Path('07_QA/Pilot518');g=np.load(qa/'fixed.npz');v,f,ids=g['v'],g['f'],g['obj'];objs=json.load(open(qa/'scene.json'))[0]
tri=v[f];sel=np.where((tri[:,:,2].max(1)>.09)&(tri[:,:,2].min(1)<25)&(tri[:,:,0].max(1)>-7)&(tri[:,:,0].min(1)<205)&(tri[:,:,1].min(1)<50)&(tri[:,:,1].max(1)>-120))[0]
tri=tri[sel];lo=tri.min(1);hi=tri.max(1)
v,f=mesh(a);plane=BVHTree.FromPolygons(v.tolist(),f.tolist(),all_triangles=True)
hits=Counter()
for k in range(0,900,5):
 x,y,h=frames[k]['stand_pose'];M=tr(x,y,0,h)
 b=np.array(a.bound_box)@M[:3,:3].T+M[:3,3]
 j=np.where(((hi>b.min(0))&(lo<b.max(0))).all(1))[0]
 if len(j):
  u=(tri[j].reshape(-1,3)-M[:3,3])@M[:3,:3]
  fixed=BVHTree.FromPolygons(u.tolist(),np.arange(len(u)).reshape(-1,3).tolist(),all_triangles=True)
  for name in set(objs[ids[sel[j[t]]]] for _,t in plane.overlap(fixed)):hits[name]+=1
print('intersections',hits)
print('paint',a.data.uv_layers.active.name,[(l.from_node.name,l.to_socket.name) for l in a.data.materials[0].node_tree.links])
