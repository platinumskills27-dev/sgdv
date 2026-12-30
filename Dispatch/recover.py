"""Independent, pre-registered RGB recovery for rejected ZBAA groups only."""

import hashlib
import json
import os
import sys
from itertools import combinations
from pathlib import Path

import cv2 as cv
import numpy as np
from algorithm import result
from algorithm.cameras.undistort import load_frame
from algorithm.common import digest, require
from algorithm.contract import check_product
from algorithm.runtime import calibrate, vision
from tests.validation.check import read, verify_files

CONFIG = Path(__file__).with_name("recover_config.json")
PIN = "2d60b20e94808b3bd3906d6515f81cdf5ac297a59949cb8b418cb198b31dadda"
ERRORS = (
    ArithmeticError,
    KeyError,
    IndexError,
    TypeError,
    ValueError,
    RuntimeError,
    OSError,
    cv.error,
)


def compare(a, b, cfg):
    first, second = (np.array(doc["T_stand_from_lidar"]) for doc in [a, b])
    cos = (np.trace(first[:3, :3] @ second[:3, :3].T) - 1) / 2
    x, y = (np.array(doc["stand_line"]["observed_x_m"]) for doc in [a, b])
    require(
        x.shape == y.shape
        and a["stand_line"]["frame_ref"] == b["stand_line"]["frame_ref"],
        "Different layouts",
    )
    far = np.array([60.0, 0.0, 0.0, 1.0])
    errors = {
        "lidar_position_m": float(np.linalg.norm(first[:3, 3] - second[:3, 3])),
        "rotation_deg": float(np.degrees(np.arccos(np.clip(cos, -1, 1)))),
        "stop_x_m": float(np.max(np.abs(x - y))),
        "axis_at_60m_m": float(
            np.linalg.norm(np.linalg.solve(first, far) - np.linalg.solve(second, far))
        ),
    }
    return {
        "errors": errors,
        "pass": all(v <= cfg["max_pairwise_" + k] for k, v in errors.items()),
    }


