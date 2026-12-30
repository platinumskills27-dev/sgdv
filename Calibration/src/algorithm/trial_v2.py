"""Isolated Trial29 solver, evidence seal and candidate-only publication."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
import redis

from . import crossbars, joint
from .common import digest, require
from .runtime import calibrate

FIELDS = """schema airport_code stand_id calib_version source_mode solver_method policy_id
policy_digest input_digest evidence_digest algorithm_sha256 frame_ref extrinsics camera
ground stand_line geometry_quality""".split()
NODE = Path(sys.executable).with_name("node")
JCS = """
function enc(x) {
 if(Array.isArray(x))return '['+x.map(enc).join(',')+']'
 if(x!==null && typeof x==='object')return '{'+Object.keys(x).sort().map(k=>JSON.stringify(k)+':'+enc(x[k])).join(',')+'}'
 return JSON.stringify(x)
}
process.stdout.write(enc(JSON.parse(require('fs').readFileSync(0,'utf8'))))
"""


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",",":")).encode()


def canonical(obj):
    return subprocess.run([str(NODE),"-e",JCS],input=encode(obj),check=True,capture_output=True,timeout=15).stdout


def sha(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def seal(path, data):
    """Publish a complete new file or confirm that a prior attempt is identical."""
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        try:
            os.link(tmp.name,path)
        except FileExistsError:
            require(not path.is_symlink() and path.read_bytes()==data,"Immutable file differs: "+path.name)
    finally:
        os.unlink(tmp.name)


def read(path):
    return json.loads(path.read_bytes())


def geometry(pose,ground):
    Q=np.array([[0,-1,0,0],[1,0,0,0],[0,0,1,0],[0,0,0,1]])
    L=Q@pose["T_stand_from_lidar"]
    C=Q@pose["T_stand_from_camera"]
    R=np.array(pose["T_camera_from_lidar"])
    for T in (L,C,R):
        require(T.shape==(4,4) and np.isfinite(T).all() and np.allclose(T[3],[0,0,0,1],atol=1e-8,rtol=0)
                and np.allclose(T[:3,:3].T@T[:3,:3],np.eye(3),rtol=0,atol=1e-6)
                and abs(np.linalg.det(T[:3,:3])-1)<1e-6,"Non-rigid sensor matrix")
    require(np.allclose(C@R,L,rtol=0,atol=1e-6) and np.allclose(L[2],[*ground["normal"],ground["height_m"]],atol=1e-6,rtol=0),"Frame or ground mismatch")
    return dict(T_S_from_lidar=L.tolist(),T_lidar_from_S=np.linalg.inv(L).tolist(),T_S_from_camera=C.tolist(),T_camera_from_lidar=R.tolist())


def lines(pose):
    match=pose["match"]
    require(match["status"]=="matched" and match["scope"]=="stop_count_only" and
            match["observed_count"]==match["expected_count"]==len(pose["stop_lines"])>0,"Count mismatch")
    rows=[]
    for row in pose["stop_lines"]:
        y=row["measured_x_m"]
        x=row["x_m"]
        require(row["id"]==len(rows)+1 and (y>rows[-1]["observed_y_m"] if rows else y==0 and x==0),"Stop order")
        rows.append(dict(stop_line_id="S"+str(row["id"]), template_y_m=x,observed_y_m=y,observed_center_s_m=[0,y,0],residual_y_m=y-x,
                         adapted_aircrafts=row["aircraft"].split(),center_source="visual_peak",
                         template_bar_s_m=[[-a,x,0] for a in reversed(row["y_range_m"])],
                         observed_bar_s_m=[None,None],endpoint_source=["unmeasured","unmeasured"]))
    return dict(layout_id=pose["layout_id"],match_scope=match["scope"],observed_count=len(rows),expected_count=len(rows),review_scope="per_line",stops=rows)


def check_files(root,attempt):
    for name,value in attempt["outputs"].items():
        p=root/name
        require(p.resolve().is_relative_to(root) and digest(p)==value,"Changed attempt evidence: "+name)


def freeze(d,case,primary,attempt):
    root=d/"calibration_run"
    recovery=primary is not attempt
    folder=root/"crossbars" if recovery else root
    files={**primary["outputs"],**attempt["outputs"],"attempt.json":digest(root/"attempt.json")}
    if recovery:
        files["crossbars/attempt.json"]=digest(folder/"attempt.json")
    library=digest(calibrate.library_path(case["airport"]))
    components={"runtime":calibrate.fingerprint(case["airport"]), "library":library}
    for name in ["joint","crossbars","common","lidar","ground","trial_v2"]:
        components[name]=digest(Path(__file__).with_name(name+".py"))
    policy=dict(primary="rgb_ot128_ground",on_visual_rejection="rgb_ot128_crossbars",
                frames=joint.KEYS,primary_scans=joint.PRIMARY,check_scans=joint.CHECK,
                height_gate_m=joint.HEIGHT_GATE,normal_gate_deg=joint.ANGLE_GATE,offsets=crossbars.OFFSETS,
                pair_limits=crossbars.LIMITS,solver_hashes=[components["joint"],components["crossbars"]])
    policy_hash=sha(policy)
    deps=dict(files=primary["inputs"],library_sha256=library,airport_code=case["airport"],stand_id=case["stand"])
    input_hash=sha(deps)
    evidence=dict(inputs=deps,files=files,components=components,policy=policy,
                  attempts=[primary,attempt] if recovery else [primary])
    blob=canonical(evidence)
    seal(root/"evidence.json",blob)
    common=dict(run_id=attempt["run_id"],parent_run_id=attempt["parent_run_id"],source_mode="auto",
                solver_method=attempt["solver_method"],input_digest=input_hash,
                evidence_digest=hashlib.sha256(blob).hexdigest(),evidence_ref="calibration_run/evidence.json",
                policy_id="t29-zhec-ground-2",policy_digest=policy_hash,algorithm_sha256=sha(components))
    run=dict(**common,case=case,attempt_status=attempt["attempt_status"],frame_indices=attempt["frame_indices"],
             total=1,errors=int(bool(attempt["exit_code"])),exit_code=attempt["exit_code"],reason=attempt["reason"],
             attempts=[{**common,**{k:v for k,v in a.items() if k not in ("outputs","inputs")}} for a in evidence["attempts"]])
    seal(root/"run.json",encode(run))
    if attempt["exit_code"]:
        return None,run
    p=read(folder/"18/fit.json" if recovery else root/"fit.json")
    if recovery:
        pairs=read(folder/"pairs.json")
        require(len(pairs)==3 and all(a["pass"] for a in pairs),"Failed pair check")
    require(p["stand"]==case["stand"] and p["airport"]==case["airport"] and p["line_support_samples"]>=115 and p["support_m"]>=15,"Fit support")
    cam=read(d/"camera.json")["camera"]
    g=read(root/"ground.json")
    extrinsics=geometry(p,g)
    seal(root/"extrinsics.json",encode(extrinsics))
    c=dict(**common,schema="vdgs.calibration.v2",airport_code=case["airport"],stand_id=case["stand"],
        calib_version=1,scene_version=1,approved=False,preview_only=True,approved_by=None,approved_at_ms=None,review_ref=None,
        frame_ref=dict(frame_id="S",origin="intersection_of_centerline_and_first_stop_line",origin_stop_id="S1",
                       line_id="CL"+case["stand"],line_version="v2",handedness="right",library_sha256=library,
                       axes=dict(x="right_when_facing_apron",y="along_centerline_away_from_terminal",z="upward_normal_to_apron")),
        extrinsics=extrinsics,stand_line=lines(p),
        camera=dict(resolution=cam["image_size"],pixel_convention="pixel_center_0_0",intrinsic_k=cam["K"],distortion_d=cam["distortion"],
                    distortion_model="plumb_bob",optical_axes="x_right_y_down_z_forward",intrinsic_status=cam.get("status")),
        ground=dict(source="lidar_ransac_plane",lidar_height_m=g["height_m"],normal_in_lidar=g["normal"],input_height_used=False,
                    primary_vs_check_height_diff_m=g["primary_vs_check_height_diff_m"],primary_vs_check_angle_diff_deg=g["primary_vs_check_angle_diff_deg"]),
        geometry_quality=dict(control_report_id=None,max_abs_xy_m=None,allowed_abs_xy_m=None,reference_check="NOT_VERIFIED"),
        created_at_ms=primary["origin_ms"],config_version=None,models_version=None,taxonomy="pl-1.0",bundle_id="avf-002")
    c["calib_digest"]=sha({k:c[k] for k in FIELDS})
    seal(root/"calibration.json",encode(c))
    return c,run


class Conflict(Exception):
    pass


def publish(client,prefix,event,raw):
    candidate,latest,stream=(prefix+k for k in ["calib:candidate:1","calib:latest","events:calibration"])
    body=encode(event)
    with client.pipeline() as tx:
        tx.watch(candidate,latest,stream)
        for key,t in [(candidate,b"string"),(latest,b"string"),(stream,b"stream")]:
            if tx.type(key) not in (b"none",t) or tx.pttl(key)>=0:
                raise Conflict("Unexpected Redis type or expiry")
        stored=tx.mget(candidate,latest)
        seen=[(i,f[b"json"]) for i,f in tx.xrange(stream) if json.loads(f[b"json"])["msg_id"]==event["msg_id"]]
        if seen:
            if len(seen)!=1 or seen[0][1]!=body or (raw and stored!=[raw,raw]):
                raise Conflict("Inconsistent event or candidate")
            return seen[0][0].decode()
        if raw and stored!=[None,None]:
            raise Conflict("Occupied candidate or latest")
        tx.multi()
        if raw:
            tx.set(candidate,raw,nx=True)
            tx.set(latest,raw)
        tx.xadd(stream,{"json":body})
        reply=tx.execute()
        if (raw and (reply[:2]!=[True,True] or client.mget(candidate,latest)!=[raw,raw])) or client.xrange(stream,reply[-1],reply[-1])!=[(reply[-1],{b"json":body})]:
            raise Conflict("Publication readback failed")
        return reply[-1].decode()


def execute(d):
    case,primary=joint.solve_once(d)
    root=d/"calibration_run"
    check_files(root,primary)
    a=primary
    if a["exit_code"]==3:
        a=crossbars.recover(d,case,primary)
        check_files(root,a)
    c,run=freeze(d,case,primary,a)
    prefix=f"vdgs:test:{case['replay_id']}:scene:ZHEC:{case['stand']}:"
    client=redis.Redis(host="127.0.0.1",port=16379,db=0,socket_timeout=4,socket_connect_timeout=4)
    for attempt in run["attempts"]:
        payload={k:attempt[k] for k in ("run_id","parent_run_id","input_digest","evidence_digest","solver_method","reason")}
        payload.update(scene_version=1,approved=False)
        success=attempt["exit_code"]==0
        if success:
            payload.update(calib_version=1,calib_digest=c["calib_digest"],candidate_key=prefix+"calib:candidate:1")
        event=dict(msg_id=attempt["run_id"]+"-evt",msg_type="evt.calib_completed" if success else "evt.calib_failed",
                   airport_code=case["airport"],stand_id=case["stand"],run_id=case["replay_id"],
                   timestamp_ms=primary.get("origin_ms"),payload=payload)
        cursor=publish(client,prefix,event,encode(c) if success else None)
        seal(root/(attempt["run_id"]+".receipt.json"),encode(dict(stream_id=cursor,event=event)))
    if c:
        seal(d/"calibration.json",encode(c))
    print(json.dumps(dict(case=case,exit_code=a["exit_code"],solver=a["solver_method"],calib_digest=c and c["calib_digest"],reason=a["reason"])))
    return a["exit_code"]


def main(args=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    try:
        return execute(parser.parse_args(args).directory)
    except Conflict as exc:
        print(str(exc),file=sys.stderr)
        return 5
    except redis.RedisError as exc:
        print(str(exc),file=sys.stderr)
        return 4
    except (ValueError,KeyError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
        print(str(exc),file=sys.stderr)
        return 2
