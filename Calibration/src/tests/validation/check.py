"""Read-only consistency checks. These do not measure absolute accuracy."""

import csv
import json
from pathlib import Path

import numpy as np

from algorithm.common import digest, require
from algorithm.contract import check_product

__all__ = ["check_clouds", "check_product", "read", "verify_files"]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify_files(folder, run):
    """Read only sealed inputs inside the run, including each exported sweep."""
    hashes = run["artifacts_sha256"]
    require(
        run["mode"] in ("manual", "auto")
        and run["exit_code"] in (0, 3)
        and run["approved"] is False
        and hashes,
        "Run is incomplete or invalid",
    )
    required = (
        {"calibration.json", "extrinsics.json"}
        if run["exit_code"] == 0
        else {"match_failed.json"}
    )
    if run["mode"] == "auto":
        required.update(["review.png", "frame.png"])
    else:
        frame = run["frame_file"]
        require(
            frame in ("frame.png", "frame.jpg", "frame.jpeg", "frame.webp"),
            "Invalid frame name",
        )
        required.update(
            [
                "ground.json",
                "review/" + frame,
                "review/camera.json",
                "review/annotation.json",
                "review/manual_pose.json",
                "review/clouds/frames.csv",
            ]
        )
        if run["sync"]:
            required.add("review/synchronized_lidar.npy")
    require(required <= hashes.keys(), "Incomplete evidence manifest")
    base = folder.resolve()
    for name, expected in hashes.items():
        path = folder / name
        require(
            not Path(name).is_absolute()
            and path.resolve().is_relative_to(base)
            and path.is_file()
            and digest(path) == expected,
            f"Evidence hash mismatch: {name}",
        )
    if run["exit_code"] == 3:
        require(
            run["status"] == "match_failed"
            and not (folder / "calibration.json").exists()
            and not (folder / "extrinsics.json").exists(),
            "Rejected run exposes calibration",
        )
        return None
    doc = read(folder / "calibration.json")
    require(
        run["calibration_sha256"] == hashes["calibration.json"]
        and not (folder / "match_failed.json").exists(),
        "Run has mixed results",
    )
    pose = read(folder / "extrinsics.json")
    for key in ("algorithm_sha256", "stand", "airport", "layout_id"):
        require(doc[key] == run[key] == pose[key], f"Run metadata differs: {key}")
    for key in (
        "T_stand_from_lidar",
        "T_stand_from_camera",
        "T_camera_from_lidar",
        "T_lidar_from_stand",
    ):
        require(doc[key] == pose[key], f"Pose differs: {key}")
    require(
        run["mode"] == doc["mode"]
        and run["status"] == doc["status"]
        and all(
            run[k] == doc["match"][k] == pose["match"][k]
            for k in ("expected_count", "observed_count")
        ),
        "Run summary differs",
    )
    observed = (
        [r["x_m"] for r in pose["match"]["visual"]["observations"]]
        if run["mode"] == "manual"
        else [r["measured_x_m"] for r in pose["stop_lines"]]
    )
    require(
        doc["stand_line"]["observed_x_m"] == observed
        and doc["stand_line"].get("schema") == run.get("stand_line_schema"),
        "Stop observations differ from sealed evidence",
    )
    return doc


def check_clouds(folder, run, pose):
    clouds = folder / "review/clouds"
    with (clouds / "frames.csv").open() as file:
        records = list(csv.DictReader(file))
    window = run["window"]
    n = window["sweeps"]
    sync = run["sync"]
    chosen = {0, n // 2, n - 1}
    if sync:
        chosen.add(sync["lidar_bin"])
    expected = list(range(n)) if run["clouds"] == "all" else sorted(chosen)
    require([int(r["index"]) for r in records] == expected, "Incomplete cloud index")
    returns = 0
    residual = None
    for row, i in zip(records, expected, strict=True):
        name = f"{i:06d}.npy"
        require(
            row["file"] == name and "review/clouds/" + name in run["artifacts_sha256"],
            "Missing cloud in manifest",
        )
        p = np.load(clouds / name, allow_pickle=False)
        require(
            p.shape == (int(row["returns"]), 4) and np.isfinite(p).all(),
            "Invalid point cloud",
        )
        returns += len(p)
        if sync and i == sync["lidar_bin"]:
            raw = np.load(folder / "review/synchronized_lidar.npy", allow_pickle=False)
            T = np.array(pose["T_stand_from_lidar"])
            require(
                raw.shape == p.shape and np.array_equal(raw[:, 3], p[:, 3]),
                "Different source sweep",
            )
            residual = float(
                np.max(np.abs(raw[:, :3] @ T[:3, :3].T + T[:3, 3] - p[:, :3]))
            )
            require(residual < 1e-4, "Cloud differs from calibrated transform")
    if run["clouds"] == "all":
        require(returns == window["distinct_returns"], "Unexpected return count")
    return {
        "cloud_frames": len(records),
        "returns": returns,
        "sync_transform_max_abs_m": residual,
    }
