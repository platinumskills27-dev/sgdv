"""Single-case Trial29 worker. No runtime controller, plan, or production endpoint."""

import json
import os
import signal
import sys
import time
from contextlib import ExitStack, closing
from hashlib import sha256
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

from redis import Redis, RedisError

from .shm import DEGRADED, LAST, LAYOUT_V2, MISSING, SYNC_V2, TEST, Ring
from .trial_input import HEIGHT, PERIOD_NS, POINTS, SCANS, WIDTH, Recording, verify


def dump(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def publish_file(path, obj):
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    with tmp.open("x") as f:
        f.write(dump(obj) + "\n")
    os.link(tmp, path)
    tmp.unlink()


def layout(ctx):
    base = f"vdgs_test_{ctx['replay_id']}_v2_ZHEC_{ctx['stand_id']}_{ctx['writer_id']}"

    def channel(kind, size, **extra):
        return dict(
            enabled=True,
            shm_name=base + "_" + kind,
            slot_count=2,
            slot_bytes=(64 + size + 63) // 64 * 64,
            **extra,
        )

    return {
        "shm_version": 2,
        "sync_layout": LAYOUT_V2,
        "shm_prefix": base,
        "primary": "lidar",
        "sync_tolerance_ms": 35,
        "sync_index_shm": base + "_sync",
        "sync_slot_count": 64,
        "sync_slot_bytes": 256,
        "writer_id": ctx["writer_id"],
        "activation_id": ctx["activation_id"],
        "scene_version": 1,
        "channels": {
            "video": channel(
                "video",
                WIDTH * HEIGHT * 3,
                max_width=WIDTH,
                max_height=HEIGHT,
                pixel_format="BGR8",
            ),
            "lidar": channel(
                "lidar",
                POINTS * 24,
                max_points=POINTS,
                scan_hz=10,
                return_mode=0,
                point_stride_bytes=24,
            ),
            "infrared": {"enabled": False},
            "radar": {"enabled": False},
        },
    }


def allocate(stack, meta):
    def create(name, kind, n, stride):
        return stack.enter_context(closing(Ring(name, kind, n, stride, protocol=2)))

    rings = {
        k: create(v["shm_name"], k, v["slot_count"], v["slot_bytes"])
        for k, v in meta["channels"].items()
        if v["enabled"]
    }
    rings["sync"] = create(meta["sync_index_shm"], "sync", meta["sync_slot_count"], 256)
    return rings


def frames(recording, rings, ctx):
    video, lidar, sync = (rings[k] for k in ("video", "lidar", "sync"))
    for i in range(SCANS):
        start = recording.origin_ns + i * PERIOD_NS
        end = start + recording.end_offset_ns
        seq = i + 1
        last = seq == SCANS
        flags = TEST | (LAST if last else 0)
        cloud = recording.scan(i)
        # This profile has one PTS per circle, starting at zero. A trigger closes
        # the circle, so the next exposure is eligible exactly at the boundary.
        while video.seq < min(seq + 1, SCANS):
            pts, image = recording.image(video.seq)
            if pts > start + PERIOD_NS:
                raise ValueError("Future exposure")
            v = video.write(
                image,
                pts,
                1,
                (WIDTH, HEIGHT, 3),
                TEST | (LAST if video.seq == SCANS - 1 else 0),
            )
            del image
        l = lidar.write(
            cloud, start, 1, (len(cloud), 0, 10), flags, frame_id=seq, scan_end_ns=end
        )
        delta = v.timestamp_ns - end
        paired = abs(delta) <= 35_000_000
        us = (1 if delta >= 0 else -1) * (abs(delta) // 1000)
        vr = (v.index, v.lock, us) if paired else MISSING
        video_id = video.seq if paired else 0
        mask = 3 if paired else 2
        payload = SYNC_V2.pack(
            seq,
            end,
            mask,
            1,
            *vr,
            l.index,
            l.lock,
            0,
            *MISSING,
            *MISSING,
            video_id,
            seq,
            0,
            0,
        )
        sync.write(payload, end, 1, flags=flags | (0 if paired else DEGRADED))
        yield {
            "seq": seq,
            "sync_frame_id": seq,
            "writer_id": ctx["writer_id"],
            "scene_version": 1,
            "ref_timestamp_ns": end,
            "scan_end_ns": end,
            "exposure_ns": v.timestamp_ns if paired else None,
            "video_frame_id": video_id,
            "lidar_scan_id": seq,
            "valid_mask": mask,
            "last": last,
            "point_count": len(cloud),
        }


class Supervisor:
    """Trial-only lease owner. Never renew a missing or superseded lease."""

    def __init__(self, db, ctx):
        self.db = db
        self.key = ctx["namespace"] + "runtime:recognizer"
        self.fields = {
            k: ctx[k] for k in ("instance_id", "run_id", "config_hash", "bundle_id")
        }
        self.stop = Event()
        self.error = None
        self.thread = Thread(target=self.heartbeat, daemon=True)

    def value(self):
        now = time.time_ns() // 10**6
        return dump(dict(self.fields, heartbeat_at_ms=now, valid_until_ms=now + 3000))

    def heartbeat(self):
        try:
            while not self.stop.wait(1):
                new = self.value()
                if not self.db.eval(
                    "if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('set',KEYS[1],ARGV[2],'PX',3000) end",
                    1,
                    self.key,
                    self.last,
                    new,
                ):
                    raise RuntimeError("Lost recognizer lease")
                self.last = new
        except (RuntimeError, RedisError, OSError) as exc:
            self.error = exc

    def close(self):
        self.stop.set()
        self.thread.join()
        self.db.eval(
            "if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('del',KEYS[1]) end",
            1,
            self.key,
            self.last,
        )


def register(db, stack, ctx, meta):
    p = ctx["namespace"]
    lease = Supervisor(db, ctx)
    epoch = {
        k: ctx[k]
        for k in (
            "activation_id",
            "config_version",
            "writer_id",
            "stream",
            "rev",
            "scene_version",
        )
    }
    epoch.update(shm_meta_ref=ctx["shm_meta_key"], shm_meta=meta, preview_only=True)
    keys = {
        p + "trial:context": dump(ctx),
        p + "runtime:shm_meta": dump(meta),
        p + "scene:epoch:1": dump(epoch),
        "vdgs:test:" + ctx["replay_id"] + ":scene:active": "ZHEC:" + ctx["stand_id"],
    }
    with db.pipeline() as pipe:
        watched = [
            *keys,
            lease.key,
            p + "trial:frame",
            p + "trial:ack",
            p + "calib:active",
            p + "config:active",
            p + "dynamic:current",
            p + "validation:current",
        ]
        candidate_key = p + "calib:candidate:1"
        pipe.watch(*watched, candidate_key)
        frozen = pipe.get(candidate_key)
        if (
            not frozen
            or sha256(dump(json.loads(frozen)).encode()).hexdigest()
            != ctx["candidate_hash"]
        ):
            raise RuntimeError("Calibration changed during preparation")
        if pipe.exists(*watched):
            raise RuntimeError("Trial context already used")
        lease.last = lease.value()
        pipe.multi()
        pipe.mset(keys)
        pipe.set(lease.key, lease.last, px=3000)
        pipe.execute()
    lease.thread.start()
    stack.callback(lease.close)
    return lease


def context(d, case, hashes, db, recording):
    replay = case["replay_id"]
    prefix = f"vdgs:test:{replay}:scene:ZHEC:{case['stand']}:"
    candidate = (d / "calibration.json").read_bytes()
    cal = json.loads(candidate)
    frozen = db.get(prefix + "calib:candidate:1")
    if (
        not frozen
        or json.loads(frozen) != cal
        or cal["airport_code"] != case["airport"]
        or cal["stand_id"] != case["stand"]
        or cal["scene_version"] != 1
        or cal["approved"] is not False
        or cal["preview_only"] is not True
        or cal["calib_version"] != 1
    ):
        raise ValueError("Calibration is not the frozen unapproved preview")
    config_hash = sha256(
        dump(
            {
                "case": case,
                "inputs": hashes,
                "calibration_sha256": sha256(candidate).hexdigest(),
                "bundle_id": "avf-002",
                "sync_layout": LAYOUT_V2,
            }
        ).encode()
    ).hexdigest()
    return {
        "namespace": prefix,
        "airport_code": "ZHEC",
        "stand_id": case["stand"],
        "replay_id": replay,
        "preview_only": True,
        "approved": False,
        "run_mode": "test",
        "writer_id": "w" + uuid4().hex[:16],
        "pid": os.getpid(),
        "activation_id": "preview-" + replay,
        "stream": "preview-" + replay,
        "rev": 1,
        "scene_version": 1,
        "config_hash": config_hash,
        "config_version": "preview-" + replay,
        "calib_version": 1,
        "calib_digest": cal["calib_digest"],
        "candidate_hash": sha256(dump(cal).encode()).hexdigest(),
        "instance_id": "avf-" + uuid4().hex[:16],
        "run_id": "run-" + uuid4().hex[:16],
        "bundle_id": "avf-002",
        "shm_meta_key": prefix + "runtime:shm_meta",
        "origin_ns": recording.origin_ns,
        "scan_count": SCANS,
    }


def run(d, stop):
    case, hashes = verify(d)
    ready = d / "load.ready.json"
    done = d / "load.done.json"
    if ready.exists() or done.exists():
        raise FileExistsError("Refuse to overwrite trial evidence")
    with ExitStack() as stack:
        db = stack.enter_context(
            Redis(
                host="127.0.0.1",
                port=16379,
                db=0,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
        )
        recording = stack.enter_context(closing(Recording(d)))
        ctx = context(d, case, hashes, db, recording)
        p = ctx["namespace"]
        meta = layout(ctx)
        rings = allocate(stack, meta)
        lease = register(db, stack, ctx, meta)
        publish_file(ready, ctx)
        print("READY", dump(ctx), flush=True)
        pairs = points = 0
        for frame in frames(recording, rings, ctx):
            if stop.is_set():
                raise InterruptedError("Stopped before EOF")
            if lease.error:
                raise lease.error
            seq = frame["seq"]
            db.set(p + "trial:frame", dump(frame))
            deadline = time.monotonic() + (3600 if seq == 1 else 300)
            while True:
                if lease.error:
                    raise lease.error
                ack = db.get(p + "trial:ack")
                if ack == str(seq):
                    break
                if ack != (None if seq == 1 else str(seq - 1)):
                    raise ValueError(f"Unexpected ACK {ack} at {seq}")
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Missing ACK at {seq}")
                if stop.wait(0.005):
                    raise InterruptedError("Stopped before ACK")
            pairs += int(frame["valid_mask"] == 3)
            points += frame["point_count"]
            if seq == 1 or seq % 100 == 0:
                print("ACK", seq, "points", points, "pairs", pairs, flush=True)
        report = {
            "replay_id": ctx["replay_id"],
            "run_id": ctx["replay_id"],
            "writer_id": ctx["writer_id"],
            "total_sync_frames": seq,
            "last_sync_frame_id": seq,
            "video_frames": rings["video"].seq,
            "paired_frames": pairs,
            "points": points,
            "status": "COMPLETE",
            "reason": "EOF",
            "preview_only": True,
            "approved": False,
        }
        db.set(p + "trial:done", dump(report))
        publish_file(done, report)
        print("DONE", dump(report), flush=True)
        while not stop.wait(0.2):
            if lease.error:
                raise lease.error


if __name__ == "__main__":
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    if len(sys.argv) != 2:
        raise SystemExit("Usage: load.sh /dev/shm/trial29/NNNN")
    run(Path(sys.argv[1]), stop)
