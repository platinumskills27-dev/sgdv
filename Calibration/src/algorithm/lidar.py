"""Offline OT128 UDP v1.4 dual-return reader for native Ethernet classic PCAP.

The two supported input containers are an acquisition.json directory and a
standalone clip. Offsets refer to host receipt timestamps, not the device clock.
"""

import csv
import datetime as dt
import itertools
import json
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .common import digest, require

TABLES = Path(__file__).resolve().parent / "ot128"
RECORD = 919  # 16-byte PCAP header, Ethernet/IPv4/UDP, 861-byte payload
HEADER = np.frombuffer(bytes.fromhex("eeff01048100800201040207"), np.uint8)
STEP_US = 100_000


def uint(buf, pos, size=2):
    return buf[:, pos : pos + size].view(f"<u{size}")[:, 0]


def utc_us(text):
    stamp = dt.datetime.fromisoformat(text)
    require(stamp.tzinfo is not None, "UTC offset required")
    return round(stamp.timestamp() * 1_000_000)


def packet_times(a):
    micros = uint(a, 4, 4)
    require(np.all(micros < 1_000_000), "Invalid PCAP microseconds")
    return uint(a, 0, 4).astype(np.int64) * 1_000_000 + micros


def files(source):
    if source.is_file():
        return None, [(source, source.stat().st_size)]
    meta = json.loads((source / "acquisition.json").read_text())
    start = utc_us(meta["start_utc"])
    items = []
    for name, size in meta["files"]:
        require(
            Path(name).name == name and name.endswith(".pcap"),
            "Invalid capture filename",
        )
        items.append((source / name, size))
    require(items, "Empty acquisition")
    return start, items


def records(path, size):
    require(
        size == path.stat().st_size
        and size >= 24 + RECORD
        and (size - 24) % RECORD == 0,
        f"Incomplete or unsupported PCAP: {path.name}",
    )
    with path.open("rb") as f:
        magic, major, minor, _, _, snap, link = struct.unpack("<IHHIIII", f.read(24))
    require(
        (magic, major, minor, link) == (0xA1B2C3D4, 2, 4, 1) and snap >= 903,
        "Expected little-endian microsecond Ethernet PCAP",
    )
    return np.memmap(path, dtype=np.uint8, mode="r", offset=24).reshape(-1, RECORD)


def validate_block(a, prev):
    require(
        np.all(uint(a, 8, 4) == 903) and np.all(uint(a, 12, 4) == 903),
        "Truncated packet or unsupported packet length",
    )
    require(
        np.all(a[:, 28:31] == [8, 0, 69])
        and np.all(a[:, 39] == 17)
        and np.all(a[:, 54:56] == [3, 101]),
        "Expected Ethernet IPv4 UDP with 861 payload bytes",
    )
    q = a[:, 58:]
    require(np.all(q[:, :12] == HEADER), "Unexpected OT128 1.4 packet header")
    az = uint(q, 12)
    require(
        np.all(az < 36000) and np.all(az == uint(q, 398)),
        "Inconsistent dual-return azimuth",
    )
    require(
        np.all(q[:, 815] % 80 == 0)
        and np.all(q[:, 816] == 0)
        and np.all(q[:, 817] == 0x39),
        "Unsupported OT128 firing or return mode",
    )
    require(
        np.all(abs(uint(q, 818).astype(int) - 600) <= 2), "Expected nominal 600 rpm"
    )
    seq = uint(q, 831, 4)
    if prev is not None:
        require(
            int(seq[0]) == (prev[0] + 1) % 2**32
            and int(az[0]) == (prev[1] + 10) % 36000,
            "Packet gap at capture boundary",
        )
    require(np.all(np.diff(seq) == 1), "Missing or reordered OT128 packets")
    require(
        np.all(np.diff(az.astype(np.int32)) % 36000 == 10),
        "Unexpected azimuth increment",
    )
    return int(seq[-1]), int(az[-1])


@dataclass
class Sweep:
    index: int
    times: np.ndarray
    payload: np.ndarray

    def check(self, start):
        require(3400 <= len(self.times) <= 3800, "Incomplete 100 ms scan")
        require(
            0 <= self.times[0] - start < 5000
            and 0 < start + STEP_US - self.times[-1] <= 5000
            and np.max(np.diff(self.times)) < 5000,
            "Invalid packet timing or incomplete window",
        )
        return self


