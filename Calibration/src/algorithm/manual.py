"""Offline manual field calibration from original annotation, RGB and native OT128."""

import argparse
import csv
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

import cv2 as cv
import numpy as np

from algorithm.runtime import calibrate, vision

from .ground import consensus, scan_fit
from .lidar import OT128, STEP_US, digest, require, sweeps
from .pose import PROFILE, annotation_inputs, check_template, checked_layout, solve
from .redis_output import add_options, publish_cli, requested
from .result import finish, save_success

ROOT = Path(__file__).resolve().parent.parent
write_json = calibrate.write_json


def fingerprint(airport, profile, corrections, library):
    """Hash the actual field components independently of the five-file image estimator."""
    sources = [
        *(
            ROOT / "algorithm" / name
            for name in (
                "manual.py",
                "common.py",
                "ground.py",
                "lidar.py",
                "pose.py",
                "result.py",
            )
        ),
        ROOT / "algorithm/cameras/undistort.py",
        *calibrate.deployment_files(airport),
    ]
    parts = {str(p.relative_to(ROOT)): digest(p) for p in sources}
    parts.update(
        camera=digest(profile),
        angles=corrections.meta["angles_sha256"],
        firetimes=corrections.meta["firetimes_sha256"],
    )
    if library:
        parts["manual_binding"] = digest(library)
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def synchronize(args, raw):
    """When supplied, bind the original frame to its source recording and clock."""
    from algorithm.cameras.undistort import load_frame

    require(
        (args.video is None) == (args.frame_index is None),
        "Use --video and --frame-index together",
    )
    if args.video is None:
        return None
    require(
        args.video.parent.name not in ("long", "short")
        or args.video.parent.name == args.stream,
        "Wrong source stream",
    )
    src = load_frame(args.video, args.frame_index)
    require(
        np.array_equal(src, raw),
        "Original frame differs from the specified video index",
    )
    log = args.video.with_name("frames.jsonl")
    with log.open() as file:
        entry = next(
            (json.loads(line) for i, line in enumerate(file) if i == args.frame_index),
            None,
        )
    require(entry and entry[0] == args.frame_index, "Missing frame timestamp")
    clock = entry[-1]
    if args.capture.is_dir():
        cap = json.loads((args.capture / "acquisition.json").read_text())
        require(
            cap["boot_id"] == clock["boot"],
            "Clock boot mismatch between video and LiDAR",
        )
    return {
        "video": str(args.video.resolve()),
        "video_sha256": digest(args.video),
        "frames_sha256": digest(log),
        "index": args.frame_index,
        "utc_ns": clock["utc_ns"],
        "boot": clock["boot"],
        "exposure_verified": clock.get("exposure_verified", False),
    }


