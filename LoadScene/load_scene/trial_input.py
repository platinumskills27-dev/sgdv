"""Strict offline reader for the Trial29 10 Hz single-return recording profile."""

import ctypes as ct
import json
import re
import struct
from hashlib import sha256
from pathlib import Path

import numpy as np

from . import POINT_DTYPE

SCANS = 900
PERIOD_NS = 100_000_000
POINTS = 1800 * 128
WIDTH, HEIGHT = 4096, 3000
FILES = {"rgb.mp4", "camera.json", "angles.csv", "fire.csv", "OT128.pcap"}


def verify(directory):
    if (
        not re.fullmatch(r"/dev/shm/trial29/00(?:0[1-9]|10)", str(directory))
        or directory.resolve() != directory
    ):
        raise ValueError("Expected /dev/shm/trial29/0001..0010")
    for name in FILES | {
        "case.json",
        "input.ready",
        "inputs.sha256",
        "calibration.json",
    }:
        p = directory / name
        if p.is_symlink() or not p.is_file():
            raise ValueError(f"Missing or indirect input {name}")
    case = json.loads((directory / "case.json").read_bytes())
    if case != {
        "airport": "ZHEC",
        "batch": "ZHEC_TEST10_20261228",
        "id": directory.name,
        "stand": case["stand"],
        "replay_id": "t29-" + directory.name,
    } or not re.fullmatch("[0-9]+", case["stand"]):
        raise ValueError("Wrong trial context")
    cam = json.loads((directory / "camera.json").read_bytes())
    if (cam["airport"], cam["stand"], cam["camera"]["image_size"]) != (
        "ZHEC",
        case["stand"],
        [WIDTH, HEIGHT],
    ):
        raise ValueError("Camera context mismatch")
    checks = (directory / "inputs.sha256").read_text().splitlines()
    hashes = {name: h for h, name in (row.split() for row in checks)}
    if len(checks) != len(FILES) or set(hashes) != FILES:
        raise ValueError("Invalid trial manifest")
    for name, h in hashes.items():
        digest = sha256()
        with (directory / name).open("rb") as f:
            for chunk in iter(lambda: f.read(2**20), b""):
                digest.update(chunk)
        if digest.hexdigest() != h:
            raise ValueError("File digest mismatch: " + name)
    return case, hashes


def firing_table(d):
    angles = np.loadtxt(d / "angles.csv", delimiter=",", skiprows=1)
    fire = np.loadtxt(d / "fire.csv", delimiter=",", skiprows=2, usecols=(0, 5, 6))
    for table in (angles, fire):
        if (
            table.shape != (128, 3)
            or not np.isfinite(table).all()
            or not np.array_equal(table[:, 0], np.arange(1, 129))
        ):
            raise ValueError("Invalid beam table")
    us = np.tile(fire[:, 1:].T, (900, 1))
    if us.min() < 0 or us.max() >= 1e5 / 1800:
        raise ValueError("Invalid firing times")
    block = np.arange(1800)[:, None]
    ns = np.rint(block * PERIOD_NS / 1800 + us * 1000).astype(np.int64)
    az = np.deg2rad(block * 0.2 + angles[:, 2] + us * 0.0036)
    el = np.deg2rad(angles[:, 1])
    rays = np.empty((1800, 128, 4), dtype="<f4")
    rays[:, :, 0] = np.sin(az) * np.cos(el)
    rays[:, :, 1] = np.cos(az) * np.cos(el)
    rays[:, :, 2] = np.sin(el)
    rays.view("<u4")[:, :, 3] = ns // 1000
    return rays, int(ns.max())


class Recording:
    def __init__(self, d):
        import cv2

        self.rays, self.end_offset_ns = firing_table(d)
        path = d / "OT128.pcap"
        with path.open("rb") as f:
            magic, major, minor, _, _, _, net, sec = struct.unpack(
                "<IHHIIIII", f.read(28)
            )
        if (
            (magic, major, minor, net) != (0xA1B2C3D4, 2, 4, 1)
            or not sec
            or path.stat().st_size != 24 + SCANS * 900 * 880
        ):
            raise ValueError("Unexpected PCAP header or length")
        self.origin_ns = sec * 10**9
        self.raw = np.memmap(path, "u1", mode="r", offset=24, shape=(SCANS, 900 * 880))
        self.decode = ct.CDLL(
            str(Path(__file__).resolve().parents[1] / "build/trial29.so")
        ).decode_circle
        self.decode.argtypes = [
            ct.c_void_p,
            ct.c_uint32,
            ct.c_uint32,
            ct.c_void_p,
            ct.c_void_p,
        ]
        self.decode.restype = ct.c_int
        self.points = np.empty(POINTS, dtype=POINT_DTYPE)
        self.video = cv2.VideoCapture(
            str(d / "rgb.mp4"), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 4]
        )
        if (
            not self.video.isOpened()
            or self.video.get(cv2.CAP_PROP_FPS) != 10
            or self.video.get(cv2.CAP_PROP_FRAME_COUNT) != SCANS
        ):
            self.close()
            raise ValueError("Expected 900 video frames at 10 Hz")

    def close(self):
        self.video.release()

    def scan(self, i):
        if not 0 <= i < SCANS:
            raise IndexError(i)
        n = self.decode(
            self.raw[i].ctypes.data,
            self.origin_ns // 10**9,
            i,
            self.rays.ctypes.data,
            self.points.ctypes.data,
        )
        if not 0 < n <= POINTS:
            raise ValueError(f"Invalid OT128 circle {i + 1}, decoder status {n}")
        return self.points[:n]

    def image(self, i):
        import cv2

        ok, image = self.video.read()
        if (
            not ok
            or image.shape != (HEIGHT, WIDTH, 3)
            or image.dtype != np.uint8
            or not image.flags.c_contiguous
        ):
            raise ValueError(f"Invalid video frame {i + 1}")
        pts_ns = round(self.video.get(cv2.CAP_PROP_POS_MSEC) * 10**6)
        if pts_ns != i * PERIOD_NS:
            raise ValueError(f"Unexpected PTS at frame {i + 1}")
        if i == SCANS - 1 and self.video.grab():
            raise ValueError("Unexpected extra video")
        return self.origin_ns + pts_ns, image
