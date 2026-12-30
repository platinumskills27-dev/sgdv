"""Dispatch adapter for the existing 06_Scripts/airports/cal346 data/estimate routines.

Use public camera calibration and OT128 ground samples. All alignment, detection
and acceptance gates are those of Calibration/src and the existing cal346 solver.
"""

import hashlib
import json

import cv2 as cv
import numpy as np
from algorithm import ground as ground_module
from algorithm import lidar as lidar_module
from algorithm import result
from algorithm.common import digest, require
from algorithm.ground import consensus, scan_fit
from algorithm.lidar import OT128, packet_times, uint
from algorithm.runtime import calibrate, vision


class Data:
    def __init__(self, reg, case):
        self.reg = reg
        self.video = reg / "rgb.mp4"
        spec = json.loads((reg / "camera.json").read_text())
        cam = spec["camera"]
        require(
            spec["airport"] == case["airport"] == "ZHEC"
            and str(spec["stand"]) == case["stand"]
            and spec["translation_unit"] == "m"
            and cam["image_size"] == [4096, 3000],
            "Wrong stand or image size",
        )
        self.camera = {
            "id": cam.get("id", "case_camera"),
            "schema": "vdgs.camera.v1",
            "stream": cam.get("stream", "short"),
            "status": "simulation_nominal",
            "model": "opencv_pinhole",
            "pixel_origin": "center_of_top_left_pixel",
            "image_size": cam["image_size"],
            "K": cam["K"],
            "distortion": cam["distortion"],
            "distortion_order": ["k1", "k2", "p1", "p2", "k3"],
            "rectification": "keep_K_and_size",
        }
        require(
            all(
                cam.get(k, self.camera[k]) == self.camera[k]
                for k in ("pixel_origin", "distortion_order")
            ),
            "Unsupported camera convention",
        )
        self.K = np.array(cam["K"], float)
        self.D = np.array(cam["distortion"], float)
        self.T = np.array(spec["T_camera_from_lidar"], float)
        require(
            self.K.shape == (3, 3)
            and np.isfinite(self.K).all()
            and self.D.shape == (5,)
            and np.isfinite(self.D).all()
            and self.T.shape == (4, 4)
            and np.allclose(self.T[:3, :3].T @ self.T[:3, :3], np.eye(3), atol=1e-6),
            "Check camera and rig",
        )
        lidar = OT128(reg / "angles.csv", reg / "fire.csv")
        self.tables = lidar.meta
        t = np.loadtxt(reg / "fire.csv", skiprows=2, delimiter=",", usecols=(5, 6)).T
        require(t.shape == (2, 128) and np.isfinite(t).all(), "Invalid firing table")
        packet = reg / "OT128.pcap"
        require(packet.stat().st_size == 712800024, "Unexpected packet count")
        with packet.open("rb") as src:
            require(src.read(4) == b"\xd4\xc3\xb2\xa1", "Bad PCAP header")
        self.a = np.memmap(packet, np.uint8, mode="r", offset=24, shape=(900, 900, 880))
        self.epoch = int(uint(self.a[0], 0, 4)[0])
        self.az = np.arange(900, dtype=int) * 40
        self.us = (np.arange(900, dtype=np.int64) * 100000 + 50000) // 900
        theta = np.deg2rad(
            np.arange(1800)[:, None] * 0.2 + lidar.az + np.tile(t, (900, 1)) * 0.0036
        )
        self.rays = (
            np.stack(
                (
                    np.sin(theta) * np.cos(lidar.elev),
                    np.cos(theta) * np.cos(lidar.elev),
                    np.broadcast_to(np.sin(lidar.elev), theta.shape),
                ),
                axis=-1,
            )
            .reshape(-1, 3)
            .astype("f")
            * 0.004
        )
        self.header = np.frombuffer(bytes.fromhex("eeff01040000800201040201"), np.uint8)

    def scan(self, i):
        a = self.a[i]
        require(
            np.all(uint(a, 8, 4) == 864)
            and np.all(uint(a, 12, 4) == 864)
            and np.all(a[:, 58:70] == self.header)
            and np.all(a[:, 855:860] == [0, 16, 2, 51, 88])
            and np.all(uint(a, 859) == 600),
            "Unexpected OT128 mode",
        )
        require(
            np.all(packet_times(a) == self.epoch * 1000000 + 100000 * i + self.us)
            and np.all(uint(a, 872, 4) == np.arange(900) + 900 * i),
            "OT128 timestamp or sequence",
        )
        require(
            np.all(uint(a, 70) == self.az) and np.all(uint(a, 456) == self.az + 20),
            "Unexpected azimuth",
        )
        units = a[:, 70:842].reshape(-1, 2, 386)[:, :, 2:].reshape(-1, 2, 128, 3)
        d = units[:, :, :, :2].view("<u2").ravel()
        keep = np.flatnonzero(d)
        require(len(keep) > 0, "Empty sweep")
        return self.rays[keep] * d[keep, None], keep

    def ground(self):
        fits = []
        for i in range(0, 450, 50):
            try:
                fits.append(dict(index=i, **scan_fit(self.scan(i)[0])))
            except (RuntimeError, ValueError) as exc:
                fits.append({"index": i, "error": str(exc)})
        return consensus(fits)


