"""OT128 ground plane plus observed visual stand markings. No pose priors."""

import hashlib
import subprocess
from pathlib import Path

import cv2 as cv
import numpy as np

from field.lidar import digest, require
from runtime import calibrate, vision

KEYS = [0, 60, 120, 180, 240]
HERE = Path(__file__).resolve().parent


def median_image(d):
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
        for k in KEYS:
            require(cap.set(1, k), "Cannot seek frame")
            got, raw = cap.read()
            require(
                got and cap.get(1) == k + 1 and raw.shape == (3000, 4096, 3),
                "Invalid source frame",
            )
            frames.append(cv.remap(raw, *maps, cv.INTER_LINEAR))
            hashes.append(hashlib.sha256(raw).hexdigest())
    finally:
        cap.release()
    frames = np.stack(frames)
    frames.partition(2, axis=0)
    return frames[2].astype("f"), kr, hashes


def estimate(d, out):
    ground = d.ground()
    calibrate.write_json(out / "ground.json", ground)
    print("ground", ground["height_m"], ground["tilt_deg"], flush=True)
    n = np.array(ground["normal"])
    f = np.array([0.0, -1.0, 0.0])
    f -= n * np.dot(f, n)
    f /= np.linalg.norm(f)
    base = np.stack((f, np.cross(n, f), n))
    image, k, hashes = median_image(d)
    h = ground["height_m"]
    H = k @ np.column_stack(
        (d.T[:3, :3] @ base.T[:, :2], d.T[:3, 3] - h * (d.T[:3, :3] @ n))
    )
    evidence = vision.evidence(image)
    m, b, pts = vision.locate(evidence, H)
    seed, _ = vision.stripe(evidence, H, m, b)
    print("visual", m, b, seed, flush=True)
    m, b = vision.refine_axis(image, H, m, b, seed)
    # A crossing can trigger the initial step detector. Scan a wider near margin.
    seed -= 4
    model = calibrate.lookup("346", airport="ZHEC")
    peaks = vision.detect_stops(image, H, m, b, seed)
    print("observed", peaks, flush=True)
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
    audit = {
        "airport": "ZHEC",
        "stand": "346",
        "group": d.reg.name,
        "batch": d.reg.parent.name,
        "runtime_sha256": calibrate.fingerprint("ZHEC"),
        "git": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "components": {
            str(p.relative_to(HERE)) if p.parent == HERE else str(p): digest(p)
            for p in [
                HERE / "estimate.py",
                HERE / "data.py",
                Path("field/ground.py"),
                Path("field/lidar.py"),
            ]
        },
        "tables": d.tables,
        "camera_sha256": digest(d.reg / "camera.json"),
        "frames": KEYS,
        "frame_sha256": hashes,
        "T_stand_from_lidar": L.tolist(),
        "T_stand_from_camera": C.tolist(),
        "T_camera_from_lidar": d.T.tolist(),
        "t_stand_from_lidar_m": L[:3, 3].tolist(),
        "R_stand_from_lidar": L[:3, :3].tolist(),
        "line_support_samples": int(supported.sum()),
        "line_fit_median_abs_m": float(np.median(errors[supported])),
        "support_m": span,
        "match": match,
        "markings": lines,
        "method": "field.ground scan consensus and runtime.vision on rectified frame median. First observed stop is origin. +X away from terminal, +Y left, +Z up. Widths for drawing only from airport library. No measurement against independent truth.",
    }
    calibrate.write_json(out / "extrinsics.json", audit)
    return audit
