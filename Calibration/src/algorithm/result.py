"""One portable product for both solvers. Contains no references to local paths."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np

from algorithm.runtime import calibrate

from .common import digest, require

SCHEMA = "vdgs.calibration.v1"
LINE_SCHEMA = "vdgs.stand-line.v1"
UPGRADE_SCHEMA = "vdgs.stand-line-upgrade.v1"
FRAMES = {
    "notation": "T_target_from_source @ [x_source,y_source,z_source,1]^T. Matrices stored as rows.",
    "stand": "Terminal T is O. +X away from terminal, +Y left looking along +X, +Z up.",
    "camera": "OpenCV optical frame. +X right, +Y down, +Z forward.",
    "lidar": "OT128. +Z up in sensor axes, azimuth from +Y towards +X.",
    "pixel": "Pixel centers. Top left (0,0), u right, v down. image_size is width,height.",
}


def _metric(value):
    return type(value) in (int, float) and math.isfinite(value)


def build_stand_line(airport, stand, layout_id, rows, observations=None, *, mode=None):
    """Build a self-contained S-frame template or a count-only set of candidates."""
    measured = observations is not None
    require(
        all(isinstance(v, str) and v for v in (airport, stand, layout_id))
        and rows
        and (
            (measured and mode in ("auto", "manual") and len(observations) == len(rows))
            or (not measured and mode is None)
        ),
        "Missing stand identity or asymmetric observations",
    )
    # Both solvers and both library formats supply ascending X. Reject an ambiguous
    # pairing instead of repairing an out-of-order or duplicate measurement.
    line_id = f"{airport}:{stand}"
    stops = []
    for index, row in enumerate(rows):
        number = row["id"]
        x = row["x_m"]
        lo, hi = row["y_range_m"]
        aircraft = row.get("aircraft", "")
        require(
            type(number) is int
            and number == index + 1
            and isinstance(aircraft, str)
            and all(_metric(v) for v in (x, lo, hi))
            and lo <= 0 <= hi
            and lo < hi
            and (x == 0 if index == 0 else x > rows[index - 1]["x_m"]),
            "Invalid ordered stop template",
        )
        observed = observations[index] if measured else None
        if measured:
            require(
                _metric(observed)
                and (index == 0 or observed > observations[index - 1])
                and (index != 0 or mode != "auto" or observed == 0),
                "Invalid observed stop order or automatic origin",
            )
        stops.append(
            {
                "stop_id": number,
                "stop_uid": f"{line_id}:{layout_id}:{number}",
                "aircraft": aircraft,
                "aircraft_labels": aircraft.split(),
                "aircraft_known": bool(aircraft.strip()),
                "template_x_m": x,
                "template_y_range_m": [lo, hi],
                "template_center_s_m": [x, 0.0, 0.0],
                "template_endpoints_s_m": [[x, lo, 0.0], [x, hi, 0.0]],
                "observed_x_m": observed,
                "observed_center_s_m": [observed, 0.0, 0.0] if measured else None,
                "observed_minus_template_x_m": observed - x if measured else None,
                "attributes_source": "template_stops",
                "observation_source": {
                    "auto": "image_peak_from_first_stop",
                    "manual": "image_peak_from_marked_O",
                    None: None,
                }[mode],
                "status": "candidate" if measured else "template_only",
            }
        )
    canonical = json.dumps(
        rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return {
        "schema": LINE_SCHEMA,
        "airport": airport,
        "stand": stand,
        "layout_id": layout_id,
        "frame_id": "S",
        "frame_ref": {
            "line_id": line_id,
            "line_version": hashlib.sha256(canonical).hexdigest(),
            "origin": "FIRST_STOP_CENTERLINE_INTERSECTION",
            "origin_stop_id": stops[0]["stop_id"],
            "x_axis": "OUTBOUND",
            "y_axis": "LEFT_FACING_OUTBOUND",
            "z_axis": "UP",
        },
        "origin_source": {
            "auto": "first_image_peak",
            "manual": "marked_O",
            None: "template",
        }[mode],
        "observation_status": "observed" if measured else "template_only",
        "match_scope": "stop_count_only" if measured else None,
        "association": "ascending_x_order" if measured else None,
        "stand_identity_verified": False,
        "approved": False,
        "template_stops": rows,
        "observed_x_m": observations,
        "stops": stops,
    }


def rgb_camera():
    """Convert the Blender pixel-edge convention to the OpenCV pixel-center convention."""
    cfg = json.loads((calibrate.ROOT / "fleet30.json").read_text())
    K = np.array(cfg["K"], float)
    K[:2, 2] -= 0.5
    return {
        "schema": "vdgs.camera.v1",
        "id": "fleet30_wide",
        "stream": "wide_angle",
        "status": "simulation_nominal",
        "model": "opencv_pinhole",
        "pixel_origin": "center_of_top_left_pixel",
        "image_size": cfg["image_size"],
        "K": K.tolist(),
        "distortion_order": ["k1", "k2", "p1", "p2", "k3"],
        "distortion": cfg["distortion"],
        "rectification": "keep_K_and_size",
    }


def make_result(pose, model, camera, *, mode, ground=None):
    """Package only a matched estimate. Source measurements are never snapped to a layout."""
    match = pose["match"]
    rows = model["stop_lines"]
    manual = mode == "manual"
    require(
        mode in ("auto", "manual") and manual == (ground is not None),
        "Wrong solve mode",
    )
    require(
        match["status"] == "matched"
        and match["scope"] == "stop_count_only"
        and len(rows) == match["expected_count"] == match["observed_count"] > 0
        and model["layout_id"] == pose["layout_id"],
        "Missing or inconsistent stop count",
    )
    if manual:
        stations = [r["x_m"] for r in match["visual"]["observations"]]
        plane = {k: ground[k] for k in ("height_m", "normal", "tilt_deg")}
        plane["source"] = "measured_ot128"
    else:
        stations = [r["measured_x_m"] for r in pose["stop_lines"]]
        plane = {"source": "nominal_installation", "constraints": pose["constraints"]}
    require(len(stations) == len(rows), "Missing image evidence")
    fields = (
        "id",
        "schema",
        "stream",
        "status",
        "model",
        "pixel_origin",
        "image_size",
        "K",
        "distortion_order",
        "distortion",
        "rectification",
    )
    cam = {k: camera[k] for k in fields}
    transforms = {
        k: np.asarray(pose[k], dtype=float)
        for k in (
            "T_stand_from_lidar",
            "T_lidar_from_stand",
            "T_stand_from_camera",
            "T_camera_from_lidar",
        )
    }
    transforms["T_lidar_from_lidar"] = np.eye(4)
    transforms["T_camera_from_stand"] = np.linalg.inv(transforms["T_stand_from_camera"])
    transforms["T_lidar_from_camera"] = np.linalg.inv(transforms["T_camera_from_lidar"])
    require(
        np.allclose(
            transforms["T_stand_from_camera"] @ transforms["T_camera_from_lidar"],
            transforms["T_stand_from_lidar"],
            atol=1e-7,
            rtol=0,
        ),
        "Inconsistent sensor chain",
    )
    blender = transforms["T_stand_from_camera"] @ np.diag([1.0, -1.0, -1.0, 1.0])
    return {
        "schema": SCHEMA,
        "mode": mode,
        "airport": pose["airport"],
        "stand": pose["stand"],
        "layout_id": pose["layout_id"],
        "status": "manual_review" if manual else "estimated",
        "approved": False,
        "translation_unit": "m",
        "coordinate_convention": FRAMES,
        "lidar": {"model": "OT128", "frame": "lidar"},
        "camera": cam,
        "rectified_camera": {
            "K": cam["K"],
            "image_size": cam["image_size"],
            "distortion": [0.0] * 5,
        },
        **{k: M.tolist() for k, M in transforms.items()},
        "position_in_stand_m": {
            name: transforms[f"T_stand_from_{name}"][:3, 3].tolist()
            for name in ("lidar", "camera")
        },
        "blender": {
            "T_stand_from_blender_camera": blender.tolist(),
            "usage": "Camera matrix_world when world = stand. Local +Y up, -Z forward. Already converted.",
        },
        "ground": plane,
        "stand_line": build_stand_line(
            pose["airport"], pose["stand"], pose["layout_id"], rows, stations, mode=mode
        ),
        "match": {
            k: match[k]
            for k in (
                "scope",
                "status",
                "expected_count",
                "observed_count",
                "stand_identity_verified",
            )
        },
        "algorithm_sha256": pose["algorithm_sha256"],
        "provenance": {
            "independent_ground_truth_verified": False,
            "rig_source": "configured_T_camera_from_lidar",
            "profile_status": cam["status"],
            "solver": pose.get("method", "rgb_fixed_mount"),
            "input_height_used": not manual,
        },
    }


def save_success(out, run, pose, model, camera, *, mode, ground=None):
    doc = make_result(pose, model, camera, mode=mode, ground=ground)
    calibrate.write_json(out / "extrinsics.json", pose)
    calibrate.write_json(out / "calibration.json", doc)
    run.update(
        calibration="calibration.json",
        calibration_sha256=digest(out / "calibration.json"),
        schema_version=SCHEMA,
        stand_line_schema=LINE_SCHEMA,
        mode=mode,
        status=doc["status"],
        approved=False,
        layout_id=doc["layout_id"],
        algorithm_sha256=doc["algorithm_sha256"],
        result_writer_sha256=digest(Path(__file__)),
        match_scope=doc["match"]["scope"],
        match_status="matched",
        observed_count=doc["match"]["observed_count"],
        expected_count=doc["match"]["expected_count"],
    )


def finish(out, run, code):
    """Seal useful evidence before exposing the completed run status."""
    run["exit_code"] = code
    if code in (0, 3):
        run["artifacts_sha256"] = {
            p.relative_to(out).as_posix(): digest(p)
            for p in sorted(out.rglob("*"))
            if p.is_file() and p != out / "run.json"
        }
    calibrate.write_json(out / "run.json", run)
    return code
