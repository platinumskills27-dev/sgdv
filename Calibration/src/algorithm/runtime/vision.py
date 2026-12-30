"""Visual stand alignment. No PCAP, gt.json or per-case pose is accessible via the model API."""

import json
from pathlib import Path

import cv2 as cv
import numpy as np

HERE = Path(__file__).resolve().parent
cv.setNumThreads(1)


# Nominal level mount at 6 m above apron. The painted datum is 20 mm above apron.
def mount(model):
    if model.get("level_mount") is not True:
        raise ValueError("Level mount required")
    return float(model["nominal_height_m"]) - float(model["marking_height_m"])


def sensor():
    spec = json.loads((HERE / "sensors.json").read_text())
    T = np.array(spec["T_camera_from_lidar"], float)
    R = T[:3, :3]
    if not (
        spec["translation_unit"] == "m"
        and spec["reference"] == "lidar"
        and np.allclose(spec["T_lidar_from_lidar"], np.eye(4))
        and T.shape == (4, 4)
        and np.isfinite(T).all()
        and np.allclose(T[3], [0, 0, 0, 1])
        and np.allclose(R.T @ R, np.eye(3), atol=1e-7)
        and np.linalg.det(R) > 0
    ):
        raise ValueError("Incorrect sensor transformation")
    return T


T = sensor()
# Virtual leveled horizontal camera coordinates: forward, left, up.
B = np.array([[0, -1, 0, 0], [1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1.0]], float)


def plane(model):
    K = np.array(model["K"], float)
    if np.any(model["distortion"]):
        raise ValueError("Undistort before using the pinhole model")
    # Blender uses pixel edges as integer boundaries. OpenCV uses pixel centres.
    K[:2, 2] -= np.array(model["origin_px"]) + 0.5
    return (
        K
        @ T[:3]
        @ B.T
        @ np.array([[1, 0, 0], [0, 1, 0], [0, 0, -mount(model)], [0, 0, 1]])
    )


def sample(im, H, forward, left):
    x, y = np.broadcast_arrays(forward, left)
    uv = cv.perspectiveTransform(np.stack([x, y], axis=-1).astype("f"), H)
    return cv.remap(im, uv, None, cv.INTER_LINEAR)


def evidence(im):
    b, g, r = cv.split(im)
    # Signed yellow chroma and luminance. Use lateral contrast to suppress asphalt.
    color = (r + g) * 0.5 - b
    lum = 0.65 * r + 0.35 * g
    return cv.merge([color, lum])


def locate(im, H):
    # Rectify to a metric plane before Hough voting. Grid samples 10 cm x 5 cm.
    x = np.arange(20, 120, 0.1)[:, None]
    y = np.arange(-7, 7, 0.05)[None, :]
    roi = sample(im, H, x, y)
    color, lum = cv.split(roi)

    def hp(a):
        return cv.GaussianBlur(a, (3, 5), 1) - cv.GaussianBlur(a, (23, 5), 4)

    score = np.minimum(hp(color) * 1.5 + hp(lum) * 0.52, 55)
    score *= np.clip((color - 6.0) / 12.0, 0.0, 1.0)
    score[lum > 210] = 0
    mask = np.uint8((color > 6) & (score > 10)) * 255
    seg = cv.HoughLinesP(mask, 1, np.pi / 720, 65, minLineLength=133, maxLineGap=42)
    if seg is None:
        raise ValueError("Centreline not visible")
    best = None
    for u, v, w, h in seg.reshape(-1, 4):
        if abs(h - v) < 115 or abs(w - u) > 0.29 * abs(h - v):
            continue
        j = np.round(u + (w - u) / (h - v) * np.arange(-v, len(score) - v)).astype(int)
        weight = np.clip(score[np.arange(len(j)), np.clip(j, 0, len(y[0]) - 1)], 0, 38)
        weight[(j < 4) | (j > len(y[0]) - 5)] = 0
        # Prefer long strokes close to the rig's forward axis. Offset at
        # grid row 370 corresponds to 57 m ahead, prior width 4 m.
        value = weight.sum() / (1 + (abs(j[370] - 140) / 80) ** 2)
        if best is None or value > best[0]:
            best = value, j
    if best is None:
        raise ValueError("Insufficient longitudinal support")
    j = best[1]
    for radius in (8, 5, 4):
        u = np.clip(
            np.rint(j[:, None]).astype(int) + np.arange(-radius, radius + 1),
            0,
            score.shape[1] - 1,
        )
        a = score[np.arange(len(j))[:, None], u]
        keep = (a.max(1) > 9) & (j > 6) & (j < len(y[0]) - 7)
        wt = np.maximum(a, 0) ** 2
        centers = (u * wt).sum(1) / (wt.sum(1) + 1e-8)
        points = np.c_[x.ravel(), centers * 0.05 - 7]
        if keep.sum() < 115:
            raise ValueError("Insufficient line evidence")
        vx, vy, cx, cy = cv.fitLine(
            points[keep].astype("f"), cv.DIST_WELSCH, 0, 0.001, 0.00001
        ).ravel()
        if abs(vx) < 0.9:
            raise ValueError("Invalid line orientation")
        m = float(vy / vx)
        intercept = float(cy - cx * m)
        j = (m * x.ravel() + intercept + 7) / 0.05
    return m, intercept, points[keep]


