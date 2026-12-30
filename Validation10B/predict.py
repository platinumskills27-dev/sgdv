"""Run the two pre-existing keyframe sets independently. No labels in this namespace."""

import sys, pathlib, json, hashlib, datetime, traceback
import numpy as np
import calibrate

P = pathlib.Path


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


root = P("/rgb")
assert calibrate.fingerprint() == sys.argv[1]
assert not P("/home/westwell/mingqi_workspace/VDGS").exists()
assert not list(root.rglob("gt.json")) and not list(root.rglob("*.pcap"))
if sys.argv[2:] == ["--check"]:
    print(
        "Sandbox ready",
        calibrate.fingerprint(),
        calibrate.cv.__version__,
        np.__version__,
    )
    sys.exit()
ids = [f"{i:02}" for i in range(1, 11)]
stands = json.loads(P("/stands.json").read_text())
assert sorted(stands) == ids and all(
    s in json.loads(P("stand_library.json").read_text())["stands"]
    for s in stands.values()
)
files = sorted(f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file())
assert files == [i + "/rgb.mp4" for i in ids]
header = dict(
    start_utc=now(),
    algorithm_sha256=calibrate.fingerprint(),
    frame_sets=[
        json.loads(P("fleet30.json").read_text())["frame_indices"],
        [37, 112, 187, 262, 337, 412, 487],
    ],
    inputs=files,
    stands=stands,
    results={},
)
assert not set(header["frame_sets"][0]) & set(header["frame_sets"][1])
base = P("/results")
for case in ids:
    video = root / case / "rgb.mp4"
    status = dict(rgb_sha256=sha(video), errors={})
    out = base / case
    out.mkdir()
    poses = {}
    for j, key in enumerate(["primary", "holdout"]):
        try:
            a = calibrate.estimate(
                video,
                indices=header["frame_sets"][j] if j else None,
                stand=stands[case],
            )
            assert a["frames"] == header["frame_sets"][j]
            poses[key] = a
            if j == 0:
                calibrate.write_json(out / "extrinsics.json", a)
        except Exception:
            status["errors"][key] = traceback.format_exc()
    if "holdout" in poses:
        rep = dict(holdout=poses["holdout"])
        if "primary" in poses:
            A, B = [
                np.asarray(poses[k]["T_stand_from_lidar"])
                for k in ["primary", "holdout"]
            ]
            rep.update(
                delta_angle_deg=float(
                    np.rad2deg(
                        np.arccos(
                            np.clip(
                                (np.trace(A[:3, :3].T @ B[:3, :3]) - 1) / 2, -1.0, 1.0
                            )
                        )
                    )
                ),
                delta_position_m=float(np.linalg.norm(A[:3, 3] - B[:3, 3])),
            )
        calibrate.write_json(out / "repeatability.json", rep)
    status.update(
        end_utc=now(), output_sha256={p.name: sha(p) for p in out.glob("*.json")}
    )
    header["results"][case] = status
    print(case, sorted(poses), "errors", list(status["errors"]), flush=True)
header["end_utc"] = now()
calibrate.write_json(base / "inference.json", header)
calibrate.write_json(
    base / "run.json",
    dict(
        algorithm_sha256=calibrate.fingerprint(),
        total=len(header["results"]),
        errors={k: v["errors"] for k, v in header["results"].items() if v["errors"]},
    ),
)
