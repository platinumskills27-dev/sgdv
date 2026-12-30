"""Visibility labels at sampled RGB times using original mesh intersections."""
import bpy,sys,os,json,numpy as np
from pathlib import Path
sys.path.insert(0,str(Path.home()/'mingqi_workspace/VDGS/02_Tools/vdpk'))
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
root=Path.cwd()
geo=root/'算法/Model/派生标签/geo-v1'
paths=sorted(geo.glob('*/**/meta.json'))+sorted((root/'测试验证/用例/geo-v1').rglob('meta.json'))
def mesh(o):
    data=o.data
    v=np.empty(len(data.vertices)*3,'f');data.vertices.foreach_get('co',v)
    f=np.empty(len(data.loop_triangles)*3,'i');data.loop_triangles.foreach_get('vertices',f)
    return v.reshape(-1,3),f.reshape(-1,3)
def bvh(v,f):
    scene=EmbreeScene()
    m=TriangleMesh(scene,np.ascontiguousarray(v,'f'),np.ascontiguousarray(f,'i'))
    return scene,m
def ray(scene,origin,rays):
    return scene.run(np.ascontiguousarray(np.broadcast_to(origin,rays.shape),'f'),np.ascontiguousarray(rays,'f'),output=1)
def background():
    vs=[];fs=[];off=0;owners=[];planes=[]
    for i in bpy.context.evaluated_depsgraph_get().object_instances:
        o=i.object
        if o.type!='MESH' or o.hide_render:continue
        v,f=mesh(o)
        if not len(f): continue
        M=np.array(i.matrix_world)
        vertices=(v@M[:3,:3].T+M[:3,3]).astype('f')
        if o.get('gear') is not None:
            planes.append((o.name,vertices,f))
        else:
            vs.append(vertices);fs.append(f+off);off+=len(v)
    static=bvh(np.vstack(vs),np.vstack(fs))
    print('background',off,'planes',len(planes),flush=True)
    if len(planes)<39: raise RuntimeError('aircraft tags')
    vs=[];fs=[];off=0;names=[]
    for name,v,f in planes:
        owners.append(np.full(len(f),len(names),'i'));names.append(name)
        vs.append(v);fs.append(f+off);off+=len(v)
    return static,bvh(np.vstack(vs),np.vstack(fs)),np.concatenate(owners),names
def pose_camera(d):
    inv=np.linalg.inv(d['T_camera_from_stand'])
    W=d['T_world_from_stand']
    K=d['K']
    y,x=np.mgrid[2:720:4,2:1280:4]
    dirs=np.c_[x.ravel(),y.ravel(),np.ones(x.size)]@np.linalg.inv(K).T@inv[:3,:3].T
    origin=inv[:3,3]
    return origin,dirs,origin@W[:3,:3].T+W[:3,3],dirs@W[:3,:3].T
def render(path):
    meta=json.loads(path.read_text())
    d=dict(np.load(path.parent/'labels.npz'))
    origin,dirs,wo,wd=pose_camera(d)
    depth=ray(static[0],wo,wd)['tfar']
    parked=ray(planes[0],wo,wd)
    exclude=[meta['asset']]
    if meta['schedule'] and 'relocated' in meta['schedule']:exclude.append(meta['schedule']['relocated'])
    ids=parked['primID']
    use=(ids>=0)&~np.isin(owners[ids], [names.index(x) for x in exclude])
    depth[use]=np.minimum(depth[use],parked['tfar'][use])
    meshpath=geo/'meshes'/(meta['asset']+'.npz')
    obj=np.load(meshpath)
    v,f,mat=obj['v'],obj['f'],obj['m']
    scene,holder=bvh(v,f)
    grid=np.arange(0,900,30)
    boxes=[];fractions=[];tires=[]
    for k in grid:
        a,b,c,e=d['clipped_projection'][k]
        xs=np.arange(max(0,int(a/4)-1),min(320,int(c/4)+2))
        ys=np.arange(max(0,int(b/4)-1),min(180,int(e/4)+2))
        ix=(ys[:,None]*320+xs).ravel()
        R=d['rotation'][k]
        if not len(ix):
            fractions.append(0.); boxes.append([0]*4); tires.append([0,0]); continue
        obs=ray(scene,(origin-d['frame_translation'][k])@R,dirs[ix]@R)
        hit=obs['primID']>=0
        vis=hit&(obs['tfar']<depth[ix])
        fractions.append(float(vis.sum()/max(1,hit.sum())))
        sel=ix[vis]
        if len(sel):
            y,x=np.divmod(sel,320)
            boxes.append([4*x.min(),4*y.min(),4*(x.max()+1),4*(y.max()+1)])
        else: boxes.append([0]*4)
        faces=obs['primID'][vis]
        q=v[f[faces[mat[faces]==4]]].mean(1)
        tires.append([int(((np.abs(q[:,0])<1.3)&(q[:,2]<1.4)&(q[:,1]*side>.1)).sum()) for side in (-1,1)])
    target=path.parent/'visibility.npz'
    with target.with_suffix('.tmp').open('wb') as fp:
        np.savez_compressed(fp,frame=grid,visible_xyxy=boxes,visible_fraction=fractions,rubber_pixels_lr=tires,grid_px=4)
    target.with_suffix('.tmp').replace(target)
    return sum(np.array(fractions)>.3)
static,planes,owners,names=background()
print('CASES',len(paths),flush=True)
for i,path in enumerate(paths):
    if (path.parent/'visibility.npz').exists(): continue
    n=render(path)
    if i%10==0 or i==len(paths)-1: print('done',i+1,path,n,flush=True)