def stripe(im, H, m, b):
    q = np.arange(20, 95, 0.05)[:, None]
    t = np.arange(-2, 2.01, 0.05)[None, :]
    v = sample(im, H, q - t * m, b + q * m + t)
    amp = v[:, :, 0] + 0.5 * v[:, :, 1]
    edge = amp[:, 38:43].mean(1) - 0.5 * (amp[:, 30:34] + amp[:, 47:51]).mean(1)
    edge = cv.GaussianBlur(edge[:, None], (1, 31), sigmaX=5).ravel()
    # edge matched filter at the first crossbar.
    a = np.clip(edge, 0, 60).astype("f")
    corr = cv.matchTemplate(
        a[:, None], np.r_[np.zeros(60), np.ones(60)].astype("f")[:, None], cv.TM_CCOEFF
    ).ravel()
    k = int(np.argmax(corr)) + 60
    return q[k, 0], v


def refine_axis(image, H, m, b, d):
    # Recenter on the native luminance ridge. Colour subsampling shifts thin strokes.
    q = np.arange(d + 1, d + 46, 0.25)[:, None]
    t = np.linspace(-0.25, 0.25, 31)[None, :]
    uv = cv.perspectiveTransform(
        np.stack([q - t * m, b + m * q + t], axis=-1).astype("f"), H
    )
    y = cv.remap(image, uv, None, cv.INTER_LANCZOS4)
    lum = (y[:, :, 1] + y[:, :, 2]) * 0.5
    amp = (
        lum
        - (lum[:, :3].mean(1, keepdims=True) + lum[:, -3:].mean(1, keepdims=True)) / 2
    )
    weight = np.maximum(amp, 0) ** 2
    center = (t * weight).sum(1) / (weight.sum(1) + 1e-7)
    pts = np.c_[q[:, 0] - m * center, b + m * q[:, 0] + center]
    ok = (np.abs(center) < 0.13) & (amp.max(1) > 7)
    if ok.sum() < 35:
        return m, b
    vx, vy, cx, cy = cv.fitLine(
        pts[ok].astype("f"), cv.DIST_HUBER, 0.025, 0.0001, 0.00001
    ).ravel()
    return float(vy / vx), float(cy - cx * vy / vx)


# A template is a count constraint. All measurement bands are camera-independent
# ground coordinates. No template row enters detection, including the first row.
SCAN_DEPTH_M = 16.0
SCAN_STEP_M = 0.025
MATCH_THRESHOLD = 100.0  # binary score for existing consumers


class MatchFailure(ValueError):
    """A rejected observation. Diagnostics deliberately contain no transform."""

    def __init__(self, reason, **evidence):
        self.diagnostics = {
            "status": "match_failed",
            "score": 0.0,
            "threshold": MATCH_THRESHOLD,
            "reason": reason,
            **evidence,
        }
        super().__init__(f"匹配失败。{reason}")


