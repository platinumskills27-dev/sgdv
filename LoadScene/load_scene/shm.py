"""Protocols v1 and v2. All wire structs are packed little endian, no implicit padding."""

import ctypes as ct
import mmap
import os
import struct
import time
from contextlib import ExitStack, contextmanager
from multiprocessing.shared_memory import SharedMemory
from typing import NamedTuple

import numpy as np

from . import POINT_DTYPE
from .config import identifier, slots

MAGIC = 0x56444753
CHANNELS = {"video": 1, "lidar": 2, "infrared": 3, "radar": 4, "sync": 9}
TEST, LAST, DEGRADED = 1, 2, 4
GLOBAL = struct.Struct("<IHHIIQIIq24x")
HEADER = struct.Struct("<QqqIIIIII8x")  # After atomic uint64 seqlock.
SYNC = struct.Struct("<QqII" + "IQi" * 4 + "104x")
HEADER_V2 = struct.Struct("<QqqIIIIIIq")
SYNC_V2 = struct.Struct("<QqII" + "IQi" * 4 + "QQQQ72x")
LAYOUT_V2 = "packed-le-192-ids"
MISSING = (0xFFFFFFFF, 0, 0)

# ctypes releases the GIL. Neither a GIL nor struct.pack_into is an IPC barrier.
_atomic = ct.CDLL("libatomic.so.1")
_load = _atomic.__atomic_load_8
_load.argtypes = [ct.c_void_p, ct.c_int]
_load.restype = ct.c_uint64
_store = _atomic.__atomic_store_8
_store.argtypes = [ct.c_void_p, ct.c_uint64, ct.c_int]
_store.restype = None
_fence = _atomic.atomic_thread_fence
_fence.argtypes = [ct.c_int]
_fence.restype = None
_atomic.__atomic_is_lock_free.argtypes = [ct.c_size_t, ct.c_void_p]
_atomic.__atomic_is_lock_free.restype = ct.c_bool
if not _atomic.__atomic_is_lock_free(8, None):
    raise RuntimeError("Need lock-free 64-bit atomics")
SEQ_CST = 5


class Overwritten(Exception):
    """The referenced slot is no longer valid. Retry using the latest sync."""


class Ref(NamedTuple):
    index: int
    lock: int
    timestamp_ns: int
    version: int


class Header(NamedTuple):
    frame_id: int
    timestamp_ns: int
    ingest_ns: int
    scene_version: int
    payload_bytes: int
    meta_a: int
    meta_b: int
    meta_c: int
    flags: int
    scan_end_ns: int = 0


