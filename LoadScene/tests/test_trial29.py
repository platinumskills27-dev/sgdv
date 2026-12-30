"""Isolated SHM v2 and preview protocol tests; only a private Unix socket Redis."""

import json
import struct
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from load_scene import POINT_DTYPE
from load_scene import trial29 as trial
from load_scene.shm import LAST, TEST, Overwritten, SceneReader
from load_scene.trial_input import verify


class Samples:
    origin_ns = 1_000_000_000
    end_offset_ns = 99_991_089

    def scan(self, i):
        return np.ones(4, POINT_DTYPE)

    def image(self, i):
        return self.origin_ns + i * trial.PERIOD_NS, np.full((2, 4, 3), i, np.uint8)


@pytest.fixture
def sample(monkeypatch):
    for k, n in (("WIDTH", 4), ("HEIGHT", 2), ("SCANS", 4), ("POINTS", 4)):
        monkeypatch.setattr(trial, k, n)
    return {
        "writer_id": "unit" + uuid4().hex,
        "activation_id": "preview-unit",
        "stand_id": "346",
        "replay_id": "unit",
    }


def test_sync_wrap_and_last(sample):
    meta = trial.layout(sample)
    with ExitStack() as stack:
        rings = trial.allocate(stack, meta)
        reader = stack.enter_context(SceneReader(meta))
        for f in trial.frames(Samples(), rings, sample):
            h, channels = reader.read(f["seq"])
            lidar, cloud, dt = channels["lidar"]
            assert dt == 0 and len(cloud) == 4 and lidar.flags & TEST
            assert h.timestamp_ns == lidar.scan_end_ns == f["scan_end_ns"]
            assert lidar.frame_id == f["seq"]
            if f["last"]:
                assert h.flags & LAST and lidar.flags & LAST
                assert "video" not in channels and f["video_frame_id"] == 0
            else:
                video, bgr, dt = channels["video"]
                assert video.frame_id == f["seq"] + 1 and dt == 8
                assert np.all(bgr == f["seq"])
        with pytest.raises(Overwritten):
            reader.read(1)


def test_reject_unrelated_slot_and_layout(sample):
    meta = trial.layout(sample)
    with pytest.raises(ValueError):
        SceneReader({**meta, "sync_layout": "v1"})
    with ExitStack() as stack:
        rings = trial.allocate(stack, meta)
        reader = stack.enter_context(SceneReader(meta))
        next(trial.frames(Samples(), rings, sample))
        struct.pack_into("<Q", rings["sync"].buf, 128 + 96, 99)
        with pytest.raises(Overwritten):
            reader.read()


@pytest.mark.parametrize(
    "d", [".", "/tmp/0001", "/dev/shm/trial29/0011", "/dev/shm/trial29/0000"]
)
def test_reject_foreign_directory(d):
    with pytest.raises(ValueError):
        verify(Path(d))


def test_lease_and_candidate(db, tmp_path):
    p = "vdgs:test:unit:scene:ZHEC:346:"
    case = {"replay_id": "unit", "airport": "ZHEC", "stand": "346"}
    candidate = {
        "airport_code": "ZHEC",
        "stand_id": "346",
        "scene_version": 1,
        "approved": False,
        "calib_version": 1,
        "calib_digest": "test",
        "preview_only": True,
    }
    path = tmp_path / "calibration.json"
    key = p + "calib:candidate:1"
    path.write_text(json.dumps(candidate))
    db.set(key, path.read_text())
    ctx = trial.context(tmp_path, case, {}, db, Samples())
    meta = trial.layout(ctx)
    with ExitStack() as stack:
        db.set(key, "{}")
        with pytest.raises(RuntimeError, match="Calibration changed"):
            trial.register(db, stack, ctx, meta)
        db.set(key, path.read_text())
        lease = trial.register(db, stack, ctx, meta)
        assert json.loads(db.get(lease.key))["run_id"] == ctx["run_id"]
        assert 0 < db.pttl(lease.key) <= 3000
        with pytest.raises(RuntimeError, match="already used"):
            trial.register(db, stack, ctx, meta)
        assert not db.exists(
            p + "calib:active",
            p + "config:active",
            p + "validation:current",
            p + "dynamic:current",
        )
    assert not db.exists(lease.key)
    assert json.loads(db.get(p + "trial:context")) == ctx


def test_worker_handshake(db, tmp_path, sample, monkeypatch):
    import time
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    p = "vdgs:test:unit:scene:ZHEC:346:"
    case = {"replay_id": "unit", "airport": "ZHEC", "stand": "346"}
    cal = {
        "schema": "vdgs.calibration.v2",
        "airport_code": "ZHEC",
        "stand_id": "346",
        "scene_version": 1,
        "approved": False,
        "preview_only": True,
        "calib_digest": "unit",
        "calib_version": 1,
    }
    (tmp_path / "calibration.json").write_text(json.dumps(cal))
    db.set(p + "calib:candidate:1", json.dumps(cal))
    monkeypatch.setattr(trial, "verify", lambda d: (case, {}))
    monkeypatch.setattr(trial, "Redis", lambda **kw: db)
    monkeypatch.setattr(trial, "Recording", lambda d: Samples())
    monkeypatch.setattr(Samples, "close", lambda self: None, raising=False)
    stop = Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(trial.run, tmp_path, stop)
        try:
            for seq in range(1, 5):
                deadline = time.monotonic() + 3
                while True:
                    if job.done():
                        job.result()
                        pytest.fail("premature exit")
                    frame = json.loads(db.get(p + "trial:frame") or "{}")
                    if frame.get("seq") == seq:
                        break
                    assert time.monotonic() < deadline
                    time.sleep(0.005)
                assert frame["last"] == (seq == 4)
                assert not (tmp_path / "load.done.json").exists()
                assert (
                    json.loads((tmp_path / "load.ready.json").read_bytes())["writer_id"]
                    == frame["writer_id"]
                )
                db.set(p + "trial:ack", str(seq))
            deadline = time.monotonic() + 3
            while not (tmp_path / "load.done.json").exists():
                assert time.monotonic() < deadline
                time.sleep(0.005)
            report = json.loads((tmp_path / "load.done.json").read_bytes())
            assert report["paired_frames"] == 3 and report["last_sync_frame_id"] == 4
            assert db.get(p + "runtime:recognizer") and not job.done()
        finally:
            stop.set()
        job.result(timeout=5)
    assert db.get(p + "runtime:recognizer") is None
    assert not Path(
        "/dev/shm", json.loads(db.get(p + "runtime:shm_meta"))["sync_index_shm"]
    ).exists()
