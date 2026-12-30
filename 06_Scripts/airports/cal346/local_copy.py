"""SSD segment, limit temporary RAM use to one in-flight render."""

import shutil
import tempfile
import time
from pathlib import Path

from audit import audit
from data import Data
from render import render
from send import BATCH

from field.lidar import digest, require


def atomically_copy(src, target):
    temp = target.with_name(".writing-" + target.name)
    sha = digest(src)
    shutil.copyfile(src, temp)
    require(digest(temp) == sha, "SSD copy checksum error")
    temp.replace(target)


def buffered(local, pose):
    t = time.monotonic()
    key = local.name
    require(
        int(key) <= 50 and shutil.disk_usage("/tmp").free > 1_400_000_000,
        "Insufficient tmpfs",
    )
    with tempfile.TemporaryDirectory(prefix="vdgs346-work-", dir="/tmp") as tmp:
        stage = Path(tmp)
        reg = stage / "Reg" / BATCH / key
        cal = stage / "Cal" / BATCH / key
        out = reg / "Alignment"
        dest = local / "Alignment"
        movie = local.parents[2] / "Cal" / BATCH / key
        out.mkdir(parents=True)
        cal.mkdir(parents=True)
        for name in (
            "OT128.pcap",
            "angles.csv",
            "fire.csv",
            "camera.json",
            "READY.json",
        ):
            shutil.copyfile(local / name, reg / name)
        shutil.copyfile(movie / "rgb.mp4", cal / "rgb.mp4")
        shutil.copyfile(dest / "extrinsics.json", out / "extrinsics.json")
        print("tmpfs read seconds", round(time.monotonic() - t, 2), flush=True)
        render(Data(reg), pose, out)
        audit(reg)
        for name in (
            "000.png",
            "450.png",
            "899.png",
            "frames.csv",
            "mapping.u32",
            "projection_check.json",
        ):
            atomically_copy(out / name, dest / name)
        atomically_copy(cal / "alignment.mp4", movie / "alignment.mp4")
        atomically_copy(out / "verified.json", dest / "verified.json")
    print("SSD stage complete seconds", round(time.monotonic() - t, 2), flush=True)
