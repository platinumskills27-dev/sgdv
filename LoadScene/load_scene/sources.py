"""All inputs yield capture time in Unix ns. No packet parsing in Python."""

import ctypes as ct
import os
import time
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Thread

import av
import numpy as np

from . import POINT_DTYPE, BaseSensorStream, RawSensorFrame, StreamType


def video_frames(directory, cfg, live):
    options = {"rtsp_transport": cfg.get("transport", "tcp")} if live else {}
    timeout = cfg.get("timeout_ms", 2000) / 1000
    uri = cfg["uri"] if live else str(directory / cfg["path"])
    kwargs = {}
    if cfg.get("hwaccel"):
        from av.codec.hwaccel import HWAccel

        kwargs["hwaccel"] = HWAccel(
            device_type=cfg["hwaccel"], allow_software_fallback=True
        )
    times = None
    if not live and "timestamps_ns" in cfg:
        times = np.load(
            directory / cfg["timestamps_ns"], mmap_mode="r", allow_pickle=False
        )
        if times.ndim != 1 or times.dtype != np.int64:
            raise ValueError("Expected int64 video timestamps")
    with av.open(uri, options=options, timeout=(timeout, timeout), **kwargs) as source:
        stream = source.streams.video[0]
        count = 0
        first_pts = None
        opened = time.monotonic()
        for frame in source.decode(stream):
            if times is not None:
                ns = int(times[count])
            elif live and cfg.get("clock") == "arrival":
                ns = time.time_ns()
            else:
                if frame.pts is None:
                    raise ValueError("Missing video PTS")
                pts = round(frame.pts * frame.time_base * 1_000_000_000)
                if first_pts is None:
                    first_pts = pts
                if not live:
                    ns = cfg["start_ns"] + pts - first_pts
                elif cfg.get("clock") == "epoch_pts":
                    ns = pts
                else:
                    epoch = source.start_time_realtime
                    if epoch is None:  # Wait for RTCP Sender Report.
                        if time.monotonic() - opened > timeout:
                            raise TimeoutError("Missing RTCP time base")
                        continue
                    ns = epoch * 1000 + pts
            count += 1
            yield ns, np.ascontiguousarray(frame.to_ndarray(format="bgr24"))
        if times is not None and len(times) != count:
            raise ValueError("Video timestamp count mismatch")


def array_frames(directory, cfg, kind):
    data = np.load(directory / cfg["path"], mmap_mode="r", allow_pickle=False)
    stamps = np.load(
        directory / cfg["timestamps_ns"], mmap_mode="r", allow_pickle=False
    )
    if stamps.ndim != 1 or stamps.dtype != np.int64 or len(data) != len(stamps):
        raise ValueError("Expected one int64 capture timestamp per frame")
    counts = None
    if kind == "lidar" and "counts" in cfg:
        counts = np.load(directory / cfg["counts"], mmap_mode="r", allow_pickle=False)
        if counts.shape != stamps.shape or counts.dtype.kind not in "ui":
            raise ValueError("Invalid lidar counts")
    for i, stamp in enumerate(stamps):
        row = data[i]
        if counts is not None:
            if not 0 <= int(counts[i]) <= len(row):
                raise ValueError("Invalid lidar point count")
            row = row[: int(counts[i])]
        yield int(stamp), row


def sdk_library(path):
    lib = ct.CDLL(str(path))
    lib.ot_open.argtypes = [ct.c_char_p] * 5 + [ct.c_int] * 4
    lib.ot_open.restype = ct.c_void_p
    lib.ot_read.argtypes = [
        ct.c_void_p,
        ct.c_void_p,
        ct.c_uint32,
        ct.c_int,
        ct.POINTER(ct.c_int64),
        ct.c_int,
    ]
    lib.ot_read.restype = ct.c_int
    lib.ot_close.argtypes = [ct.c_void_p]
    lib.ot_close.restype = None
    return lib


def library_path(directory, cfg):
    library = cfg.get("sdk_library", os.environ.get("VDGS_HESAI_LIB"))
    path = (
        directory / library
        if library
        else Path(__file__).resolve().parents[1] / "build/libload_scene_hesai.so"
    )
    return path.resolve()


def validate_inputs(settings):
    """Check local resources before placing the service in READY."""
    for kind, cfg in settings.inputs.items():
        replay = settings.mode == "test"
        array = replay and Path(cfg["path"]).suffix == ".npy"
        required = ["path"] if replay else []
        if replay and (array or "timestamps_ns" in cfg):
            required.append("timestamps_ns")
        elif (
            replay
            and kind == "video"
            and (
                type(cfg.get("start_ns")) is not int or not 0 < cfg["start_ns"] < 2**63
            )
        ):
            raise ValueError("Video replay requires start_ns or timestamps_ns")
        if kind == "lidar":
            if array:
                if "counts" in cfg:
                    required.append("counts")
            else:
                sdk_library(library_path(settings.directory, cfg))
                if replay or "correction_file" in cfg or cfg.get("ptc_port") == 0:
                    required.append("correction_file")
                if "firetimes" in cfg:
                    required.append("firetimes")
        for name in required:
            if not cfg.get(name) or not (settings.directory / cfg[name]).is_file():
                raise FileNotFoundError(f"{kind}: missing {name} file {cfg.get(name)}")


