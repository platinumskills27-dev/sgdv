"""Single authorized Trial29 replay. Never reads plans, labels, or previous results."""

import json
import os
import re
import sys
import time
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path

from .observations import Results, geometry
from .slots import Capture, check
from .transport import Bus, encode


def read(folder, name):
    path = folder / name
    check(path.is_file() and not path.is_symlink(), f"missing or invalid {name}")
    return json.loads(path.read_bytes())


def inputs(folder):
    check(
        re.fullmatch(r"/dev/shm/trial29/(000[1-9]|0010)", str(folder)) and folder.resolve() == folder,
        "path",
    )
    case = read(folder, "case.json")
    stand = case["stand"]
    replay = "t29-" + folder.name
    check(
        case
        == {
            "airport": "ZHEC",
            "stand": stand,
            "batch": "ZHEC_TEST10_20261228",
            "id": folder.name,
            "replay_id": replay,
        }
        and re.fullmatch("[0-9]+", stand),
        "not Trial29",
    )
    ctx = read(folder, "load.ready.json")
    cal = read(folder, "calibration.json")
    p = f"vdgs:test:{replay}:scene:ZHEC:{stand}:"
    check(
        ctx["namespace"] == p
        and ctx["shm_meta_key"] == p + "runtime:shm_meta"
        and ctx["run_mode"] == "test"
        and ctx["approved"] is False
        and ctx["preview_only"] is True
        and ctx["replay_id"] == replay
        and ctx["stand_id"] == stand
        and ctx["airport_code"] == "ZHEC"
        and ctx["bundle_id"] == "avf-002"
        and ctx["calib_version"] == cal["calib_version"] == ctx["scene_version"] == ctx["rev"] == 1
        and ctx["calib_digest"] == cal["calib_digest"]
        and ctx["scan_count"] == 900
        and ctx["activation_id"] == ctx["stream"] == ctx["config_version"] == "preview-" + replay
        and re.fullmatch("w[a-f0-9]{16}", ctx["writer_id"])
        and ctx["origin_ns"] % 1_000_000 == 0,
        "context mismatch",
    )
    return ctx, cal, geometry(cal, stand)


def validate_rings(meta, ctx):
    base = f"vdgs_test_{ctx['replay_id']}_v2_ZHEC_{ctx['stand_id']}_{ctx['writer_id']}"
    check(
        all(ctx[k] == meta[k] for k in ("writer_id", "activation_id", "scene_version"))
        and meta["shm_prefix"] == base
        and meta["sync_index_shm"] == base + "_sync"
        and meta["primary"] == "lidar",
        "ring owner",
    )
    for kind in ("lidar", "video"):
        channel = meta["channels"][kind]
        check(channel["enabled"] is True and channel["shm_name"] == base + "_" + kind, "ring domain")
    check(
        meta["channels"]["video"]["pixel_format"] == "BGR8"
        and meta["channels"]["lidar"]["point_stride_bytes"] == 24,
        "channel format",
    )


def finish(folder, ctx, bus, path, counts, types):
    deadline = time.monotonic() + 30
    while not (folder / "load.done.json").exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    done = read(folder, "load.done.json")
    n = ctx["scan_count"]
    check(
        done["writer_id"] == ctx["writer_id"]
        and done["replay_id"] == ctx["replay_id"]
        and done["last_sync_frame_id"] == done["total_sync_frames"] == n
        and done["status"] == "COMPLETE"
        and done["paired_frames"] == counts["paired"]
        and counts["scans"] == n
        and counts["NO_NEW_SCAN"] == n
        and bus.db.get(bus.ack) == str(n).encode(),
        "EOF mismatch",
    )
    digest = bus.verify(path, 2 * n)
    report = {
        "status": "COMPLETE",
        "preview_only": True,
        "approved": False,
        "run_id": ctx["run_id"],
        "instance_id": ctx["instance_id"],
        "writer_id": ctx["writer_id"],
        "replay_id": ctx["replay_id"],
        "results_sha256": digest,
        "first_seq": 0,
        "last_seq": 2 * n - 1,
        "result_count": 2 * n,
        "last_sync_frame_id": n,
        "missing_ranges": [],
        "counts": counts,
        "types": types,
        "stream": bus.stream,
    }
    data = encode(report) + b"\n"
    temp = folder / "infer.done.pending"
    with temp.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.rename(temp, folder / "infer.done.json")
    print(data.decode())


