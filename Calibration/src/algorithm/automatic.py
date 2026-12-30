"""Image-only inference, via the unchanged standalone runtime."""

import argparse
import json
import sys
from pathlib import Path

import cv2 as cv

from algorithm.runtime import calibrate, vision

from .redis_output import add_options, publish_cli, requested
from .result import finish, rgb_camera, save_success


def solve(video, stand, airport, out):
    """Do not reuse any existing result or retry a rejected match."""
    out.mkdir(parents=True, exist_ok=False)
    run = {
        "schema": "vdgs.auto-run.v1",
        "mode": "auto",
        "status": "incomplete",
        "approved": False,
        "airport": airport,
        "stand": stand,
        "input": str(video.resolve()),
    }
    calibrate.write_json(out / "run.json", run)
    try:
        if not stand:
            raise ValueError("Missing stand number")
        model = calibrate.lookup(stand, airport=airport)
        run.update(
            stand=model["stand"],
            layout_id=model["layout_id"],
            algorithm_sha256=calibrate.fingerprint(airport),
        )
        pose = calibrate.estimate(
            video, stand=stand, airport=airport, review_path=out / "review.png"
        )
        save_success(out, run, pose, model, rgb_camera(), mode="auto")
        return finish(out, run, 0)
    except vision.MatchFailure as exc:
        calibrate.write_failure(
            out / "match_failed.json", run["stand"], exc, airport=airport
        )
        run.update(
            status="match_failed",
            error=str(exc),
            match_status="match_failed",
            observed_count=exc.diagnostics.get("observed_count"),
            expected_count=len(model["stop_lines"]),
        )
        return finish(out, run, 3)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, cv.error) as exc:
        run.update(status="error", error=str(exc))
        return finish(out, run, 2)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--video", type=Path)
    group.add_argument("--fleet", type=Path)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--stand")
    g.add_argument("--stand-map", type=Path)
    p.add_argument("--airport", type=str.upper, choices=tuple(calibrate.AIRPORT_SCENES))
    p.add_argument("--output", type=Path, required=True, help="A new run directory")
    add_options(p)
    a = p.parse_args(argv)
    if a.fleet and a.redis:
        p.error(
            "Redis output is for a single stand. Use publish --run for a selected result."
        )
    out = a.output
    if out.exists():
        p.error("Choose a new output directory")
    try:
        airport = calibrate.input_airport(a.video or a.fleet, a.airport)
        if a.video:
            if not a.stand:
                p.error("--video requires --stand")
            code = solve(a.video, a.stand, airport, out)
            info = json.loads((out / "run.json").read_text())
            print(
                info["status"],
                info.get("error", ""),
                out,
                file=sys.stderr if code else sys.stdout,
            )
            if code == 0 and requested(a):
                return publish_cli(out)
            return code
        if out.resolve().is_relative_to(a.fleet.resolve()):
            p.error("Choose an output outside the fleet")
        folders = sorted(d for d in a.fleet.iterdir() if d.is_dir())
        if not folders:
            p.error("No scene folders")
        mapping = json.loads(a.stand_map.read_text()) if a.stand_map else {}
        if not isinstance(mapping, dict):
            p.error("Expected a folder to stand mapping")
        out.mkdir(parents=True)
        codes = {}
        for folder in folders:
            code = solve(
                folder / "rgb.mp4",
                mapping.get(folder.name, a.stand),
                airport,
                out / folder.name,
            )
            codes[folder.name] = code
            print(folder.name, code, flush=True)
        overall = 2 if 2 in codes.values() else 3 if 3 in codes.values() else 0
        calibrate.write_json(
            out / "run.json",
            {
                "schema": "vdgs.batch-run.v1",
                "airport": airport,
                "mode": "auto",
                "algorithm_sha256": calibrate.fingerprint(airport),
                "total": len(codes),
                "codes": codes,
                "errors": {key: val for key, val in codes.items() if val},
                "exit_code": overall,
            },
        )
        return overall
    except (OSError, ValueError) as exc:
        p.error(str(exc))