def acquire(args, decoder, sync, report, cache):
    start = round(args.start * 1e6)
    duration = round(args.end * 1e6) - start
    require(
        duration >= 5 * STEP_US and duration % STEP_US == 0,
        "Use at least five whole 100 ms sweeps",
    )
    count = duration // STEP_US
    # Interleave the fitting and check sets. The latter never contribute to the estimate.
    times = np.linspace(
        0, count - 1, min(17, count if count % 2 else count - 1), dtype=int
    )
    selected = set(times.tolist())
    selected_index = None
    totals = 0
    fits = []
    verification = []
    snapshots = {}
    for sweep in sweeps(
        args.capture, start, duration, report, epoch_utc=args.epoch_utc
    ):
        i = sweep.index
        if i == 0 and sync:
            delta = sync["utc_ns"] - (report["epoch_us"] + start) * 1000
            require(
                0 <= delta < duration * 1000,
                "Annotation timestamp outside LiDAR window",
            )
            selected_index = delta // (STEP_US * 1000)
            sync["lidar_bin"] = selected_index
            sync["offset_from_bin_midpoint_ms"] = (delta % (STEP_US * 1000)) / 1e6 - 50
        p = decoder.decode(sweep)
        totals += len(p)
        if cache:
            np.save(cache / f"{i:06d}.npy", p, allow_pickle=False)
        if i == selected_index or i in (0, count // 2, count - 1):
            snapshots[i] = p
        if i not in selected:
            continue
        try:
            row = scan_fit(p)
        except (ValueError, RuntimeError, np.linalg.LinAlgError) as exc:
            row = {"error": str(exc)}
        row["index"] = i
        if i in times[::2]:
            fits.append(row)
        else:
            verification.append(row)
    report["distinct_returns"] = totals
    ground = consensus(fits)
    valid = [r for r in verification if "normal" in r]
    require(
        len(valid) >= int(np.ceil(len(verification) * 0.7)), "Insufficient check scans"
    )
    dh = max(abs(r["height_m"] - ground["height_m"]) for r in valid)
    angle = max(
        float(
            np.degrees(
                np.arccos(np.clip(np.dot(r["normal"], ground["normal"]), -1.0, 1.0))
            )
        )
        for r in valid
    )
    ground.update(
        check_scans=verification, max_check_delta_m=dh, max_check_angle_deg=angle
    )
    require(dh <= 0.10 and angle <= 0.30, "Ground estimates disagree on check scans")
    return ground, snapshots


def transform(points, T):
    xyz = points.copy()
    xyz[:, :3] = points[:, :3].astype("d") @ T[:3, :3].T + T[:3, 3]
    return xyz


def export_points(out, cache, snapshots, report, T):
    dest = out / "clouds"
    dest.mkdir()
    with (dest / "frames.csv").open("w", newline="") as f:
        rows = csv.writer(f)
        rows.writerow(
            ["file", "index", "start_utc_us", "end_exclusive_utc_us", "returns"]
        )
        for i in range(report["sweeps"]) if cache else sorted(snapshots):
            name = f"{i:06d}.npy"
            raw = np.load(cache / name, allow_pickle=False) if cache else snapshots[i]
            np.save(dest / name, transform(raw, T), allow_pickle=False)
            ts = report["epoch_us"] + report["start_offset_us"] + i * STEP_US
            rows.writerow([name, i, ts, ts + STEP_US, len(raw)])


def execute(args, out, run):
    ann, raw, lens = annotation_inputs(
        args.annotation, args.image, args.airport, args.stand, args.profile, args.stream
    )
    model = checked_layout(ann, args.library)
    require(vision.SCAN_DEPTH_M <= args.scan_depth <= 60, "Scan depth must be 16–60 m")
    sync = synchronize(args, raw)
    decoder = OT128(args.angles, args.firetimes)
    camera = json.loads(args.profile.read_text())
    field_hash = fingerprint(args.airport, args.profile, decoder, args.library)
    run.update(
        algorithm_sha256=field_hash,
        vision_sha256=calibrate.fingerprint(args.airport),
        opencv=cv.__version__,
        numpy=np.__version__,
        sensor_corrections=decoder.meta,
        annotation_sha256=digest(args.annotation),
        source_image_sha256=ann["source"]["sha256"],
        capture=str(args.capture.resolve()),
        annotation=str(args.annotation.resolve()),
        source_image=str(args.image.resolve()),
        camera_id=camera["id"],
        camera_status=camera["status"],
        camera_sha256=digest(args.profile),
        layout_id=ann["layout_id"],
        sync=sync,
        window={},
    )
    with tempfile.TemporaryDirectory(prefix=".scans-", dir=out) as tmp:
        cache = Path(tmp) if args.export_clouds else None
        g, snaps = acquire(args, decoder, sync, run["window"], cache)
        write_json(out / "ground.json", g)
        pose = solve(ann["points_px"], lens, g, vision.T)
        rect = lens.frame(raw)
        match = check_template(pose, lens, model, rect, depth=args.scan_depth)
        success = match["status"] == "matched"
        candidate = dict(
            **pose,
            airport=args.airport,
            stand=args.stand,
            layout_id=ann["layout_id"],
            algorithm_sha256=field_hash,
            method="manual_OX_on_measured_ground",
            status="manual_review",
            approved=False,
            match=match,
            camera_id=camera["id"],
            camera_status=camera["status"],
            height_input_used=False,
            points_raw_px=ann["points_px"],
            image_sha256=ann["source"]["sha256"],
        )
        review = out / "review"
        review.mkdir()
        write_json(review / "manual_pose.json", candidate)
        write_json(review / "camera.json", camera)
        # Freeze inputs for separate, repeatable verification without reopening the
        # live camera profile, the active stand library or the source capture.
        suffix = args.image.suffix.lower()
        require(suffix in (".png", ".jpg", ".jpeg", ".webp"), "Unsupported still image")
        frame = review / ("frame" + suffix)
        shutil.copyfile(args.image, frame)
        shutil.copyfile(args.annotation, review / "annotation.json")
        require(
            digest(frame) == candidate["image_sha256"]
            and digest(review / "annotation.json") == run["annotation_sha256"],
            "Input changed during calibration",
        )
        run["frame_file"] = frame.name
        if sync:
            np.save(
                review / "synchronized_lidar.npy",
                snaps[sync["lidar_bin"]],
                allow_pickle=False,
            )
        export_points(
            review, cache, snaps, run["window"], np.array(pose["T_stand_from_lidar"])
        )
        run.update(
            status="manual_review" if success else "match_failed",
            approved=False,
            candidate="review/manual_pose.json",
            clouds="all" if cache else "samples",
            ground_height_m=g["height_m"],
            match_status=match["status"],
            match_scope=match["scope"],
            expected_count=match["expected_count"],
            observed_count=match["observed_count"],
            scan_depth_m=match["scan_depth_m"],
        )
        if success:
            save_success(out, run, candidate, model, camera, mode="manual", ground=g)
        else:
            write_json(
                out / "match_failed.json",
                {
                    "status": "match_failed",
                    "airport": args.airport,
                    "stand": args.stand,
                    "algorithm_sha256": field_hash,
                    "match": match,
                },
            )
        return 0 if success else 3


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("capture", "image", "annotation", "output"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument(
        "--airport",
        choices=tuple(calibrate.AIRPORT_SCENES),
        required=True,
        type=str.upper,
    )
    p.add_argument("--stand", required=True, type=str.upper)
    p.add_argument(
        "--start",
        type=float,
        default=0.0,
        help="Inclusive seconds from acquisition start",
    )
    p.add_argument(
        "--end",
        type=float,
        required=True,
        help="Exclusive seconds from acquisition start",
    )
    p.add_argument(
        "--epoch-utc", help="Override first packet epoch for standalone PCAP only"
    )
    p.add_argument(
        "--scan-depth",
        type=float,
        default=vision.SCAN_DEPTH_M,
        help="Fixed stopping zone depth in metres, 16 to 60 (default 16)",
    )
    p.add_argument("--profile", type=Path, default=PROFILE)
    p.add_argument("--stream", choices=["short"], default="short")
    p.add_argument("--angles", type=Path)
    p.add_argument("--firetimes", type=Path)
    p.add_argument(
        "--library",
        type=Path,
        help="Bound copy exported from the airport annotation page",
    )
    p.add_argument(
        "--video", type=Path, help="Original recording alongside frames.jsonl"
    )
    p.add_argument(
        "--frame-index", type=int, help="Zero-based index of the original still"
    )
    p.add_argument(
        "--export-clouds",
        action="store_true",
        help="Write all sweeps instead of samples",
    )
    add_options(p)
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    out = args.output
    if out.exists():
        p.error("Choose a new output directory")
    out.mkdir(parents=True)
    if args.airport == "ZBAA" and args.stand.isdigit():
        args.stand = "G" + args.stand
    run = {
        "schema": "vdgs.field-run.v1",
        "mode": "manual",
        "airport": args.airport,
        "stand": args.stand,
        "status": "incomplete",
        "approved": False,
    }
    write_json(out / "run.json", run)
    try:
        code = execute(args, out, run)
    except (
        KeyError,
        ValueError,
        TypeError,
        IndexError,
        OSError,
        OverflowError,
        RuntimeError,
        np.linalg.LinAlgError,
        cv.error,
    ) as exc:
        run.update(status="error", error=str(exc))
        code = 2
    finish(out, run, code)
    print(
        run["status"],
        run.get("error", ""),
        out,
        file=sys.stderr if code else sys.stdout,
    )
    if code == 0 and requested(args):
        return publish_cli(out)
    return code


if __name__ == "__main__":
    sys.exit(main())
