import numpy as np

def rotation(a):
    return np.array([[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]])

def crop(q,refl,dt,pred):
    # Local X is along the approximate inbound axis reversed, towards the tail.
    R=rotation(pred[3]+np.pi)
    center=np.array(pred[:2])+6*R[:,0]
    mask=(q[:,2]>-.14)&(q[:,2]<1.62)&(np.abs(q[:,0]-center[0])<11)&(np.abs(q[:,1]-center[1])<11)
    points=q[mask].copy()
    points[:,:2]=(points[:,:2]-center)@R
    points=np.c_[points,refl[mask]/255,dt[mask]]
    points=points[(np.abs(points[:,:2])<7.68).all(1)]
    return points.astype('f'),center,R

def bins(points):
    a=points[points[:,2]>.085]
    x,y=np.floor(a[:,:2]*25+192).astype('i').clip(0,383).T
    z=np.searchsorted([.2,.35,.5,.65,.8,1.,1.2,1.4],a[:,2])
    return np.unique(((z*384+y)*384+x).astype('i'))
