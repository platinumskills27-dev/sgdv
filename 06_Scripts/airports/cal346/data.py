"""Decode fixed-length OT128 UDP 1.4 single returns, operational state 2, 600 rpm."""

import json

import numpy as np

from field.ground import consensus, scan_fit
from field.lidar import OT128, packet_times, require, uint


class Data:
    def __init__(self, reg):
        self.reg = reg
        self.video = reg.parents[2] / "Cal" / reg.parent.name / reg.name / "rgb.mp4"
        spec = json.loads((reg / "camera.json").read_text())
        cam = spec["camera"]
        require(
            spec["airport"] == "ZHEC"
            and str(spec["stand"]) == "346"
            and cam["image_size"] == [4096, 3000],
            "Wrong stand or image size",
        )
        self.K = np.array(cam["K"], float)
        self.D = np.array(cam["distortion"], float)
        self.T = np.array(spec["T_camera_from_lidar"], float)
        require(
            self.D.shape == (5,)
            and self.T.shape == (4, 4)
            and np.allclose(self.T[:3, :3].T @ self.T[:3, :3], np.eye(3), atol=1e-6),
            "Check camera and rig",
        )
        lidar = OT128(reg / "angles.csv", reg / "fire.csv")
        self.tables = lidar.meta
        t = np.loadtxt(reg / "fire.csv", skiprows=2, delimiter=",", usecols=(5, 6)).T
        require(t.shape == (2, 128) and np.isfinite(t).all(), "Invalid firing table")
        packet = reg / "OT128.pcap"
        require(packet.stat().st_size == 712800024, "Unexpected packet count")
        with packet.open("rb") as src:
            require(src.read(4) == b"\xd4\xc3\xb2\xa1", "Bad PCAP header")
        self.a = np.memmap(packet, np.uint8, mode="r", offset=24, shape=(900, 900, 880))
        self.epoch = int(uint(self.a[0], 0, 4)[0])
        self.az = np.arange(900, dtype=int) * 40
        self.us = (np.arange(900, dtype=np.int64) * 100000 + 50000) // 900
        theta = np.deg2rad(
            np.arange(1800)[:, None] * 0.2 + lidar.az + np.tile(t, (900, 1)) * 0.0036
        )
        self.rays = (
            np.stack(
                (
                    np.sin(theta) * np.cos(lidar.elev),
                    np.cos(theta) * np.cos(lidar.elev),
                    np.broadcast_to(np.sin(lidar.elev), theta.shape),
                ),
                axis=-1,
            )
            .reshape(-1, 3)
            .astype("f")
            * 0.004
        )
        self.header = np.frombuffer(bytes.fromhex("eeff01040000800201040201"), np.uint8)

    def scan(self, i):
        a = self.a[i]
        require(
            np.all(uint(a, 8, 4) == 864)
            and np.all(uint(a, 12, 4) == 864)
            and np.all(a[:, 58:70] == self.header)
            and np.all(a[:, 855:860] == [0, 16, 2, 51, 88])
            and np.all(uint(a, 859) == 600),
            "Unexpected OT128 mode",
        )
        require(
            np.all(packet_times(a) == self.epoch * 1000000 + 100000 * i + self.us)
            and np.all(uint(a, 872, 4) == np.arange(900) + 900 * i),
            "OT128 timestamp or sequence",
        )
        require(
            np.all(uint(a, 70) == self.az) and np.all(uint(a, 456) == self.az + 20),
            "Unexpected azimuth",
        )
        units = a[:, 70:842].reshape(-1, 2, 386)[:, :, 2:].reshape(-1, 2, 128, 3)
        d = units[:, :, :, :2].view("<u2").ravel()
        keep = np.flatnonzero(d)
        require(len(keep) > 0, "Empty sweep")
        return self.rays[keep] * d[keep, None], keep

    def ground(self):
        fits = []
        for i in range(0, 450, 50):
            try:
                fits.append(dict(index=i, **scan_fit(self.scan(i)[0])))
            except (RuntimeError, ValueError) as exc:
                fits.append({"index": i, "error": str(exc)})
        return consensus(fits)
