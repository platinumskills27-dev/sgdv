import multiprocessing
import socket
import struct
from contextlib import closing

import numpy as np
import pytest

from load_scene import POINT_DTYPE, RawSensorFrame, StreamType
from load_scene.config import Settings
from load_scene.shm import (
    DEGRADED,
    GLOBAL,
    LAST,
    MISSING,
    SYNC,
    TEST,
    Overwritten,
    SceneReader,
)
from load_scene.sync import TimeSyncEngine


def video(ms=100):
    return RawSensorFrame(
        StreamType.VIDEO, "cam_front_0", 1, ms * 10**6, np.full((4, 8, 3), 37, np.uint8)
    )


def lidar(ms=100):
    return RawSensorFrame(
        StreamType.LIDAR, "lidar_ot128_0", 1, ms * 10**6, np.ones(20, POINT_DTYPE)
    )


def test_wire(cfg):
    assert POINT_DTYPE.itemsize == 24
    assert [POINT_DTYPE.fields[k][1] for k in POINT_DTYPE.names] == [
        0,
        4,
        8,
        12,
        16,
        18,
        19,
        20,
    ]
    with closing(TimeSyncEngine(cfg)) as eng, SceneReader(cfg.metadata) as r:
        assert r.read() is None
        eng.publish(lidar(40), 8)
        f = video()
        f.is_eof = True
        assert eng.publish(f, 8) == 3
        assert GLOBAL.unpack_from(r.sync.buf)[:7] == (0x56444753, 1, 9, 64, 256, 1, 0)
        assert struct.unpack_from("<Q", r.sync.buf, 64) == (2,)
        assert struct.unpack_from("<II", r.sync.buf, 96) == (8, 192)
        assert SYNC.unpack_from(r.sync.buf, 128) == (
            1,
            10**8,
            3,
            8,
            0,
            2,
            0,
            0,
            2,
            -60000,
            *MISSING,
            *MISSING,
        )
        h, frames = r.read()
        assert h.flags == TEST | LAST
        assert frames["video"][0].meta_c == 3
        assert frames["lidar"][0].meta_a == 20
        np.testing.assert_array_equal(frames["video"][1], f.data)
        assert frames["lidar"][1].dtype == POINT_DTYPE


def test_matching(cfg):
    with closing(TimeSyncEngine(cfg)) as e, SceneReader(cfg.metadata) as r:
        e.publish(lidar(90), 1)
        e.publish(lidar(132), 1)
        assert e.publish(video(100), 1) == 3
        assert r.read()[1]["lidar"][2] == -10000
        assert e.publish(video(120), 1) == 3
        assert r.read()[1]["lidar"][2] == 12000
        assert e.publish(video(193), 1) == 1
        assert r.read()[0].flags & DEGRADED
        assert e.publish(video(140), 2) == 1
        assert "lidar" not in r.read()[1]
        e.publish(lidar(140), 2)
        assert e.publish(video(140), 2, {"lidar"}) == 1


def test_lidar_primary_and_wake(cfg, tmp_path):
    cfg.primary = "lidar"
    addr = str(tmp_path / "wake.sock")
    cfg.options["notify_sockets"] = [addr]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as wake:
        wake.bind(addr)
        wake.settimeout(1)
        with closing(TimeSyncEngine(cfg)) as e, SceneReader(cfg.metadata) as r:
            e.publish(video(70), 1)
            assert r.sync.latest == 0
            e.publish(lidar(90), 1)
            assert int.from_bytes(wake.recv(8), "little") == 1
            assert r.read()[1]["video"][2] == -20000


def test_wrap_during_zero_copy(cfg):
    cfg.channels["video"]["slot_count"] = 1
    with closing(TimeSyncEngine(cfg)) as e, SceneReader(cfg.metadata) as r:
        e.publish(video(), 1)
        with pytest.raises(Overwritten), r.view() as snapshot:
            assert not snapshot[1]["video"][1].flags.writeable
            e.publish(video(), 1)
        with pytest.raises(Overwritten):
            r.read(1)
        for _ in range(70):
            e.publish(video(), 1)
        with pytest.raises(Overwritten):
            r.read(2)
        assert r.read()[0].frame_id == 72


def _read_once(meta):
    with SceneReader(meta) as r:
        assert r.read()[1]["video"][1].mean() == 37


def test_multiple_independent_readers(cfg):
    with closing(TimeSyncEngine(cfg)) as e:
        e.publish(video(), 1)
        ctx = multiprocessing.get_context("spawn")
        readers = [
            ctx.Process(target=_read_once, args=(cfg.metadata,)) for _ in range(2)
        ]
        for p in readers:
            p.start()
        for p in readers:
            p.join(10)
            assert p.exitcode == 0
        _read_once(cfg.metadata)


def test_oversize_and_bad_config(cfg):
    with closing(TimeSyncEngine(cfg)) as e:
        frame = lidar()
        frame.data = np.empty(129, POINT_DTYPE)
        with pytest.raises(ValueError):
            e.publish(frame, 1)
        assert e.rings["lidar"].seq == 0
    cfg.sources["video"]["slot_count"] = 3
    with pytest.raises(ValueError):
        Settings(cfg.directory, "test", cfg.static, cfg.sources, cfg.options)
    cfg.static.aircraft_map["A321"]["stop_line_id"] = "unknown"
    with pytest.raises(ValueError, match="A321"):
        Settings(cfg.directory, "test", cfg.static, cfg.sources, cfg.options)
