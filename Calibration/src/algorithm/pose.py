"""Transform manual image observations to a physical stand frame on the fitted apron."""

import json
from pathlib import Path

import numpy as np

from algorithm.cameras.undistort import Rectifier, load_frame
from algorithm.runtime import calibrate, vision

from .common import digest, require

PROFILE = Path(__file__).resolve().parent / "cameras/short_4096x3000.json"
MIN_DIRECTION_M = 3.0


def annotation_inputs(path, media, airport, stand, profile, stream):
    """Read only the original, unrectified file identified by the UI."""
    ann = json.loads(path.read_text())
    require(
        ann["schema"] == "vdgs.manual-annotation.v1"
        and ann["status"] == "manual_review",
        "Expected a saved manual annotation",
    )
    require(
        ann["airport"] == airport and ann["stand"] == stand,
        "Annotation belongs to another stand or airport",
    )
    ref = ann["source"]
    require(
        ref["size_bytes"] == media.stat().st_size and ref["sha256"] == digest(media),
        "Original media hash mismatch",
    )
    require(
        ref["kind"] == "image" and ref["frame_index"] is None,
        "Annotate an original-size raw still, not a video seek or a rectified frame",
    )
    raw = load_frame(media, None)
    h, w = raw.shape[:2]
    require(ref["image_size"] == [w, h], "Annotation size mismatch")
    data = json.loads(profile.read_text())
    lens = Rectifier(profile, stream=stream, size=(w, h))
    sensor_hash = data.get("fit", {}).get("sensor_config_sha256")
    if sensor_hash:
        require(
            sensor_hash == digest(calibrate.ROOT / "sensors.json"),
            "Rig differs from the one used to fit this camera",
        )
    pts = ann["points_px"]
    require(
        set(pts) == set("OXAB")
        and set(ann["occluded"]) == {k for k, p in pts.items() if p is None},
        "Incomplete annotation or inconsistent occlusions",
    )
    for key, p in pts.items():
        if key in ("A", "B") and p is None:
            continue
        require(
            isinstance(p, list)
            and len(p) == 2
            and all(type(q) in (int, float) for q in p)
            and np.isfinite(p).all()
            and 0 <= p[0] < w
            and 0 <= p[1] < h,
            f"Invalid pixel for {key}",
        )
    require(
        (pts["A"] is None or pts["A"][0] < pts["O"][0])
        and (pts["B"] is None or pts["B"][0] > pts["O"][0]),
        "Reversed transverse endpoints",
    )
    return ann, raw, lens


def checked_layout(ann, library=None):
    """Never substitute a visually similar template when the binding is missing."""
    airport, stand, key = ann["airport"], ann["stand"], ann["layout_id"]
    expected = ann["template"]
    require(
        expected["unit"] == "m"
        and expected["source"]["airport"] == airport
        and list(expected["layouts"]) == [key],
        "Bad airport template snapshot",
    )
    if library is None:
        model = calibrate.lookup(stand, airport=airport)
    else:
        db = json.loads(library.read_text())
        link = db["manual_binding"]
        require(
            db["unit"] == "m"
            and db["source"]["scene"] == calibrate.AIRPORT_SCENES[airport]
            and (link["airport"], link["stand"], link["layout_id"])
            == (airport, stand, key)
            and db["stands"][stand]["layout_id"] == key,
            "Wrong exported airport binding",
        )
        rows = db["layouts"][key]["stop_lines"]
        require(1 <= len(rows) <= 32, "Invalid manual layout size")
        last = -1
        for idx, row in enumerate(rows, 1):
            x = row["x_m"]
            low, high = row["y_range_m"]
            require(
                row["id"] == idx
                and 0 <= x <= 60
                and x > last
                and np.isfinite([low, high]).all()
                and low <= 0 <= high
                and low < high,
                "Unsupported manual bar geometry",
            )
            if idx == 1:
                require(
                    x == 0 and low < 0 < high,
                    "Expected a complete terminal T at zero",
                )
            last = x
        model = {
            "layout_id": key,
            "stop_lines": rows,
            "stations_m": [r["x_m"] for r in rows],
        }
    require(
        model["layout_id"] == key
        and model["stop_lines"] == expected["layouts"][key]["stop_lines"],
        "Template changed since annotation or not bound to this stand",
    )
    return model