def lidar_frames(directory, cfg, meta, live, stop):
    sdk = sdk_library(library_path(directory, cfg))

    def file(key):
        if not cfg.get(key):
            return b""
        return os.fsencode((directory / cfg[key]).resolve(strict=True))

    handle = sdk.ot_open(
        b"" if live else file("path"),
        file("correction_file"),
        file("firetimes"),
        cfg.get("device_ip", "").encode(),
        cfg.get("host_ip", "").encode(),
        cfg.get("udp_port", 2368),
        cfg.get("ptc_port", 9347),
        cfg.get("device_udp_src_port", 0),
        cfg["timeout_ms"],
    )
    if not handle:
        raise OSError("Hesai SDK initialization failed")
    try:
        while not stop.is_set():
            data = np.empty(meta["max_points"], dtype=POINT_DTYPE)
            ns = ct.c_int64()
            start = time.monotonic()
            while not stop.is_set():
                n = sdk.ot_read(
                    handle,
                    data.ctypes.data,
                    len(data),
                    meta["return_mode"],
                    ct.byref(ns),
                    50,
                )
                if n == -1 and not live:
                    return
                if n == -2:
                    raise ValueError(f"OT128 scan exceeds max_points={len(data)}")
                if n < 0:
                    raise OSError(f"Hesai SDK read failed ({n})")
                if n:
                    yield ns.value, data[:n]
                    break
                if time.monotonic() - start > cfg["timeout_ms"] / 1000:
                    raise TimeoutError("OT128 timed out")
    finally:
        sdk.ot_close(handle)


def decoder(settings, kind, stop):
    cfg = settings.inputs[kind]
    live = settings.mode == "runtime"
    directory = settings.directory
    if not live and Path(cfg["path"]).suffix == ".npy":
        return array_frames(directory, cfg, kind)
    if kind == "video":
        return video_frames(directory, cfg, live)
    return lidar_frames(directory, cfg, settings.channels[kind], live, stop)


class ReplayClock:
    def __init__(self):
        self.origin = None

    def start(self, earliest_ns):
        self.origin = time.monotonic_ns() - earliest_ns

    def remaining(self, ns):
        return max(0, (self.origin + ns - time.monotonic_ns()) / 1e9)


class SensorStream(BaseSensorStream):
    """One decoder thread per channel. Replay prefetch uses bounded backpressure."""

    def __init__(self, settings, kind, clock=None, decode=decoder):
        self.settings = settings
        self.kind = kind
        self.clock = clock
        self.decode = decode
        self.sensor_id = settings.inputs[kind]["sensor_id"]
        self.count = 0
        self.dropped = 0
        self.thread = None

    def open(self):
        self.stop = Event()
        self.queue = Queue(3 if self.clock else 1)
        self.head = None
        self.disconnected = None
        self.done = False
        self.thread = Thread(
            target=self._worker, name=f"decode-{self.kind}", daemon=True
        )
        self.thread.start()

    def _put(self, item):
        while not self.stop.is_set():
            try:
                self.queue.put(
                    item,
                    timeout=0.05 if self.clock or isinstance(item, Exception) else 0,
                )
                return
            except Full:
                if not self.clock and not isinstance(item, Exception):
                    try:
                        self.queue.get_nowait()
                        self.dropped += 1
                    except Empty:
                        pass

    def _worker(self):
        while not self.stop.is_set():
            try:
                self._decode()
                return
            except Exception as exc:  # noqa: BLE001 - forward decoder failures to the owner
                if self.clock or not isinstance(
                    exc, (OSError, EOFError, av.FFmpegError)
                ):
                    self._put(exc)
                    return
                # The failed decoder is closed before retrying, independently
                # of all other channels. Do not include credentials in events.
                self.disconnected = type(exc).__name__
                self.stop.wait(
                    self.settings.inputs[self.kind]["reconnect_interval_ms"] / 1000
                )

    def _decode(self):
        frames = self.decode(self.settings, self.kind, self.stop)
        previous = None
        last_timestamp = 0
        try:
            for ns, data in frames:
                if self.stop.is_set():
                    return
                if not (0 < ns < 2**63) or ns < last_timestamp:
                    raise ValueError("Invalid or regressing capture timestamp")
                last_timestamp = ns
                self.count += 1
                frame = RawSensorFrame(
                    StreamType(self.kind), self.sensor_id, self.count, ns, data
                )
                if self.clock:
                    if previous:
                        self._put(previous)
                    previous = frame
                else:
                    self.disconnected = None
                    self._put(frame)
        finally:
            frames.close()
        if self.clock and previous:
            previous.is_eof = True
            self._put(previous)
        else:
            raise EOFError(f"Empty or disconnected stream {self.sensor_id}")

    def peek(self, timeout_ms):
        if not self.done and self.head is None:
            try:
                item = self.queue.get(timeout=timeout_ms / 1000)
            except Empty:
                return None
            if isinstance(item, Exception):
                raise item
            self.head = item
        return self.head

    def read_next(self, timeout_ms=50):
        deadline = time.monotonic() + timeout_ms / 1000
        frame = self.peek(timeout_ms)
        if frame is None:
            return None
        if self.clock:
            if self.clock.origin is None:
                self.clock.start(frame.timestamp_ns)
            delay = self.clock.remaining(frame.timestamp_ns)
            if delay:
                self.stop.wait(min(delay, max(0, deadline - time.monotonic())))
                if self.stop.is_set() or self.clock.remaining(frame.timestamp_ns):
                    return None
        self.head = None
        self.done = frame.is_eof
        return frame

    def close(self):
        if self.thread:
            self.stop.set()
            self.thread.join(
                timeout=self.settings.inputs[self.kind]["timeout_ms"] / 500 + 2
            )
            if self.thread.is_alive():
                raise TimeoutError(f"Decoder did not stop: {self.sensor_id}")
            self.thread = None
