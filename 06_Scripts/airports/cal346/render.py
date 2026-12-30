"""Generate synchronized 10 Hz replay, all frame-to-pixel correspondences and audit."""

import csv
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2 as cv
import numpy as np
from mapping import Mapper
from view import View

from field.lidar import digest, require
from runtime.calibrate import write_json

HERE = Path(__file__).resolve().parent
FFMPEG = next(
    Path(
        "../../02_Tools/tour-env/lib/python3.12/site-packages/imageio_ffmpeg/binaries"
    ).glob("ffmpeg-linux-*")
).resolve()


def render(d, audit, out):
    ready = json.loads((d.reg / "READY.json").read_text())
    require(
        ready["approved"]
        and ready["frames"] == 900
        and ready["fps"] == 10
        and ready["id"] == d.reg.name
        and ready["batch"] == d.reg.parent.name
        and ready["airport"] == "ZHEC"
        and str(ready["stand"]) == "346",
        "Mismatched marker",
    )
    dest = d.video.with_name("alignment.mp4")
    record = out / "verified.json"
    if record.is_file():
        data = json.loads(record.read_text())
        require(
            data["alignment_sha256"] == digest(dest)
            and data["extrinsics_sha256"] == digest(out / "extrinsics.json"),
            "Previous output changed",
        )
        return
    begin = time.time()
    mapper = Mapper(d, audit)
    view = View(d, audit)
    cap = cv.VideoCapture(str(d.video), cv.CAP_FFMPEG, [cv.CAP_PROP_N_THREADS, 4])
    require(
        cap.isOpened() and cap.get(5) == 10 and cap.get(7) == 900,
        "Source stream mismatch",
    )
    temp = dest.with_name(".alignment.part.mp4")
    command = [
        str(FFMPEG),
        "-hide_banner",
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        "1280x720",
        "-r",
        "10",
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "3",
        "-preset",
        "veryfast",
        "-crf",
        "21",
        "-maxrate",
        "2300k",
        "-bufsize",
        "2800k",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(temp),
    ]
    total = 0
    valid = 0
    visible = []
    rejected = 0
    table = out / "mapping.u32"
    index = out / "frames.csv"
    with (
        ThreadPoolExecutor(1) as pool,
        subprocess.Popen(command, stdin=subprocess.PIPE) as enc,
        table.with_suffix(".part.u32").open("wb") as pairs,
        index.with_suffix(".part.csv").open("w") as file,
    ):
        writer = csv.writer(file)
        writer.writerow(
            [
                "frame",
                "seconds",
                "sweep_start_us",
                "valid_returns",
                "in_view",
                "rgb_count",
                "pair_offset",
            ]
        )
        next_frame = pool.submit(cap.read)
        for i in range(900):
            p, keys, idx, pix, candidates = mapper.frame(i)
            ok, raw = next_frame.result()
            require(
                ok and raw.shape == (3000, 4096, 3) and cap.get(1) == i + 1,
                "Source decode discontinuity",
            )
            next_frame = pool.submit(cap.read)
            rgb = view.draw(raw, p, idx, pix, i)
            enc.stdin.write(rgb)
            if i in (0, 450, 899):
                require(
                    cv.imwrite(str(out / f"{i:03d}.png"), rgb),
                    "Could not write preview",
                )
            writer.writerow(
                [
                    i,
                    i / 10,
                    d.epoch * 1000000 + i * 100000,
                    len(keys),
                    candidates,
                    len(idx),
                    total,
                ]
            )
            pairs.write(np.column_stack((keys[idx], pix)).astype("<u4"))
            visible.append(len(idx))
            valid += len(keys)
            rejected += candidates - len(idx)
            total += len(idx)
            if i % 150 == 0:
                print("render", i, round(time.time() - begin, 1), flush=True)
        require(not next_frame.result()[0], "Extra source frames")
        cap.release()
        enc.stdin.close()
        require(enc.wait() == 0, "Video encoding failed")
    check = cv.VideoCapture(str(temp), cv.CAP_FFMPEG, [cv.CAP_PROP_N_THREADS, 3])
    require(
        check.isOpened()
        and [check.get(j) for j in (3, 4, 5, 7)] == [1280, 720, 10, 900],
        "Wrong output dimensions or timing",
    )
    count = 0
    while check.grab():
        count += 1
    check.release()
    require(
        count == 900 and temp.stat().st_size < 30000000,
        "Frame count or upload size error",
    )
    require(
        table.with_suffix(".part.u32").stat().st_size == total * 8,
        "Mapping length mismatch",
    )
    temp.replace(dest)
    table.with_suffix(".part.u32").replace(table)
    index.with_suffix(".part.csv").replace(index)
    summary = {
        "status": "decoded",
        "id": d.reg.name,
        "batch": d.reg.parent.name,
        "frames": count,
        "fps": 10,
        "size": [1280, 720],
        "duration_s": 90,
        "valid_returns": valid,
        "rgb_mapped": total,
        "depth_rejections": rejected,
        "min_mapped": min(visible),
        "max_mapped": max(visible),
        "mapping_format": "frames.csv pair_offset is a zero-based record index into mapping.u32. Each record is two little-endian uint32: ray = packet_in_sweep*256 + block*128 + channel; pixel = 4096*v+u. All indices zero based. Raw distorted camera frame i paired with PCAP sweep i. Nearest positive camera depth per rounded pixel. No inter-frame accumulation.",
        "mapping_sha256": digest(table),
        "frames_sha256": digest(index),
        "alignment_sha256": digest(dest),
        "extrinsics_sha256": digest(out / "extrinsics.json"),
        "algorithm": {
            s: digest(HERE / s) for s in ["render.py", "view.py", "mapping.py"]
        },
        "wall_s": time.time() - begin,
    }
    write_json(record, summary)
    print("verified", summary, flush=True)
