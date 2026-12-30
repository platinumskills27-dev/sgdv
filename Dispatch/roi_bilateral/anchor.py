"""One bilateral transverse-paint cue. No layout, case metadata or template."""
from types import FunctionType
import cv2 as cv
import numpy as np
from algorithm.runtime import vision

def cue(evidence, H, m, b, cfg, record):
    lo, hi = cfg["search_forward_m"]
    step = cfg["grid_m"]
    q = np.arange(lo, hi, step)
    pad = round(cfg["background_offset_m"] / step)
    x = lo + np.arange(-pad, len(q) + pad)[:, None] * step
    arm = np.arange(8,29) * 0.05
    y = np.r_[-arm[::-1], arm][None, :] / np.hypot(1, m)
    uv = cv.perspectiveTransform(np.stack([x - m*y, b + m*x + y], axis=-1).astype("f"), H)
    h,w = evidence.shape[:2]
    if not np.all(np.isfinite(uv) & (uv>=0) & (uv<[w-1,h-1])):
        raise vision.MatchFailure("Double-arm cue outside full image")
    # Channel zero is the native signed yellow chroma of the median frame.
    yellow = cv.remap(evidence[:,:,0], uv, None, cv.INTER_LINEAR)
    mid = yellow[pad:-pad]
    local = mid - 0.5 * (yellow[:-2*pad] + yellow[2*pad:])
    def sides(arr):
        return np.stack([np.median(v,axis=1) for v in np.hsplit(arr,2)],axis=1)
    scores=sides(local)
    both=scores.min(axis=1)
    i=int(np.argmax(both))
    exclusion=cfg["local_peak_radius_m"]
    apart=np.abs(q-q[i]) > exclusion
    j=int(np.flatnonzero(apart)[np.argmax(both[apart])])
    color=sides(mid)[i]
    record.update(forward_m=float(q[i]), arm_contrast=scores[i].tolist(), arm_yellow=color.tolist(),
                  min_contrast=float(both[i]), runner_up=float(both[j]),runner_up_forward_m=float(q[j]),
                  uv=vision.review_pixels({"origin_px":[0,0]},H,m,b,q[i],0)[0], accepted=False)
    if i==0 or i==len(q)-1 or min(color)<=cfg["min_yellow_exclusive"] or both[i]<=cfg["min_contrast_exclusive"]:
        raise vision.MatchFailure("Weak bilateral crossbar cue")
    if both[i] <= cfg["required_peak_ratio"] * max(0.,both[j]):
        raise vision.MatchFailure("Ambiguous bilateral crossbar cue")
    record["accepted"]=True
    return float(q[i])

def solve(model, image, trace, cfg, record):
    def propose(f,H,m,b):
        original,grid=vision.stripe(f,H,m,b)
        record["original_stripe_forward_m"]=float(original)
        return cue(f,H,m,b,cfg,record),grid
    # Call the unchanged solve bytecode with a private namespace. Only the
    # initial scalar from stripe is supplied by this adapter. Its sample grid,
    # peak localization, observations, fitted transforms and gates stay native.
    src=vision.solve
    isolated=FunctionType(src.__code__,dict(src.__globals__,stripe=propose),
                          src.__name__,src.__defaults__,src.__closure__)
    isolated.__kwdefaults__=src.__kwdefaults__
    p=isolated(model,image,trace=trace)
    record["fit_delta_m"]=float(abs(p["refined_forward_m"]-record["forward_m"]))
    if record["fit_delta_m"]>cfg["max_fit_delta_m"]:
        raise vision.MatchFailure("Original fit disagrees with independent bilateral cue")
    p["independent_cue"]=record
    return p