@contextmanager
def recording(path, ctx, counts):
    with path.open("xb") as out:
        try:
            yield out
        except Exception as exc:
            last = counts["scans"]
            failure = {
                "status": "FAILED",
                "run_id": ctx["run_id"],
                "replay_id": ctx["replay_id"],
                "last_confirmed_sync_frame_id": last,
                "unconfirmed_scan_ranges": [[last + 1, ctx["scan_count"]]]
                if last < ctx["scan_count"]
                else [],
                "error": f"{type(exc).__name__}: {exc}",
            }
            print(encode(failure).decode(), file=sys.stderr)
            with path.with_name("infer.failed.json").open("xb") as log:
                log.write(encode(failure) + b"\n")
            raise


def run(folder):
    ctx, cal, (transforms, camera) = inputs(folder)
    path = folder / "results.jsonl"
    check(
        not any(
            (folder / name).exists()
            for name in (
                "load.done.json",
                "infer.done.json",
                "infer.done.pending",
                "infer.failed.json",
                "results.jsonl",
            )
        ),
        "used output directory",
    )
    bus = Bus(ctx)
    validate_rings(bus.meta, ctx)
    from 算法.src.识别.engine import Engine

    engine = Engine("算法/ModelResult", transforms, camera, bundle=ctx["bundle_id"])
    result = Results(ctx, cal, engine)
    counts, types = Counter(), Counter()
    with (
        closing(Capture(bus.meta, ctx, camera["image_size"])) as capture,
        recording(path, ctx, counts) as archive,
    ):
        for i in range(1, ctx["scan_count"] + 1):
            frame, notice = bus.wait(i)
            start = time.perf_counter_ns()
            src, scan, image = capture.take(notice, i)
            empty = result.make(2 * i - 2, src)
            empty["processing_ms"] = 0
            raw = engine.run((int(src["scan_end_ns"]) - capture.origin) * 1e-9, scan, image)
            row = result.make(2 * i - 1, src, raw)
            row["processing_ms"] = round((time.perf_counter_ns() - start) / 1e6, 3)
            payloads = [encode(empty), encode(row)]
            if i == 1:
                bus.claim(engine, frame)
            for seq, payload in enumerate(payloads, 2 * i - 2):
                bus.publish(frame, seq, payload)
                archive.write(payload + b"\n")
            archive.flush()
            bus.confirm(frame, i)
            counts["scans"] += 1
            counts["NO_NEW_SCAN"] += 1
            counts["paired"] += int(image is not None)
            counts[row["status"]] += 1
            if row["aircraft"]:
                types[row["aircraft"]["type"]["label"]] += 1
                counts["aircraft"] += 1
                counts["visual_match"] += int(row["aircraft"]["bbox_2d_xyxy_px"] is not None)
                counts["nose_gear_box"] += int(row["nose_gear"]["bbox_3d"] is not None)
                counts["measured"] += int(row["nose_gear"]["contact"]["state"] == "MEASURED")
                counts["motion"] += int(row["preview"]["motion"]["velocity_s_mps"] is not None)
                counts["projection"] += int(row["preview"]["nose_gear_projection"] is not None)
            if i == 1 or i % 90 == 0:
                print(i, dict(counts), dict(types), row["processing_ms"], flush=True)
        os.fsync(archive.fileno())
        finish(folder, ctx, bus, path, counts, types)


if __name__ == "__main__":
    check(len(sys.argv) == 2, "one argument required")
    run(Path(sys.argv[1]))
