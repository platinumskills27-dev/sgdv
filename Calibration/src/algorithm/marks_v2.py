"""Seal a distinct candidate for separately annotated Trial29 frames."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

import redis

from . import marked_trial
from .common import digest, require
from .runtime import calibrate
from .trial_v2 import (
    FIELDS,
    Conflict,
    canonical,
    encode,
    geometry,
    lines,
    publish,
    read,
    seal,
    sha,
)


def freeze(d, case, attempt):
    archive = d / "calibration_run"
    root = archive / "marks"
    folder = root
    primary = read(archive / "attempt.json")
    prev = read(archive / "edges/run.json")
    prior = read(archive / "edges/evidence.json")
    require(
        prev["run_id"] == attempt["parent_run_id"]
        and prev["exit_code"] == 3
        and digest(archive / "edges/evidence.json") == prev["evidence_digest"]
        and prev["input_digest"] == sha(prior["inputs"]),
        "Invalid previous run",
    )
    for name, value in prior["files"].items():
        require(
            (archive / name).resolve().is_relative_to(archive)
            and digest(archive / name) == value,
            "Parent evidence changed",
        )
    library = digest(calibrate.library_path(case["airport"]))
    require(
        prior["components"]["library"] == library
        and prior["components"]["runtime"] == calibrate.fingerprint(case["airport"]),
        "Different library or vision runtime",
    )
    components = {
        **prior["components"],
        "marked_trial": digest(marked_trial.__file__),
        "marks_v2": digest(__file__),
    }
    for name, value in prior["components"].items():
        if name not in ("library", "runtime"):
            require(
                value == digest(Path(__file__).with_name(name + ".py")),
                "Prior code drift",
            )
    policy = {
        **prior["policy"],
        "assisted_method": "manual_multiframe",
        "annotation_offsets": marked_trial.OFFSETS,
        "annotation_solver": components["marked_trial"],
    }
    files = {
        **attempt["outputs"],
        "marks/attempt.json": digest(root / "attempt.json"),
        "edges/evidence.json": prev["evidence_digest"],
        "edges/run.json": digest(archive / "edges/run.json"),
    }
    deps = {**prior["inputs"], "annotation_sha256": digest(root / "annotation.json")}
    evidence = {
        "inputs": deps,
        "files": files,
        "components": components,
        "policy": policy,
        "attempts": [attempt],
        "parent_evidence_ref": prev["evidence_ref"],
        "parent_evidence_digest": prev["evidence_digest"],
    }
    blob = canonical(evidence)
    seal(root / "evidence.json", blob)
    common = {
        "run_id": attempt["run_id"],
        "parent_run_id": attempt["parent_run_id"],
        "source_mode": "manual",
        "solver_method": attempt["solver_method"],
        "input_digest": sha(deps),
        "evidence_digest": hashlib.sha256(blob).hexdigest(),
        "evidence_ref": "calibration_run/marks/evidence.json",
        "policy_id": "t29-zhec-assist-4",
        "policy_digest": sha(policy),
        "algorithm_sha256": sha(components),
    }
    run = dict(
        **common,
        case=case,
        attempt_status=attempt["attempt_status"],
        frame_indices=attempt["frame_indices"],
        total=1,
        errors=int(bool(attempt["exit_code"])),
        exit_code=attempt["exit_code"],
        reason=attempt["reason"],
        parent_evidence_digest=prev["evidence_digest"],
    )
    seal(root / "run.json", encode(run))
    if attempt["exit_code"]:
        return None, run
    p = read(folder / "4/fit.json")
    pairs = read(folder / "pairs.json")
    require(len(pairs) == 3 and all(a["pass"] for a in pairs), "Failed pair check")
    require(
        p["stand"] == case["stand"]
        and p["airport"] == case["airport"]
        and p["line_support_samples"] >= 115
        and p["support_m"] >= 15,
        "Fit support",
    )
    cam = read(d / "camera.json")["camera"]
    g = read(archive / "ground.json")
    extrinsics = geometry(p, g)
    seal(root / "extrinsics.json", encode(extrinsics))
    c = dict(
        **common,
        schema="vdgs.calibration.v2",
        airport_code=case["airport"],
        stand_id=case["stand"],
        calib_version=1,
        scene_version=1,
        annotation_source="assistant_visual_annotation",
        approved=False,
        preview_only=True,
        approved_by=None,
        approved_at_ms=None,
        review_ref=None,
        frame_ref={
            "frame_id": "S",
            "origin": "intersection_of_centerline_and_first_stop_line",
            "origin_stop_id": "S1",
            "line_id": "CL" + case["stand"],
            "line_version": "v2",
            "handedness": "right",
            "library_sha256": library,
            "axes": {
                "x": "right_when_facing_apron",
                "y": "along_centerline_away_from_terminal",
                "z": "upward_normal_to_apron",
            },
        },
        extrinsics=extrinsics,
        stand_line=lines(p),
        camera={
            "resolution": cam["image_size"],
            "pixel_convention": "pixel_center_0_0",
            "intrinsic_k": cam["K"],
            "distortion_d": cam["distortion"],
            "distortion_model": "plumb_bob",
            "optical_axes": "x_right_y_down_z_forward",
            "intrinsic_status": cam.get("status"),
        },
        ground={
            "source": "lidar_ransac_plane",
            "lidar_height_m": g["height_m"],
            "normal_in_lidar": g["normal"],
            "input_height_used": False,
            "primary_vs_check_height_diff_m": g["primary_vs_check_height_diff_m"],
            "primary_vs_check_angle_diff_deg": g["primary_vs_check_angle_diff_deg"],
        },
        geometry_quality={
            "control_report_id": None,
            "max_abs_xy_m": None,
            "allowed_abs_xy_m": None,
            "reference_check": "NOT_VERIFIED",
        },
        created_at_ms=primary["origin_ms"],
        config_version=None,
        models_version=None,
        taxonomy="pl-1.0",
        bundle_id="avf-002",
    )
    c["calib_digest"] = sha({k: c[k] for k in FIELDS})
    seal(root / "calibration.json", encode(c))
    return c, run


def execute(d):
    case, a = marked_trial.solve(d)
    c, run = freeze(d, case, a)
    root = d / "calibration_run/marks"
    prefix = f"vdgs:test:{case['replay_id']}:scene:ZHEC:{case['stand']}:"
    client = redis.Redis(
        host="127.0.0.1", port=16379, db=0, socket_timeout=4, socket_connect_timeout=4
    )
    payload = {
        k: run[k]
        for k in (
            "run_id",
            "parent_run_id",
            "input_digest",
            "evidence_digest",
            "solver_method",
            "reason",
        )
    }
    payload.update(scene_version=1, approved=False)
    if c:
        payload.update(
            calib_version=1,
            calib_digest=c["calib_digest"],
            candidate_key=prefix + "calib:candidate:1",
        )
    event = {
        "msg_id": a["run_id"] + "-evt",
        "msg_type": "evt.calib_completed" if c else "evt.calib_failed",
        "airport_code": case["airport"],
        "stand_id": case["stand"],
        "run_id": case["replay_id"],
        "timestamp_ms": a["origin_ms"],
        "payload": payload,
    }
    cursor = publish(client, prefix, event, encode(c) if c else None)
    seal(
        root / (a["run_id"] + ".receipt.json"),
        encode({"stream_id": cursor, "event": event}),
    )
    if c:
        seal(d / "calibration.json", encode(c))
    print(
        encode(
            {
                "case": case,
                "exit_code": a["exit_code"],
                "solver": a["solver_method"],
                "calib_digest": c and c["calib_digest"],
                "reason": a["reason"],
            }
        ).decode()
    )
    return a["exit_code"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    try:
        return execute(parser.parse_args().directory)
    except Conflict as exc:
        print(str(exc), file=sys.stderr)
        return 5
    except redis.RedisError as exc:
        print(str(exc), file=sys.stderr)
        return 4
    except (
        ValueError,
        KeyError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
