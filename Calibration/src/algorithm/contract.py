"""Shared structural and geometric checks for a single portable calibration."""

import json

import cv2 as cv
import numpy as np

from .common import require
from .result import build_stand_line


def check_product(doc):
    """Check a self-contained product with no live rig, library, annotations or GT."""
    require(
        doc["schema"] == "vdgs.calibration.v1" and doc["translation_unit"] == "m",
        "Unknown coordinate contract",
    )
    require(
        doc["mode"] in ("auto", "manual")
        and doc["status"] == ("estimated" if doc["mode"] == "auto" else "manual_review")
        and doc["approved"] is False,
        "Incorrect release status",
    )
    require(
        doc["lidar"]["model"] == "OT128"
        and all(
            isinstance(doc[k], str) and doc[k]
            for k in ("airport", "stand", "layout_id", "algorithm_sha256")
        ),
        "Incomplete rig identity",
    )
    m = doc["match"]
    rows = doc["stand_line"]["template_stops"]
    obs = np.asarray(doc["stand_line"]["observed_x_m"], float)
    require(
        m["status"] == "matched"
        and m["scope"] == "stop_count_only"
        and m["stand_identity_verified"] is False
        and m["expected_count"] == m["observed_count"] == len(rows) > 0
        and obs.shape == (len(rows),)
        and np.isfinite(obs).all()
        and (np.diff(obs) > 0).all(),
        "Invalid stop count or ordering",
    )
    line = doc["stand_line"]
    legacy = set(line) == {"template_stops", "observed_x_m"}
    if not legacy:
        expected = build_stand_line(
            doc["airport"],
            doc["stand"],
            doc["layout_id"],
            rows,
            line["observed_x_m"],
            mode=doc["mode"],
        )
        # Canonical JSON also distinguishes false from 0 and true from 1.
        require(
            expected.keys() <= line.keys()
            and json.dumps(
                {k: line[k] for k in expected}, sort_keys=True, allow_nan=False
            )
            == json.dumps(expected, sort_keys=True, allow_nan=False),
            "Inconsistent S-frame stop attributes",
        )
    cam = doc["camera"]
    K = np.asarray(cam["K"], float)
    D = np.asarray(cam["distortion"], float)
    require(
        cam["model"] == "opencv_pinhole"
        and cam["pixel_origin"] == "center_of_top_left_pixel"
        and cam["distortion_order"] == ["k1", "k2", "p1", "p2", "k3"]
        and len(cam["image_size"]) == 2
        and all(type(x) is int and x > 0 for x in cam["image_size"])
        and K.shape == (3, 3)
        and D.shape == (5,)
        and np.isfinite(K).all()
        and np.isfinite(D).all()
        and K[0, 0] > 0
        and K[1, 1] > 0
        and np.array_equal(K[2], [0, 0, 1])
        and K[1, 0] == K[0, 1] == 0,
        "Invalid pinhole model or pixel convention",
    )
    rect = doc["rectified_camera"]
    require(
        rect["K"] == cam["K"]
        and rect["image_size"] == cam["image_size"]
        and rect["distortion"] == [0.0] * 5,
        "Rectified camera mismatch",
    )
    matrices = {}
    for target, source in (
        ("stand", "lidar"),
        ("lidar", "stand"),
        ("stand", "camera"),
        ("camera", "stand"),
        ("camera", "lidar"),
        ("lidar", "camera"),
        ("lidar", "lidar"),
    ):
        key = f"T_{target}_from_{source}"
        t = np.array(doc[key], float)
        require(
            t.shape == (4, 4)
            and np.isfinite(t).all()
            and np.array_equal(t[3], [0, 0, 0, 1]),
            f"Invalid {key}",
        )
        r = t[:3, :3]
        require(
            abs(np.linalg.det(r) - 1) < 1e-7
            and np.max(np.abs(r.T @ r - np.eye(3))) < 1e-7,
            f"Invalid rotation in {key}",
        )
        matrices[target, source] = t
    diffs = [v @ matrices[b, a] - np.eye(4) for (a, b), v in matrices.items()]
    lidar = matrices["stand", "lidar"]
    camera = matrices["stand", "camera"]
    diffs.extend(
        [
            matrices["lidar", "lidar"] - np.eye(4),
            camera @ matrices["camera", "lidar"] - lidar,
            camera @ np.diag([1.0, -1.0, -1.0, 1.0])
            - doc["blender"]["T_stand_from_blender_camera"],
        ]
    )
    error = float(np.max(np.abs(diffs)))
    require(error < 1e-7, "Inconsistent sensor chain or inverse")
    for name, T in (("lidar", lidar), ("camera", camera)):
        require(
            doc["position_in_stand_m"][name] == T[:3, 3].tolist(),
            "Sensor position does not match pose",
        )
    if doc["mode"] == "manual":
        require(
            np.allclose(doc["ground"]["normal"], lidar[2, :3], atol=1e-7, rtol=0)
            and abs(doc["ground"]["height_m"] - lidar[2, 3]) < 1e-7,
            "Ground differs from pose",
        )
    xyz = matrices["camera", "stand"][:3, 3]
    require(xyz[2] > 0, "Stand origin behind camera")
    uv = cv.projectPoints(xyz[None], np.zeros(3), np.zeros(3), K, D)[0].reshape(2)
    require(np.isfinite(uv).all(), "Invalid projected origin")
    return {
        "max_chain_abs": error,
        "origin_raw_uv_px": uv.tolist(),
        "stop_count": len(obs),
        "stand_line_schema": line.get("schema"),
        "first_observed_x_m": float(obs[0]),
        "stop_identity_verified": False,
        "independent_ground_truth_verified": False,
        "approved": False,
    }
