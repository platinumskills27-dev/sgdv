"""Third and last optical check for Trial29. See Trial29/cal.md revision 3."""

import hashlib

import cv2 as cv
import numpy as np

from . import crossbars, joint
from . import trial_v2 as v2
from .common import digest, require
from .runtime import calibrate, vision

OFFSETS = [9, 27, 47]
Q = np.arange(1000, 4001) * 0.01


def median_raw(d, keys):
    cap = cv.VideoCapture(str(d.video), cv.CAP_FFMPEG, [cv.CAP_PROP_N_THREADS, 4])
    raw = np.empty((5, 3000, 4096, 3), np.uint8)
    hashes = []
    try:
        for i, k in enumerate(keys):
            require(cap.set(1, k), "Seek error")
            ok, frame = cap.read()
            require(
                ok and cap.get(1) == k + 1 and frame.shape == raw.shape[1:],
                "Wrong source frame",
            )
            hashes.append(hashlib.sha256(frame).hexdigest())
            raw[i] = frame
    finally:
        cap.release()
    original = raw[0].copy()
    raw.partition(2, axis=0)
    return raw[2].copy(), original, hashes


def steps(rgb, uv):
    u, v = uv.T
    require(
        np.all(np.diff(v) < 0) and np.all((uv >= 0) & (uv < [4095, 2999])),
        "Incomplete raw search",
    )
    rows = np.arange(int(np.ceil(v[-1])), int(np.floor(v[0])) + 1)
    cols = np.rint(np.interp(rows, v[::-1], u[::-1])).astype(int)
    blue, green, red = rgb[rows, cols, :].astype(float).T
    light = (green + red) / 2
    gold = light - blue
    mask = (light >= 160) & (gold >= 60)
    bounds = np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2)
    hits = []
    for i, j in bounds:
        if j - i < 2:
            continue
        require(i >= 3 and j + 3 <= len(rows), "Partial paint")
        rises = float(max(light[i : min(i + 3, j)]) - min(light[i - 3 : i]))
        falls = float(max(light[max(i, j - 3) : j]) - min(light[j : j + 3]))
        if min(rises, falls) < 35:
            continue
        center = (rows[i] + rows[j - 1]) / 2
        hits.append(
            {
                "x": float(np.interp(center, v[::-1], Q[::-1])),
                "row": float(center),
                "rise": rises,
                "fall": falls,
                "color": float(np.median(gold[i:j])),
                "extent_px": [int(rows[i]), int(rows[j - 1])],
            }
        )
    return hits


def arm(raw, d, B, m, b, side):
    hits = []
    for j in range(8, 21):
        t = side * j * 0.025 / np.hypot(1, m)
        points = np.c_[Q - t * m, b + m * Q + t, np.ones_like(Q)] @ B.T
        require(np.all(points[:, 2] > 0), "Ray behind camera")
        uv = cv.projectPoints(points, np.zeros(3), np.zeros(3), d.K, d.D)[0].reshape(
            -1, 2
        )
        for hit in steps(raw, uv):
            hits.append(dict(ray=j, **hit))
    clusters = []
    for hit in sorted(hits, key=lambda h: h["x"]):
        if not clusters or hit["x"] - clusters[-1][0]["x"] > 0.15:
            clusters.append([])
        clusters[-1].append(hit)
    result = []
    for cluster in clusters:
        n = len({h["ray"] for h in cluster})
        status = (
            "isolated"
            if n < 7
            else "accepted"
            if n >= 10 and n == len(cluster)
            else "ambiguous"
        )
        result.append(
            {
                "status": status,
                "support": n,
                "x": float(np.median([h["x"] for h in cluster])),
                "samples": cluster,
            }
        )
    return result


def observe(raw, d, B, m, b, out):
    sides = [arm(raw, d, B, m, b, side) for side in [-1, 1]]
    calibrate.write_json(
        out / "arms.json",
        {"right": sides[0], "left": sides[1], "slope": m, "intercept": b},
    )
    require(
        all(h["status"] != "ambiguous" for side in sides for h in side),
        "Ambiguous single-arm paint",
    )
    right, left = (
        [h["x"] for h in side if h["status"] == "accepted"] for side in sides
    )
    require(len(right) == len(left) > 0, "Missing or extra arm")
    require(
        all(abs(a - b) <= 0.05 for a, b in zip(right, left, strict=True)),
        "Arms disagree",
    )
    return [(a + b) / 2 for a, b in zip(right, left, strict=True)]


