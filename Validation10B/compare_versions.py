"""Side-by-side exact output comparison. Does not run either estimator or read truth."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

D = Path(__file__).resolve().parent


def obj(p):
    return json.loads(p.read_text())


def compare(label, a, b):
    # a is the updated code and b is the previous release.
    for d in (a, b):
        subprocess.run(
            ["sha256sum", "-c", "--quiet", "../" + d.name + ".sha256"],
            cwd=d,
            check=True,
        )
    new, old = [obj(d / "inference.json") for d in (a, b)]
    assert new["algorithm_sha256"] == (D / "fingerprint.txt").read_text().strip()
    assert (
        old["algorithm_sha256"]
        == "941de980f699d50967535023a1b6cf8202b52ffeee77df79d6a91287809c1085"
    )
    assert (
        new["frame_sets"] == old["frame_sets"]
        and new["stands"] == old["stands"]
        and len(new["stands"]) == 10
    )
    rows = []
    for case, stand in sorted(new["stands"].items()):
        assert new["results"][case]["rgb_sha256"] == old["results"][case]["rgb_sha256"]
        for k, name in [
            ("primary", "extrinsics.json"),
            ("holdout", "repeatability.json"),
        ]:
            item = {
                "case": case,
                "stand": stand,
                "split": k,
                "rgb_sha256": new["results"][case]["rgb_sha256"],
            }
            x, y = [d / case / name for d in (a, b)]
            item.update(updated_output=x.exists(), previous_output=y.exists())
            if x.exists() and y.exists():
                p, q = [obj(f) if k == "primary" else obj(f)["holdout"] for f in (x, y)]
                assert p.pop("algorithm_sha256") == new["algorithm_sha256"]
                assert q.pop("algorithm_sha256") == old["algorithm_sha256"]
                assert (
                    p["frame_sha256"] == q["frame_sha256"]
                    and p["stand"] == q["stand"] == stand
                )
                missing = lambda r: ",".join(
                    "S" + str(v["id"]) for v in r["stop_lines"] if not v["detected"]
                )
                item.update(
                    full_prediction_equal=p == q,
                    stop_measurements_equal=p["stop_lines"] == q["stop_lines"],
                    updated_missing=missing(p),
                    previous_missing=missing(q),
                )
                for sensor in ("lidar", "camera"):
                    key = "T_stand_from_" + sensor
                    item[sensor + "_max_diff"] = float(
                        np.max(np.abs(np.array(p[key]) - np.array(q[key])))
                    )
            rows.append(item)
    out = D / "comparison"
    out.mkdir(exist_ok=True)
    with (out / (label + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(c for r in rows for c in r))
        )
        w.writeheader()
        w.writerows(rows)
    summary = {
        "updated": new["algorithm_sha256"],
        "previous": old["algorithm_sha256"],
        "total": len(rows),
        "pairs": sum("full_prediction_equal" in r for r in rows),
        "identical": sum(r.get("full_prediction_equal") is True for r in rows),
        "stops_equal": sum(r.get("stop_measurements_equal") is True for r in rows),
        "max_matrix_delta": max(
            [
                r[k]
                for r in rows
                for k in ["lidar_max_diff", "camera_max_diff"]
                if k in r
            ],
            default=None,
        ),
        "misses": [
            (r["case"], r["stand"], r["split"], r.get("updated_missing"))
            for r in rows
            if r.get("updated_missing")
        ],
    }
    print(summary)
    (out / (label + ".json")).write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["--history"]:
        compare("Blind10", D / "history", D.parent / "Validation10/predictions")
    else:
        assert (D / "sealed_at.txt").exists()
        compare("Blind10B", D / "predictions", D / "control")
