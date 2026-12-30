import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import BaseStaticConfigLoader, SceneStaticBundle
from .geometry import prepare_static


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", value):
        raise ValueError(f"Invalid identifier {value!r}")
    return value


def positive(n):
    if type(n) is not int or n <= 0:
        raise ValueError(f"Expected positive integer, got {n!r}")
    return n


def slots(n):
    if positive(n) & (n - 1) or n >= 2**32:
        raise ValueError("slot count must be a power of two fitting uint32")
    return n


class JsonLoader(BaseStaticConfigLoader):
    def load_from_dir(self, data_dir):
        return SceneStaticBundle(
            **json.loads((data_dir / "scene.json").read_text("utf8"))
        )


@dataclass
class Settings:
    directory: Path
    mode: str
    static: SceneStaticBundle
    sources: dict
    options: dict

    @classmethod
    def load(cls, directory, mode, loader=None):
        directory = Path(directory).resolve()
        bundle = (loader or JsonLoader()).load_from_dir(directory)
        opts = json.loads((directory / "streams.json").read_text("utf8"))
        return cls(directory, mode, bundle, opts[mode], opts)

    def __post_init__(self):
        if self.mode not in ("test", "runtime"):
            raise ValueError("mode must be test or runtime")
        self.static = b = prepare_static(self.static)
        self.airport = identifier(b.base["airport_code"])
        self.stand = identifier(b.base["stand_id"])
        self.ctx = f"{self.airport}:{self.stand}"
        for code, entry in b.aircraft_map.items():
            line = b.stop_lines.get(entry["stop_line_id"])
            if (
                code != entry["aircraft_type"]
                or not line
                or code not in line["adapted_aircrafts"]
            ):
                raise ValueError(f"Invalid aircraft mapping {code}")
        opt = self.options
        self.primary = opt.get("primary", "video")
        if self.primary not in self.sources or self.sources.keys() - {"video", "lidar"}:
            raise ValueError("Select an enabled primary and only video/lidar sources")
        self.tolerance_ns = int(opt.get("sync_tolerance_ms", 60) * 1_000_000)
        if not 0 <= self.tolerance_ns < 2**31 * 1000:
            raise ValueError("Invalid sync tolerance")
        self.dataset = opt.get("dataset_id", self.directory.name)
        self.prefix = identifier(opt.get("shm_prefix", "vdgs_shm_" + self.stand))
        self.sync_slots = slots(opt.get("sync_slots", 64))
        if len(self.prefix) > 94:
            raise ValueError("SHM prefix too long")
        self.channels = {}
        self.inputs = {}
        for kind in ("video", "lidar", "infrared", "radar"):
            suffix = "ir" if kind == "infrared" else kind
            meta = self.channels[kind] = {
                "enabled": False,
                "shm_name": f"{self.prefix}_{suffix}",
                "slot_count": 0,
                "slot_bytes": 0,
            }
            if kind not in self.sources:
                continue
            src = self.sources[kind]
            sid = identifier(src["sensor_id"])
            cal = b.calibration[sid]
            if cal["sensor_id"] != sid or cal["sensor_type"] != kind:
                raise ValueError(f"Calibration mismatch for {sid}")
            cfg = dict(src)
            if self.mode == "runtime":
                conn = (b.connections or {})[sid]
                if conn["protocol"] != {"video": "rtsp", "lidar": "hesai_udp"}[kind]:
                    raise ValueError(f"Unexpected protocol for {sid}")
                cfg.update(conn)
                if kind == "video" and not cfg.get("uri", "").startswith(
                    ("rtsp://", "rtsps://")
                ):
                    raise ValueError("Expected RTSP URI")
            elif "path" not in cfg:
                raise ValueError(f"Missing replay path for {sid}")
            cfg.setdefault("timeout_ms", 2000)
            cfg.setdefault("reconnect_interval_ms", 2000)
            if positive(cfg["timeout_ms"]) >= 2**31:
                raise ValueError("Timeout exceeds signed int32")
            positive(cfg["reconnect_interval_ms"])
            self.inputs[kind] = cfg
            meta.update(
                enabled=True, slot_count=slots(src.get("slot_count", 8)), sensor_id=sid
            )
            if kind == "video":
                if cfg.get("clock", "rtcp") not in ("rtcp", "epoch_pts", "arrival"):
                    raise ValueError("Invalid camera clock")
                w, h = cal["resolution"]
                minimum = positive(w) * positive(h) * 3 + 64
                meta.update(max_width=w, max_height=h, pixel_format="BGR8")
                default = 6291456 if (w, h) == (1920, 1080) else minimum
            else:
                for field, default in (
                    ("ptc_port", 9347),
                    ("udp_port", 2368),
                    ("device_udp_src_port", 0),
                ):
                    port = cfg.get(field, default)
                    if type(port) is not int or not (
                        int(field == "udp_port") <= port <= 65535
                    ):
                        raise ValueError(f"Invalid {field}")
                n = positive(src.get("max_points", 700000))
                scan = cal["scan_hz"]
                ret = {"single": 0, "strongest": 0, "last": 1, "dual": 2}[
                    cal["return_mode"]
                ]
                if scan not in (10, 20):
                    raise ValueError("OT128 requires 10 or 20 Hz")
                meta.update(
                    max_points=n, point_stride_bytes=24, return_mode=ret, scan_hz=scan
                )
                minimum = 24 * n + 64
                default = 16801792 if n == 700000 else minimum
            stride = src.get("slot_bytes", (default + 63) // 64 * 64)
            if not minimum <= positive(stride) < 2**32 or stride % 64:
                raise ValueError(
                    "slot_bytes must fit header and maximum payload and be 64B aligned"
                )
            meta["slot_bytes"] = stride

    @property
    def metadata(self):
        return {
            "shm_prefix": self.prefix,
            "sync_index_shm": self.prefix + "_sync",
            "sync_slot_count": self.sync_slots,
            "sync_slot_bytes": 256,
            "channels": self.channels,
            "primary": self.primary,
        }