def estimate(d, out, model, case, ground, offset):
    review = out / "review"
    review.mkdir()
    keys = [i + offset for i in joint.KEYS]
    n = np.array(ground["normal"])
    f = np.array([0.0, -1.0, 0.0])
    f -= n * np.dot(f, n)
    f /= np.linalg.norm(f)
    base = np.stack((f, np.cross(n, f), n))
    native, raw, hashes = median_raw(d, keys)
    k = d.K.copy()
    k[:2, 2] -= [384, 850]
    maps = cv.initUndistortRectifyMap(d.K, d.D, None, k, (3328, 2150), cv.CV_16SC2)
    image = cv.remap(native, *maps, cv.INTER_LINEAR).astype("f")
    require(cv.imwrite(str(review / "frame.png"), raw), "Cannot save original")
    h = ground["height_m"]
    H = k @ np.column_stack(
        (d.T[:3, :3] @ base.T[:, :2], d.T[:3, 3] - h * (d.T[:3, :3] @ n))
    )
    calibrate.write_json(
        review / "frames.json", {"indices": keys, "sha256_raw_bgr": hashes}
    )
    evidence = vision.evidence(image)
    m, b, pts = vision.locate(evidence, H)
    m, b = vision.refine_axis(image, H, m, b, 20.0)
    xs = observe(native, d, np.linalg.solve(k, H), m, b, out)
    seed = xs[0]
    peaks = [
        {
            "x_m": float((v - seed) * np.hypot(1, m)),
            "sides": [-1, 1],
            "cue": "native_color_steps",
        }
        for v in xs
    ]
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
        "method": "rgb_ot128_native_edges",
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


def solve(d):
    case, parent = joint.solve_once(d)
    root = d / "calibration_run"
    require(
        parent["exit_code"] == 3 and (root / "crossbars/attempt.json").is_file(),
        "Expected two archived rejections",
    )
    last = v2.read(root / "crossbars/attempt.json")
    require(
        last["exit_code"] == 3
        and last["solver_sha256"] == digest(crossbars.__file__)
        and last["inputs"] == parent["inputs"],
        "Invalid second rejection",
    )
    for a in [parent, last]:
        v2.check_files(root, a)
    out = root / "edges"
    if not (out / "attempt.json").exists():
        require(
            not (d / "calibration.json").exists(), "Successful solve already exists"
        )
        require(v2.execute(d) == 3, "Parent not rejected")
        out.mkdir()
        data = joint.Data(d, case)
        g = v2.read(root / "ground.json")
        model = calibrate.lookup(case["stand"], airport=case["airport"])
        poses = []
        failures = []
        cv.setNumThreads(2)
        for offset in OFFSETS:
            folder = out / str(offset)
            folder.mkdir()
            try:
                pose = estimate(data, folder, model, case, g, offset)
                calibrate.write_json(folder / "fit.json", pose)
                poses.append(pose)
            except (
                ValueError,
                RuntimeError,
                KeyError,
                cv.error,
                OSError,
                IndexError,
                np.linalg.LinAlgError,
            ) as exc:
                failures.append(str(exc))
                calibrate.write_json(
                    folder / "match_failed.json",
                    getattr(exc, "diagnostics", {"reason": str(exc)}),
                )
        if not failures:
            pairs = crossbars.compare(poses)
            calibrate.write_json(out / "pairs.json", pairs)
            if len(pairs) != 3 or not all(p["pass"] for p in pairs):
                failures.append("Three-group consistency failed")
        attempt = dict(
            last,
            run_id=case["replay_id"] + "-cal-3",
            parent_run_id=last["run_id"],
            solver_sha256=digest(__file__),
            solver_method="rgb_ot128_native_edges",
            frame_indices=[[k + s for k in joint.KEYS] for s in OFFSETS],
            reason=failures or None,
            exit_code=3 if failures else 0,
            attempt_status="match_failed" if failures else "solved",
        )
        attempt["outputs"] = {
            str(p.relative_to(root)): digest(p)
            for p in sorted(out.rglob("*"))
            if p.is_file()
        }
        v2.seal(out / "attempt.json", v2.encode(attempt))
    attempt = v2.read(out / "attempt.json")
    require(
        attempt["inputs"] == parent["inputs"]
        and attempt["solver_sha256"] == digest(__file__),
        "Different inputs or solver",
    )
    v2.check_files(root, attempt)
    return case, attempt
