"""Consume a completed, isolated Trial29 recording. No active/control path."""

import json
import os
import re
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from guidance import Guidance, require, target


def encode(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def check(obj, **expected):
    for k, v in expected.items():
        require(
            k in obj and type(obj[k]) is type(v) and obj[k] == v,
            f"unexpected {k}: {obj.get(k)!r}",
        )


def domain(arg):
    require(
        re.fullmatch(r"/dev/shm/trial29/(?:000[1-9]|0010)", arg),
        "expected /dev/shm/trial29/0001 .. 0010",
    )
    d = Path(arg)
    require(d.is_dir() and d.resolve() == d, "unavailable or aliased test path")
    return d


def read(d, name):
    p = d / name
    require(p.is_file() and not p.is_symlink(), f"missing or linked {name}")
    return p.read_bytes()


AXES = {
    "x": "right_when_facing_apron",
    "y": "along_centerline_away_from_terminal",
    "z": "upward_normal_to_apron",
}


def check_frame(frame, stand):
    check(
        frame,
        frame_id="S",
        origin_stop_id="S1",
        line_id="CL" + stand,
        line_version="v2",
        axes=AXES,
        handedness="right",
    )


def context(d):
    case, plan, cal, ctx, done, infer = [
        json.loads(read(d, fn + ".json"))
        for fn in (
            "case",
            "plan",
            "calibration",
            "load.ready",
            "load.done",
            "infer.done",
        )
    ]
    replay = "t29-" + d.name
    stand = case["stand"]
    check(
        case, id=d.name, batch="ZHEC_TEST10_20261228", airport="ZHEC", replay_id=replay
    )
    require(re.fullmatch(r"[A-Z0-9]+", stand), "bad stand")
    prefix = f"vdgs:test:{replay}:scene:ZHEC:{stand}:"
    check(
        ctx,
        namespace=prefix,
        airport_code="ZHEC",
        stand_id=stand,
        replay_id=replay,
        scan_count=900,
        scene_version=1,
        rev=1,
        approved=False,
        preview_only=True,
        run_mode="test",
        calib_version=1,
        calib_digest=cal["calib_digest"],
        stream="preview-" + replay,
        activation_id="preview-" + replay,
    )
    check(
        cal,
        schema="vdgs.calibration.v2",
        airport_code="ZHEC",
        stand_id=stand,
        approved=False,
        preview_only=True,
        calib_version=1,
    )
    check_frame(cal["frame_ref"], stand)
    check(
        done,
        status="COMPLETE",
        writer_id=ctx["writer_id"],
        replay_id=replay,
        total_sync_frames=900,
        last_sync_frame_id=900,
    )
    lines = read(d, "results.jsonl")
    require(
        len(lines.splitlines()) == 1800 and lines.endswith(b"\n"), "incomplete results"
    )
    digest = sha256(lines).hexdigest()
    check(
        infer,
        results_sha256=digest,
        status="COMPLETE",
        approved=False,
        preview_only=True,
        run_id=ctx["run_id"],
        writer_id=ctx["writer_id"],
        instance_id=ctx["instance_id"],
        replay_id=replay,
        result_count=1800,
        first_seq=0,
        last_seq=1799,
        last_sync_frame_id=900,
        missing_ranges=[],
    )
    return ctx, cal, done, target(plan, cal), lines


def validate(ctx, r, seq):
    keys = [
        "stand_id",
        "stream",
        "rev",
        "writer_id",
        "instance_id",
        "run_id",
        "replay_id",
        "activation_id",
        "config_version",
        "scene_version",
        "calib_version",
    ]
    check(
        r,
        **{k: ctx[k] for k in keys},
        seq=seq,
        airport_id="ZHEC",
        schema_version="3.0",
        mode="REPLAY",
        time_base="REPLAY_UNIX_MS",
        approved=False,
        preview_only=True,
        frame_id="S",
        position_valid=False,
        position_at_ms=None,
        expires_ms=None,
        reference_point_s_m=None,
    )
    check(
        r["versions"], config_hash=ctx["config_hash"], calibration=ctx["calib_digest"]
    )
    check(r["target_check"], valid=False)
    check_frame(r["frame_ref"], ctx["stand_id"])
    now = ctx["origin_ns"] // 1000000 + (seq + 1) * 50
    check(r, at=now, t_ms=now)
    require(type(r["expires"]) is int and r["expires"] > now, "invalid message time")
    src = r["source"]
    if seq % 2 == 0:
        require(
            r["status"] == "INPUT_INVALID" and "NO_NEW_SCAN" in r["reasons"],
            "unexpected empty cycle",
        )
        require(
            not any(
                src.get(k)
                for k in (
                    "lidar_scan_id",
                    "video_frame_id",
                    "sync_frame_id",
                    "scan_end_ns",
                    "exposure_ns",
                )
            )
            and not r.get("nose_gear")
            and not r.get("track_id"),
            "nonempty empty cycle",
        )
    else:
        i = (seq + 1) // 2
        check(src, lidar_scan_id=i, sync_frame_id=i)
        require(
            ctx["origin_ns"] + seq * 50000000
            <= int(src["scan_end_ns"])
            < ctx["origin_ns"] + i * 100000000,
            "scan out of cycle",
        )
        require(
            (src.get("video_frame_id") == i + 1 and i < 900)
            or (not src.get("video_frame_id") and src.get("exposure_ns") is None),
            "bad video index",
        )


def record(engine, ctx, r, entry, expired=False):
    now = engine.previous["expires"] if expired else r["at"]
    sim = engine.step(r, expired)
    seq = r["seq"]
    until = min(r["expires"], sim["expires"])
    why = [
        "PREVIEW_ONLY",
        "CALIBRATION_NOT_APPROVED",
        "NO_ACTIVE_CONFIG",
        "POSITION_INVALID",
        "TARGET_UNVERIFIED",
        "SAFETY_UNKNOWN",
        "G215",
        *engine.latches,
    ]
    if engine.stops:
        why.append("EXTERNAL_STOP")
    why.extend(c for c in sim["reason_codes"] if c in ("G213", "G214"))
    keys = [
        "stand_id",
        "stream",
        "writer_id",
        "instance_id",
        "run_id",
        "replay_id",
        "activation_id",
        "scene_version",
        "config_version",
        "calib_version",
        "config_hash",
        "airport_code",
    ]
    return dict(
        **{k: ctx[k] for k in keys},
        schema="vdgs.integration.decision.v1",
        domain="TEST",
        preview_only=True,
        approved=False,
        seq=seq,
        result_entry_id=entry,
        decision_id=f"{ctx['run_id']}-{seq:04d}-{'02' if expired else '01'}",
        trigger="EXPIRY" if expired else "RESULT",
        input_rev=r["rev"],
        output_rev=r["rev"],
        phase=r.get("phase") or "PREVIEW",
        turn_id=r.get("turn_id"),
        arrival_id=r.get("arrival_id"),
        occupancy_id=r.get("occupancy_id"),
        track_id=r["track_id"],
        status=r["status"],
        source=r["source"],
        target_status=r["target_check"]["status"],
        recognition_reasons=r.get("reasons", []),
        position_at_ms=r["position_at_ms"],
        expires_ms=r["expires_ms"],
        position_valid=False,
        result_at=r["at"],
        result_expires=r["expires"],
        at=now,
        expires=until,
        consume_ms=now,
        elapsed_ms=now - ctx["origin_ns"] // 1000000,
        decision_expires=until,
        usable=False,
        allowed=[],
        reason_codes=why,
        stop_required=bool(engine.stops),
        safety_known=False,
        stop_refs=list(engine.stops.values()),
        latches=list(engine.latches.values()),
        error_profile_id=None,
        calib_digest=ctx["calib_digest"],
        screen_intent="STOP",
        active_stop_line_id=None,
        distance_raw_m=None,
        over_m=None,
        lateral_pilot=None,
        rel_heading_deg=None,
        approach_speed_mps=None,
        approach_speed_valid=False,
        stationary=None,
        simulation=sim,
    )


def decisions(ctx, line, rows, lines):
    engine = Guidance(line)
    last = None
    for seq, ((entry, fields), raw) in enumerate(
        zip(rows, lines.splitlines(), strict=True)
    ):
        require(fields[b"payload"] == raw, f"file/stream mismatch at {seq}")
        r = json.loads(raw)
        try:
            validate(ctx, r, seq)
        except (ValueError, KeyError) as e:
            raise ValueError(f"result seq={seq}: {e}") from e
        if last and engine.previous["valid"] and engine.previous["expires"] < r["at"]:
            yield record(engine, ctx, *last, expired=True)
        yield record(engine, ctx, r, entry.decode("ascii"))
        if engine.previous["valid"] and not engine.previous["held"]:
            last = r, entry.decode("ascii")
    if last and engine.previous["valid"]:
        yield record(engine, ctx, *last, expired=True)


def outputs(ctx, items, lines):
    base = [x for x in items if x["trigger"] == "RESULT"]
    scans = [x["simulation"] for x in base if x["source"].get("lidar_scan_id")]
    require(len(scans) == 900 and len(base) == 1800, "unexpected counts")
    blobs = [encode(x) for x in items]
    data = {"decisions.jsonl": b"", "decisions.events.jsonl": b""}
    for key, trigger in zip(data, ("RESULT", "EXPIRY"), strict=True):
        data[key] = b"".join(
            b + b"\n" for b, x in zip(blobs, items) if x["trigger"] == trigger
        )
    report = {
        "replay_id": ctx["replay_id"],
        "run_id": ctx["run_id"],
        "status": "COMPLETE",
        "preview_only": True,
        "approved": False,
        "decisions": len(base),
        "events": len(items) - len(base),
        "scans": len(scans),
        "valid_preview": sum(s["valid"] for s in scans),
        "screens": Counter(s["screen_intent"] for s in scans),
        "usable": sum(x["usable"] for x in items),
        "results_sha256": sha256(lines).hexdigest(),
        "sha256": {k: sha256(v).hexdigest() for k, v in data.items()},
    }
    data["decision.done.json"] = encode(report) + b"\n"
    return data, blobs


def publish(pipe, stream, current, blobs):
    if pipe.exists(stream, current):
        saved = pipe.xrange(stream)
        require(
            pipe.get(current) == blobs[-1] and [x[1][b"json"] for x in saved] == blobs,
            "conflicting prior decisions",
        )
        pipe.multi()
        pipe.ping()
        pipe.execute()
        return
    pipe.multi()
    for blob in blobs:
        pipe.xadd(stream, {b"json": blob})
    pipe.set(current, blobs[-1])
    replies = pipe.execute()
    require(len(replies) == len(blobs) + 1 and all(replies), "commit incomplete")


def freeze(p, blob):
    if not p.exists():
        with NamedTemporaryFile(dir=p.parent) as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
            try:
                os.link(f.name, p)
            except FileExistsError:
                pass
    require(not p.is_symlink() and p.read_bytes() == blob, "output conflict " + p.name)


def run(d):
    from redis import Redis

    ctx, cal, done, line, lines = context(d)
    p = ctx["namespace"]
    results = p + "recognize:test:" + ctx["replay_id"] + ":results"
    stream, current = p + "integration:decisions", p + "integration:current"
    refs = {
        p + "trial:context": ctx,
        p + "calib:candidate:1": cal,
        p + "trial:done": done,
    }
    with (
        Redis(
            host="127.0.0.1",
            port=16379,
            db=0,
            socket_timeout=10,
            socket_connect_timeout=2,
        ) as db,
        db.pipeline() as pipe,
    ):
        active = [
            p + k
            for k in (
                "config:active",
                "calib:active",
                "validation:current",
                "dynamic:current",
            )
        ]
        pipe.watch(*refs, results, stream, current, *active)
        require(not pipe.exists(*active), "unexpected activation")
        for key, obj in refs.items():
            require(
                json.loads(pipe.get(key) or b"null") == obj, "context changed: " + key
            )
        rows = pipe.xrange(results)
        items = list(decisions(ctx, line, rows, lines))
        data, blobs = outputs(ctx, items, lines)
        for name, blob in data.items():
            path = d / name
            require(
                not path.is_symlink()
                and (not path.exists() or path.read_bytes() == blob),
                "conflict " + name,
            )
        require(context(d) == (ctx, cal, done, line, lines), "changed inputs")
        publish(pipe, stream, current, blobs)
        require(
            [item[b"json"] for _, item in db.xrange(stream)] == blobs
            and db.get(current) == blobs[-1],
            "confirmation failed",
        )
    for name, blob in data.items():
        freeze(d / name, blob)
    print(data["decision.done.json"].decode().strip())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: decide.sh /dev/shm/trial29/0001")
    run(domain(sys.argv[1]))
