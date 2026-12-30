"""Inspect original-pixel annotations with three disjoint unmodified edge censuses."""

from pathlib import Path

import cv2 as cv
import numpy as np

from . import crossbars, joint
from . import trial_v2 as v2
from .common import digest, require
from .native_edges import median_raw, observe
from .runtime import calibrate, vision

OFFSETS = [4, 23, 51]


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
    _, _, pts = vision.locate(evidence, H)
    B = np.linalg.solve(k, H)
    marks = v2.read(out.parent / "annotation.json")
    px = np.asarray([*marks["crossings"], marks["direction"]], dtype=float)
    xy = cv.perspectiveTransform(
        cv.undistortPoints(px[None], d.K, d.D), np.linalg.inv(B)
    ).reshape(-1, 2)
    require(np.isfinite(xy).all() and xy[-1, 0] - xy[0, 0] >= 15, "Short mark baseline")
    m = float((xy[-1, 1] - xy[0, 1]) / (xy[-1, 0] - xy[0, 0]))
    b = float(xy[0, 1] - m * xy[0, 0])
    lateral = (xy[:, 1] - m * xy[:, 0] - b) / np.hypot(1, m)
    require(np.max(abs(lateral)) <= 0.05, "Annotation off axis")
    xs = observe(native, d, B, m, b, out)
    require(len(xs) == len(xy) - 1, "Extra or missing image mark")
    pts3 = np.c_[xs, np.asarray(xs) * m + b, np.ones(len(xs))] @ B.T
    uv = cv.projectPoints(pts3, np.zeros(3), np.zeros(3), d.K, d.D)[0].reshape(-1, 2)
    dy = uv[:, 1] - px[:-1, 1]
    forward = (np.array(xs) - xy[:-1, 0]) * np.hypot(1, m) - lateral[:-1] * m
    calibrate.write_json(
        out / "anchor_check.json",
        {
            "marks_px": px.tolist(),
            "plane_xy": xy.tolist(),
            "observations_px": uv.tolist(),
            "lateral_m": lateral.tolist(),
            "forward_delta_m": forward.tolist(),
            "row_delta_px": dy.tolist(),
        },
    )
    require(
        np.max(abs(forward)) <= 0.05 and np.max(abs(dy)) <= 1.5,
        "Image marks and observed bars disagree",
    )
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
        "method": "manual_multiframe",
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
    marks_file = Path(__file__).resolve().parents[3] / "Trial29/cal_marks.json"
    marks = v2.read(marks_file).get(d.name)
    root = d / "calibration_run"
    require(
        marks and (root / "edges/attempt.json").is_file(),
        "Missing marks or previous rejection",
    )
    case, parent = joint.solve_once(d)
    last = v2.read(root / "edges/attempt.json")
    require(
        marks["stand"] == case["stand"]
        and parent["exit_code"] == 3
        and last["exit_code"] == 3
        and last["inputs"] == parent["inputs"],
        "Not an annotated rejection",
    )
    for a in [parent, v2.read(root / "crossbars/attempt.json"), last]:
        require(a["exit_code"] == 3, "Nonvisual failure")
        v2.check_files(root, a)
    marks.update(
        source="assistant_visual_annotation",
        human_approval=False,
        frame_index=0,
        frame_sha256=digest(root / "review/frame.png"),
        raw_bgr_sha256=v2.read(root / "review/frames.json")["sha256_raw_bgr"][0],
    )
    out = root / "marks"
    if not (out / "attempt.json").exists():
        require(
            not (d / "calibration.json").exists(), "Successful solve already exists"
        )
        require(
            (root / "edges/run.json").exists()
            and v2.read(root / "edges/run.json")["exit_code"] == 3,
            "Parent not rejected",
        )
        out.mkdir()
        v2.seal(out / "annotation.json", v2.encode(marks))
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
            run_id=case["replay_id"] + "-cal-4",
            parent_run_id=last["run_id"],
            solver_sha256=digest(__file__),
            solver_method="manual_multiframe",
            source_mode="manual",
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
    require(v2.read(out / "annotation.json") == marks, "Annotation drift")
    v2.check_files(root, attempt)
    return case, attempt
