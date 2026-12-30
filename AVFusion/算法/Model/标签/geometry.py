"""Geometry in aircraft-local Blender coordinates. The nose points along -X."""
from pathlib import Path
import json,sys,hashlib
import numpy as np
from scipy.spatial import ConvexHull
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

def bounds(v):
    return dict(center=((v.min(0)+v.max(0))*.5).tolist(),size=np.ptp(v,axis=0).tolist())

def aircraft(v):
    box=bounds(v)
    nose=v[v[:,0]<v[:,0].min()+.04]
    if len(nose)==0 or abs(np.median(nose[:,1]))>1.5: raise ValueError('nose')
    anchor=[float(v[:,0].min()),0.,float(np.median(nose[:,2]))]
    if not (v[:,0].min()<-2 and v[:,0].max()>20 and np.ptp(v[:,1])>20 and v[:,2].min()>-.1): raise ValueError(box)
    return dict(body=box,nose=anchor,geometry_id=hashlib.sha256(v.tobytes()).hexdigest())

def wheels(v,f,mat,names):
    tri=f[np.isin(mat,np.flatnonzero(names=='Rubber'))]
    mid=v[tri].mean(1)
    tri=tri[(np.abs(mid[:,0])<1.5)&(np.abs(mid[:,1])<1.5)&(mid[:,2]<1.8)]
    # Rubber can also be assigned to metal spanning both wheels. Retain only
    # connected components reaching the road. Flag joined wheels explicitly.
    ix,faces=np.unique(tri.ravel(),return_inverse=True)
    faces=faces.reshape(-1,3)
    edges=np.stack([faces,np.roll(faces,1,axis=1)]).reshape(2,-1)
    graph=coo_matrix((np.ones(edges.shape[1]),tuple(edges)),shape=(len(ix),len(ix)))
    _,labels=connected_components(graph,directed=False)
    contact_ids=np.unique(labels[v[ix,2]<.025])
    tire=v[ix[np.isin(labels,contact_ids)]]
    joined=any(np.ptp(v[ix[labels==i],1])>.8 for i in contact_ids)
    box=bounds(tire)
    if not .5<box['size'][0]<1.7 or abs(tire[:,2].min())>.05: raise ValueError(box)
    centers=[]
    for sign in (-1,1):
        side=tire[tire[:,1]*sign>.10]
        a=side[:,[0,2]].astype(float)
        # Fit the outer tire contour using the support in each angular sector.
        center=(a.min(0)+a.max(0))*.5
        theta=np.arange(72)*np.pi/36
        outer=a[(a@np.stack([np.cos(theta),np.sin(theta)])).argmax(0)]
        for _ in range(6):
            d=outer-center
            r=np.linalg.norm(d,axis=1)
            weights=np.minimum(1,.015/(np.abs(r-np.median(r))+1e-8))
            J=np.c_[d/r[:,None],np.ones(len(r))]
            center+=np.linalg.lstsq(J*weights[:,None],(r-np.median(r))*weights,rcond=None)[0][:2]
        centers.append([float(center[0]),float((side[:,1].min()+side[:,1].max())*.5),float(center[1])])
    axle=np.mean(centers,axis=0)
    return dict(gear=box,centers=centers,axle=axle.tolist(),projection_nominal=[float(axle[0]),float(axle[1]),0.],
                joined=bool(joined),geometry_review=bool(joined or np.linalg.norm(axle[:2])>.03 or np.linalg.norm(np.diff(np.array(centers)[:,[0,2]],axis=0))>.03))


if __name__=='__main__':
    folder=Path(sys.argv[1])
    result={}
    for path in sorted(folder.glob('*.npz')):
        with np.load(path) as mesh:
            v=mesh['v']
            item=aircraft(v)
            if 'tires' in sys.argv: item.update(wheels(v,mesh['f'],mesh['m'],mesh['materials']))
            item['hull']=v[ConvexHull(v).vertices].tolist()
            result[path.stem]=item
            if '_1_G' in path.name: print(path.stem,np.round(item['body']['size'],2),np.round(item['nose'],2),np.round(item.get('axle',[]),3),item.get('geometry_review'))
    assert len(result)==39
    print('unique vertex digests',len({m['geometry_id'] for m in result.values()}))
    (folder/'geometry.json').write_text(json.dumps(result))
