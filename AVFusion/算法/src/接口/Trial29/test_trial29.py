"""Synthetic unit tests. No input data, network or model weights."""

import time
from types import SimpleNamespace

import fakeredis
import numpy as np
import pytest

from avf29.observations import OLD_FROM_S, Motion, Results, angle, point
from avf29.transport import Bus, encode, redis


def test_rotation():
    assert angle(180) == -90
    assert angle(0) == 90
    p = [100.0, -1.2, 0.1]
    assert point(p) == [1.2, 100.0, 0.1]
    np.testing.assert_allclose(OLD_FROM_S @ [*point(p), 1], [*p, 1])


def test_motion():
    m = Motion()
    ns = 1797897600099991089
    for i in range(6):
        v, r = m.update(
            "a", ns + i * 100000000, [i * 0.02, 10 - i * 0.3, 0], (179 + i + 180) % 360 - 180
        )
        if i == 0:
            assert v is None and r is None
        else:
            np.testing.assert_allclose(v, [0.2, -3])
            assert r == pytest.approx(10)
    assert len(m.samples) == 5
    assert m.update("b", ns + 600000000, [2, 3, 0], 0) == (None, None)
    assert m.update("b", ns + 800000000, [2, 3, 0], 0) == (None, None)
    assert m.update("b", ns + 900000000, None, None) == (None, None)
    assert not m.samples


@pytest.fixture
def context():
    return {
        "stream": "s",
        "rev": 1,
        "activation_id": "a",
        "scene_version": 1,
        "writer_id": "w",
        "instance_id": "i",
        "run_id": "r",
        "replay_id": "t29-0001",
        "config_hash": "f",
        "bundle_id": "avf-002",
        "origin_ns": 1797897600000000000,
        "config_version": "test",
        "namespace": "vdgs:test:t29-0001:scene:ZHEC:346:",
    }


@pytest.fixture
def engine():
    return SimpleNamespace(
        contour=SimpleNamespace(lib=SimpleNamespace(version="pl-1.0", records=["a", "b"])), classes=["a"]
    )


def test_preview(context, engine):
    cal = {"stand_id": "346", "frame_ref": {}, "calib_version": 1, "calib_digest": "x"}
    r = Results(context, cal, engine)
    for i in range(1, 4):
        end = context["origin_ns"] + 100_000_000 * i - 8911
        source = {
            "lidar_end_ms": end // 1_000_000,
            "scan_end_ns": str(end),
            "lidar_scan_id": i,
            "pair_skew_ms": None,
        }
        empty = r.make(2 * i - 2, source)
        assert empty["status"] == "INPUT_INVALID" and empty["source"]["scan_end_ns"] is None
        assert empty["preview"]["motion"]["velocity_s_mps"] is None
        assert empty["aircraft"] is None and empty["position_valid"] is False
        p = [12 - i, -0.2, 0.0]
        raw = {
            "status": "OK",
            "reasons": [],
            "track_id": "a",
            "aircraft": {
                "bbox_3d": None,
                "heading_deg": 180,
                "nose_anchor_s_m": p,
                "type": {"state": "UNKNOWN"},
            },
            "nose_gear": {"bbox_3d": None, "contact": {"state": "MEASURED", "point_s_m": p}},
        }
        row = r.make(2 * i - 1, source, raw)
        assert row["status"] == "PARTIAL" and row["position_at_ms"] is None
        assert row["motion"]["approach_speed_valid"] is False
        assert row["preview"]["position_at_ms"] == end // 1_000_000
        assert row["at"] == empty["at"] + 50 and row["target_check"]["valid"] is False
        assert row["preview"]["motion"]["sample_count"] == i
        if i > 1:
            assert row["preview"]["motion"]["approach_speed_mps"] == pytest.approx(10)


def test_publish(monkeypatch, context, engine, tmp_path):
    db = fakeredis.FakeRedis()
    monkeypatch.setattr(redis, "Redis", lambda **kwargs: db)
    p = context["namespace"]
    now = time.time_ns() // 1_000_000
    frame = encode({"seq": 1})
    db.set(p + "trial:context", encode(context))
    db.set(
        p + "runtime:recognizer", encode(dict(context, heartbeat_at_ms=now, valid_until_ms=now + 3000))
    )
    db.set(p + "runtime:shm_meta", b"{}")
    db.set(p + "trial:frame", frame)
    bus = Bus(context)
    bus.claim(engine, frame)
    data = encode({"seq": 0})
    bus.publish(frame, 0, data)
    assert db.get(bus.latest) == data and 0 < db.pttl(bus.latest) <= 200
    db.delete(bus.latest)
    bus.publish(frame, 0, data)
    assert db.xlen(bus.stream) == 1 and db.get(bus.latest) is None
    with pytest.raises(ValueError):
        bus.publish(frame, 0, b"bad")
    with pytest.raises(ValueError):
        bus.confirm(frame, 1)
    data2 = encode({"seq": 1})
    bus.publish(frame, 1, data2)
    bus.confirm(frame, 1)
    assert db.get(bus.ack) == b"1"
    path = tmp_path / "sample"
    path.write_bytes(data + b"\n" + data2 + b"\n")
    assert len(bus.verify(path, 2)) == 64
    db.delete(bus.lease)
    with pytest.raises(ValueError):
        bus.publish(frame, 2, b"{}")


def test_bad_header():
    from avf29.slots import SLOT, Ring

    ring = Ring.__new__(Ring)
    ring.count = 1
    ring.stride = 128
    ring.mem = bytearray(192)
    ring.identity = ring.mem[:16]
    ring.mem[128:132] = b"test"
    for lock, flag, scene in [(1, 1, 1), (2, 0, 1), (2, 1, 2), (4, 1, 1), (2, 9, 1)]:
        SLOT.pack_into(ring.mem, 64, lock, 1, 1, 1, scene, 4, 0, 0, 0, flag, 0)
        with pytest.raises(ValueError):
            ring.read(0, 2, 1, 1)
    SLOT.pack_into(ring.mem, 64, 2, 1, 1, 1, 1, 4, 0, 0, 0, 1, 0)
    assert ring.read(0, 2, 1, 1)[1] == b"test"


def test_failed_run(context, tmp_path):
    import json
    from collections import Counter

    from avf29.run import recording

    path = tmp_path / "results.jsonl"
    with (
        pytest.raises(ValueError, match="fault"),
        recording(path, dict(context, scan_count=900), Counter(scans=7)),
    ):
        raise ValueError("fault")
    error = json.loads((tmp_path / "infer.failed.json").read_bytes())
    assert error["unconfirmed_scan_ranges"] == [[8, 900]]
    assert not (tmp_path / "infer.done.json").exists()
    with pytest.raises(FileExistsError), recording(path, context, Counter()):
        pytest.fail("should not overwrite prior output")


def test_mixed_scene(context):
    from avf29.run import validate_rings

    meta = dict(context, writer_id="another")
    with pytest.raises(ValueError, match="owner"):
        validate_rings(meta, dict(context, stand_id="346"))