def run(d, out, log):
    require(d.is_absolute() and d.is_dir(), "Absolute case path required")
    f = d / "calibration_run"
    video = d / "rgb.mp4"
    case = read(d / "case.json")
    require(
        not os.path.lexists(d / "calibration.json")
        and not (d / "camera.json").exists(),
        "Not an unresolved RGB-only case",
    )
    data = CONFIG.read_bytes()
    require(hashlib.sha256(data).hexdigest() == PIN, "Unexpected recovery config")
    cfg = json.loads(data)
    require(case["airport"] == cfg["airport"] == "ZBAA", "Recovery is for ZBAA only")
    old = read(f / "run.json")
    audit = read(f / "match_failed.json")
    model = calibrate.lookup(case["stand"], airport=case["airport"])
    require(
        old["exit_code"] == 3
        and old["mode"] == "auto"
        and old["status"] == "match_failed"
        and verify_files(f, old) is None,
        "Not a sealed original rejection",
    )
    require(
        old["airport"] == audit["airport"] == case["airport"]
        and old["stand"] == audit["stand"] == model["stand"]
        and old["layout_id"] == model["layout_id"],
        "Rejection belongs to a different case",
    )
    require(
        calibrate.fingerprint(case["airport"])
        == cfg["runtime_sha256"]
        == old["algorithm_sha256"]
        == audit["algorithm_sha256"],
        "Different runtime",
    )
    video_sha = digest(video)
    expected, name = (d / "rgb.sha256").read_text().split()
    require(name == "rgb.mp4" and video_sha == expected, "RGB digest mismatch")
    original = load_frame(video, audit["review"]["frame_index"])
    require(
        np.array_equal(original, load_frame(f / "frame.png", None)),
        "Original rejection frame mismatch",
    )
    keys = cfg["base_keyframes"]
    require(
        keys == read(calibrate.ROOT / "fleet30.json")["frame_indices"],
        "Changed baseline indices",
    )
    groups = {delta: [n + delta for n in keys] for delta in cfg["fixed_offsets"]}
    require(len(set(keys).union(*groups.values())) == 28, "Overlapping pools")
    log.update(
        case=case,
        original_run_sha256=digest(f / "run.json"),
        original_reason=old["error"],
        rgb_sha256=video_sha,
        config=cfg,
        config_sha256=PIN,
        script_sha256=digest(__file__),
        groups=[],
        pairs=[],
    )
    docs = {}
    for delta, indices in groups.items():
        group = out / f"offset_{delta}"
        group.mkdir()
        row = {"offset": delta, "frames": indices, "pass": False}
        log["groups"].append(row)
        try:
            p = calibrate.estimate(
                video,
                indices=indices,
                airport=case["airport"],
                stand=case["stand"],
                review_path=group / "review.png",
            )
            require(
                p["frames"] == indices
                and p["algorithm_sha256"] == cfg["runtime_sha256"],
                "Changed runtime or frame list",
            )
            doc = result.make_result(p, model, result.rgb_camera(), mode="auto")
            checks = check_product(doc)
            require(
                np.linalg.norm(
                    np.array(p["centerline_uv"][0]) - checks["origin_raw_uv_px"]
                )
                < 0.05,
                "Optical round trip failed",
            )
            calibrate.write_json(group / "extrinsics.json", p)
            row.update(
                {
                    "pass": True,
                    "checks": checks,
                    "observed_x_m": doc["stand_line"]["observed_x_m"],
                    "extrinsics_sha256": digest(group / "extrinsics.json"),
                }
            )
            docs[delta] = doc
        except vision.MatchFailure as exc:
            calibrate.write_failure(
                group / "match_failed.json",
                model["stand"],
                exc,
                airport=case["airport"],
            )
            row.update(
                error=str(exc), observed_count=exc.diagnostics.get("observed_count")
            )
        except ERRORS as exc:
            row.update(error=str(exc))
    for a, b in combinations(docs, 2):
        log["pairs"].append({"offsets": [a, b], **compare(docs[a], docs[b], cfg)})
    require(
        len(docs) == cfg["required_passes"] == 3,
        "At least one independent median failed original gates",
    )
    require(
        len(log["pairs"]) == 3 and all(r["pass"] for r in log["pairs"]),
        "Independent geometry disagreement",
    )
    require(
        digest(video) == video_sha
        and digest(f / "run.json") == log["original_run_sha256"]
        and read(d / "case.json") == case,
        "Source changed",
    )
    doc = docs[cfg["output_offset"]]
    doc["provenance"]["recovery"] = {
        "method": "three_disjoint_fixed_rgb_medians",
        "original_status": "match_failed",
        "config_sha256": PIN,
        "source_offset": cfg["output_offset"],
        "original_run_sha256": log["original_run_sha256"],
        "rgb_sha256": video_sha,
    }
    check_product(doc)
    calibrate.write_json(out / "candidate.json", doc)
    log.update(
        status="recovered",
        exit_code=0,
        calibration_sha256=digest(out / "candidate.json"),
    )
    calibrate.write_json(out / "recovery.json", log)
    os.link(out / "candidate.json", d / "calibration.json")


def main(d):
    out = d / "recovery"
    log = {
        "schema": "vdgs.rgb-recovery-report.v1",
        "approved": False,
        "independent_ground_truth_verified": False,
    }
    created = False
    try:
        out.mkdir(exist_ok=False)
        created = True
        run(d, out, log)
    except ERRORS as exc:
        log.update(status="rejected", exit_code=3, error=str(exc))
        if created:
            calibrate.write_json(out / "recovery.json", log)
    print(
        json.dumps(
            {
                k: v
                for k, v in log.items()
                if k in ("case", "exit_code", "error", "status", "calibration_sha256")
            },
            ensure_ascii=False,
        ),
        file=sys.stderr if log["exit_code"] else sys.stdout,
    )
    return log["exit_code"]


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
