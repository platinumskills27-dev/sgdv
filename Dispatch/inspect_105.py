"""Measure the fixed foreground occluder in this rejected case. No pose output."""

import sys
from pathlib import Path

import cv2 as cv
import numpy as np
from algorithm.common import digest, require
from algorithm.result import rgb_camera
from algorithm.runtime import calibrate, vision
from tests.validation.check import read, verify_files

from cal_recovery import WideScans


def inspect(d, q):
    case = read(d / "case.json")
    require(
        (case["airport"], case["stand"], case["batch"])
        == ("ZHEC", "105", "ZHEC_20261224_144326_8c13e9eb"),
        "Different case",
    )
    f = d / "calibration_run"
    run = read(f / "run.json")
    require(
        verify_files(f, run) is None and run["exit_code"] == 3, "No sealed rejection"
    )
    m = read(f / "match_failed.json")
    p0, p1 = np.array(m["review"]["pixels"]["axis_uv"])

    def center(v):
        return p0[0] + (v - p0[1]) * (p1[0] - p0[0]) / (p1[1] - p0[1])

    # Extrapolate the visible line only as a test for occlusion, never as a pose.
    yy = np.arange(440, 520)[:, None]
    xx = np.rint(center(yy)).astype(int) + np.arange(-12, 13)[None, :]
    v = cv.VideoCapture(str(d / "rgb.mp4"), cv.CAP_FFMPEG, [cv.CAP_PROP_N_THREADS, 2])
    dark = []
    try:
        for i in range(900):
            ok, im = v.read()
            require(ok and im.shape == (720, 1280, 3), "Missing frame")
            dark.append(float(np.mean(im[yy, xx].max(axis=-1) < 35)))
    finally:
        v.release()
    scans = WideScans(d)
    g = scans.ground()
    K = np.array(rgb_camera()["K"])
    n = np.array(g["normal"])
    T = vision.T
    # Fixed directions, so use a wide angular prefilter before transforming actual ranges.
    rays = scans.rays @ T[:3, :3].T
    uv = rays @ K.T
    ok = uv[:, 2] > 0
    uv[ok, :2] /= uv[ok, 2, None]
    allowed = (
        ok & (uv[:, 0] > 515) & (uv[:, 0] < 685) & (uv[:, 1] > 375) & (uv[:, 1] < 590)
    )
    counts = []
    distances = []
    for i in range(900):
        xyz, keep = scans.scan(i)
        xyz = xyz[allowed[keep]]
        camera = xyz @ T[:3, :3].T + T[:3, 3]
        pix = camera @ K.T
        u, v = (pix[:, :2] / pix[:, 2, None]).T
        region = (
            (np.abs(u - center(v)) <= 18.0)
            & (v >= 440)
            & (v < 520)
            & (camera[:, 2] > 0)
        )
        points = xyz[region]
        distance = -points[:, 1]
        amounts = np.abs(points @ n + g["height_m"]) < 0.08
        counts.append([len(points), int(amounts.sum())])
        distances.append(distance)
    total = np.array(counts)
    report = {
        "case": case,
        "decision": "reject",
        "original_run_sha256": digest(f / "run.json"),
        "camera": rgb_camera(),
        "frame_count": len(dark),
        "sweep_count": len(counts),
        "original_expected": run["expected_count"],
        "original_observed": run["observed_count"],
        "original_axis": m["review"]["pixels"]["axis_uv"],
        "ground": g,
        "pixel_rows_inclusive": [440, 519],
        "rgb_half_width_px": 12,
        "black_definition": "max(B,G,R) < 35",
        "dark_fraction_min": float(min(dark)),
        "dark_fraction_median": float(np.median(dark)),
        "projected_lidar_half_width_px": 18,
        "projected_points": int(total[:, 0].sum()),
        "min_points_per_scan": int(total[:, 0].min()),
        "ground_tolerance_m": 0.08,
        "ground_points": int(total[:, 1].sum()),
        "forward_m_p05_p50_p95": np.percentile(
            np.concatenate(distances), [5, 50, 95]
        ).tolist(),
        "reason": "Foreground sign obscures the near transverse region. No identifiable terminal T or observable first bar. No pose inferred from the sign, stand template, other stands or parked aircraft.",
    }
    calibrate.write_json(q / "occlusion.json", report)
    print({k: v for k, v in report.items() if k not in ("ground", "camera")})


if __name__ == "__main__":
    inspect(Path(sys.argv[1]), Path(sys.argv[2]))