def sweeps(source, start_us, duration_us, report, *, epoch_utc=None):
    """Yield only [start,start+duration) and reject missing bins and packet gaps."""
    epoch, items = files(Path(source))
    if epoch_utc is not None:
        require(epoch is None, "Acquisition directory already specifies the epoch")
        epoch = utc_us(epoch_utc)
    require(
        start_us >= 0 and duration_us >= STEP_US and duration_us % STEP_US == 0,
        "Use a nonnegative offset and whole 100 ms intervals",
    )
    pieces = []
    prev = None
    last_stamp = None
    frame = 0
    report.update(
        packets=0,
        files=[],
        duration_us=duration_us,
        start_offset_us=start_us,
        clock="pcap_host_arrival",
    )
    for path, size in items:
        a = records(path, size)
        first, last = packet_times(a[[0, -1]])
        if epoch is None:
            epoch = int(first)
        begin = epoch + start_us
        end = begin + duration_us
        if last < begin:
            continue
        if first >= end:
            break
        ts = packet_times(a)
        require(np.all(np.diff(ts) >= 0), "Out-of-order PCAP timestamps")
        l, r = ts.searchsorted([begin, end])
        if r == l:
            continue
        ts = ts[l:r]
        if last_stamp is not None:
            require(
                0 <= int(ts[0]) - last_stamp < 5000,
                "Time discontinuity at capture boundary",
            )
        else:
            report.update(
                epoch_us=epoch,
                first_us=int(ts[0]),
                first_sequence=int(uint(a[l : l + 1, 58:], 831, 4)[0]),
            )
        last_stamp = int(ts[-1])
        report["files"].append({"name": path.name, "packets": len(ts)})
        report["packets"] += len(ts)
        ids = (ts - begin) // STEP_US
        edges = np.r_[0, np.flatnonzero(np.diff(ids)) + 1, len(ts)]
        for i, j in itertools.pairwise(edges):
            if ids[i] != frame:
                require(
                    ids[i] == frame + 1 and pieces, "Missing scan in requested window"
                )
                buf = np.concatenate(pieces)
                yield Sweep(frame, packet_times(buf), buf[:, 58:]).check(
                    begin + frame * STEP_US
                )
                pieces = []
                frame += 1
            part = a[l + i : l + j]
            prev = validate_block(part, prev)
            pieces.append(part.copy())
        if last >= end:
            break
    require(
        pieces and frame + 1 == duration_us // STEP_US,
        "Requested time window is not covered",
    )
    buf = np.concatenate(pieces)
    yield Sweep(frame, packet_times(buf), buf[:, 58:]).check(begin + frame * STEP_US)
    report.update(
        last_us=last_stamp, last_sequence=prev[0], sweeps=frame + 1, sequence_gaps=0
    )


class OT128:
    """Apply channel angles and state-dependent firing delay using measured RPM."""

    def __init__(self, angles=None, firetimes=None):
        require(
            (angles is None) == (firetimes is None), "Supply both correction tables"
        )
        src = "bundled_sdk_reference" if angles is None else "provided"
        angles = angles or TABLES / "angles.csv"
        firetimes = firetimes or TABLES / "firetimes.csv"
        self.meta = {
            "source": src,
            "angles_sha256": digest(angles),
            "firetimes_sha256": digest(firetimes),
        }
        with Path(firetimes).open(encoding="utf-8-sig", newline="") as f:
            rows = csv.reader(f)
            require(
                next(rows, [])[1:5] == ["0"] * 4
                and next(rows, [])[1:5] == list("0123"),
                "Unexpected OT128 state columns",
            )
        a = np.loadtxt(angles, delimiter=",", skiprows=1, ndmin=2)
        t = np.genfromtxt(
            firetimes,
            delimiter=",",
            skip_header=2,
            usecols=range(5),
            missing_values="-",
            ndmin=2,
        )
        require(
            a.shape == (128, 3)
            and t.shape == (128, 5)
            and np.array_equal(a[:, 0], np.arange(1, 129))
            and np.array_equal(t[:, 0], a[:, 0]),
            "Expected 128 ordered channel corrections",
        )
        require(
            np.isfinite(a).all()
            and np.max(abs(a[:, 1:])) < 90
            and np.nanmax(abs(t[:, 1:])) < 1000,
            "Invalid OT128 correction values",
        )
        self.delay = t[:, 1:]
        self.elev = np.deg2rad(a[:, 1])
        self.az = a[:, 2]

    def decode(self, sweep):
        """Return Nx4 float32 in LiDAR coordinates (m, raw reflectivity)."""
        q = sweep.payload
        units = q[:, 12:784].reshape(-1, 2, 386)[:, :, 2:].reshape(-1, 2, 128, 3)
        d = units[:, :, :, :2].view("<u2").reshape(-1, 2, 128)
        keep = d != 0
        keep[:, 1] &= d[:, 1] != d[:, 0]
        i, r, c = np.nonzero(keep)
        require(len(i) > 0, "Scan has no valid returns")
        delay = self.delay[c, q[i, 815] >> 6]
        require(np.isfinite(delay).all(), "Unspecified firing time for active channel")
        # microseconds * RPM * 360/(60*1e6) gives azimuth in degrees
        theta = np.deg2rad(
            uint(q, 12)[i] * 0.01 + self.az[c] + uint(q, 818)[i] * 6e-6 * delay
        )
        el = self.elev[c]
        dist = d[i, r, c] * 0.004
        xy = dist * np.cos(el)
        return np.column_stack(
            (
                xy * np.sin(theta),
                xy * np.cos(theta),
                dist * np.sin(el),
                units[i, r, c, 2],
            )
        ).astype("f")
