"""Standalone full-frame review. Run in wellocean tmpfs. No production publication."""
import anchor
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import cv2 as cv
import numpy as np
from algorithm import result
from algorithm.cameras.undistort import load_frame
from algorithm.common import digest, require
from algorithm.contract import check_product
from algorithm.runtime import calibrate, vision
from tests.validation.check import read, verify_files
from recover import CONFIG, PIN, ERRORS, compare
from itertools import combinations

HERE = Path(__file__).resolve().parent
TMP = Path("/dev/shm/vdgs-bilateral-261225")
ROOT = Path("/dev/shm/vdgs-e2e")
POLICY = read(HERE / "policy.json")
ORIG = read(CONFIG)
FAILURE = "匹配失败。停止区扫描范围超出图像"

def ident():
    return digest(HERE / "pin.sha256")

def selected():
    require(digest(HERE/"selected.log")==POLICY["selected_sha256"],"Roster changed")
    require(digest(HERE.parent/"recover.py")==POLICY["baseline_script_sha256"],"Changed reference script")
    require(digest(CONFIG)==PIN==POLICY["baseline_config_sha256"],"Changed reference config")
    require(calibrate.fingerprint("ZBAA")==ORIG["runtime_sha256"],"Runtime mismatch")
    rows={}
    for line in (HERE/"selected.log").read_text().splitlines():
        n, gate, rc, payload=line.split(" ",3)
        item=json.loads(payload)
        case=item["case"]
        require(case["airport"]=="ZBAA" and case["stand"]==gate and gate in {"G708","G709","G952","G956"}
                and rc=="3" and item["error"]==FAILURE and item["status"]=="match_failed","Out of scope")
        rows[f"{int(n):04d}"]=case
    require(len(rows)==94,"Wrong cohort")
    return rows

def inspect_case(n,case,local):
    d=ROOT/n
    f=d/"calibration_run"
    rec=d/"recovery/recovery.json"
    old=read(f/"run.json")
    require(d.resolve()==d and read(d/"case.json")==case==local["case"],"Case differs")
    require(old["error"]==local["original_reason"]==FAILURE and local["original_run_sha256"]==digest(f/"run.json"),"Original changed")
    require(read(rec)==local and local["config"]==ORIG and local["config_sha256"]==PIN and
            local["script_sha256"]==POLICY["baseline_script_sha256"],"Recheck differs")
    require(old["exit_code"]==3 and old["mode"]=="auto" and old["status"]=="match_failed" and
            verify_files(f,old) is None,"Bad original")
    require(local["status"] in ("recovered","rejected") and not (d/"camera.json").exists(),"Unexpected prior state")
    if local["status"]=="recovered":
        require(local["exit_code"]==0 and digest(d/"calibration.json")==local["calibration_sha256"],"Bad recovered result")
    else:
        require(local["exit_code"]==3 and not os.path.lexists(d/"calibration.json"),"Not an unresolved group")
    return d, digest(rec)

def estimate_full(video, indices, *, stand, airport, review_path, evidence):
    """Use the same median, solver and displayed frames as calibrate.estimate."""
    model = read(calibrate.ROOT / "fleet30.json")
    require(model["origin_px"]==POLICY["prior_origin_px"] and model["roi_size"]==POLICY["prior_roi_size"]
            and model["image_size"]==POLICY["roi_size"], "Unexpected camera window")
    model.update(calibrate.lookup(stand, airport=airport))
    model.update(origin_px=POLICY["origin_px"], roi_size=POLICY["roi_size"])
    keys=list(indices)
    require(len(set(keys))==7, "Expected seven distinct indices")
    frames, hashes=calibrate.read_video(video,model,keys,full=True)
    model.update(indices=keys,hashes=hashes,source=video.name)
    median=np.median(frames,axis=0).astype("f")
    trace={}
    try:
        p=anchor.solve(model,median,trace,POLICY["cue"],evidence)
    except ValueError as exc:
        error=exc if isinstance(exc,vision.MatchFailure) else vision.MatchFailure(str(exc))
        error.review=calibrate.write_review(review_path,model,frames,frames,median,trace,None,error)
        if error is exc:
            raise
        raise error from exc
    p["review"]=calibrate.write_review(review_path,model,frames,frames,median,trace,p,None)
    p.update(image_aggregation="median",alternatives=[],stand=model["stand"],layout_id=model["layout_id"],
             airport=airport,algorithm_sha256=calibrate.fingerprint(airport),opencv=cv.__version__,numpy=np.__version__,
             T_camera_from_lidar=vision.T.tolist(),T_lidar_from_stand=np.linalg.inv(p["T_stand_from_lidar"]).tolist(),
             analysis_roi_xywh_px=POLICY["origin_px"]+POLICY["roi_size"],review_adapter_sha256=ident())
    return p

