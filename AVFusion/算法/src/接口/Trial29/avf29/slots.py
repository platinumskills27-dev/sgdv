"""Read-only v2 rings. Copy before rechecking every seqlock. Never unlink producer SHM."""

import mmap
import os
import re
from pathlib import Path
from struct import Struct, unpack_from

import numpy as np


def check(valid, why):
    if not valid:
        raise ValueError(why)


GLOBAL = Struct("<IHHIIQIIq24x")
SLOT = Struct("<QQqqIIIIIIq")
SYNC = Struct("<QqII" + "IQi" * 4 + "QQQQ72x")
POINT = np.dtype(
    [
        ("xyz", "<f4", 3),
        ("intensity", "<f4"),
        ("ring", "<u2"),
        ("return", "u1"),
        ("reserved", "u1"),
        ("offset", "<u4"),
    ]
)


class Ring:
    def __init__(self, name, kind):
        name = name.removeprefix("/")
        check(re.fullmatch(r"[a-zA-Z0-9_.-]+", name) and name not in (".", ".."), "bad SHM name")
        fd = os.open(Path("/dev/shm") / name, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            self.mem = mmap.mmap(fd, 0, access=mmap.ACCESS_READ)
        finally:
            os.close(fd)
        magic, version, channel, self.count, self.stride, *_ = GLOBAL.unpack_from(self.mem)
        check((magic, version, channel) == (0x56444753, 2, kind), "SHM v2 channel mismatch")
        check(
            self.count
            and not self.count & (self.count - 1)
            and self.stride % 64 == 0
            and self.stride >= 64
            and len(self.mem) >= 64 + self.count * self.stride,
            "SHM size",
        )
        self.identity = self.mem[:16]

    def read(self, index, expected, fid, scene):
        check(0 <= index < self.count and self.mem[:16] == self.identity, "slot bounds")
        start = 64 + index * self.stride
        h = SLOT.unpack_from(self.mem, start)
        lock, frame, _ts, _ingest, version, size, _a, _b, _c, flags, _end = h
        check(lock and not lock % 2 and (expected is None or lock == expected), "stale seqlock")
        check(frame == fid and version == scene and flags & 1 and not flags & 24, "invalid TEST slot")
        check(0 < size <= self.stride - 64, "payload bounds")
        data = self.mem[start + 64 : start + 64 + size]
        check(self.mem[start : start + 64] == SLOT.pack(*h), "overwritten slot")
        return h, data


class Capture:
    def __init__(self, meta, ready, wh):
        check(
            meta["shm_version"] == 2 and meta["sync_layout"] == "packed-le-192-ids", "unsupported sync"
        )
        self.sync = Ring(meta["sync_index_shm"], 9)
        self.video = Ring(meta["channels"]["video"]["shm_name"], 1)
        self.lidar = Ring(meta["channels"]["lidar"]["shm_name"], 2)
        self.scene = ready["scene_version"]
        self.count = ready["scan_count"]
        self.origin = int(ready["origin_ns"])
        self.wh = wh
        self.tol = min(35, float(meta.get("sync_tolerance_ms", 35))) * 1_000_000

    def close(self):
        for r in (self.sync, self.video, self.lidar):
            r.mem.close()

    def take(self, notice, i):
        seq, slot = unpack_from("<QI", self.sync.mem, 16)
        check(
            seq == i == int(notice["sync_frame_id"]) and slot == (i - 1) % self.sync.count,
            "sync sequence",
        )
        h, data = self.sync.read(slot, 2 * ((i - 1) // self.sync.count + 1), seq, self.scene)
        s = SYNC.unpack(data)
        sync_id, end, mask, scene = s[:4]
        vid, lid = s[16:18]
        check(
            (sync_id, scene, mask) == (i, self.scene, notice["valid_mask"]) and mask in (2, 3),
            "sync identity",
        )
        check(
            (lid, vid) == (int(notice["lidar_scan_id"]), int(notice["video_frame_id"])) and lid == i,
            "frame ID",
        )
        check(end == h[2] == int(notice["ref_timestamp_ns"]) == int(notice["scan_end_ns"]), "sync time")
        check(bool(h[9] & 2) == bool(notice["last"]), "sync EOF")
        lh, raw = self.lidar.read(s[7], s[8], lid, scene)
        check(bool(lh[9] & 2) == (i == self.count), "scan EOF")
        start = lh[2]
        check(
            s[9] == 0
            and end == lh[10]
            and start == self.origin + (i - 1) * 100_000_000
            and 50_000_000 <= end - start <= 100_000_000,
            "invalid scan time",
        )
        points = np.frombuffer(raw, POINT)
        check(
            len(points) == lh[6] == notice["point_count"] and len(points) > 0 and lh[8] == 10,
            "scan layout",
        )
        check(
            np.isfinite(points["xyz"]).all()
            and np.isfinite(points["intensity"]).all()
            and int(points["offset"].max()) * 1000 <= end - start,
            "invalid returns",
        )
        scan = (
            points["xyz"],
            points["intensity"],
            (start - self.origin) * 1e-9 + points["offset"] * 1e-6,
            points["ring"],
        )
        exp = image = skew = None
        if mask & 1:
            vh, pixels = self.video.read(s[4], s[5], vid, scene)
            check(bool(vh[9] & 2) == (vid == self.count), "video EOF")
            exp = vh[2]
            check(
                exp == int(notice["exposure_ns"])
                and abs(exp - end) <= self.tol
                and s[6] == int((exp - end) / 1000)
                and exp <= start + 100_000_000,
                "invalid exposure",
            )
            check(
                vh[8] == 3 and list(vh[6:8]) == self.wh and len(pixels) == 3 * self.wh[0] * self.wh[1],
                "image geometry",
            )
            image = np.frombuffer(pixels, "u1").reshape(self.wh[1], self.wh[0], 3)
            skew = (end - exp) / 1e6
        else:
            check(
                notice["exposure_ns"] is None and vid == 0 and s[4:7] == (0xFFFFFFFF, 0, 0),
                "invalid unmatched video",
            )
        check((seq, slot) == unpack_from("<QI", self.sync.mem, 16), "new sync during read")
        src = {
            "sync_frame_id": i,
            "lidar_scan_id": lid,
            "video_frame_id": vid or None,
            "scan_start_ns": str(start),
            "scan_end_ns": str(end),
            "exposure_ns": str(exp) if exp else None,
            "lidar_start_ms": start // 1_000_000,
            "lidar_end_ms": end // 1_000_000,
            "video_ms": exp // 1_000_000 if exp else None,
            "pair_skew_ms": skew,
            "image_wh_px": self.wh if image is not None else None,
            "clock_valid": True,
            "motion_compensated": False,
        }
        return src, scan, image
