"""Independent full-zone yellow/black transverse marks on the OT128 plane (Trial29)."""
import hashlib
import itertools
import json

import cv2 as cv
import numpy as np

from . import joint
from .common import digest, require
from .runtime import calibrate, vision

OFFSETS = [18, 37, 56]
LIMITS = [0.10, 0.10, 0.15, 0.15]
GRID = np.arange(1000, 4001) * 0.01


def arm(image, H, m, b, side):
    q = GRID[:, None]
    lateral = (side * np.arange(8, 21) * 0.025 / np.hypot(1, m))[None,:]
    uv = cv.perspectiveTransform(np.stack((q - m*lateral, b + m*q + lateral),axis=-1).astype('f'),H)
    h,w=image.shape[:2]
    require(np.all((uv>=0)&(uv<[w-1,h-1])), "Crossbar search outside image")
    blue,green,red = cv.split(cv.remap(image,uv,None,cv.INTER_LINEAR))
    lum=(red+green)/2.
    color=np.median(lum-blue,axis=1)
    light=np.median(lum,axis=1)
    def edges(sign):
        idx = np.clip(np.arange(len(q))[:,None] + sign*np.arange(4,15)[None,:],0,len(q)-1)
        return idx[np.arange(len(idx)),np.argmin(light[idx],axis=1)]
    lo,hi=edges(-1),edges(1)
    brighter=np.maximum(light[lo],light[hi])
    score=light-brighter
    mask=(color>20)&(brighter<90)&(score>35)
    require(not (mask[:15].any() or mask[-15:].any()),"Truncated transverse paint")
    bounds=np.flatnonzero(np.diff(np.r_[False,mask,False])).reshape(-1,2)
    hits=[]
    for start,end in bounds:
        i=start+int(np.argmax(score[start:end]))
        x=float((GRID[lo[i]]+GRID[hi[i]])/2)
        hit=dict(x=x,contrast=float(score[i]),yellow=float(color[i]),
                 black_edges=[float(light[lo[i]]),float(light[hi[i]])],
                 edges_m=[float(GRID[lo[i]]),float(GRID[hi[i]])])
        if hits and abs(x-hits[-1]["x"])<=0.20:
            if hit["contrast"]>hits[-1]["contrast"]:
                hits[-1]=hit
        else:
            hits.append(hit)
    return hits


def observe(image,H,m,b,out):
    right,left=(arm(image,H,m,b,s) for s in (-1,1))
    calibrate.write_json(out/"arms.json",{"right":right,"left":left,"slope":m,"intercept":b})
    require(len(right)>0 and len(right)==len(left),"Missing or extra single-sided crossbar")
    xs=[]
    for a,b in zip(right,left,strict=True):
        require(abs(a["x"]-b["x"])<=0.05,"Crossbar arms disagree")
        xs.append((a["x"]+b["x"])/2)
    return xs


def compare(poses):
    pairs=[]
    for a,b in itertools.combinations(poses,2):
        A,B=(np.array(p["T_stand_from_lidar"]) for p in [a,b])
        angle=np.degrees(np.arccos(np.clip((np.trace(A[:3,:3]@B[:3,:3].T)-1)/2,-1.,1.)))
        stops=max(abs(x["measured_x_m"]-y["measured_x_m"]) for x,y in zip(a["stop_lines"],b["stop_lines"],strict=True))
        delta=(np.linalg.inv(A)-np.linalg.inv(B))@np.array([60,0,0,1])
        vals=[float(np.linalg.norm(A[:3,3]-B[:3,3])),float(angle),float(stops),float(np.linalg.norm(delta[:3]))]
        pairs.append({"offsets":[a["frames"][0],b["frames"][0]],"position_m":vals[0],"rotation_deg":vals[1],"stops_m":vals[2],"far_m":vals[3],"pass":bool(np.all(np.array(vals)<=LIMITS))})
    return pairs