def run(d, out, log):
    require(d.is_absolute() and d.is_dir(), "Absolute case path required")
    f = d / "calibration_run"
    video = out / "rgb.mp4"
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
            p = estimate_full(
                video,
                indices=indices,
                airport=case["airport"],
                stand=case["stand"],
                review_path=group / "review.png",
                evidence=row.setdefault("cue", {}),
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
                    "detected_count": p["detected_count"],
                    "support_m": p["support_m"],
                    "inlier_count": p["line_support_samples"],
                    "coarse_forward_m": p["coarse_forward_m"],
                    "refined_forward_m": p["refined_forward_m"],
                    "origin_px": p["centerline_uv"][0],
                    "lidar_position_m": doc["position_in_stand_m"]["lidar"],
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
        "method": POLICY["method"],
        "analysis_roi_xywh_px": POLICY["origin_px"]+POLICY["roi_size"],
        "review_adapter_sha256": ident(),
        "policy_sha256": digest(HERE/"policy.json"),
        "prior_recheck_sha256": log["prior_recheck_sha256"],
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

def execute(n, case, local):
    d, sha=inspect_case(n,case,local)
    require(local["status"]=="rejected","Do not touch recovered cases")
    require(sha==digest(d/"recovery/recovery.json"),"Prior recheck changed")
    TMP.mkdir(exist_ok=True, mode=0o700)
    require(TMP.resolve()==TMP and TMP.stat().st_uid==os.getuid() and TMP.stat().st_mode&0o077==0, "Unsafe tmpfs")
    out=TMP/n
    out.mkdir(exist_ok=False)
    video=out/"rgb.mp4"
    log=dict(schema="vdgs.bilateral-full-frame-review.v1",seq=n,case=case,approved=False,
             independent_ground_truth_verified=False,policy=POLICY,review_adapter_sha256=ident(),
             prior_recheck_sha256=sha,policy_sha256=digest(HERE/"policy.json"))
    try:
        with video.open("xb") as fp:
            shutil.copyfileobj(sys.stdin.buffer,fp)
        require(digest(video)==local["rgb_sha256"],"Transport corruption")
        try:
            run(d,out,log)
        except ERRORS as exc:
            if len(log.get("groups",[]))!=3:
                raise
            log.update(status="rejected",exit_code=3,error=str(exc))
            calibrate.write_json(out/"recovery.json",log)
        require(inspect_case(n,case,local)==(d,sha),"Prior evidence changed")
        if log["status"]=="recovered":
            os.link(out/"candidate.json",d/"calibration.json")
            require(digest(d/"calibration.json")==log["calibration_sha256"],"New output mismatch")
        print(json.dumps(log,ensure_ascii=False,allow_nan=False),flush=True)
    finally:
        video.unlink(missing_ok=True)

if __name__=="__main__":
    rows=selected()
    if sys.argv[1]=="check":
        print(json.dumps(dict(adapter=ident(),cases=len(rows))))
    else:
        n=sys.argv[1]
        execute(n,rows[n],json.loads(sys.stdin.buffer.readline()))