def solve(points, lens, ground, relative):
    """Camera rays in LiDAR axes intersect n dot P + height = 0, with n pointing up."""
    n = np.asarray(ground["normal"], float)
    h = ground["height_m"]
    require(
        np.isclose(np.linalg.norm(n), 1.0) and n[2] > 0 and h > 0,
        "Invalid fitted ground",
    )
    keys = [k for k in "OXAB" if points[k] is not None]
    pixels = lens.points([points[k] for k in keys])
    require(
        np.all((pixels >= 0) & (pixels < lens.size)),
        "Click outside the usable rectified image",
    )
    inverse = np.linalg.inv(relative)
    camera = inverse[:3, 3]
    rays = (
        np.c_[pixels, np.ones(len(keys))] @ np.linalg.inv(lens.K).T @ inverse[:3, :3].T
    )
    require(
        camera @ n + h > 0 and (rays @ n < -0.02).all(),
        "Ray is above or too near the horizon",
    )
    xyz = camera + rays * ((-h - camera @ n) / (rays @ n))[:, None]
    origin = xyz[0]
    direction = xyz[1] - origin
    span = np.linalg.norm(direction)
    require(span >= MIN_DIRECTION_M, "Move X farther along the centerline")
    ex = direction / span
    ey = np.cross(n, ex)
    require(
        ex @ origin > 0 and np.linalg.norm(xyz[1]) > np.linalg.norm(origin),
        "X must point away from the terminal",
    )
    R = np.stack([ex, ey, n])
    require(
        np.allclose(R @ R.T, np.eye(3), atol=1e-7) and np.isclose(np.linalg.det(R), 1),
        "Invalid right-handed pose",
    )
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = -R @ origin
    mapped = (xyz - origin) @ R.T
    for key, sign in (("A", 1), ("B", -1)):
        if key in keys:
            require(
                sign * mapped[keys.index(key), 1] > 0, f"{key} on the wrong side of OX"
            )
    return {
        "T_stand_from_lidar": T.tolist(),
        "T_lidar_from_stand": np.linalg.inv(T).tolist(),
        "T_stand_from_camera": (T @ inverse).tolist(),
        "T_camera_from_lidar": relative.tolist(),
        "t_stand_from_lidar_m": T[:3, 3].tolist(),
        "R_stand_from_lidar": R.tolist(),
        "convention": "Column vectors in metres. O is the terminal T, X outward, Y left, Z up.",
        "direction_span_m": float(span),
        "points_rectified_px": dict(zip(keys, pixels.tolist(), strict=True)),
        "points_stand_m": dict(zip(keys, mapped.tolist(), strict=True)),
    }


def homography(pose, K):
    camera = np.linalg.inv(pose["T_stand_from_camera"])
    return K @ camera[:3, [0, 1, 3]]


def check_template(pose, lens, model, rectified, *, depth=vision.SCAN_DEPTH_M):
    """Compare image and library counts only. O and X alone define the pose."""
    H = homography(pose, lens.K)
    require(vision.SCAN_DEPTH_M <= depth <= 60, "Scan depth must be 16–60 m")
    require(
        H[2, 2] > 0 and H[2, 2] + H[2, 0] * depth > 0,
        "Invalid view of the approach axis",
    )
    trace = {}
    try:
        _, _, match = vision.match_layout(
            dict(model, origin_px=[0, 0]),
            rectified,
            H,
            0.0,
            0.0,
            0.0,
            trace,
            depth=depth,
        )
    except vision.MatchFailure as e:
        match = e.diagnostics
    return {
        "status": match["status"],
        "scope": "stop_count_only",
        "expected_count": len(model["stop_lines"]),
        "observed_count": match.get("observed_count"),
        "scan_depth_m": depth,
        "reasons": [match["reason"]] if "reason" in match else [],
        "visual": match,
        "trace_rectified_px": trace,
        "stand_identity_verified": False,
    }