class Ring:
    def __init__(self, name, kind, count, stride, *, protocol=1):
        if protocol not in (1, 2):
            raise ValueError("Unsupported protocol")
        self.protocol = protocol
        self.count = slots(count)
        if stride % 64 or not 64 <= stride < 2**32:
            raise ValueError("Invalid stride")
        self.stride = stride
        self.seq = 0
        size = 64 + count * stride
        self.shm = SharedMemory(name=identifier(name), create=True, size=size)
        try:
            # Reserve pages now. A sparse tmpfs allocation could SIGBUS mid-copy.
            fd = os.open("/dev/shm/" + name, os.O_RDWR)
            try:
                os.posix_fallocate(fd, 0, size)
            finally:
                os.close(fd)
            self.buf = self.shm.buf
            self.addr = ct.addressof(ct.c_char.from_buffer(self.buf))
            # Fault in every page before scene_ready, outside the publication path.
            ct.memset(self.addr, 0, size)
            GLOBAL.pack_into(
                self.buf,
                0,
                MAGIC,
                protocol,
                CHANNELS[kind],
                count,
                stride,
                0,
                count - 1,
                os.getpid(),
                time.time_ns(),
            )
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.shm is not None:
            self.shm.unlink()
            self.shm.close()
            self.shm = self.addr = None

    def write(
        self,
        data,
        timestamp,
        version,
        meta=(0, 0, 0),
        flags=0,
        *,
        frame_id=None,
        scan_end_ns=0,
    ):
        if self.shm is None:
            raise ValueError("Ring closed")
        payload = memoryview(data).cast("B")
        if len(payload) > self.stride - 64:
            raise ValueError("Oversize payload")
        idx = self.seq & (self.count - 1)
        off = 64 + idx * self.stride
        # Each slot is visited exactly once per wrap, sequence starts at 2.
        even = 2 * (self.seq // self.count + 1)
        _store(self.addr + off, even - 1, SEQ_CST)
        self.buf[off + 64 : off + 64 + len(payload)] = payload
        now = time.time_ns()
        layout = HEADER_V2 if self.protocol == 2 else HEADER
        layout.pack_into(
            self.buf,
            off + 8,
            self.seq + 1 if frame_id is None else frame_id,
            timestamp,
            now,
            version,
            len(payload),
            *meta,
            flags,
            *((scan_end_ns,) if self.protocol == 2 else ()),
        )
        _store(self.addr + off, even, SEQ_CST)
        struct.pack_into("<I", self.buf, 24, idx)
        _store(self.addr + 32, now, SEQ_CST)
        self.seq += 1
        _store(self.addr + 16, self.seq, SEQ_CST)
        return Ref(idx, even, timestamp, version)


class ReadRing:
    def __init__(self, name, kind, protocol=1):
        self.protocol = protocol
        # No resource tracker on consumers. An exiting reader cannot unlink SHM.
        with open("/dev/shm/" + identifier(name), "rb") as f:
            self.buf = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        magic, version, channel, count, stride, *_ = GLOBAL.unpack_from(self.buf)
        if (
            (magic, version, channel) != (MAGIC, protocol, CHANNELS[kind])
            or stride % 64
            or stride < 64
            or len(self.buf) != 64 + slots(count) * stride
        ):
            raise ValueError("Invalid SHM layout")
        self.kind = kind
        self.count = count
        self.stride = stride
        self.addr = np.frombuffer(self.buf, dtype="u1").ctypes.data

    def close(self):
        # NumPy views keep the read-only mapping alive for their own lifetime.
        self.buf = None
        self.addr = None

    @property
    def latest(self):
        if self.buf is None:
            raise ValueError("Reader closed")
        return _load(self.addr + 16, SEQ_CST)

    @contextmanager
    def view(self, index, expected):
        if (
            self.buf is None
            or not 0 <= index < self.count
            or not expected
            or expected & 1
        ):
            raise Overwritten
        offset = 64 + index * self.stride
        # Keep mmap alive until after the second atomic load.
        mapping = self.buf
        addr = self.addr + offset
        if _load(addr, SEQ_CST) != expected:
            raise Overwritten
        layout = HEADER_V2 if self.protocol == 2 else HEADER
        h = Header(*layout.unpack_from(mapping, offset + 8))
        size = h.payload_bytes
        start = offset + 64
        if size > self.stride - 64:
            raise Overwritten
        if self.kind == "sync" and size == SYNC.size:
            sync_layout = SYNC_V2 if self.protocol == 2 else SYNC
            data = sync_layout.unpack_from(self.buf, start)
        elif self.kind == "video" and size == h.meta_a * h.meta_b * 3 and h.meta_c == 3:
            data = np.frombuffer(self.buf, "u1", size, start).reshape(
                h.meta_b, h.meta_a, 3
            )
        elif self.kind == "lidar" and size == h.meta_a * POINT_DTYPE.itemsize:
            data = np.frombuffer(self.buf, POINT_DTYPE, h.meta_a, start)
        else:
            raise Overwritten
        yield h, data
        _fence(SEQ_CST)
        if _load(addr, SEQ_CST) != expected:
            raise Overwritten


class SceneReader:
    def __init__(self, meta):
        self.protocol = meta.get("shm_version", 1)
        if self.protocol not in (1, 2) or (
            self.protocol == 2 and meta.get("sync_layout") != LAYOUT_V2
        ):
            raise ValueError("Unsupported sync layout")
        self.sync = ReadRing(meta["sync_index_shm"], "sync", self.protocol)
        self.channels = {
            k: ReadRing(v["shm_name"], k, self.protocol)
            for k, v in meta["channels"].items()
            if v["enabled"]
        }

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        for r in [self.sync, *self.channels.values()]:
            r.close()

    @contextmanager
    def view(self, seq=None):
        """Only use arrays inside the context. Discard results on Overwritten."""
        seq = self.sync.latest if seq is None else seq
        if seq < 1 or seq > self.sync.latest:
            yield None
            return
        idx = (seq - 1) % self.sync.count
        expected = 2 * ((seq - 1) // self.sync.count + 1)
        with self.sync.view(idx, expected) as (h, values):
            frame_id, ns, mask, version = values[:4]
            if self.protocol == 2 and (h.frame_id != seq or mask & ~15):
                raise Overwritten
            if (frame_id, ns, version) != (seq, h.timestamp_ns, h.scene_version):
                raise Overwritten
        with ExitStack() as views:
            result = {}
            for i, kind in enumerate(("video", "lidar", "infrared", "radar")):
                if mask & (1 << i):
                    slot, lock, dt_us = values[4 + i * 3 : 7 + i * 3]
                    header, arr = views.enter_context(
                        self.channels[kind].view(slot, lock)
                    )
                    if header.scene_version != version:
                        raise Overwritten
                    if self.protocol == 2:
                        if (
                            header.frame_id != values[16 + i]
                            or not header.frame_id
                            or header.flags & 24
                        ):
                            raise Overwritten
                        if (
                            kind == "lidar"
                            and not 0 < header.timestamp_ns <= header.scan_end_ns
                        ):
                            raise Overwritten
                    result[kind] = (header, arr, dt_us)
            yield h, result

    def read(self, seq=None):
        """Owned snapshot. Raises Overwritten for a stale sync or payload."""
        with self.view(seq) as snapshot:
            if snapshot is None:
                return None
            h, channels = snapshot
            return h, {
                k: (header, arr.copy(), dt) for k, (header, arr, dt) in channels.items()
            }