KEYS = [0, 60, 120, 180, 240]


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
            if k == KEYS[0]:
                first = raw.copy()
            frames.append(cv.remap(raw, *maps, cv.INTER_LINEAR))
            hashes.append(hashlib.sha256(raw).hexdigest())
    finally:
        cap.release()
    frames = np.stack(frames)
    frames.partition(2, axis=0)
    return frames[2].astype("f"), kr, hashes, first


def estimate(d, out, model, case):
    ground = d.ground()
    calibrate.write_json(out / "ground.json", ground)
    n = np.array(ground["normal"])
    f = np.array([0.0, -1.0, 0.0])
    f -= n * np.dot(f, n)
    f /= np.linalg.norm(f)
    base = np.stack((f, np.cross(n, f), n))
    image, k, hashes, raw = median_image(d)
    require(cv.imwrite(str(out / "frame.png"), raw), "Cannot save original")
    h = ground["height_m"]
    H = k @ np.column_stack(
        (d.T[:3, :3] @ base.T[:, :2], d.T[:3, 3] - h * (d.T[:3, :3] @ n))
    )
    evidence = vision.evidence(image)
    m, b, pts = vision.locate(evidence, H)
    seed, _ = vision.stripe(evidence, H, m, b)
    m, b = vision.refine_axis(image, H, m, b, seed)
    # A crossing can trigger the initial step detector. Scan a wider near margin.
    seed -= 4
    peaks = vision.detect_stops(image, H, m, b, seed)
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
    require(cv.imwrite(str(out / "review.png"), raw), "Cannot save overlay")
    components = {
        "adapter": digest(__file__),
        "ground": digest(ground_module.__file__),
        "lidar": digest(lidar_module.__file__),
        "camera": digest(d.reg / "camera.json"),
        "runtime": calibrate.fingerprint(case["airport"]),
        "tables": d.tables,
    }
    pose = {
        "airport": case["airport"],
        "stand": model["stand"],
        "layout_id": model["layout_id"],
        "algorithm_sha256": hashlib.sha256(
            json.dumps(components, sort_keys=True).encode()
        ).hexdigest(),
        "components": components,
        "frames": KEYS,
        "frame_sha256": hashes,
        "T_stand_from_lidar": L.tolist(),
        "T_lidar_from_stand": np.linalg.inv(L).tolist(),
        "T_stand_from_camera": C.tolist(),
        "T_camera_from_lidar": d.T.tolist(),
        "method": "cal346_ot128_ground_rectified_rgb_median",
        "constraints": {"level_mount": False, "input_height_used": False},
        "line_support_samples": int(supported.sum()),
        "line_fit_median_abs_m": float(np.median(errors[supported])),
        "support_m": span,
        "match": match,
        "centerline_uv": center,
        "review": {
            "image_size": d.camera["image_size"],
            "frame_index": KEYS[0],
            "original_file": "frame.png",
            "file": "review.png",
            "transverse_extents_source": "template",
        },
        "stop_lines": [
            dict(row, measured_x_m=p["x_m"] - peaks[0]["x_m"])
            for row, p in zip(model["stop_lines"], peaks, strict=True)
        ],
    }
    return pose, ground


def solve(directory, case, model, out):
    out.mkdir(exist_ok=False)
    run = {
        "schema": "vdgs.auto-run.v1",
        "mode": "auto",
        "airport": case["airport"],
        "stand": model["stand"],
        "batch": case["batch"],
        "id": case["id"],
        "approved": False,
        "status": "incomplete",
    }
    calibrate.write_json(out / "run.json", run)
    try:
        data = Data(directory, case)
        pose, ground = estimate(data, out, model, case)
        result.save_success(out, run, pose, model, data.camera, mode="auto")
        # result.py normally labels automatic solves with a nominal height.
        # This profile instead estimates ground from the case's single-return scans.
        target = out / "calibration.json"
        doc = json.loads(target.read_text())
        doc["ground"] = {k: ground[k] for k in ("normal", "height_m", "tilt_deg")}
        doc["ground"]["source"] = "measured_ot128"
        doc["provenance"].update(
            input_height_used=False,
            rig_source="case_camera_json",
            ground_source="OT128.pcap",
        )
        calibrate.write_json(target, doc)
        run["calibration_sha256"] = digest(target)
        return result.finish(out, run, 0)
    except vision.MatchFailure as exc:
        calibrate.write_json(
            out / "match_failed.json",
            {
                "status": "match_failed",
                "error": str(exc),
                "diagnostics": exc.diagnostics,
            },
        )
        run.update(status="match_failed", match_status="match_failed", error=str(exc))
        return result.finish(out, run, 3)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        RuntimeError,
        ArithmeticError,
        cv.error,
    ) as exc:
        run.update(status="error", error=str(exc))
        return result.finish(out, run, 2)