def median_image(d,keys):
    # Rectify only the useful image region, preserving the native pixel pitch.
    ox, oy = 384, 850
    w, h = 3328, 2150
    kr = d.K.copy()
    kr[:2, 2] -= [ox, oy]
    maps = cv.initUndistortRectifyMap(d.K, d.D, None, kr, (w, h), cv.CV_16SC2)
    cap = cv.VideoCapture(str(d.video), cv.CAP_FFMPEG, [cv.CAP_PROP_N_THREADS, 4])
    require(
        cap.isOpened() and cap.get(5) == 10 and cap.get(7) == 900,
        "Expected 900 frames at 10 Hz",
    )
    hashes = []
    frames = []
    try:
        for k in keys:
            require(cap.set(1, k), "Cannot seek frame")
            got, raw = cap.read()
            require(
                got and cap.get(1) == k + 1 and raw.shape == (3000, 4096, 3),
                "Invalid source frame",
            )
            if k == keys[0]:
                first = raw.copy()
            frames.append(cv.remap(raw, *maps, cv.INTER_LINEAR))
            hashes.append(hashlib.sha256(raw).hexdigest())
    finally:
        cap.release()
    frames = np.stack(frames)
    frames.partition(2, axis=0)
    return frames[2].astype("f"), kr, hashes, first


def estimate(d, out, model, case, ground, offset):
    review=out/"review"
    review.mkdir()
    keys=[i+offset for i in joint.KEYS]
    n = np.array(ground["normal"])
    f = np.array([0.0, -1.0, 0.0])
    f -= n * np.dot(f, n)
    f /= np.linalg.norm(f)
    base = np.stack((f, np.cross(n, f), n))
    image, k, hashes, raw = median_image(d,keys)
    require(cv.imwrite(str(review / "frame.png"), raw), "Cannot save original")
    h = ground["height_m"]
    H = k @ np.column_stack(
        (d.T[:3, :3] @ base.T[:, :2], d.T[:3, 3] - h * (d.T[:3, :3] @ n))
    )
    calibrate.write_json(review/"frames.json", {"indices":keys,"sha256_raw_bgr":hashes})
    evidence = vision.evidence(image)
    m, b, pts = vision.locate(evidence, H)
    m,b=vision.refine_axis(image,H,m,b,20.)
    xs=observe(image,H,m,b,out)
    seed=xs[0]
    peaks=[{"x_m":float((v-seed)*np.hypot(1,m)), "sides":[-1,1], "cue":"yellow_black_edges"} for v in xs]
    match = vision.assess_layout(
        model["stop_lines"], peaks, vision.display_slots(model["stop_lines"], peaks)
    )
    cs = 1 / np.hypot(1, m)
    x = seed + peaks[0]["x_m"] * cs
    axis = np.array([cs, cs * m, 0.0]) @ base
    L = np.eye(4)
    L[:3, :3] = np.stack((axis, np.cross(n, axis), n))
    L[:3, 3] = -L[:3, :3] @ base.T @ np.array([x, b + x * m, -h])
    C = L @ np.linalg.inv(d.T)
    errors = np.abs(pts[:, 1] - m * pts[:, 0] - b) * cs
    supported = (errors < 0.15) & (pts[:, 0] >= x)
    require(supported.sum() >= 115, "Insufficient visual inliers")
    span = float((np.percentile(pts[supported, 0], 98) - x) / cs)
    require(span >= 15, "Insufficient visual support")
    lines = [{"id": 0, "ends": [[0, 0, 0], [span, 0, 0]]}]
    for row, p in zip(model["stop_lines"], peaks, strict=True):
        lines.append(
            {
                "id": row["id"],
                "ends": [[p["x_m"] - peaks[0]["x_m"], y, 0] for y in row["y_range_m"]],
            }
        )
    require(
        np.allclose(L[2, :3], n, rtol=0, atol=1e-7) and abs(L[2, 3] - h) < 1e-7,
        "Invalid ground transform",
    )
    # Project the measured stations with template widths into the first raw frame.
    inverse = np.linalg.inv(C)
    rotation = cv.Rodrigues(inverse[:3, :3])[0]
    for mark in lines:
        pts3 = np.array(mark["ends"], dtype=float)
        require(
            np.all((pts3 @ inverse[2, :3] + inverse[2, 3]) > 0), "Marking behind camera"
        )
        pixels = cv.projectPoints(pts3, rotation, inverse[:3, 3], d.K, d.D)[0].reshape(
            -1, 2
        )
        if mark["id"] == 0:
            center = pixels.tolist()
        a, b = np.rint(pixels).astype(int)
        cv.line(
            raw,
            tuple(a),
            tuple(b),
            (45, 245, 50) if mark["id"] else (255, 200, 0),
            6,
            cv.LINE_AA,
        )
    require(cv.imwrite(str(review / "review.png"), raw), "Cannot save overlay")
    pose = {
        "airport": case["airport"],
        "stand": model["stand"],
        "layout_id": model["layout_id"],
        "frames": keys,
        "frame_sha256": hashes,
        "T_stand_from_lidar": L.tolist(),
        "T_lidar_from_stand": np.linalg.inv(L).tolist(),
        "T_stand_from_camera": C.tolist(),
        "T_camera_from_lidar": d.T.tolist(),
        "method": "rgb_ot128_crossbars",
        "constraints": {"level_mount": False, "input_height_used": False},
        "line_support_samples": int(supported.sum()),
        "line_fit_median_abs_m": float(np.median(errors[supported])),
        "support_m": span,
        "match": match,
        "centerline_uv": center,
        "review": {
            "image_size": d.camera["image_size"],
            "frame_index": keys[0],
            "original_file": "review/frame.png",
            "file": "review/review.png",
            "transverse_extents_source": "template",
        },
        "stop_lines": [
            dict(row, measured_x_m=p["x_m"] - peaks[0]["x_m"])
            for row, p in zip(model["stop_lines"], peaks, strict=True)
        ],
    }
    return pose


