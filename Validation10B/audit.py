"""Post-prediction checks only. Uses frozen matrices, never imports the estimator."""

import csv
import datetime
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np

R = Path(__file__).resolve().parent
V = R.parent
P = R / "predictions"
S = R / "scored/eval/src/tests"
A = R / "audit"


def read(p):
    return json.loads(p.read_text())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(p, x):
    p.write_text(json.dumps(x, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def csvout(p, rows):
    if not rows:
        return
    keys = dict.fromkeys(k for r in rows for k in r)
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(keys))
        w.writeheader()
        w.writerows(rows)


def check(d, *files):
    subprocess.run(["sha256sum", "-c", "--quiet", *files], cwd=d, check=True)


def point(T, x):
    return (T @ np.r_[x, 1.0])[:3]


def matrix_angle(M):
    return float(
        np.degrees(
            np.arctan2(
                np.linalg.norm(
                    [M[1, 0] - M[0, 1], M[0, 2] - M[2, 0], M[2, 1] - M[1, 2]]
                )
                / 2,
                (np.trace(M) - 1) / 2,
            )
        )
    )


def stats(a):
    v = np.abs(np.array([x for x in a if x is not None], float))
    return (
        {
            "n": len(v),
            "mean": float(v.mean()),
            "median": float(np.median(v)),
            "p95": float(np.percentile(v, 95)),
            "max": float(v.max()),
            "rmse": float(np.mean(v * v) ** 0.5),
        }
        if len(v)
        else {
            "n": 0,
            "mean": None,
            "median": None,
            "p95": None,
            "max": None,
            "rmse": None,
        }
    )


def close(a, b, tol=1.0e-7):
    assert np.allclose(a, b, atol=tol, rtol=0), (a, b)


def judge_pose(estimate, G, E, meta, lim):
    L = np.array(estimate["T_stand_from_lidar"])
    C = np.array(estimate["T_stand_from_camera"])
    close(C @ E, L)
    for m in (G, L):
        close(m[:3, :3].T @ m[:3, :3], np.eye(3))
        close(np.linalg.det(m[:3, :3]), 1.0)
        close(m[3], [0, 0, 0, 1])
    C_gt = G @ np.linalg.inv(E)
    d = L[:3, 3] - G[:3, 3]
    angle = matrix_angle(L[:3, :3] @ G[:3, :3].T)
    cangle = matrix_angle((C @ np.linalg.inv(C_gt))[:3, :3])
    close(angle, cangle)
    p = np.linalg.solve(G, [40, 0, 0, 1])
    cross = float(abs((L @ p)[1]))
    K = np.array(meta["K"])

    def project(T):
        uv = K @ np.linalg.solve(T, [0, 0, 0, 1])[:3]
        return uv[:2] / uv[2]

    pixel = float(np.linalg.norm(project(C) - project(C_gt)))
    flags = [
        a
        for a, x, y in zip(["纵向", "横向", "高度"], abs(d), lim["max_abs_xyz_m"])
        if x > y
    ]
    for lab, num, bound in [
        ("角度", angle, "max_angle_deg"),
        ("重投影", pixel, "max_origin_reprojection_px"),
        ("40米横偏", cross, "max_centerline_cross_track_at_40m_m"),
    ]:
        if num > lim[bound]:
            flags.append(lab)
    return (
        {
            "dx_m": float(d[0]),
            "dy_m": float(d[1]),
            "dz_m": float(d[2]),
            "translation_error_m": float(np.linalg.norm(d)),
            "angle_deg": angle,
            "camera_error_m": float(np.linalg.norm(C[:3, 3] - C_gt[:3, 3])),
            "camera_angle_deg": cangle,
            "origin_reprojection_px": pixel,
            "cross_track_40m_m": cross,
            "pose_pass": not flags,
            "pose_failures": "、".join(flags),
        },
        L,
        C,
    )


def main():
    assert (R / "verification.done").is_file()
    check(R, "protocol.sha256", "plan.sha256", "predictor.sha256", "verifier.sha256")
    check(R / "baseline", "../baseline.sha256")
    check(R / "control", "../control.sha256")
    check(R / "previous", "../previous.sha256")
    assert (R / "sealed_at.txt").is_file()
    assert (R / "predictions.frozen").stat().st_mtime <= (
        R / "verification.sent"
    ).stat().st_mtime
    assert (R / "control.frozen").stat().st_mtime <= (
        R / "verification.sent"
    ).stat().st_mtime
    check(P, "../predictions.sha256")
    A.mkdir(exist_ok=True)
    ids = [f"{i:02d}" for i in range(1, 11)]
    lock = read(V / "07_QA/Blind10B/locked.json")
    inf = read(P / "inference.json")
    assert sorted(lock) == sorted(inf["results"]) == ids
    lim = read(R / "baseline/tests/limits.json")
    E = np.array(read(R / "baseline/runtime/sensors.json")["T_camera_from_lidar"])
    K = read(R / "baseline/runtime/fleet30.json")["K"]
    old = V / "08_Exports/Fleet30"
    seeds = {read(f)["seed"] for f in old.glob("??/gt.json")}
    rgbs = {sha(f) for f in old.glob("??/rgb.mp4")}
    seeds.update(
        read(f)["seed"] for f in (V / "08_Exports/Blind10_GT").glob("??/gt.json")
    )
    rgbs.update(sha(f) for f in (V / "08_Exports/Blind10").glob("??/rgb.mp4"))
    assert len(rgbs) == 40
    assert inf["algorithm_sha256"] == (R / "fingerprint.txt").read_text().strip()
    run = read(P / "run.json")
    assert run["total"] == 10 and run["errors"] == {
        case: inf["results"][case]["errors"]
        for case in ids
        if inf["results"][case]["errors"]
    }
    assert sorted(p.name for p in P.iterdir() if p.is_dir()) == ids
    rows = []
    lines = []
    detail = {}
    deliveries = []
    for case in ids:
        src = V / "08_Exports/Blind10B" / case
        label = V / "08_Exports/Blind10B_GT" / case
        meta = read(label / "gt.json")
        report = read(label / "verified.json")
        s = S / "results" / case
        pred = P / case
        stage = inf["results"][case]
        hashes = {
            n: h
            for h, n in [
                v.split() for v in (label / "SHA256SUMS").read_text().splitlines()
            ]
        }
        for name, h in hashes.items():
            if name == "OT128.pcap":
                continue
            assert sha((src if name.endswith(".mp4") else label) / name) == h
        assert stage["rgb_sha256"] == hashes["rgb.mp4"]
        assert meta["seed"] not in seeds and hashes["rgb.mp4"] not in rgbs
        seeds.add(meta["seed"])
        rgbs.add(hashes["rgb.mp4"])
        for key in ["model", "stand", "seed"]:
            assert meta[key] == lock[case][key]
        assert meta["stand"] == inf["stands"][case]
        assert (
            len(meta["frames"]) == 900
            and report["id"] == case
            and report["frames"] == 900
        )
        for f, h in stage["output_sha256"].items():
            assert h == sha(pred / f) == sha(s / f)
        for typ in ("rgb", "lidar"):
            receipt = read(V / "07_QA/Blind10B" / case / (typ + ".receipt.json"))
            assert (
                receipt["ok"]
                and receipt["data"]["chat_id"]
                == read(R / "receipts/start.json")["data"]["chat_id"]
            )
            deliveries.append(
                {
                    "case": case,
                    "kind": typ,
                    "message_id": receipt["data"]["message_id"],
                    "time": receipt["data"]["create_time"],
                }
            )
        close(meta["lidar_to_camera"], E)
        close(meta["K"], K)
        # Independently reconstruct the evaluation datum from the simulator transformation.
        G = np.array(meta["lidar_to_stand"])
        O = point(G, meta["centerline"][0])
        G[:3, 3] -= O
        close(point(G, meta["centerline"][0]), [0, 0, 0])
        far = point(G, meta["centerline"][1])
        assert far[0] > 0
        close(far[1:], [0, 0])
        near = np.array([point(G, p) for p in meta["stop_lines"][0]["ends"]])
        assert near[1, 1] > near[0, 1]
        close(near[:, [0, 2]], np.zeros((2, 2)))
        desc = {"case": case, "stand": meta["stand"], "model": meta["model"]}
        rec = dict(
            **desc,
            seed=meta["seed"],
            target=next(r["id"] for r in meta["stop_lines"] if r["target"]),
            mount_y_m=report["mount_y_m"],
            drift_m=report["drift_m"],
            gt_frames=len(meta["frames"]),
            qa_rays=report["rays"],
            qa_matched=report["matched"],
        )
        facts = dict(
            **desc,
            gt_T_stand_from_lidar=G.tolist(),
            gt_T_stand_from_camera=(G @ np.linalg.inv(E)).tolist(),
            simulator_origin_correction_m=O.tolist(),
            hashes=hashes,
            prediction_errors=stage["errors"],
        )
        errors = []
        stops = []
        estimates = {}
        for part, fn, cn, j in [
            ("primary", "extrinsics.json", "主测", 0),
            ("holdout", "repeatability.json", "复测", 1),
        ]:
            prefix = "" if not j else "holdout_"
            if not (pred / fn).is_file():
                errors.append(cn + "无输出")
                rec[prefix + "pose_pass"] = None
                continue
            pose = read(pred / fn)
            if j:
                pose = pose["holdout"]
            assert (
                pose["stand"] == meta["stand"]
                and pose["algorithm_sha256"] == inf["algorithm_sha256"]
            )
            assert pose["frames"] == inf["frame_sets"][j]
            metrics, L, C = judge_pose(pose, G, E, meta, lim)
            estimates[part] = L
            facts[part] = dict(
                T_stand_from_lidar=L.tolist(), T_stand_from_camera=C.tolist(), **metrics
            )
            for k, v in metrics.items():
                rec[prefix + k] = v
            if not metrics["pose_pass"]:
                errors.append(cn + metrics["pose_failures"] + "超限")
            rec[prefix + "image_aggregation"] = pose["image_aggregation"]
            rec[prefix + "centerline_span_m"] = pose["support_m"]
            marks = {m["id"]: m["ends"] for m in pose["markings"]}
            hits = 0
            missing = []
            for bar, gt in zip(pose["stop_lines"], meta["stop_lines"], strict=True):
                idx = bar["id"]
                assert idx == gt["id"] and bar["aircraft"] == gt["labels"]
                hit = bool(bar["detected"] and idx in marks)
                r = dict(
                    **desc, split=part, stop_id=idx, target=gt["target"], detected=hit
                )
                if hit:
                    hits += 1
                    ends = np.array([point(L, p) for p in gt["ends"]])
                    station = ends[:, 0].mean()
                    err = float(
                        np.linalg.norm(ends - np.array(marks[idx]), axis=1).max()
                    )
                    stops.append(err)
                    r.update(
                        raw_dx_m=float(bar["measured_x_m"] - station),
                        fitted_dx_m=float(bar["x_m"] - station),
                        max_endpoint_m=err,
                    )
                else:
                    missing.append(str(idx))
                lines.append(r)
            if missing:
                errors.append(cn + "漏检 S" + "/".join(missing))
            rec[prefix + "stop_count"] = hits
            assert hits == pose["detected_count"]
        if len(estimates) == 2:
            L, B = estimates.values()
            rec["repeat_position_m"] = float(np.linalg.norm(L[:3, 3] - B[:3, 3]))
            rec["repeat_angle_deg"] = matrix_angle(L[:3, :3] @ B[:3, :3].T)
        if stops:
            rec["max_stop_endpoint_m"] = max(stops)
            if max(stops) > lim["max_stop_endpoint_m"]:
                errors.append("停位线端点超限")
        logdir = S / "cache" / case
        if (logdir / "decode.log").exists():
            se = (logdir / "decode.log").read_text().strip().splitlines()[-1].split()
            if se[0] == "frames":
                dc = dict(zip(se[::2], map(int, se[1::2])))
                rec.update(
                    frames=dc["frames"],
                    packets=dc["packets"],
                    valid_points=dc["points"],
                )
                assert dc["points"] == report["points"]
                rh = {
                    n: h
                    for h, n in [
                        v.split() for v in (logdir / "hash").read_text().splitlines()
                    ]
                }
                assert all(
                    rh[n] == hashes[n] for n in ["OT128.pcap", "angles.csv", "fire.csv"]
                )
        if (s / "validation.json").exists():
            z = read(s / "validation.json")
            assert (
                z["case"] == case
                and z["algorithm_sha256"] == inf["algorithm_sha256"]
                and z["pcap_sha256"] == hashes["OT128.pcap"]
            )
            for k in [
                "translation_error_m",
                "angle_deg",
                "origin_reprojection_px",
                "cross_track_40m_m",
                "max_stop_endpoint_m",
                "repeat_position_m",
                "repeat_angle_deg",
                "stop_count",
                "holdout_stop_count",
                "frames",
                "packets",
                "valid_points",
            ]:
                close(rec[k], z[k], 1e-6)
            close([rec[k + "_m"] for k in ["dx", "dy", "dz"]], z["delta_m"])
            close(rec["holdout_translation_error_m"], z["holdout_position_m"])
            close(rec["holdout_angle_deg"], z["holdout_angle_deg"], 1e-6)
            assert (
                rec["pose_pass"] == z["pose_pass"]
                and rec["holdout_pose_pass"] == z["holdout_pass"]
            )
            for k in [
                "ground_median_abs_z_m",
                "moving_frames",
                "moving_alignment_p95_m",
                "matched_aircraft_rays",
                "aircraft_hit_p95_m",
                "original_hash_checked",
            ]:
                rec[k] = z[k]
            tests = [
                ("帧数", z["frames"] == lim["required_frames"]),
                ("包数", z["packets"] == lim["required_packets"]),
                ("动态帧", z["moving_frames"] >= lim["min_dynamic_frames"]),
                ("中心线", z["centerline_span_m"] >= lim["min_line_span_m"]),
                (
                    "地面",
                    z["ground_median_abs_z_m"] <= lim["max_ground_median_abs_z_m"],
                ),
                (
                    "机身抽查",
                    z["aircraft_hit_p95_m"]
                    <= lim["max_aircraft_point_alignment_p95_m"],
                ),
                (
                    "动态点",
                    z["moving_alignment_p95_m"]
                    <= lim["max_aircraft_point_alignment_p95_m"],
                ),
                ("校验和", z["original_hash_checked"]),
            ]
            errors.extend(n + "未通过" for n, v in tests if not v)
            rec["full_pass"] = not errors
            assert z["final_rgb"] == rec["full_pass"], (case, z, errors)
            with (s / "sweeps.csv").open() as f:
                sweeps = list(csv.DictReader(f))
            assert (
                len(sweeps) == 900
                and sum(int(x["valid_returns"]) for x in sweeps) == z["valid_points"]
            )
            with (s / "aircraft_controls.csv").open() as f:
                controls = list(csv.DictReader(f))
            assert len(controls) == z["matched_aircraft_rays"]
            close(
                np.percentile([float(a["alignment_error_m"]) for a in controls], 95),
                z["aircraft_hit_p95_m"],
            )
        else:
            rec["full_pass"] = None
            errors.append("完整验证缺失")
            facts["validation_trace"] = (S / "logs" / (case + ".log")).read_text()[
                -800:
            ]
        rec["issues"] = "，".join(errors)
        rows.append(rec)
        detail[case] = facts
    assert len({d["message_id"] for d in deliveries}) == 20
    assert len({r["stand"] for r in rows}) == 10
    assert len({r["seed"] for r in rows}) == 10
    assert len({r["model"] for r in rows}) == 10
    numbers = {
        k: stats([r.get(k) for r in rows])
        for k in [
            "dx_m",
            "dy_m",
            "dz_m",
            "translation_error_m",
            "angle_deg",
            "camera_error_m",
            "camera_angle_deg",
            "origin_reprojection_px",
            "cross_track_40m_m",
            "max_stop_endpoint_m",
            "ground_median_abs_z_m",
            "moving_alignment_p95_m",
            "aircraft_hit_p95_m",
            "repeat_position_m",
            "repeat_angle_deg",
            "holdout_translation_error_m",
            "holdout_angle_deg",
        ]
    }
    for p in ["primary", "holdout"]:
        for k in ["raw_dx_m", "fitted_dx_m", "max_endpoint_m"]:
            numbers[p + "_" + k] = stats(
                [l.get(k) for l in lines if l["split"] == p and l["detected"]]
            )
    result = {
        k: sum(r.get(k) is True for r in rows)
        for k in ["pose_pass", "holdout_pose_pass", "full_pass"]
    }
    result.update(
        {
            k: sum(r.get(k, 0) for r in rows)
            for k in [
                "stop_count",
                "holdout_stop_count",
                "frames",
                "packets",
                "valid_points",
                "matched_aircraft_rays",
                "qa_rays",
            ]
        }
    )
    result.update(
        reference_rgb_count=40,
        baseline_commit=(R / "head.txt").read_text().strip(),
        targets_by_bar={
            f"S{i}": sum(r["target"] == i for r in rows) for i in range(1, 7)
        },
        target_detected={
            split: sum(
                r["detected"] for r in lines if r["target"] and r["split"] == split
            )
            for split in ("primary", "holdout")
        },
        models=len({r["model"] for r in rows}),
        stands=len({r["stand"] for r in rows}),
        inputs=len(rows),
        algorithm=inf["algorithm_sha256"],
        sealed_utc=inf["end_utc"],
        checked_utc=datetime.datetime.now(datetime.UTC).isoformat(),
        predictions_manifest=sha(R / "predictions.sha256"),
        stats=numbers,
    )
    save(A / "summary.json", result)
    save(A / "poses.json", detail)
    save(A / "cases.json", rows)
    csvout(A / "Blind10B-cases.csv", rows)
    csvout(A / "Blind10B-stops.csv", lines)
    csvout(A / "video_receipts.csv", deliveries)
    for r in rows:
        print(
            r["case"],
            r["model"],
            r["stand"],
            r.get("translation_error_m"),
            r.get("angle_deg"),
            r["issues"] or "OK",
        )
    print({k: v for k, v in result.items() if k != "stats"})


if __name__ == "__main__":
    main()
