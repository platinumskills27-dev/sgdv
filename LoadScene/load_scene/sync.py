import socket
from collections import deque
from contextlib import ExitStack

import numpy as np

from . import POINT_DTYPE
from .shm import DEGRADED, LAST, MISSING, SYNC, TEST, Ring


class TimeSyncEngine:
    """Causal nearest neighbour over committed slots from the same scene."""

    def __init__(self, settings):
        self.cfg = settings
        self.rings = {}
        self.history = {}
        self.wake = settings.options.get("notify_sockets", [])
        with ExitStack() as resources:
            for kind in settings.inputs:
                spec = settings.channels[kind]
                ring = Ring(
                    spec["shm_name"], kind, spec["slot_count"], spec["slot_bytes"]
                )
                resources.callback(ring.close)
                self.rings[kind] = ring
                self.history[kind] = deque(maxlen=ring.count)
            self.sync = Ring(
                settings.metadata["sync_index_shm"], "sync", settings.sync_slots, 256
            )
            resources.callback(self.sync.close)
            if self.wake:
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
                resources.callback(self.sock.close)
                self.sock.setblocking(False)
            self.resources = resources.pop_all()

    def close(self):
        self.resources.close()

    def _meta(self, kind, a):
        spec = self.cfg.channels[kind]
        if not a.flags.c_contiguous:
            raise ValueError("Expected contiguous array")
        if kind == "video":
            if (
                a.dtype != np.uint8
                or a.ndim != 3
                or a.shape[2] != 3
                or not 0 < a.shape[1] <= spec["max_width"]
                or not 0 < a.shape[0] <= spec["max_height"]
            ):
                raise ValueError("Expected BGR8 within configured bounds")
            return a.shape[1], a.shape[0], 3
        if a.dtype != POINT_DTYPE or a.ndim != 1 or len(a) > spec["max_points"]:
            raise ValueError("Expected OT128 POINT_DTYPE within configured bounds")
        return len(a), spec["return_mode"], spec["scan_hz"]

    def publish(self, frame, version, down=()):
        kind = frame.stream_type.value
        ns = frame.timestamp_ns
        if frame.sensor_id != self.cfg.inputs[kind]["sensor_id"] or not 0 < ns < 2**63:
            raise ValueError("Unexpected sensor or capture time")
        flags = TEST if self.cfg.mode == "test" else 0
        if frame.is_eof:
            flags |= LAST
        if down:
            flags |= DEGRADED
        meta = self._meta(kind, frame.data)
        current = self.rings[kind].write(frame.data, ns, version, meta, flags)
        self.history[kind].append(current)
        if kind != self.cfg.primary:
            return None
        mask = 0
        refs = []
        for i, channel in enumerate(("video", "lidar")):
            if channel == kind:
                ref = current
            else:
                candidates = (
                    r for r in self.history.get(channel, ()) if r.version == version
                )
                ref = min(
                    candidates, key=lambda r: abs(r.timestamp_ns - ns), default=None
                )
            if (
                ref
                and channel not in down
                and abs(ref.timestamp_ns - ns) <= self.cfg.tolerance_ns
            ):
                mask |= 1 << i
                delta = ref.timestamp_ns - ns
                us = abs(delta) // 1000 * (-1 if delta < 0 else 1)
                refs.extend((ref.index, ref.lock, us))
            else:
                refs.extend(MISSING)
        if mask.bit_count() < len(self.rings):
            flags |= DEGRADED
        payload = SYNC.pack(
            self.sync.seq + 1, ns, mask, version, *refs, *MISSING, *MISSING
        )
        self.sync.write(payload, ns, version, flags=flags)
        for address in self.wake:
            try:
                self.sock.sendto(self.sync.seq.to_bytes(8, "little"), address)
            except OSError:
                pass  # Best effort; the shared sequence remains authoritative.
        return mask