def detect_stops(image, H, m, b, seed, *, depth=SCAN_DEPTH_M):
    """Find paint independently on both sides, merging opposite arms at the same X."""
    cs = 1.0 / np.hypot(1, m)
    x = np.arange(-2.0, depth + 1.5, SCAN_STEP_M)
    y = np.arange(-38, 39) * 0.05
    u, v = np.meshgrid(x, y)
    forward = seed + (u - v * m) * cs
    left = b + seed * m + (u * m + v) * cs
    uv = cv.perspectiveTransform(np.stack([forward, left], axis=-1).astype("f"), H)
    h, w = image.shape[:2]
    if not np.all(np.isfinite(uv) & (uv >= 0) & (uv < [w - 1, h - 1])):
        raise MatchFailure("停止区扫描范围超出图像")
    # Use the local pixel footprint to merge blurred copies, never a distance
    # between expected markings. The two cues can peak at slightly different x.
    axis = uv[len(y) // 2]
    px_per_m = np.linalg.norm(np.gradient(axis, SCAN_STEP_M, axis=0), axis=1)
    radius = np.clip(0.85 / np.maximum(px_per_m, 1e-6), 0.30, 0.85)
    data = cv.remap(image, uv, None, cv.INTER_LINEAR).astype("f")
    lum = 0.5 * (data[:, :, 1] + data[:, :, 2])
    yellow = lum - data[:, :, 0]

    def blur(a, sigma):
        return cv.GaussianBlur(a, (0, 1), sigmaX=sigma / SCAN_STEP_M)

    # At night the paint can be darker than concrete. Use yellow contrast
    # directly. Low-resolution video can retain luma after chroma subsampling.
    color = blur(yellow, 0.10) - blur(yellow, 0.8)
    native = lum - blur(lum, 0.8)
    fine = cv.remap(image, uv, None, cv.INTER_LANCZOS4).astype("f")
    gray = 0.5 * (fine[:, :, 1] + fine[:, :, 2])
    light = 0.5 * (
        blur(gray, 0.15) - blur(gray, 0.75) + blur(gray, 0.22) - blur(gray, 1.0)
    )
    # Colour casts vary between floodlights. Estimate the unpainted background
    # using strips just outside the scanning bands.
    base = np.median(yellow[abs(y) >= 1.60], axis=0)
    candidates = []
    for side in (-1, 1):
        outer = yellow[y * side >= 1.6].mean(0)
        for cue, response, reach in (
            ("yellow", color, 0.60),
            ("yellow", color, 1.40),
            ("luma", light, 1.40),
        ):
            band = (y * side >= 0.25) & (y * side <= reach + 1e-6)
            profile = response[band].mean(0)
            chroma = yellow[band].mean(0)
            contrast = chroma - np.minimum(base, outer)
            support = native[band].mean(0)
            mask = (profile[1:-1] > profile[:-2]) & (profile[1:-1] >= profile[2:])
            for j in np.flatnonzero(mask) + 1:
                if not -0.85 <= x[j] <= depth:
                    continue
                strength = float(profile[j])
                fraction = float((response[band, j] > 0).mean())
                # At <= 4 px/m a crossbar is typically thinner than a pixel.
                # Prefer a real luminance peak to shifted chroma copies. Require
                # stronger spatial agreement for sub-level 8-bit contrasts.
                if cue == "yellow":
                    if (
                        strength < 4
                        or chroma[j] < 5
                        or fraction < 0.60
                        or (px_per_m[j] <= 4 and np.max(support[j - 32 : j + 33]) > 1)
                    ):
                        continue
                elif (
                    px_per_m[j] > 4
                    or strength < 0.18
                    or fraction < 0.35
                    or np.max(support[j - 10 : j + 11]) < 0.10
                    or chroma[j] < -5
                    or contrast[j] < 2
                    or (
                        strength < 1.0
                        and (contrast[j] < 4 or fraction < 0.65 or chroma[j] < 0)
                    )
                ):
                    continue
                curv = 2 * profile[j] - profile[j - 1] - profile[j + 1]
                dx = (profile[j + 1] - profile[j - 1]) / max(2 * float(curv), 1e-6)
                pos = float(x[j] + np.clip(dx, -0.5, 0.5) * SCAN_STEP_M)
                candidates.append(
                    (strength, pos, side, cue, fraction, float(radius[j]))
                )

    peaks = []
    for strength, pos, side, cue, fraction, r in sorted(candidates, reverse=True):
        near = [p for p in peaks if abs(p["x_m"] - pos) <= max(p["radius_m"], r)]
        if near:
            same = min(near, key=lambda p: abs(p["x_m"] - pos))
            if side not in same["sides"]:
                same["sides"].append(side)
            continue
        peaks.append(
            {
                "x_m": pos,
                "sides": [side],
                "response": strength,
                "cue": cue,
                "positive_fraction": fraction,
                "radius_m": r,
            }
        )
    return sorted(peaks, key=lambda p: p["x_m"])


def display_slots(rows, peaks):
    """On rejection only, suggest missing/extra labels for the review image."""
    if len(rows) == len(peaks):
        return dict(enumerate(range(len(peaks))))
    # These labels are estimates. Without a spacing constraint, a count
    # discrepancy cannot identify the lost bar unambiguously.
    pairs = sorted(
        (abs(p["x_m"] - peaks[0]["x_m"] - row["x_m"]), i, j)
        for i, row in enumerate(rows)
        for j, p in enumerate(peaks)
    )
    slots = {}
    for _, i, j in pairs:
        if i not in slots and j not in slots.values():
            slots[i] = j
    return slots


def assess_layout(rows, peaks, slots):
    """Only compare cardinalities. No metric or intensity score is a template gate."""
    expected, observed = len(rows), len(peaks)
    equal = expected == observed
    extra = [p for j, p in enumerate(peaks) if j not in slots.values()]
    missing = [i + 1 for i in range(expected) if i not in slots]
    diagnostics = {
        "scope": "stop_count_only",
        "stand_identity_verified": False,
        "score": 100.0 if equal else 0.0,
        "threshold": MATCH_THRESHOLD,
        "expected_count": expected,
        "observed_count": observed,
        "observations": peaks,
        "missing_ids": missing,
        "extra_stops": extra,
        "labels_tentative": not equal,
    }
    if not equal:
        raise MatchFailure(
            f"停止线条数不符，图像检出 {observed} 条，模板 {expected} 条", **diagnostics
        )
    return {"status": "matched", **diagnostics}


def review_pixels(model, H, m, b, forward, lateral):
    """Project points on the detected axis and its perpendicular to full-frame pixels."""
    x, y = np.broadcast_arrays(forward, lateral)
    coords = np.column_stack([x - y * m, b + x * m + y]).astype("d")
    uv = cv.perspectiveTransform(coords[None], H)[0] + model["origin_px"]
    return uv.tolist()


def match_layout(model, image, H, m, b, seed, trace=None, *, depth=SCAN_DEPTH_M):
    """Measure first. Retrieve the declared stop count only after detection."""
    peaks = detect_stops(image, H, m, b, seed, depth=depth)
    rows = model["stop_lines"]
    slots = display_slots(rows, peaks)
    cs = 1.0 / np.hypot(1, m)
    first = peaks[0]["x_m"] if peaks else 0.0
    if trace is not None:

        def segment(pos, bounds):
            return review_pixels(model, H, m, b, seed + pos * cs, np.array(bounds) * cs)

        if peaks and "axis_uv" in trace:
            trace["axis_uv"][0] = segment(first, [0])[0]
        trace.update(
            peaks=[
                {
                    "id": i + 1,
                    "x_from_s1_m": peaks[j]["x_m"] - first,
                    "uv": segment(peaks[j]["x_m"], rows[i]["y_range_m"]),
                }
                for i, j in sorted(slots.items())
            ],
            extra_uv=[
                segment(p["x_m"], [-0.65, 0.65])
                for j, p in enumerate(peaks)
                if j not in slots.values()
            ],
        )
    match = assess_layout(rows, peaks, slots)
    stops = []
    for row, p in zip(rows, peaks, strict=True):
        x = p["x_m"] - first
        stops.append(
            {
                "id": row["id"],
                "aircraft": row["aircraft"],
                "measured_x_m": x,
                "detected": True,
                "score": p["response"],
                "positive_fraction": p["positive_fraction"],
                "x_m": x,
                "template_x_m": row["x_m"],
                "source": "image_peak",
                "y_range_m": row["y_range_m"],
            }
        )
    return seed + first * cs, stops, match


def solve(model, image, *, trace=None):
    """Fit T_stand_from_lidar from a fixed camera median BGR image (ROI in model)."""
    image = np.asarray(image, dtype=np.float32)
    if image.ndim != 3 or image.shape[2] != 3 or not np.isfinite(image).all():
        raise ValueError("Invalid BGR input")
    f = evidence(image)
    H = plane(model)
    m, b, points = locate(f, H)
    coarse, v = stripe(f, H, m, b)
    # The through-bar extends on BOTH sides of the centreline. Side profiles reject a
    # false end where the centre stroke is dimmed by a shadow or chroma subsampling.
    u = np.arange(-2.0, 2.01, 0.05)
    q = np.arange(20, 95, 0.05)
    band = (np.abs(u) > 0.35) & (np.abs(u) <= 1.40)
    value = v[:, :, 0] + 0.7 * v[:, :, 1]

    def peak(profile, lo, hi):
        a = cv.GaussianBlur(profile[:, None], (1, 0), sigmaX=6).ravel()
        a -= cv.GaussianBlur(profile[:, None], (1, 0), sigmaX=23).ravel()
        sel = np.flatnonzero((q > lo) & (q < hi))
        if not sel.size:
            raise ValueError("Missing near crossbar")
        j = sel[np.argmax(a[sel])]
        if j == 0 or j == len(a) - 1:
            raise ValueError("Crossbar outside view")
        curvature = a[j + 1] + a[j - 1] - 2 * a[j]
        shift = 0.5 * (a[j - 1] - a[j + 1]) / curvature if curvature < 0 else 0
        return float(q[j] + 0.05 * np.clip(shift, -0.5, 0.5)), float(a[j])

    d, strength = peak(value[:, band].mean(1), coarse - 2.75, coarse + 1.15)
    if not np.isfinite(strength) or not np.isfinite(m):
        raise ValueError("Invalid measurement")
    m, b = refine_axis(image, H, m, b, d)
    if trace is not None:
        supported = points[
            (np.abs(points[:, 1] - m * points[:, 0] - b) < 0.15) & (points[:, 0] > d), 0
        ]
        if len(supported) >= 2:
            trace["axis_uv"] = review_pixels(
                model, H, m, b, np.percentile(supported, [2, 98]), 0
            )
    anchor = d
    d, stops, match = match_layout(model, image, H, m, b, anchor, trace)
    if abs(d - anchor) > 0.85:
        raise ValueError("No stop at the visible centerline origin")
    a = np.arctan(m)
    cs, sn = np.cos(a), np.sin(a)
    O = np.array([d, b + m * d, -mount(model)])
    rect = np.eye(4)
    rect[:2, :2] = [[cs, sn], [-sn, cs]]
    rect[:3, 3] = -rect[:3, :3] @ O
    # rect maps the level, forward-left-up plane to the visually detected stand.
    # The optical centre and the OT128 origin are physically distinct.
    camera = rect @ B @ np.linalg.inv(T)
    lidar = camera @ T
    # Preserve image measurements for independent inspection. Only report observed
    # segments. Transverse template dimensions are for drawing only.
    inlier = (np.abs(points[:, 1] - m * points[:, 0] - b) < 0.15) & (points[:, 0] > d)
    if inlier.sum() < 115:
        raise ValueError("Not enough inliers")
    far = float(np.percentile(points[inlier, 0], 98))
    supporting = (points[inlier, 0] - d) / cs
    span = float((far - d) / cs)
    if span < 15 or len(supporting) < 115 or strength < 0.40:
        raise ValueError("Weak marking support")

    def transform(x, y):
        return [float((x - d) / cs), float(y / cs), 0.0]

    marks = [{"id": 0, "ends": [transform(d, 0), transform(far, 0)]}]
    for stop in stops:
        if stop["detected"]:
            marks.append(
                {
                    "id": stop["id"],
                    "ends": [[stop["x_m"], y, 0.0] for y in stop["y_range_m"]],
                    "source": stop["source"],
                }
            )
    boundary = O[:2] + np.array([cs, sn]) * span
    uv = cv.perspectiveTransform(np.array([[O[:2], boundary]], dtype="f"), H).reshape(
        -1, 2
    )
    return {
        "estimated_dof": ["x_m", "y_m", "yaw_deg"],
        "yaw_deg": float(np.rad2deg(np.arctan2(lidar[1, 0], lidar[0, 0]))),
        "line_support_samples": int(inlier.sum()),
        "line_fit_median_abs_m": float(
            np.median(abs(points[inlier, 1] - m * points[inlier, 0] - b)) * cs
        ),
        "T_stand_from_lidar": lidar.tolist(),
        "R_stand_from_lidar": lidar[:3, :3].tolist(),
        "t_stand_from_lidar_m": lidar[:3, 3].tolist(),
        "T_stand_from_camera": camera.tolist(),
        "convention": "column vectors, metres. +X away from terminal, +Y left, +Z up",
        "constraints": {
            "level_mount": True,
            "nominal_height_m": model["nominal_height_m"],
            "marking_height_m": model["marking_height_m"],
            "visual_dof": ["longitudinal", "lateral", "yaw"],
        },
        "centerline_uv": (uv + model["origin_px"]).tolist(),
        "markings": marks,
        "stop_lines": stops,
        "match": match,
        "detected_count": sum(line["detected"] for line in stops),
        "support_m": span,
        "coarse_forward_m": float(coarse),
        "refined_forward_m": d,
        "source": model["source"],
        "frames": model["indices"],
        "frame_sha256": model["hashes"],
    }
