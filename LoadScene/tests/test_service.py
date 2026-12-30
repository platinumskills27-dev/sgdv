import json
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from uuid import uuid4

import av
import numpy as np
import pytest

from load_scene import POINT_DTYPE
from load_scene.config import Settings
from load_scene.control import State
from load_scene.service import LoadScene
from load_scene.shm import LAST, TEST, SceneReader
from load_scene.sources import SensorStream, video_frames


def wait(predicate):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.005)
    pytest.fail("Timed out waiting for condition")


def events(db, kind):
    return [
        json.loads(v["json"])["payload"] for _, v in db.xrange("vdgs.201.evt." + kind)
    ]


def command(db, payload, identifier=None, airport="ZSPD"):
    env = {
        "msg_id": identifier or str(uuid4()),
        "msg_type": "aviation.switch.cmd",
        "timestamp_ms": time.time_ns() // 10**6,
        "airport_code": airport,
        "stand_id": "201",
        "payload": payload,
    }
    db.xadd("vdgs.201.cmd.aviation_switch", {"json": json.dumps(env)})


def test_replay_and_switch(cfg, db):
    active_key = "vdgs:scene:ZSPD:201:calib:active"
    approved = '{"calibration_id":"approved-1","frame_id":"S"}'
    db.set(active_key, approved)
    app = LoadScene(cfg, db)
    with ThreadPoolExecutor() as pool:
        task = pool.submit(app.run)
        ready = wait(lambda: events(db, "scene_ready"))[0]
        assert db.get("vdgs:scene:active") == "ZSPD:201"
        assert ready["enabled_streams"] == ["video", "lidar"]
        with SceneReader(json.loads(db.get(ready["shm_meta_key"]))) as reader:
            wait(lambda: reader.sync.latest)
            assert reader.read(1)[1]["lidar"][2] == 0
            command(db, {"action": "START", "aviation_type": "B999"})
            command(db, {"action": "STOP"}, airport="ZBAA")
            db.xadd(app.control.cmd, {"json": "broken"})
            code = str(uuid4())
            for _ in range(2):
                command(
                    db,
                    {
                        "action": "START",
                        "aviation_type": "A321",
                        "flight_no": "MU5101",
                        "docking_session_id": "session",
                    },
                    code,
                )
            switched = wait(lambda: events(db, "aviation_switched"))[0]
            assert switched["scene_version"] == 2 and switched["reset_required"]
            assert switched["active_stop_line_id"] == "SL_A"
            assert json.loads(db.get(app.control.current_key))["flight_no"] == "MU5101"
            wait(lambda: reader.read()[0].scene_version == 2)
            command(db, {"action": "STOP"})
            result = task.result(timeout=3)
            assert app.state == State.FINISHED
            assert result == events(db, "playback_finished")[0]
            assert 0.96 <= result["duration_sec"] < 2
            assert result["total_sync_frames"] == 30
            assert app.engine.rings["lidar"].seq == 10
            assert result["dropped_frames"] == {"video": 0, "lidar": 0}
            header, frames = reader.read()
            assert header.flags & LAST and header.flags & TEST
            assert header.scene_version == 3
            assert frames["video"][1][0, 0, 0] == 29
        with pytest.raises(FileNotFoundError):
            SceneReader(cfg.metadata)
    assert len(events(db, "aviation_switched")) == 2
    assert json.loads(db.get(app.control.current_key))["current_aviation"] is None
    assert {"ERR_UNSUPPORTED_AVIATION", "ERR_INVALID_COMMAND"} <= {
        e["code"] for e in events(db, "sensor_health")
    }
    app.control.load()
    assert app.control.version == 4
    assert db.get(active_key) == approved
    assert app.control.read_active_calibration() == json.loads(approved)


def test_end_after_all_streams(cfg, db):
    cfg.primary = "lidar"
    app = LoadScene(cfg, db)
    assert app.run()["total_sync_frames"] == 10
    assert app.counts == {"video": 30, "lidar": 10}
    assert app.result["duration_sec"] >= 0.96


