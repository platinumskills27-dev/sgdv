"""Independent ground fit in a local stand-parallel XY frame."""
import numpy as np

def plane(points,xy):
    radius=np.linalg.norm(points[:,:2]-xy,axis=1)
    near=points[(radius>1.2)&(radius<4.5)&(abs(points[:,2])<.14),:3].astype(float)
    if len(near)<12: return None
    A=np.c_[near[:,:2]-xy,np.ones(len(near))]
    mask=np.ones(len(near),bool)
    for _ in range(3):
        if mask.sum()<12 or np.linalg.cond(A[mask])>30:return None
        coeff=np.linalg.lstsq(A[mask],near[mask,2],rcond=None)[0]
        delta=near[:,2]-A@coeff
        mask=abs(delta)<.04
    if mask.sum()<12 or np.linalg.norm(coeff[:2])>.08 or np.median(abs(delta))>.025:return None
    n=np.r_[-coeff[:2],1.]
    n/=np.linalg.norm(n)
    return n,-np.dot(n,np.r_[xy,coeff[2]])

def project(x,ground):
    n,d=ground
    return x-(x@n+d)*n

def measure(points,gear,size,axle,confidence):
    record=dict(box=None,axis=None,joint=None,reason='NO_DETECTION',score=float(confidence))
    if confidence<.1:return record
    record['box']=(gear-[0,0,size[2]/2]).tolist()
    g=plane(points,gear[:2])
    if g is None:
        record['reason']='GROUND_INVALID'
        return record
    record['axis']=project(axle,g).tolist()
    q=points[:,:3]
    h=q@g[0]+g[1]
    x,y=(q[:,:2]-gear[:2]).T
    chosen=(abs(x)<size[0]*.7+.08)&(abs(y)<size[1]*.66+.05)&(h>.095)&(h<size[2]+.04)
    side=abs(y)>.12*size[1]
    good=chosen&side
    if min((good&(y<0)).sum(),(good&(y>0)).sum())<3:
        record['reason']='INSUFFICIENT_TIRE_SUPPORT'
        return record
    rad=np.clip(size[2]/2,.26,.78)
    z=h[good]
    if np.ptp(z)<.20:
        record['reason']='SHORT_ARC'
        return record
    # Front arc hypothesis. Rear-facing or unresolvable geometry is rejected.
    dx=x[good]+np.sqrt(np.maximum(0,2*rad*z-z*z))
    median=np.median(dx)
    spread=np.median(abs(dx-median))
    cy=np.mean(np.percentile(y[chosen],[3,97]))
    if spread>.06 or abs(median)>.16 or abs(cy)>.13:
        record['reason']='AMBIGUOUS_GEOMETRY'
        return record
    center=gear+np.array([median,cy,0.])
    record.update(joint=project(center,g).tolist(),reason='MEASURED',support=int(good.sum()),mad_m=float(spread))
    return record

def publish(record):
    """Use robust tire geometry as an evidence gate, not as a substitute for the learned axle."""
    if record['joint'] is None or record['axis'] is None:
        return None,record['reason']
    if np.linalg.norm(np.subtract(record['joint'][:2],record['axis'][:2]))>.20:
        return None,'AXIS_DISAGREEMENT'
    return record['axis'],'MEASURED'
