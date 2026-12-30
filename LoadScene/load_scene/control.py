"""Low-rate control plane. Redis clients use decode_responses=True."""

import json
import time
from enum import Enum
from queue import Empty, SimpleQueue
from threading import Event, Thread
from uuid import uuid4


class State(str, Enum):
    INIT = "INIT"
    LOADING_CONFIG = "LOADING_CONFIG"
    READY = "READY"
    RUNNING = "RUNNING"
    SWITCHING = "SWITCHING"
    DEGRADED = "DEGRADED"
    FINISHED = "FINISHED"
    ERROR = "ERROR"


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def ms():
    return time.time_ns() // 1_000_000


class DynamicStateManager:
    def __init__(self, cfg, client):
        self.cfg = cfg
        self.db = client
        self.prefix = f"vdgs:scene:{cfg.ctx}:"
        self.topic = f"vdgs.{cfg.stand}."
        self.cmd = self.topic + "cmd.aviation_switch"
        self.cursor_key = self.prefix + "runtime:command_cursor"
        self.current_key = self.prefix + "dynamic:current"
        self.meta_key = self.prefix + "runtime:shm_meta"
        self.active_calibration_key = self.prefix + "calib:active"
        self.switching = False
        self.alerts = SimpleQueue()
        self.stop = Event()
        self.failure = None
        self.thread = None

    def read_active_calibration(self):
        """Only Calibration can publish the approved result. Never substitute priors."""
        raw = self.db.get(self.active_calibration_key)
        return None if raw is None else json.loads(raw)

    def emit(self, event, payload, pipe=None):
        envelope = {
            "msg_id": str(uuid4()),
            "msg_type": event.replace("_", ".") + ".evt",
            "airport_code": self.cfg.airport,
            "stand_id": self.cfg.stand,
            "timestamp_ms": ms(),
            "payload": payload,
        }
        target = self.db if pipe is None else pipe
        target.xadd(self.topic + "evt." + event, {"json": dump(envelope)}, maxlen=10000)

    def load(self):
        b = self.cfg.static
        previous = json.loads(self.db.get(self.current_key) or "{}")
        self.version = previous.get("scene_version", 0) + 1
        if not 1 <= self.version < 2**32:
            raise ValueError("scene_version exhausted")
        self.current = {
            "scene_version": self.version,
            "flight_no": None,
            "current_aviation": None,
            "active_stop_line_id": None,
            "docking_session_id": None,
            "status": "IDLE",
            "updated_at_ms": ms(),
        }
        self.cursor = self.db.get(self.cursor_key)
        if self.cursor is None:
            latest = self.db.xrevrange(self.cmd, count=1)
            self.cursor = latest[0][0] if latest else "0-0"
        with self.db.pipeline() as pipe:
            pipe.set(
                self.prefix + "static:base",
                dump(dict(b.base, run_mode=self.cfg.mode, updated_at_ms=ms())),
            )
            for name in ("stop_lines", "aircraft_map", "calibration", "connections"):
                key = self.prefix + "static:" + name
                values = getattr(b, name)
                pipe.delete(key)
                if values:
                    pipe.hset(key, mapping={k: dump(v) for k, v in values.items()})
            pipe.set(self.current_key, dump(self.current))
            pipe.set(self.meta_key, dump(self.cfg.metadata))
            pipe.set(self.cursor_key, self.cursor)
            pipe.set("vdgs:scene:active", self.cfg.ctx)
            self.emit(
                "scene_ready",
                {
                    "run_mode": self.cfg.mode,
                    "redis_active_prefix": self.cfg.ctx,
                    "scene_version": self.version,
                    "enabled_streams": list(self.cfg.inputs),
                    "shm_meta_key": self.meta_key,
                },
                pipe,
            )
            pipe.execute()

    def health(self, code, sensor_id, detail, metrics=None, level="WARN"):
        self.alerts.put(
            {
                "level": level,
                "code": code,
                "sensor_id": sensor_id,
                "detail": detail,
                "metrics": metrics or {},
            }
        )

    def _apply(self, entry_id, fields):
        try:
            msg = json.loads(fields["json"])
            if (
                msg["airport_code"] != self.cfg.airport
                or msg["stand_id"] != self.cfg.stand
            ):
                self.db.set(self.cursor_key, entry_id)
                return
            payload = msg["payload"]
            action = payload["action"]
            msg_id = msg["msg_id"]
            if (
                not isinstance(msg_id, str)
                or not 1 <= len(msg_id) <= 128
                or action not in ("START", "STOP")
            ):
                raise ValueError
            for field in ("flight_no", "docking_session_id"):
                if (
                    field in payload
                    and payload[field] is not None
                    and not isinstance(payload[field], str)
                ):
                    raise ValueError
            code = payload["aviation_type"] if action == "START" else None
            if action == "START" and (not isinstance(code, str) or not code):
                raise ValueError
        except (KeyError, ValueError, TypeError):
            self.health(
                "ERR_INVALID_COMMAND", "control", "Invalid aviation_switch envelope"
            )
            self.db.set(self.cursor_key, entry_id)
            return
        dedup = self.prefix + "runtime:seen:" + msg_id
        if self.db.exists(dedup):
            self.db.set(self.cursor_key, entry_id)
            return
        line = None
        if code:
            entry = self.db.hget(self.prefix + "static:aircraft_map", code)
            if entry:
                lid = json.loads(entry)["stop_line_id"]
                raw = self.db.hget(self.prefix + "static:stop_lines", lid)
                if raw and code in json.loads(raw)["adapted_aircrafts"]:
                    line = lid
        with self.db.pipeline() as pipe:
            pipe.set(self.cursor_key, entry_id)
            pipe.set(dedup, "1", ex=86400)
            if code and not line:
                self.emit(
                    "sensor_health",
                    {
                        "level": "WARN",
                        "code": "ERR_UNSUPPORTED_AVIATION",
                        "sensor_id": "control",
                        "detail": code,
                        "metrics": {},
                    },
                    pipe,
                )
                pipe.execute()
                return
            version = self.version + 1
            if version >= 2**32:
                raise OverflowError("scene_version exhausted")
            current = {
                "scene_version": version,
                "flight_no": payload.get("flight_no") if code else None,
                "current_aviation": code,
                "active_stop_line_id": line,
                "docking_session_id": payload.get("docking_session_id")
                if code
                else None,
                "status": "ACTIVE" if code else "IDLE",
                "updated_at_ms": ms(),
            }
            pipe.set(self.current_key, dump(current))
            self.emit(
                "aviation_switched",
                {
                    "scene_version": version,
                    "prev_aviation": self.current["current_aviation"],
                    "current_aviation": code,
                    "active_stop_line_id": line,
                    "docking_session_id": current["docking_session_id"],
                    "reset_required": True,
                    "config_redis_key": self.current_key,
                },
                pipe,
            )
            pipe.execute()
            self.current = current
            self.version = version

    def _drain(self):
        while True:
            try:
                alert = self.alerts.get_nowait()
            except Empty:
                return
            self.emit("sensor_health", alert)

    def _listen(self):
        try:
            while not self.stop.is_set():
                self._drain()
                for _, messages in self.db.xread(
                    {self.cmd: self.cursor}, count=32, block=20
                ):
                    for entry_id, fields in messages:
                        self.switching = True
                        try:
                            self._apply(entry_id, fields)
                            self.cursor = entry_id
                        finally:
                            self.switching = False
            self._drain()
        except Exception as exc:  # noqa: BLE001 - propagate worker failures in check()
            self.failure = exc

    def start(self):
        self.thread = Thread(target=self._listen, name="scene-control", daemon=True)
        self.thread.start()

    def check(self):
        if self.failure:
            raise RuntimeError("Redis control plane stopped") from self.failure

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=5)
            if self.thread.is_alive():
                raise TimeoutError("Control thread did not stop")
        self.check()
