"""Independent firing-time geometry for the Blender and triangle QA passes."""
import numpy as np

def beam_pose(frames, fire, k, i):
    azimuth, channel = divmod(i, 128)
    assert 0 <= azimuth < 1800 and 0 <= k < 900
    fraction = azimuth / 1800.0 + fire[channel, azimuth % 2] * 1e-5
    start = np.asarray(frames[k]['stand_pose'], dtype=np.float64)
    end = np.asarray(frames[min(k+1,899)]['stand_pose'], dtype=np.float64)
    return start + fraction * (end-start)

def local_ray(origin, direction, pose):
    # Only convert to Blender's float vectors AFTER removing the translation.
    x, y, heading = pose
    c, s = np.cos(heading), np.sin(heading)
    inverse = np.array([[c,s,0],[-s,c,0],[0,0,1]], dtype=np.float64)
    return inverse @ (origin - np.array([x,y,0.])), inverse @ direction

def intersections(mesh, origin, direction, limit=231.0):
    """Return ordered face IDs, metric distances and barycentric coordinates."""
    tri = mesh['v'][mesh['f']]
    d = np.asarray(direction,dtype=np.float64)
    d = d / np.linalg.norm(d)
    end = origin + limit*d
    lo,hi = np.minimum(origin,end),np.maximum(origin,end)
    ix = np.flatnonzero(np.all((tri.max(1)>=lo)&(tri.min(1)<=hi),axis=1))
    tri = tri[ix].astype(np.float64)
    e = tri[:,1]-tri[:,0]
    h = tri[:,2]-tri[:,0]
    n = np.cross(d,h)
    den = (n*e).sum(1)
    valid = np.abs(den)>1e-12
    den[~valid] = 1
    r = origin-tri[:,0]
    u = (r*n).sum(1)/den
    cross = np.cross(r,e)
    w = (cross@d)/den
    t = (cross*h).sum(1)/den
    good = valid & (u>=0) & (w>=0) & (u+w<=1) & (t>0) & (t<=limit)
    hits = np.flatnonzero(good)
    for j in hits[np.argsort(t[hits])]:
        yield int(ix[j]), float(t[j]), np.array([1-u[j]-w[j],u[j],w[j]])
