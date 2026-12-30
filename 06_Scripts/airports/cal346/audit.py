"""Read back a completed group. Use an independent OpenCV projection as a check."""

import csv
import json
import sys
from pathlib import Path

import cv2 as cv
import numpy as np
from data import Data

from field.lidar import digest, require
from runtime.calibrate import write_json


def audit(reg):
    d = Data(reg)
    out = reg / "Alignment"
    v = json.loads((out / "verified.json").read_text())
    index = out / "frames.csv"
    mapping = out / "mapping.u32"
    require(
        digest(index) == v["frames_sha256"] and digest(mapping) == v["mapping_sha256"],
        "Mapping hash mismatch",
    )
    pairs = np.memmap(mapping, dtype="<u4", mode="r").reshape(-1, 2)
    with index.open() as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == 900 and len(pairs) == v["rgb_mapped"], "Mapping incomplete")
    position = 0
    for i, r in enumerate(rows):
        require(
            int(r["frame"]) == i
            and int(r["pair_offset"]) == position
            and float(r["seconds"]) == i / 10
            and int(r["sweep_start_us"]) == d.epoch * 1000000 + i * 100000,
            "Discontinuous index",
        )
        position += int(r["rgb_count"])
    require(position == len(pairs), "Incomplete pixel pairs")
    sample = []
    for i in (0, 450, 899):
        j = int(rows[i]["pair_offset"])
        records = pairs[j : j + int(rows[i]["rgb_count"])]
        xyz, keys = d.scan(i)
        ix = np.searchsorted(keys, records[:, 0])
        require(np.array_equal(keys[ix], records[:, 0]), "Key mismatch")
        p = xyz[ix].astype("d")
        uv = cv.projectPoints(p, cv.Rodrigues(d.T[:3, :3])[0], d.T[:3, 3], d.K, d.D)[0][
            :, 0, :
        ]
        pixels = np.column_stack((records[:, 1] % 4096, records[:, 1] // 4096))
        delta = abs(pixels - uv)
        sample.append(
            {
                "frame": i,
                "count": len(ix),
                "median_px": float(np.median(delta)),
                "max_px": float(np.max(delta)),
            }
        )
        require(delta.max() < 0.51, "Incorrect pixel assignment")
    write_json(
        out / "projection_check.json",
        {
            "samples": sample,
            "scope": "Raw pixel rounding consistency against direct OpenCV projection, separate from extrinsic accuracy. No ground truth.",
        },
    )
    print(reg.name, sample)


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
