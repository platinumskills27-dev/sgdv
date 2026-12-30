"""Offline, near-frontal contour check. Never use a missing wing to infer a short span."""
from pathlib import Path
from collections import deque
import json
import numpy as np
import cv2

LIBRARY = json.loads(Path(__file__).with_suffix('.json').read_text())


def measure(cloud, gear, heading):
    theta = np.deg2rad((heading % 360)-180)
    if abs(theta) > np.deg2rad(12):
        return None
    c,s = np.cos(theta), np.sin(theta)
    local = (cloud[:,:2]-np.asarray(gear[:2])) @ np.array([[c,-s],[s,c]])
    x,y = local.T
    z = cloud[:,2]
    # Exclude low ground traffic and foreground stairs from the wing search.
    body = (abs(y)<4.5)&(x>-13)&(x<79)&(z>2)&(z<26)
    nose = body & (x<0) & (z<9)
    if nose.sum()<60:
        return None
    wing = (x>8)&(x<57)&(abs(y)>4.5)&(abs(y)<45)&(z>2.8)&(z<12)
    tips,engines = [],[]
    for side in (-1,1):
        yy = side*y
        hit = wing & (yy>0)
        if hit.sum()<40:
            return None
        # Reject isolated outliers. Require adjacent support from inboard to tip.
        hist = np.bincount(yy[hit].astype(int),minlength=46)
        bins = np.flatnonzero(hist>=3)
        if not len(bins) or bins[-1]<14 or (hist[6:bins[-1]]>0).mean()<.88:
            return None
        outer = hit & (yy>=bins[-1]-1)&(yy<bins[-1]+2)
        end = np.percentile(yy[outer],98)
        edge = outer & (yy>end-.65)
        if edge.sum()<4:
            return None
        tips.append([np.median(x[edge]),side*end,np.median(z[edge])])
        # The lower front arc of each nacelle is distinct from the swept wing.
        arc = (x>6)&(x<36)&(yy>4)&(yy<16)&(z>.85)&(z<2.9)
        if arc.sum()>=40:
            front = np.percentile(x[arc],2)
            rim = arc & (x<front+1.)
            if rim.sum()>=25:
                lo,hi = np.percentile(yy[rim],[1,99])
                if 1.1<hi-lo<5:
                    engines.append(side*(lo+hi)*.5)
    a,b = np.array(tips)
    if abs(a[1]+b[1])>4 or abs(a[0]-b[0])>5 or abs(a[2]-b[2])>2:
        return None
    span = np.linalg.norm((a-b)[:2])
    # Length is only a lower bound: tail returns are often occluded.
    use = body | (wing & (abs(y)<span/2+2)) | ((x>7)&(x<45)&(abs(y)<17)&(z>1)&(z<3))
    length = np.percentile(x[use],99.95)-np.percentile(x[nose],.5)
    if length<.5*span or length>1.65*span:
        return None
    return dict(span_m=float(span),visible_length_m=float(length),
                nacelle_spacing_m=float(engines[1]-engines[0]) if len(engines)==2 else None), cloud[use]


def project_roi(points,cal):
    T=np.array(cal['T_camera_from_stand'])
    q=points@T[:3,:3].T+T[:3,3]
    camera=cal['camera']
    if q[:,2].min()<=0:
        return None
    uv=cv2.projectPoints(q,np.zeros(3),np.zeros(3),np.asarray(camera['K']),
                         np.asarray(camera['distortion']))[0].reshape(-1,2)
    lo,hi=np.percentile(uv,[.02,99.98],axis=0)
    margin=(hi-lo)*[.09,.25]
    wh=np.asarray(camera['image_size'])
    box=np.clip(np.r_[np.floor(lo-margin),np.ceil(hi+margin)],0,np.tile(wh,2)).astype(int)
    return box.tolist() if (box[2:]>box[:2]).all() else None


class History:
    """Use only consecutive, same-track measurements. Thresholds for pilot diagnostics."""
    def __init__(self):
        self.items = deque(maxlen=5)
        self.prev = None

    def check(self, seq, track, obs):
        if not track or not obs or self.prev != (seq-1,track):
            self.items.clear()
        self.prev = (seq,track)
        if not track or not obs:
            return None
        self.items.append(obs)
        if len(self.items)<5:
            return None
        spans = [item['span_m'] for item in self.items]
        if np.ptp(spans)>1.5:
            return None
        span = float(np.median(spans))
        length = float(np.median([item['visible_length_m'] for item in self.items]))
        candidates = [k for k,d in LIBRARY.items()
                      if abs(d['span_m']-span)<=max(2.,.05*d['span_m']) and
                      length<=d['length_m']+2.]
        visual = [k for k in candidates if 'geometry_sha256' in LIBRARY[k]]
        return dict(span_m=span,visible_length_m=length,candidates=candidates,
                    visual_classes=visual,decision='REVIEW' if visual else 'UNKNOWN')
