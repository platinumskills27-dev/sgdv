"""Measure raw returns in aircraft axes, independently of class and predicted box size."""
import numpy as np


def observation(xyz, nose_anchor, yaw, axle=None):
    """yaw in radians points towards the nose. Points and optional axle are in stand axes."""
    a = np.asarray(xyz)
    if a.ndim != 2 or a.shape[1] != 3 or not np.isfinite(yaw):
        return {}
    # Anchor is only a search prior. Never reuse the predicted dimensions as observations.
    c,s = np.cos(yaw),np.sin(yaw)
    R = np.array([[-c,s],[-s,-c]])
    p = a[(a[:,2]>1.8) & (a[:,2]<28)]
    xy = (p[:,:2]-np.asarray(nose_anchor)[:2]) @ R
    x,y = xy.T
    z = p[:,2]
    keep = (x>-10)&(x<96)&(abs(y)<49)
    x,y,z = x[keep],y[keep],z[keep]
    core = (abs(y)<5)&(x<12)&(z<10)
    if core.sum()<40:
        return {}
    # Robust leading edge plus a local symmetry check.
    x0 = np.percentile(x[core],1)
    tip = core & (x<=x0+.6)
    if tip.sum()<8 or np.ptp(z[tip])<.25:
        return {}
    y0 = np.median(y[tip])
    if abs(y0)>3.5:
        return {}
    x = x-x0
    y = y-y0
    out = {}
    if axle is not None:
        ax,ay = (np.asarray(axle)[:2]-np.asarray(nose_anchor)[:2]) @ R
        if abs(ay-y0)<1.0 and 0<ax-x0<15:
            out['nose_to_nlg'] = float(ax-x0)

    # A single visible side does not establish fuselage diameter.
    def width(station, band):
        hit = (abs(x-station)<band)&(abs(y)<4.6)&(z<11)
        if hit.sum()<12:
            return None
        left,right = np.percentile(y[hit],[2,98])
        if left>=-.3 or right<=.3 or abs(left+right)>.7:
            return None
        if min((y[hit]<left+.3).sum(),(y[hit]>right-.3).sum())<2:
            return None
        return float(right-left)

    profile = [width(d,.18) for d in (1,2,4)]
    if all(v is not None for v in profile) and np.min(np.diff(profile))>-.25:
        out['profile'] = profile
    sections = [v for d in (9,10,11,12,13,14) if (v:=width(d,.45)) is not None]
    if len(sections)>=3 and np.ptp(sections)<.6:
        out['fuselage_width'] = float(np.median(sections))

    # A single return cloud cannot certify the back of a partially occluded tail.
    axis = (x>20)&(abs(y)<4.5)
    if axis.sum()>=15:
        end = np.percentile(x[axis],99)
        tail = axis & (x>end-1.5)
        if tail.sum()>=4:
            out['length_min'] = float(end)
    tips = []
    for side in (-1,1):
        yy = side*y
        wing = (x>10)&(x<65)&(yy>5)&(z>2.6)&(z<14)
        if wing.sum()<25:
            break
        bins = np.bincount(yy[wing].astype(int))
        supported = np.flatnonzero(bins>=3)
        if not len(supported) or supported[-1]<12:
            break
        # A disconnected outer cluster can be a neighbouring aircraft.
        runs = np.split(supported,np.flatnonzero(np.diff(supported)>3)+1)
        inner = next((r for r in runs if r[0]<=11 and r[-1]>=12),None)
        if inner is None:
            break
        last = inner[-1]
        if (bins[6:last]>0).mean()<.65:
            break
        edge = wing & (yy>last-.8)&(yy<last+2)
        reach = np.percentile(yy[edge],98)
        near = edge & (yy>reach-.8)
        if near.sum()<4 or np.ptp(x[near])>7:
            break
        tips.append([np.median(x[near]),side*reach,np.median(z[near])])
    if len(tips)==2:
        left,right = np.array(tips)
        if abs(left[0]-right[0])<12 and abs(left[2]-right[2])<4:
            out['span_min'] = float(right[1]-left[1])
        if abs(left[1]+right[1])<3 and abs(left[0]-right[0])<4 and abs(left[2]-right[2])<2:
            out['span'] = float(np.linalg.norm((left-right)[:2]))
    return out
