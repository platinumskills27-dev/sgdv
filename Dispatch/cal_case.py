"""Single-case facade for Calibration. No Redis, training, or reference data."""

import json
import os
import sys
from pathlib import Path

import cv2 as cv
from algorithm import automatic
from algorithm.common import require
from algorithm.redis_output import load_result
from algorithm.runtime import calibrate


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dispatch(d):
    require(d.is_absolute() and d.is_dir(), "Expected absolute case directory")
    output = d / "calibration.json"
    run = d / "calibration_run"
    require(
        not os.path.lexists(output) and not os.path.lexists(run),
        "Choose a fresh case directory",
    )
    case = read(d / "case.json")
    for name in ("airport", "batch", "id", "stand"):
        require(
            isinstance(case[name], str) and case[name].strip(), f"Invalid case.{name}"
        )
    airport, stand = case["airport"], case["stand"]
    model = calibrate.lookup(stand, airport=airport)
    video = d / "rgb.mp4"
    require(video.is_file() and video.stat().st_size, "Missing or empty rgb.mp4")
    if (d / "camera.json").exists():
        from cal_camera import solve

        code = solve(d, case, model, run)
    else:
        code = automatic.solve(video, stand, airport, run)
    if code:
        error = read(run / "run.json")
        print(
            json.dumps(
                {
                    "case": case,
                    "exit_code": code,
                    "status": error["status"],
                    "error": error.get("error", "calibration failed"),
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return code

    # This reader validates the sealed artifact, pose chain and observed stops locally.
    # Neither publishing code nor a Redis connection is invoked.
    _, raw, checksum = load_result(run)
    doc = json.loads(raw)
    line = doc["stand_line"]
    require(
        doc["airport"] == airport
        and doc["stand"] == model["stand"]
        and doc["layout_id"] == model["layout_id"]
        and line["template_stops"] == model["stop_lines"]
        and line["frame_id"] == "S"
        and line["frame_ref"]["origin_stop_id"] == 1
        and line["stops"][0]["observed_center_s_m"] == [0, 0, 0]
        and line["approved"] is False
        and doc["match"]["scope"] == "stop_count_only",
        "Case binding or S origin inconsistent",
    )
    require(case == read(d / "case.json"), "Case changed during solve")
    tmp = run / ".dispatch.tmp"
    with tmp.open("xb") as f:
        f.write(raw)
    try:
        os.link(tmp, output)
    finally:
        tmp.unlink()
    print(
        json.dumps(
            {
                "case": case,
                "exit_code": 0,
                "status": doc["status"],
                "approved": doc["approved"],
                "stops": len(line["stops"]),
                "sha256": checksum,
                "file": str(output),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(dispatch(Path(sys.argv[1])))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        RuntimeError,
        ArithmeticError,
        ImportError,
        cv.error,
    ) as exc:
        print(
            json.dumps(
                {
                    "status": "error",
                    "exit_code": 2,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        sys.exit(2)
