"""Read-only postflight on wellocean. Never invoke detection or use other sources."""
from datetime import datetime,timezone
from collections import Counter
from itertools import combinations
import json,os,sys
from pathlib import Path
from roi_run import (selected, ident, digest, read, ORIG, POLICY, PIN, ROOT, TMP,
                     FAILURE, check_product, verify_files, calibrate, result, compare, require)
import numpy as np

ADAPTER="0105cbc30ebf5864a774ab0fe84b94c430ebe358ff7cbd4e3689eebf55dedc7f"

def audit(n,c,loc):
    d=ROOT/n
    o=TMP/n
    f=d/"calibration_run"
    old=read(f/"run.json")
    rec=d/"recovery/recovery.json"
    previous=read(rec)
    r=read(o/"recovery.json")
    def test(cond,tag):
        require(cond,n+" "+tag)
    test(d.resolve()==d and read(d/"case.json")==r["case"]==previous["case"]==c==loc["case"],"case mismatch")
    test(digest(f/"run.json")==r["original_run_sha256"]==previous["original_run_sha256"],"original run")
    test(old["error"]==r["original_reason"]==previous["original_reason"]==FAILURE and old["exit_code"]==3 and
         old["status"]=="match_failed" and verify_files(f,old) is None,"sealed rejection")
    test(previous==loc["prior"] and previous["status"]=="rejected" and previous["exit_code"]==3 and
         digest(rec)==r["prior_recheck_sha256"],"previous review")
    test(r==loc["report"] and r["seq"]==n and r["policy"]==POLICY and r["review_adapter_sha256"]==ADAPTER and
         r["config"]==previous["config"]==ORIG and r["config_sha256"]==PIN and
         r["script_sha256"]==digest(Path(__file__).with_name("roi_run.py")),"frozen config")
    test(r["rgb_sha256"]==previous["rgb_sha256"]==(d/"rgb.sha256").read_text().split()[0] and
         not (o/"rgb.mp4").exists(),"source or scratch file")
    test({str(p.relative_to(o)):digest(p) for p in o.rglob("*") if p.is_file()}==loc["files"],"archive changed")
    test(not r["approved"] and not r["independent_ground_truth_verified"],"unexpected approval")
    test([g["offset"] for g in r["groups"]]==ORIG["fixed_offsets"]==[18,37,56],"frame sets")
    docs={}
    model=calibrate.lookup(c["stand"],airport=c["airport"])
    errors=[]
    counts=[]
    for g in r["groups"]:
        t=g["offset"]
        test(g["frames"]==[t+x for x in ORIG["base_keyframes"]],"wrong frames")
        folder=o/f"offset_{t}"
        pose=folder/("extrinsics.json" if g["pass"] else "match_failed.json")
        p=read(pose)
        info=p["review"]
        test(info["image_size"]==[1280,720] and info["frame_index"] in g["frames"] and
             digest(folder/"review.png")==info["png_sha256"] and digest(folder/"frame.png")==info["original_png_sha256"],"missing images")
        if not g["pass"]:
            test(p["status"]=="match_failed" and "error" in g,"failure reason")
            errors.append(g["error"])
            counts.append(g.get("observed_count"))
            continue
        cue=g["cue"]
        test(g["extrinsics_sha256"]==digest(pose) and p["frames"]==g["frames"] and
             p["algorithm_sha256"]==ORIG["runtime_sha256"] and p["review_adapter_sha256"]==ADAPTER and
             p["analysis_roi_xywh_px"]==[0,0,1280,720] and p["independent_cue"]==cue,"pose provenance")
        test(cue["accepted"] and min(cue["arm_yellow"])>6 and min(cue["arm_contrast"])>10 and
             min(cue["arm_contrast"])>1.5*max(0,cue["runner_up"]) and
             20<cue["forward_m"]==p["coarse_forward_m"]<95 and abs(cue["forward_m"]-p["refined_forward_m"])<=.85,"cue not unique")
        test(p["match"]["status"]=="matched" and p["match"]["scope"]=="stop_count_only" and
             p["match"]["score"]==p["match"]["threshold"]==100 and p["match"]["observed_count"]==p["match"]["expected_count"]==6 and
             p["support_m"]>=15 and p["line_support_samples"]>=115,"original gates")
        doc=result.make_result(p,model,result.rgb_camera(),mode="auto")
        checks=check_product(doc)
        test(checks==g["checks"] and np.linalg.norm(np.array(p["centerline_uv"][0])-checks["origin_raw_uv_px"])<.05,"projection")
        counts.append(p["detected_count"])
        docs[t]=doc
    pairs=[dict(offsets=[a,b],**compare(docs[a],docs[b],ORIG)) for a,b in combinations(docs,2)]
    test(pairs==r["pairs"],"pairwise measurements")
    passed=len(docs)==len(pairs)==3 and all(pair["pass"] for pair in pairs)
    dst=d/"calibration.json"
    test(passed==(r["status"]=="recovered") and r["exit_code"]==(0 if passed else 3),"decision differs")
    category=None
    if passed:
        test(dst.is_file() and not dst.is_symlink() and digest(dst)==r["calibration_sha256"]==digest(o/"candidate.json"),"publication digest")
        doc=read(dst)
        check_product(doc)
        pr=doc["provenance"].pop("recovery")
        test(pr["method"]==POLICY["method"] and pr["source_offset"]==18 and pr["review_adapter_sha256"]==ADAPTER and
             pr["rgb_sha256"]==r["rgb_sha256"] and pr["original_run_sha256"]==r["original_run_sha256"] and
             pr["prior_recheck_sha256"]==digest(rec) and pr["config_sha256"]==PIN and
             pr["analysis_roi_xywh_px"]==[0,0,1280,720] and doc==docs[18],"wrong output group")
        test(not doc["approved"] and not doc["provenance"]["independent_ground_truth_verified"] and
             not doc["match"]["stand_identity_verified"],"review flags")
    else:
        test(r["status"]=="rejected" and not os.path.lexists(dst) and not (o/"candidate.json").exists(),"rejection leaked")
        if len(docs)==3:category="pairwise_geometry"
        elif all("停止线条数不符" in e for e in errors):category="stop_count"
        else:category="other_or_mixed"
    return dict(seq=n,n=int(n),case=c,status=r["status"],observed_counts=counts,passed_groups=len(docs),
                failure_class=category,errors=errors,final_error=r.get("error"),pairs=pairs,
                path=str(dst) if passed else None,calibration_sha256=r.get("calibration_sha256"),
                audit=f"bilateral/{n}.json",evidence=f"bilateral/{n}/",original_run_sha256=r["original_run_sha256"],
                recheck_sha256=digest(rec),rgb_sha256=r["rgb_sha256"],archive_verified=True)

