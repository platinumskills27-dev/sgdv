"""Verify every group through an inclusive upper bound from the two destinations."""

import argparse
import csv
import json
import os
import subprocess
from pathlib import Path

import numpy as np
from send import BATCH, CHAT, HERE

from field.lidar import digest, require
from runtime.calibrate import write_json


def load(path):
    return json.loads(path.read_text())


def size(path):
    return path.stat().st_size


def read_remote(client, path):
    return json.loads(b"".join(client.read(path)))


def remote_size(client, path):
    return client.stat(path)[7]


def report(last, full=False):
    ssd = subprocess.check_output(
        ["findmnt", "-no", "TARGET", "-S", "/dev/sdb3"], text=True
    ).strip()
    rows = []
    if last > 50:
        from network import share

        client = share.Share()
    for i in range(1, last + 1):
        key = f"{i:03d}"
        if i <= 50:
            require(os.path.ismount(ssd), "Storage disconnected")
            root = Path(ssd) / "VDGS/ZHEC"
            read, number_bytes, sha = load, size, digest
        else:
            root = Path(".")
            from functools import partial

            read = partial(read_remote, client)
            number_bytes = partial(remote_size, client)
            sha = client.sha
        reg = root / "Reg" / BATCH / key
        out = reg / "Alignment"
        vid = root / "Cal" / BATCH / key / "alignment.mp4"
        ready = read(reg / "READY.json")
        v = read(out / "verified.json")
        pose = read(out / "extrinsics.json")
        plane = read(out / "ground.json")
        r = read(out / "receipt.json")
        m = read(out / "projection_check.json")
        require(
            ready["approved"]
            and ready["id"] == v["id"] == pose["group"] == r["group"] == key
            and ready["batch"] == v["batch"] == pose["batch"] == r["batch"] == BATCH
            and ready["airport"] == pose["airport"] == "ZHEC"
            and str(ready["stand"]) == pose["stand"] == "346",
            f"Group inconsistency {key}",
        )
        require(
            r["ok"]
            and r["identity"] == "bot"
            and r["data"]["chat_id"] == CHAT
            and r["data"]["message_id"].startswith("om_")
            and r["alignment_sha256"] == v["alignment_sha256"]
            and r == load(HERE / "logs" / f"{key}.sent.json"),
            f"Invalid receipt {key}",
        )
        require(
            v["frames"] == 900
            and v["fps"] == 10
            and v["size"] == [1280, 720]
            and v["duration_s"] == 90
            and v["min_mapped"] > 0
            and number_bytes(vid) > 0
            and number_bytes(out / "mapping.u32") == v["rgb_mapped"] * 8
            and sha(out / "extrinsics.json") == v["extrinsics_sha256"]
            and sha(out / "frames.csv") == v["frames_sha256"]
            and [s["frame"] for s in m["samples"]] == [0, 450, 899]
            and max(s["max_px"] for s in m["samples"]) < 0.51,
            f"Output mismatch {key}",
        )
        if full:
            require(
                sha(vid) == v["alignment_sha256"]
                and sha(out / "mapping.u32") == v["mapping_sha256"],
                f"Large file hash mismatch {key}",
            )
        lidar = np.array(pose["T_stand_from_lidar"])
        camera = np.array(pose["T_stand_from_camera"])
        rig = np.array(read(reg / "camera.json")["T_camera_from_lidar"])
        require(
            np.allclose(camera @ rig, lidar, atol=1e-7)
            and np.allclose(lidar[:3, :3].T @ lidar[:3, :3], np.eye(3), atol=1e-7)
            and np.linalg.det(lidar[:3, :3]) > 0.999999
            and abs(lidar[2, 3] - plane["height_m"]) < 1e-7
            and pose["match"]["observed_count"] == pose["match"]["expected_count"] == 3,
            f"Pose mismatch {key}",
        )
        rows.append(
            {
                "id": key,
                "message_id": r["data"]["message_id"],
                "created": r["data"]["create_time"],
                "frames": v["frames"],
                "height_m": plane["height_m"],
                "tilt_deg": plane["tilt_deg"],
                "line_fit_median_abs_m": pose["line_fit_median_abs_m"],
                "rgb_mapped": v["rgb_mapped"],
                "valid_returns": v["valid_returns"],
                "alignment_sha256": v["alignment_sha256"],
                "mapping_sha256": v["mapping_sha256"],
            }
        )
    if last > 50:
        client.close()
    require(len({r["message_id"] for r in rows}) == last, "Duplicate message ids")
    folder = HERE / "logs"
    prefix = folder / f"through-{last:03d}"
    with prefix.with_suffix(".csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "groups": last,
        "hash_readback": full,
        "frames": sum(r["frames"] for r in rows),
        "mapped_pairs": sum(r["rgb_mapped"] for r in rows),
        "unique_receipts": last,
        "last": rows[-1],
    }
    write_json(prefix.with_suffix(".json"), summary)
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("last", type=int, choices=range(1, 251))
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    report(args.last, args.full)
