"""Measure paired SHM publish cost without Redis, decoder or network."""

import argparse
import time
import uuid
from contextlib import closing
from pathlib import Path

import numpy as np

from load_scene import POINT_DTYPE, RawSensorFrame, StreamType
from load_scene.config import JsonLoader, Settings
from load_scene.sync import TimeSyncEngine


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--points", type=int, default=700000)
    cli.add_argument("--iterations", type=int, default=200)
    args = cli.parse_args()
    static = JsonLoader().load_from_dir(Path(__file__).parent)
    static.calibration["lidar_ot128_0"]["return_mode"] = "dual"
    inputs = {
        "video": {"sensor_id": "cam_front_0", "path": ""},
        "lidar": {"sensor_id": "lidar_ot128_0", "path": "", "max_points": args.points},
    }
    cfg = Settings(
        Path.cwd(), "test", static, inputs, {"shm_prefix": "bench_" + uuid.uuid4().hex}
    )
    with closing(TimeSyncEngine(cfg)) as engine:
        video = RawSensorFrame(
            StreamType.VIDEO, "cam_front_0", 1, 1, np.ones((1080, 1920, 3), np.uint8)
        )
        lidar = RawSensorFrame(
            StreamType.LIDAR, "lidar_ot128_0", 1, 1, np.ones(args.points, POINT_DTYPE)
        )
        times = []
        for _ in range(args.iterations):
            video.timestamp_ns = lidar.timestamp_ns = time.time_ns()
            start = time.perf_counter_ns()
            engine.publish(lidar, 1)
            engine.publish(video, 1)
            times.append((time.perf_counter_ns() - start) / 1e6)
        print(f"1080p + {args.points} points, {len(times)} pairs")
        for pct in (50, 95, 99, 100):
            print(f"P{pct} {np.percentile(times, pct):.3f} ms")
        print(f">10 ms: {sum(t > 10 for t in times)}")


if __name__ == "__main__":
    main()
