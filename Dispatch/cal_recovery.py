"""Read wide-angle simulation data using the dispatch decoder and standard calibration."""

import json
from pathlib import Path

import cv2 as cv
import numpy as np
from algorithm import pose, result
from algorithm.common import digest, require
from algorithm.lidar import OT128, uint
from algorithm.runtime import calibrate, vision

from cal_camera import Data


class WideScans(Data):
    # Same 900-packet single-return format as the short-focus captures.
    # No camera file exists here. Use only the angle/fire tables and packets.
    def __init__(self, reg):
        self.reg = reg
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


def evidence(frame, H):
    """Evaluate every native longitudinal row through the entire fixed scan corridor."""
    # Plane projection v=(aX+b)/(cX+d) on Y=0. Invert at native integer pixel rows.
    lo, hi = -2.0, 17.5

    def v(x):
        return (H[1, 0] * x + H[1, 2]) / (H[2, 0] * x + H[2, 2])

    def x(r):
        return (H[1, 2] - H[2, 2] * r) / (H[2, 0] * r - H[1, 0])

    rows = np.arange(np.ceil(v(hi)), np.floor(v(lo)) + 1)
    left = np.arange(0.20, 0.601, 0.025)
    ys = np.r_[left, -left]
    gr = cv.cvtColor(frame, cv.COLOR_BGR2GRAY).astype("f")

    def stripe(r):
        xx, yy = np.broadcast_arrays(x(r[:, None]), ys[None, :])
        uv = cv.perspectiveTransform(np.stack([xx, yy], axis=-1).astype("f"), H)
        require(
            np.all((uv > 1) & (uv < [gr.shape[1] - 2, gr.shape[0] - 2])), "Partial scan"
        )
        return cv.remap(gr, uv, None, cv.INTER_LINEAR)

    # Signed distance to interpolated background. Measure both arms independently.
    strength = abs(stripe(rows) - 0.5 * (stripe(rows - 1) + stripe(rows + 1)))
    return rows, np.median(strength.reshape(len(rows), 2, -1), axis=2)


def check_bars(frame, H, points):
    # First detect ALL transverse responses over the full search window, before using
    # clicks or the catalog. Consecutive rows form one edge pair. No template widths.
    rows, s = evidence(frame, H)
    signal = np.where(s.max(1) >= 10.0)[0]
    groups = (
        np.split(signal, np.where(np.diff(signal) > 1)[0] + 1) if signal.size else []
    )
    bars = []
    for part in groups[::-1]:
        index = part[np.argmax(s[part].sum(1))]
        bars.append(
            {
                "row": float(rows[index]),
                "extent": rows[part].tolist(),
                "arm_max": s[part].max(0).tolist(),
            }
        )
    peaks = vision.detect_stops(frame, H, 0.0, 0.0, 0.0)
    detections = []
    for peak in peaks:
        x = peak["x_m"]
        det = H @ np.array([x, 0.0, 1.0])
        detections.append(dict(peak, row=float(det[1] / det[2])))
    valid = len(bars) == len(points)
    supported = []
    for bar, point in zip(bars, points):
        nearby = [p for p in detections if abs(p["row"] - point[1]) <= 1.5]
        ok = (
            len(nearby) == 1
            and abs(bar["row"] - point[1]) <= 1.5
            and min(bar["arm_max"]) >= 10
            and len(bar["extent"]) <= 4
        )
        valid &= ok
        if ok:
            supported.append(nearby[0]["x_m"])
    return {
        "transverse_bars": bars,
        "original_peaks": detections,
        "valid": bool(valid),
        "supported_x_m": supported,
        "rows": rows.tolist(),
        "arm_scores": s.tolist(),
    }


