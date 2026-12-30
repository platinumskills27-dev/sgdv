"""Diagnostic fit of frontal, near-straight wheel returns. Not a production measurement."""
import numpy as np

def fit(points,window,yaw):
    c,s=np.cos(yaw),np.sin(yaw)
    R=np.array([[c,-s],[s,c]])
    xy=(points[:,:2]-window)@R
    ground=(np.abs(points[:,2])<.10)&(np.linalg.norm(xy,axis=1)>1.35)
    if ground.sum()<12: return None,'ground'
    z=points[:,2]-np.median(points[ground,2])
    take=(z>.11)&(z<1.15)&(abs(xy[:,0])<1.18)&(abs(xy[:,1])<1.12)
    if take.sum()<10: return None,'sparse'
    x,y=xy[take].T
    z=z[take]
    left,right=np.percentile(y,[2,98])
    if not .38<right-left<1.9: return None,'span'
    cy=(left+right)/2
    # Axle/strut points near the centre contaminate a tire surface fit.
    dy=(y-cy)/(right-left)
    side=(abs(dy)>.14)&(abs(dy)<.55)
    if (side&(dy>0)).sum()<3 or (side&(dy<0)).sum()<3: return None,'side'
    x,z=x[side],z[side]
    if np.ptp(z)<.20: return None,'arc'
    # The circle is tangent to the road. Robustly fit the visible front arc.
    rad=np.arange(.28,.821,.01)[:,None]
    chord=2*rad*z-z*z
    candidate=x+np.sqrt(np.maximum(0,chord))
    cx=np.median(candidate,axis=1,keepdims=True)
    residual=np.abs(np.hypot(x-cx,z-rad)-rad)
    score=np.minimum(residual,.09).mean(axis=1)
    j=score.argmin()
    if score[j]>.046: return None,'fit'
    return window+R@np.array([cx[j,0],cy]),'fit_candidate'
