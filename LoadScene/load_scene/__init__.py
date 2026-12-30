"""VDGS Load Scene public interfaces."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np

POINT_DTYPE = np.dtype(
    [
        ("x", "<f4"),
        ("y", "<f4"),
        ("z", "<f4"),
        ("intensity", "<f4"),
        ("ring", "<u2"),
        ("return_type", "u1"),
        ("reserved", "u1"),
        ("time_offset_us", "<u4"),
    ]
)


class StreamType(str, Enum):
    VIDEO = "video"
    LIDAR = "lidar"
    INFRARED = "infrared"
    RADAR = "radar"


@dataclass
class SceneStaticBundle:
    base: dict[str, Any]
    stop_lines: dict[str, dict]
    aircraft_map: dict[str, dict]
    calibration: dict[str, dict]
    connections: dict[str, dict] | None = None


class BaseStaticConfigLoader(ABC):
    @abstractmethod
    def load_from_dir(self, data_dir: Path) -> SceneStaticBundle:
        """Parse local static configuration."""


@dataclass
class RawSensorFrame:
    stream_type: StreamType
    sensor_id: str
    frame_id: int
    timestamp_ns: int
    data: np.ndarray
    is_eof: bool = False  # Last real sample, still publish its payload.


class BaseSensorStream(ABC):
    @abstractmethod
    def open(self) -> None: ...

    @abstractmethod
    def read_next(self, timeout_ms: int = 50) -> RawSensorFrame | None: ...

    @abstractmethod
    def close(self) -> None: ...
