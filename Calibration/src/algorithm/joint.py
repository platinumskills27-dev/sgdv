"""ZHEC 10 Hz single-return OT128 and distorted RGB solver, from Dispatch/cal_camera."""

import hashlib
import json

import cv2 as cv
import numpy as np
from algorithm import ground as ground_module
from algorithm import lidar as lidar_module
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
            "status": cam.get("status","simulation_nominal"),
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
            and min(self.K[0,0],self.K[1,1])>0
            and np.allclose(self.K[2], [0,0,1])
            and self.D.shape == (5,)
            and np.isfinite(self.D).all()
            and self.T.shape == (4, 4)
            and np.isfinite(self.T).all()
            and np.allclose(self.T[3],[0,0,0,1]) and np.linalg.det(self.T[:3,:3])>0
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

    def fits(self, indices):
        fits = []
        for i in indices:
            cloud, _ = self.scan(i)  # Malformed packets are never dropped.
            try:
                fits.append(dict(index=i, **scan_fit(cloud)))
            except (RuntimeError, ValueError) as exc:
                fits.append({"index": i, "error": str(exc)})
        return fits

    def ground(self, out):
        ground = consensus(self.fits(PRIMARY))
        checks = self.fits(CHECK)
        ground["check_samples"] = checks
        calibrate.write_json(out / "ground.json",ground)
        consensus(checks)
        valid = [s for s in checks if "normal" in s]
        dh = max(abs(s["height_m"] - ground["height_m"]) for s in valid)
        da = max(float(np.degrees(np.arccos(np.clip(np.dot(s["normal"], ground["normal"]), -1, 1)))) for s in valid)
        ground.update(primary_vs_check_height_diff_m=dh,primary_vs_check_angle_diff_deg=da)
        calibrate.write_json(out / "ground.json",ground)
        require(dh<=HEIGHT_GATE and da<=ANGLE_GATE, "Held-out ground disagreement")
        return ground


PRIMARY = list(range(0,401,50))
CHECK = list(range(25,401,50))
HEIGHT_GATE,ANGLE_GATE = 0.10,0.30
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
    cv.setNumThreads(2)
    review = out / "review"
    review.mkdir()
    np.save(review / "cloud_lidar.npy",d.scan(0)[0],allow_pickle=False)
    ground = d.ground(out)
    n = np.array(ground["normal"])
    f = np.array([0.0, -1.0, 0.0])
    f -= n * np.dot(f, n)
    f /= np.linalg.norm(f)
    base = np.stack((f, np.cross(n, f), n))
    image, k, hashes, raw = median_image(d)
    require(cv.imwrite(str(review / "frame.png"), raw), "Cannot save original")
    h = ground["height_m"]
    H = k @ np.column_stack(
        (d.T[:3, :3] @ base.T[:, :2], d.T[:3, 3] - h * (d.T[:3, :3] @ n))
    )
    calibrate.write_json(review/"frames.json", {"indices":KEYS,"sha256_raw_bgr":hashes})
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
    require(cv.imwrite(str(review / "review.png"), raw), "Cannot save overlay")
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
            "original_file": "review/frame.png",
            "file": "review/review.png",
            "transverse_extents_source": "template",
        },
        "stop_lines": [
            dict(row, measured_x_m=p["x_m"] - peaks[0]["x_m"])
            for row, p in zip(model["stop_lines"], peaks, strict=True)
        ],
    }
    return pose, ground


def solve_once(directory):
    """Freeze one trial fit. Redis retries use frozen evidence and never refit."""
    import re
    from pathlib import Path
    from .common import digest

    d = Path(directory)
    require(re.fullmatch(r"/dev/shm/trial29/(000[1-9]|0010)",str(d)) and d.resolve()==d and (d/"input.ready").is_file(), "Invalid or unready trial")
    case=json.loads((d/"case.json").read_bytes())
    require(case.get("batch")=="ZHEC_TEST10_20261228" and case["airport"]=="ZHEC" and case["id"]==d.name and case["replay_id"]=="t29-"+d.name and re.fullmatch(r"[0-9]{3}",case["stand"]), "Wrong trial identity")
    hashes = {}
    names={"rgb.mp4","camera.json","angles.csv","fire.csv","OT128.pcap"}
    for line in (d/"inputs.sha256").read_text().splitlines():
        value,name=line.split()
        require(name in names and name not in hashes and (d/name).resolve()==d/name and digest(d/name)==value,"Trial input changed")
        hashes[name]=value
    require(set(hashes)==names, "Incomplete inputs")
    hashes["case.json"]=digest(d/"case.json")
    out=d/"calibration_run"
    if (out/"attempt.json").exists():
        attempt=json.loads((out/"attempt.json").read_bytes())
        require(attempt["inputs"]==hashes and attempt["solver_sha256"]==digest(__file__),"Changed inputs or solver")
        return case,attempt
    require(not (d/"calibration.json").exists(),"Candidate already exists")
    out.mkdir()
    attempt={"inputs":hashes,"solver_sha256":digest(__file__),"reason":None,"exit_code":0,
             "attempt_status":"solved","frame_indices":KEYS,"run_id":case["replay_id"]+"-cal-1","parent_run_id":None,
             "source_mode":"auto","solver_method":"rgb_ot128_ground"}
    try:
        model=calibrate.lookup(case["stand"],airport=case["airport"])
        data=Data(d,case)
        attempt["origin_ms"]=data.epoch*1000
        pose,ground=estimate(data,out,model,case)
        calibrate.write_json(out/"fit.json",pose)
    except (ValueError, RuntimeError, KeyError, cv.error, OSError, IndexError, np.linalg.LinAlgError) as exc:
        code=3 if (out/"review/frames.json").is_file() else 2
        attempt.update(exit_code=code,attempt_status="match_failed" if code==3 else "input_failed",reason=str(exc))
        calibrate.write_json(out/"match_failed.json",getattr(exc,"diagnostics",{"reason":str(exc)}))
    attempt["outputs"]={str(p.relative_to(out)):digest(p) for p in sorted(out.rglob("*")) if p.is_file()}
    calibrate.write_json(out/"attempt.json",attempt)
    return case,attempt
