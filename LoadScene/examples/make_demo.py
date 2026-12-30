"""Write a small, deterministic, synthetic two-stream replay fixture."""

import json
import sys
from pathlib import Path

import numpy as np

from load_scene import POINT_DTYPE


def make_demo(directory, seconds=2):
    directory.mkdir(parents=True, exist_ok=True)
    base_ns = 1798436800000000000
    video = np.zeros((30 * seconds, 90, 160, 3), np.uint8)
    video[:, :, :, 0] = np.arange(len(video), dtype=np.uint8)[:, None, None]
    points = np.zeros((10 * seconds, 128), POINT_DTYPE)
    points["ring"] = np.arange(128)
    points["y"] = 50 - np.arange(len(points))[:, None]
    points["time_offset_us"] = np.arange(128)
    for name, data, fps in (("video", video, 30), ("lidar", points, 10)):
        np.save(directory / (name + ".npy"), data)
        np.save(
            directory / (name + "_ns.npy"),
            base_ns + np.arange(len(data), dtype=np.int64) * 10**9 // fps,
        )
    scene = json.loads(Path(__file__).with_name("scene.json").read_text("utf8"))
    # Intrinsics for the tiny synthetic frames, in pixel-center coordinates.
    camera = scene["calibration"]["cam_front_0"]
    camera["resolution"] = [160, 90]
    camera["intrinsic_k"] = [[120, 0, 79.5], [0, 120, 44.5], [0, 0, 1]]
    camera["distortion_d"] = [0, 0, 0, 0, 0]
    opts = {
        "dataset_id": "demo",
        "primary": "video",
        "sync_tolerance_ms": 60,
        "test": {
            "video": {
                "sensor_id": "cam_front_0",
                "path": "video.npy",
                "timestamps_ns": "video_ns.npy",
            },
            "lidar": {
                "sensor_id": "lidar_ot128_0",
                "path": "lidar.npy",
                "timestamps_ns": "lidar_ns.npy",
                "max_points": 128,
            },
        },
    }
    for name, obj in (("scene", scene), ("streams", opts)):
        (directory / (name + ".json")).write_text(
            json.dumps(obj, indent=2) + "\n", encoding="utf8"
        )


if __name__ == "__main__":
    make_demo(Path(sys.argv[1]))