def manual307(d, out):
    import hashlib
    import shutil

    from algorithm import manual
    from algorithm.redis_output import load_result
    from tests.validation.check import read, verify_files
    from tests.validation.inspect_run import add_links, inspect_run

    case = read(d / "case.json")
    require(
        case
        == {
            "airport": "ZHEC",
            "batch": "ZHEC_20261224_145656_4f12d958",
            "id": "01",
            "stand": "307",
        },
        "Wrong case for these clicks",
    )
    old = d / "calibration_run"
    require(
        verify_files(old, read(old / "run.json")) is None
        and not (d / "calibration.json").exists(),
        "Expected original unresolved rejection",
    )
    frame = old / "frame.png"
    require(
        digest(frame)
        == "d2a966a543cd89f00dad589d618c4662e13567daf1dca443e21bc094b3c1031d",
        "Different annotated still",
    )
    out.mkdir(exist_ok=False)
    archive = out / "review"
    archive.mkdir()
    shutil.copyfile(frame, archive / "frame.png")
    camera = result.rgb_camera()
    calibrate.write_json(archive / "camera.json", camera)
    model = calibrate.lookup(case["stand"], airport=case["airport"])
    key = model["layout_id"]
    # Fixed manual annotation of the original 1280x720 frame 225, not a projection
    # from the template. O and X alone determine position and yaw.
    pts = {
        "O": [615.0, 530.0],
        "X": [550.0, 425.0],
        "A": [595.5, 530.0],
        "B": [631.0, 530.0],
    }
    marks = [pts["O"], [610.0, 522.0], [605.0, 514.0]]
    ann = {
        "schema": "vdgs.manual-annotation.v1",
        "status": "manual_review",
        "airport": case["airport"],
        "stand": case["stand"],
        "layout_id": key,
        "points_px": pts,
        "occluded": [],
        "marked_intersections_px": marks,
        "annotation_source": "assistant_visual_annotation_of_raw_frame",
        "selected_video_index": 225,
        "source": {
            "kind": "image",
            "name": "frame.png",
            "image_size": [1280, 720],
            "frame_index": None,
            "sha256": digest(frame),
            "size_bytes": frame.stat().st_size,
        },
        "template": {
            "unit": "m",
            "source": {"airport": case["airport"]},
            "layouts": {key: {"stop_lines": model["stop_lines"]}},
        },
    }
    calibrate.write_json(archive / "annotation.json", ann)
    ann, raw, lens = pose.annotation_inputs(
        archive / "annotation.json",
        archive / "frame.png",
        case["airport"],
        case["stand"],
        archive / "camera.json",
        "wide_angle",
    )
    model = pose.checked_layout(ann)
    scans = WideScans(d)
    g = scans.ground()
    calibrate.write_json(out / "ground.json", g)
    p = pose.solve(pts, lens, g, vision.T)
    H = pose.homography(p, lens.K)
    original = pose.check_template(p, lens, model, lens.frame(raw))
    calibrate.write_json(out / "rejected_single_frame.json", original)
    cfg = read(calibrate.ROOT / "fleet30.json")
    keys = cfg["frame_indices"]
    frames, hashes = calibrate.read_video(d / "rgb.mp4", cfg, keys, full=True)
    require(
        np.array_equal(raw, frames[keys.index(225)]), "Annotation does not match video"
    )
    # Independently check horizontal support in all 7 original frames, unmodified
    # high-pass candidates, click locations, and full scan extent.
    details = [
        dict(frame=i, **check_bars(lens.frame(im), H, marks))
        for i, im in zip(keys, frames, strict=True)
    ]
    calibrate.write_json(
        out / "all_frames.json", {"frame_sha256": hashes, "frames": details}
    )
    require(
        all(t["valid"] for t in details),
        "Not all 7 frames confirm every manually marked bar, or extra bar",
    )
    measured = np.array([t["supported_x_m"] for t in details])
    require(np.max(np.ptp(measured, axis=0)) <= 0.10, "Cross-frame inconsistency")
    peaks = [
        {"x_m": float(x), "source": "median_seven_confirmed_image_peaks"}
        for x in np.median(measured, axis=0)
    ]
    rows = model["stop_lines"]
    visual = vision.assess_layout(rows, peaks, vision.display_slots(rows, peaks))
    match = {
        "visual": visual,
        "status": visual["status"],
        "scope": visual["scope"],
        "scan_depth_m": vision.SCAN_DEPTH_M,
        "expected_count": visual["expected_count"],
        "observed_count": visual["observed_count"],
        "reasons": [],
        "stand_identity_verified": False,
        "method": "manual_crossbars_with_seven_frame_transverse_confirmation",
    }
    from cal_camera import __file__ as decoder_path

    components = {
        "vision": calibrate.fingerprint("ZHEC"),
        "manual": digest(pose.__file__),
        "adapter": digest(__file__),
        "decoder": digest(decoder_path),
        "ground": digest(Path(manual.__file__).with_name("ground.py")),
        "lidar": digest(Path(manual.__file__).with_name("lidar.py")),
        "tables": scans.tables,
    }
    fp = hashlib.sha256(json.dumps(components, sort_keys=True).encode()).hexdigest()
    p.update(
        stand=case["stand"],
        airport=case["airport"],
        layout_id=key,
        algorithm_sha256=fp,
        method="manual_OX_measured_OT128_seven_frame_transverse_confirmation",
        status="manual_review",
        approved=False,
        match=match,
        camera_id=camera["id"],
        camera_status=camera["status"],
        height_input_used=False,
        points_raw_px=pts,
        image_sha256=digest(frame),
        components=components,
    )
    calibrate.write_json(archive / "manual_pose.json", p)
    window = {"epoch_us": scans.epoch * 1000000, "start_offset_us": 0, "sweeps": 900}
    snaps = {}
    for i in (0, 225, 450, 899):
        xyz, keep = scans.scan(i)
        intensity = (
            scans.a[i, :, 70:842].reshape(-1, 2, 386)[:, :, 2:].reshape(-1, 3)[keep, 2]
        )
        snaps[i] = np.column_stack([xyz, intensity]).astype("f")
    np.save(archive / "synchronized_lidar.npy", snaps[225], allow_pickle=False)
    manual.export_points(
        archive, None, snaps, window, np.array(p["T_stand_from_lidar"])
    )
    run = dict(
        schema="vdgs.field-run.v1",
        mode="manual",
        frame_file="frame.png",
        sync={
            "lidar_bin": 225,
            "source": "common_simulation_10hz_indices",
            "video_sha256": digest(d / "rgb.mp4"),
        },
        window=window,
        clouds="samples",
        **case,
        original_failure_sha256=digest(old / "run.json"),
        pcap_sha256=digest(d / "OT128.pcap"),
        method=p["method"],
        approved=False,
    )
    result.save_success(out, run, p, model, camera, mode="manual", ground=g)
    product = read(out / "calibration.json")
    product["provenance"]["recovery"] = {
        "method": p["method"],
        "raw_image_sha256": digest(frame),
        "original_status": "match_failed",
        "original_manual_detector_status": original["status"],
        "original_manual_detector_count": original["observed_count"],
        "raw_clicks": pts,
        "bar_clicks": marks,
        "verified_frames": keys,
        "source": "assistant_visual_annotation",
        "manual_approval": False,
        "description": "Seven independent fixed RGB frames. Full depth transverse census, both arms, original image peaks and manual centres must agree. No template positions fitted.",
    }
    calibrate.write_json(out / "calibration.json", product)
    run["calibration_sha256"] = digest(out / "calibration.json")
    result.finish(out, run, 0)
    _, _, sha = load_result(out)
    check = out.parent / (out.name + "-validation")
    check.mkdir()
    report = inspect_run(out, check)
    require(report["status"] == "consistent", "Failed independent validation")
    calibrate.write_json(check / "validation.json", report)
    add_links(check, None)
    print(sha, report)
    print("positions", measured.tolist())
    print("ground", g["height_m"], "origin", p["t_stand_from_lidar_m"])
    return sha
