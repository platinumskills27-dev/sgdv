"""Re-run every MP4 using an isolated 5-file estimator. Demand identical numerical results."""

import hashlib
import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from algorithm.runtime.calibrate import deployment_files, fingerprint, write_json
from tests.paths import OUTPUT_DIR, PROJECT_DIR, TEST_DIR, VIDEO_FLEET


def replay(cases):
    random.Random(321).shuffle(cases)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for file in deployment_files():
            target = folder / file.relative_to(PROJECT_DIR)
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(file, target)
        mapping = json.loads((TEST_DIR / "fleet30_stands.json").read_text())
        write_json(
            folder / "stands.json",
            {f"video_{k:03d}": mapping[c] for k, c in enumerate(cases)},
        )
        for k, case in enumerate(cases):
            clean = folder / "anonymous" / f"video_{k:03d}"
            clean.mkdir(parents=True)
            src = VIDEO_FLEET / case / "rgb.mp4"
            shutil.copyfile(src, clean / "rgb.mp4")
        subprocess.run(
            [
                sys.executable,
                "algorithm/runtime/calibrate.py",
                "--fleet",
                "anonymous",
                "--stand-map",
                "stands.json",
                "--output",
                "out",
            ],
            cwd=tmp,
            check=True,
        )
        report = {}
        for k, case in enumerate(cases):
            isolated = json.loads(
                (folder / "out" / f"video_{k:03d}" / "extrinsics.json").read_text()
            )
            expected = json.loads(
                (OUTPUT_DIR / "results" / case / "extrinsics.json").read_text()
            )
            if (
                isolated["algorithm_sha256"] != fingerprint()
                or isolated["frame_sha256"] != expected["frame_sha256"]
            ):
                raise RuntimeError(f"Source changed {case}")
            diff = np.max(
                np.abs(
                    np.array(isolated["T_stand_from_lidar"])
                    - np.array(expected["T_stand_from_lidar"])
                )
            )
            if diff > 1e-10 or not np.isfinite(diff):
                raise ValueError(f"{case} mismatch {diff}")
            sha = hashlib.sha256(
                (folder / "anonymous" / f"video_{k:03d}" / "rgb.mp4").read_bytes()
            ).hexdigest()
            report[case] = {
                "anonymous_index": k,
                "max_matrix_difference": float(diff),
                "video_sha256": sha,
            }
        write_json(
            OUTPUT_DIR / "results" / "replay.json",
            {"algorithm_sha256": fingerprint(), "scenes": report},
        )
        print(f"{len(cases)} identical results in a shuffled RGB + stand ID replay")


if __name__ == "__main__":
    replay(sys.argv[1:] or [f"{i:02d}" for i in range(1, 31)])