def main():
    selected_cases=selected()
    payload=json.load(sys.stdin)
    require(ident()==ADAPTER,"adapter changed")
    full=payload["full"]
    folder=Path("/dev/shm/vdgs-roi-261225/0083")
    trial=read(folder/"recovery.json")
    require(trial==full["report"] and trial["status"]=="rejected" and
            trial["review_adapter_sha256"]==POLICY["prior_pilot_method_sha256"] and
            [g.get("observed_count") for g in trial["groups"]]==[0,0,0] and
            full["files"]=={str(p.relative_to(folder)):digest(p) for p in folder.rglob("*") if p.is_file()},"pilot original full-frame evidence")
    detail=payload["cases"]
    if sys.argv[1]=="subset":
        for n in sorted(detail):
            a=audit(n,selected_cases[n],detail[n])
            print(n,a["status"])
        return
    require(sys.argv[1]=="all" and set(detail)==set(selected_cases)=={p.name for p in TMP.iterdir()} and
            len(selected_cases)==94,"missing or extra cases")
    rows=[audit(n,c,detail[n]) for n,c in sorted(selected_cases.items())]
    good=[r for r in rows if r["status"]=="recovered"]
    bad=[r for r in rows if r["status"]=="rejected"]
    require(len(good)+len(bad)==94 and len({tuple(r["case"].values()) for r in rows})==94,"duplicate cases")
    pairs=[p["errors"] for r in good for p in r["pairs"]]
    maxima={k:max(p[k] for p in pairs) for k in pairs[0]}
    by_stand={}
    for stand in sorted({c["stand"] for c in selected_cases.values()}):
        g=[r for r in rows if r["case"]["stand"]==stand]
        npass=sum(r["status"]=="recovered" for r in g)
        by_stand[stand]=dict(total=len(g),recovered=npass,rejected=len(g)-npass)
    summary=dict(schema="vdgs.roi-review-summary.v1",verified_at=datetime.now(timezone.utc).isoformat(),
                 verified_on="wellocean",total=len(rows),recovered=len(good),rejected=len(bad),pending=0,skipped=0,
                 recovered_ids=[r["n"] for r in good],rejected_ids=[r["n"] for r in bad],
                 by_stand=by_stand,failure_classes=Counter(r["failure_class"] for r in bad),
                 group_failure_reasons=Counter(e for r in bad for e in r["errors"]),
                 max_pairwise_among_recovered=maxima,verified_calibration_files=len(good),
                 verified_no_output_for_rejected=len(bad),all_prior_rejections_unchanged=True,all_archives_verified=True,
                 audit_sha256=digest(__file__),policy=POLICY,adapter_sha256=ident(),gates=ORIG,config_sha256=PIN,
                 pilot=dict(seq="0083",full_frame_only="rejected",full_frame_counts=[0,0,0],full_frame_report="0083.json",
                            bilateral="recovered",bilateral_report="bilateral/0083.json"),
                 approved=False,independent_ground_truth_verified=False,stand_identity_verified=False,
                 limitations=["RGB only. Fixed mount, height and intrinsics. No GT, LiDAR or training.",
                              "The original matcher checks count only. Repeatability is not absolute accuracy.",
                              "The adapter supplies the coarse candidate from dual-arm pixel evidence. All three unmodified fits and all pairs must pass. No result selection."],
                 cases=rows)
    print(json.dumps(summary,ensure_ascii=False,allow_nan=False,indent=2))
if __name__=="__main__":main()