def test_error_not_eof(cfg, db):
    np.save(cfg.directory / "video_ns.npy", np.zeros(30, np.int64))
    app = LoadScene(cfg, db)
    with pytest.raises(ValueError):
        app.run()
    assert app.state == State.ERROR and not events(db, "playback_finished")
    with pytest.raises(FileNotFoundError):
        SceneReader(cfg.metadata)


def test_live_reconnect(cfg, db):
    cfg.static.connections = {
        "cam_front_0": {"protocol": "rtsp", "uri": "rtsp://localhost/cam"},
        "lidar_ot128_0": {"protocol": "hesai_udp", "reconnect_interval_ms": 120},
    }
    live = Settings(cfg.directory, "runtime", cfg.static, cfg.sources, cfg.options)
    attempts = []

    def decode(settings, kind, stop):
        if kind == "lidar":
            attempts.append(1)
            if len(attempts) == 1:
                raise OSError("test disconnect")
        data = (
            np.ones((5, 7, 3), np.uint8) if kind == "video" else np.ones(7, POINT_DTYPE)
        )
        while not stop.wait(0.01):
            yield time.time_ns(), data

    app = LoadScene(live, db, partial(SensorStream, decode=decode))
    with ThreadPoolExecutor() as pool:
        task = pool.submit(app.run)
        try:
            wait(lambda: app.state == State.DEGRADED and app.counts["video"] >= 2)
            wait(lambda: app.state == State.RUNNING and app.counts["lidar"] >= 2)
            with SceneReader(live.metadata) as r:
                assert not r.read()[0].flags & TEST
        finally:
            app.stop.set()
        assert task.result(timeout=2) is None
    assert len(attempts) == 2
    assert [v["code"] for v in events(db, "sensor_health")] == [
        "STREAM_DISCONNECTED",
        "STREAM_RECOVERED",
    ]
    assert not events(db, "playback_finished")


def test_video_pts(tmp_path):
    with av.open(str(tmp_path / "v.mp4"), "w") as dst:
        stream = dst.add_stream("mpeg4", rate=30)
        stream.codec_context.width = 32
        stream.codec_context.height = 16
        stream.codec_context.pix_fmt = "yuv420p"
        for i in [0, 1, 3]:
            f = av.VideoFrame.from_ndarray(
                np.zeros((16, 32, 3), np.uint8), format="bgr24"
            )
            f.pts = i
            dst.mux(stream.encode(f))
        dst.mux(stream.encode())
    frames = list(video_frames(tmp_path, {"path": "v.mp4", "start_ns": 1000}, False))
    assert [n for n, _ in frames] == [1000, 33334333, 100001000]
    assert frames[0][1].shape == (16, 32, 3)


def test_drift_and_latency_health(cfg, db, monkeypatch):
    # Two consecutive missing matches trigger an alert, one gap does not.
    ns = np.load(cfg.directory / "lidar_ns.npy")
    ns[1:] += 200_000_000
    np.save(cfg.directory / "lidar_ns.npy", ns)
    from load_scene.sync import TimeSyncEngine

    real = TimeSyncEngine.publish

    def slow(self, *args):
        if self.sync.seq == 0:
            time.sleep(0.015)
        return real(self, *args)

    monkeypatch.setattr(TimeSyncEngine, "publish", slow)
    app = LoadScene(cfg, db)
    app.run()
    assert app.result["duration_sec"] >= 1.1
    codes = {e["code"] for e in events(db, "sensor_health")}
    assert codes == {"SYNC_DRIFT_HIGH", "SYNC_LATENCY_EXCEEDED"}


def test_interrupt_is_not_playback_finished(cfg, db):
    app = LoadScene(cfg, db)
    with ThreadPoolExecutor() as pool:
        task = pool.submit(app.run)
        wait(lambda: app.counts["video"] >= 2)
        app.stop.set()
        assert task.result(timeout=2) is None
    assert not events(db, "playback_finished")
    with pytest.raises(FileNotFoundError):
        SceneReader(cfg.metadata)


def test_missing_recording_fails_before_ready(cfg, db):
    (cfg.directory / "video.npy").unlink()
    with pytest.raises(FileNotFoundError):
        LoadScene(cfg, db).run()
    assert not events(db, "scene_ready")
    assert not db.exists("vdgs:scene:active")
