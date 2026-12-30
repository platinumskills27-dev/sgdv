import time
from collections import Counter
from contextlib import ExitStack
from threading import Event

from .control import DynamicStateManager, State
from .sources import ReplayClock, SensorStream, validate_inputs
from .sync import TimeSyncEngine


class LoadScene:
    def __init__(self, settings, client, stream_factory=SensorStream):
        self.cfg = settings
        self.control = DynamicStateManager(settings, client)
        self.stream_factory = stream_factory
        self.stop = Event()
        self._state = State.INIT
        self.down = set()
        self.counts = Counter()
        self.latency_sum = 0.0
        self.last_alert = {}
        self.unmatched = 0
        self.result = None

    @property
    def state(self):
        return State.SWITCHING if self.control.switching else self._state

    def _warning(self, code, kind, detail):
        now = time.monotonic()
        if now - self.last_alert.get((code, kind), -1) < 1:
            return
        self.last_alert[code, kind] = now
        elapsed = max(now - self.start_time, 0.001)
        metrics = {
            "video_fps": self.counts["video"] / elapsed,
            "lidar_fps": self.counts["lidar"] / elapsed,
            "avg_commit_latency_ms": self.latency_sum / max(1, self.counts.total()),
        }
        self.control.health(code, self.cfg.inputs[kind]["sensor_id"], detail, metrics)

    def _publish(self, frame):
        kind = frame.stream_type.value
        if kind in self.down:
            self.down.remove(kind)
            self.control.health(
                "STREAM_RECOVERED", frame.sensor_id, "Frames resumed", level="INFO"
            )
        self._state = State.DEGRADED if self.down else State.RUNNING
        start = time.perf_counter_ns()
        mask = self.engine.publish(frame, self.control.version, self.down)
        latency = (time.perf_counter_ns() - start) / 1e6
        self.counts[kind] += 1
        self.latency_sum += latency
        if latency > 10:
            self._warning(
                "SYNC_LATENCY_EXCEEDED",
                kind,
                f"Write-to-commit latency {latency:.3f} ms",
            )
        if mask is None:
            return
        # 30 Hz vs 10 Hz can legitimately miss one 60 ms window each cycle.
        # Keep each mask exact, but report drift only on consecutive misses.
        self.unmatched = (
            self.unmatched + 1 if mask.bit_count() < len(self.streams) else 0
        )
        if self.unmatched >= 2:
            for peer in self.streams.keys() - {kind} - self.down:
                history = self.engine.history[peer]
                if history and history[-1].version == self.control.version:
                    self._warning(
                        "SYNC_DRIFT_HIGH", peer, "No matching frame within tolerance"
                    )

    def _replay(self, clock):
        active = set(self.streams)
        while active and not self.stop.is_set():
            self.control.check()
            # Look at one head per input before advancing the shared clock.
            # At equal timestamps commit the non-primary first.
            heads = [(self.streams[k].peek(50), k) for k in active]
            if any(f is None for f, _ in heads):
                continue
            head, kind = min(
                heads,
                key=lambda pair: (pair[0].timestamp_ns, pair[1] == self.cfg.primary),
            )
            if clock.origin is None:
                clock.start(head.timestamp_ns)
                self.start_time = time.monotonic()
            frame = self.streams[kind].read_next()
            if frame is None:
                continue
            self._publish(frame)
            if frame.is_eof:
                active.remove(kind)
        if not active:
            self.result = {
                "dataset_id": self.cfg.dataset,
                "total_sync_frames": self.engine.sync.seq,
                "last_sync_frame_id": self.engine.sync.seq,
                "duration_sec": time.monotonic() - self.start_time,
                "dropped_frames": {k: s.dropped for k, s in self.streams.items()},
                "reason": "EOF",
            }

    def _live(self):
        last = dict.fromkeys(self.streams, time.monotonic())
        while not self.stop.is_set():
            self.control.check()
            received = False
            for kind, stream in self.streams.items():
                frame = stream.read_next(0)
                now = time.monotonic()
                if frame is not None:
                    last[kind] = now
                    self._publish(frame)
                    received = True
                elif (
                    stream.disconnected
                    or now - last[kind] > self.cfg.inputs[kind]["timeout_ms"] / 1000
                ) and kind not in self.down:
                    self.down.add(kind)
                    self.engine.history[kind].clear()
                    self._state = State.DEGRADED
                    self.control.health(
                        "STREAM_DISCONNECTED",
                        stream.sensor_id,
                        stream.disconnected or "No frames within timeout",
                    )
            if not received:
                self.stop.wait(0.0005)

    def run(self):
        try:
            if self.stream_factory is SensorStream:
                validate_inputs(self.cfg)
            self.control.db.ping()
            with ExitStack() as stack:
                self.engine = TimeSyncEngine(self.cfg)
                stack.callback(self.engine.close)
                self._state = State.LOADING_CONFIG
                self.control.load()
                self._state = State.READY
                self.control.start()
                clock = ReplayClock() if self.cfg.mode == "test" else None
                self.streams = {}
                self.start_time = time.monotonic()
                with ExitStack() as streams:
                    streams.callback(self.control.close)
                    for kind in self.cfg.inputs:
                        src = self.stream_factory(self.cfg, kind, clock)
                        self.streams[kind] = src
                        src.open()
                        streams.callback(src.close)
                    if clock:
                        self._replay(clock)
                    else:
                        self._live()
                if self.result:
                    self.control.emit("playback_finished", self.result)
                    self._state = State.FINISHED
                return self.result
        except BaseException:
            self._state = State.ERROR
            raise