def recover(d,case,parent):
    root=d/"calibration_run"
    out=root/"crossbars"
    require(parent["exit_code"]==3 and (root/"review/frames.json").is_file(),"Not a visual rejection")
    if (out/"attempt.json").exists():
        prior=json.loads((out/"attempt.json").read_bytes())
        require(prior["inputs"]==parent["inputs"] and prior["solver_sha256"]==digest(__file__),"Different recovery inputs")
        return prior
    out.mkdir()
    attempt=dict(parent,solver_sha256=digest(__file__),parent_run_id=parent["run_id"],run_id=case["replay_id"]+"-cal-2",
                 solver_method="rgb_ot128_crossbars",frame_indices=[[k+s for k in joint.KEYS] for s in OFFSETS])
    data=joint.Data(d,case)
    ground=json.loads((root/"ground.json").read_bytes())
    model=calibrate.lookup(case["stand"],airport=case["airport"])
    cv.setNumThreads(2)
    poses=[]
    failures=[]
    for offset in OFFSETS:
        folder=out/str(offset)
        folder.mkdir()
        try:
            p=estimate(data,folder,model,case,ground,offset)
            calibrate.write_json(folder/"fit.json",p)
            poses.append(p)
        except (ValueError, RuntimeError, KeyError, cv.error, OSError, IndexError, np.linalg.LinAlgError) as exc:
            failures.append(str(exc))
            calibrate.write_json(folder/"match_failed.json",getattr(exc,"diagnostics",{"reason":str(exc)}))
    if failures:
        attempt.update(reason=failures)
    else:
        pairs=compare(poses)
        calibrate.write_json(out/"pairs.json",pairs)
        if len(pairs)==3 and all(row["pass"] for row in pairs):
            attempt.update(attempt_status="solved",reason=None,exit_code=0)
        else:
            attempt.update(reason="Independent geometry disagreement")
    attempt["outputs"]={str(p.relative_to(root)):digest(p) for p in sorted(out.rglob("*")) if p.is_file()}
    calibrate.write_json(out/"attempt.json",attempt)
    return attempt
