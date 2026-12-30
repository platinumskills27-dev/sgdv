"""Read-only Trial29 candidate, evidence chain, Redis and raw S1 spot check."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import cv2 as cv
import numpy as np
import redis

from algorithm.common import digest, require

FIELDS = (
    "schema",
    "airport_code",
    "stand_id",
    "calib_version",
    "source_mode",
    "solver_method",
    "policy_id",
    "policy_digest",
    "input_digest",
    "evidence_digest",
    "algorithm_sha256",
    "frame_ref",
    "extrinsics",
    "camera",
    "ground",
    "stand_line",
    "geometry_quality",
)


def read(p):
    return json.loads(p.read_bytes())


def encode(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()


def sha(value):
    # Independently canonicalize via an ordered property list. Arrays keep their order.
    program = """
const keys=new Set();
const tree=JSON.parse(require('fs').readFileSync(0,'utf8'),(name,v)=>{keys.add(name);return v});
process.stdout.write(JSON.stringify(tree,Array.from(keys).sort()))
"""
    p = subprocess.run(
        [str(Path(sys.executable).with_name("node")), "-e", program],
        input=encode(value),
        capture_output=True,
        timeout=10,
        check=True,
    )
    return hashlib.sha256(p.stdout).hexdigest()


INPUTS = {"case.json", "camera.json", "rgb.mp4", "angles.csv", "fire.csv", "OT128.pcap"}


def check_evidence(d, ref, expected, seen):
    root = d / "calibration_run"
    path = d / ref
    require(
        path.resolve().is_relative_to(root)
        and path not in seen
        and digest(path) == expected,
        "Broken evidence reference",
    )
    seen.add(path)
    e = read(path)
    for name, value in e["files"].items():
        f = root / name
        require(
            f.resolve().is_relative_to(root) and digest(f) == value,
            "Changed evidence: " + name,
        )
    if "parent_evidence_ref" in e:
        check_evidence(d, e["parent_evidence_ref"], e["parent_evidence_digest"], seen)
    return e


def inspect_paint(image, C, K, D):
    # Check the centerline in a short region above S1 independently of the solver.
    # No calibration adjustment is made. This is image consistency, not ground truth.
    inverse = np.linalg.inv(C)
    pts = np.c_[np.zeros(401), np.linspace(0, 1, 401), np.zeros(401)]
    u, v = (
        cv.projectPoints(pts, cv.Rodrigues(inverse[:3, :3])[0], inverse[:3, 3], K, D)[0]
        .reshape(-1, 2)
        .T
    )
    offsets = []
    lateral = []
    for r in range(round(v[0]) - 28, round(v[0]) - 11):
        x = float(np.interp(r, v[::-1], u[::-1]))
        start = round(x) - 48
        stripe = image[r, start : start + 97].astype(float)
        if len(stripe) != 97:
            continue
        lum = stripe[:, 1:].mean(1)
        # Two dark outlines on either side of the bright longitudinal paint.
        candidates = (
            np.flatnonzero(
                (lum[1:-1] < 100) & (lum[1:-1] <= lum[:-2]) & (lum[1:-1] < lum[2:])
            )
            + 1
        )
        pairs = [
            (lum[a] + lum[b], (a + b) / 2)
            for a in candidates
            for b in candidates
            if 22 <= b - a <= 40
            and lum[(a + b) // 2] > 160
            and lum[(a + b) // 2] - stripe[(a + b) // 2, 0] > 45
        ]
        if pairs:
            center = start + min(pairs)[1]
            offsets.append(float(center - x))
            xy = cv.undistortPoints(np.array([[[center, r]]]), K, D).reshape(2)
            ray = C[:3, :3] @ np.r_[xy, 1.0]
            lateral.append(float(C[0, 3] - C[2, 3] * ray[0] / ray[2]))
    return {
        "s1_projected_px": [float(u[0]), float(v[0])],
        "usable_rows": len(offsets),
        "stripe_median_x_s_m": float(np.median(lateral)) if len(lateral) >= 9 else None,
        "stripe_minus_projection_median_px": float(np.median(offsets))
        if len(offsets) >= 9
        else None,
    }


def audit(d, *, files_only=False):
    require(
        re.fullmatch(r"/dev/shm/trial29/(000[1-9]|0010)", str(d)) and d.resolve() == d,
        "Invalid trial",
    )
    case = read(d / "case.json")
    c = read(d / "calibration.json")
    require(
        case["batch"] == "ZHEC_TEST10_20261228"
        and case["airport"] == c["airport_code"] == "ZHEC"
        and case["id"] == d.name
        and c["stand_id"] == case["stand"]
        and case["replay_id"] == "t29-" + d.name
        and re.fullmatch(r"[0-9]{3}", case["stand"]),
        "Identity",
    )
    require(
        c["schema"] == "vdgs.calibration.v2"
        and c["approved"] is False
        and c["preview_only"] is True
        and c["frame_ref"]["origin_stop_id"] == "S1"
        and c["frame_ref"]["frame_id"] == "S"
        and c["geometry_quality"]["reference_check"] == "NOT_VERIFIED",
        "Authority",
    )
    require(sha({k: c[k] for k in FIELDS}) == c["calib_digest"], "Candidate digest")
    e = check_evidence(d, c["evidence_ref"], c["evidence_digest"], set())
    require(
        sha(e["inputs"]) == c["input_digest"]
        and sha(e["policy"]) == c["policy_digest"]
        and sha(e["components"]) == c["algorithm_sha256"],
        "Dependency digest",
    )
    require(set(e["inputs"]["files"]) == INPUTS, "Unexpected input")
    missing = []
    for name, value in e["inputs"]["files"].items():
        if not (d / name).is_file():
            missing.append(name)
        else:
            require(digest(d / name) == value, "Input drift")
    folder = (d / c["evidence_ref"]).parent
    require(
        read(folder / "run.json")["exit_code"] == 0
        and read(folder / "calibration.json") == c,
        "Run status",
    )
    if c["source_mode"] == "manual":
        require(
            digest(folder / "annotation.json") == e["inputs"]["annotation_sha256"]
            and c["annotation_source"] == "assistant_visual_annotation",
            "Annotation source",
        )
    for stop in c["stand_line"]["stops"]:
        require(
            stop["observed_center_s_m"] == [0, stop["observed_y_m"], 0]
            and stop["observed_bar_s_m"] == [None, None],
            "Stop provenance",
        )
    prefix = f"vdgs:test:{case['replay_id']}:scene:ZHEC:{case['stand']}:"
    receipt = read(folder / (c["run_id"] + ".receipt.json"))
    event = receipt["event"]
    require(
        event["msg_type"] == "evt.calib_completed"
        and event["run_id"] == case["replay_id"]
        and event["payload"]["run_id"] == c["run_id"]
        and event["payload"]["candidate_key"] == prefix + "calib:candidate:1"
        and event["payload"]["calib_digest"] == c["calib_digest"]
        and event["payload"]["evidence_digest"] == c["evidence_digest"],
        "Frozen receipt",
    )
    events = None
    if not files_only:
        client = redis.Redis(host="127.0.0.1", port=16379, db=0, socket_timeout=3)
        keys = [
            prefix + k for k in ("calib:candidate:1", "calib:latest", "calib:active")
        ]
        require(
            client.mget(keys) == [encode(c), encode(c), None]
            and all(client.pttl(k) == -1 for k in keys[:2]),
            "Redis mismatch",
        )
        events = client.xrange(prefix + "events:calibration")
        require(
            events[-1]
            == (receipt["stream_id"].encode(), {b"json": encode(receipt["event"])})
            and receipt["event"]["payload"]["calib_digest"] == c["calib_digest"],
            "Publication receipt",
        )
    ext = c["extrinsics"]
    L, C, R, inv = (
        np.array(ext[k])
        for k in (
            "T_S_from_lidar",
            "T_S_from_camera",
            "T_camera_from_lidar",
            "T_lidar_from_S",
        )
    )
    require(
        np.max(abs(C @ R - L)) < 1e-6 and np.max(abs(inv @ L - np.eye(4))) < 1e-6,
        "Matrix chain",
    )
    points = np.load(d / "calibration_run/review/cloud_lidar.npy", allow_pickle=False)
    x, y, z = points.T
    patch = points[(abs(x) < 18) & (y < -10) & (y > -40) & (z < 0)]
    ground_z = patch @ L[2, :3] + L[2, 3]
    image = cv.imread(str(d / "calibration_run/review/frame.png"))
    K = np.array(c["camera"]["intrinsic_k"])
    D = np.array(c["camera"]["distortion_d"])
    return {
        "case": case["id"],
        "stand": c["stand_id"],
        "solver": c["solver_method"],
        "calib_digest": c["calib_digest"],
        "input_files_released": missing,
        "events": None if files_only else len(events),
        "redis_check": "not_requested" if files_only else "live_readback",
        "position_s_m": L[:3, 3].tolist(),
        "stops_y_m": [s["observed_y_m"] for s in c["stand_line"]["stops"]],
        "ground_scan0_patch_count": len(patch),
        "ground_scan0_median_abs_z_m": float(np.median(abs(ground_z))),
        **inspect_paint(image, C, K, D),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--files-only",
        action="store_true",
        help="Verify archived evidence and receipt without Redis",
    )
    args = parser.parse_args()
    print(encode(audit(args.directory, files_only=args.files_only)).decode())
