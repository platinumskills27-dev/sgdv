"""Read back static archives and validate all IPS times against the task and raw results."""

from pathlib import Path
import json, gzip, hashlib, sys, math
from collections import Counter
from decimal import Decimal, ROUND_CEILING
from contextlib import closing
from publish import Share, site


def read(name):
    b = b"".join(c.read(site / "data" / k / name))
    assert [hashlib.sha256(b).hexdigest(), len(b)] == a["files"][name]
    return gzip.decompress(b) if name.endswith(".gz") else b


def rows(n):
    return list(map(json.loads, read(n + ".jsonl.gz").splitlines()))


def check():
    case = json.loads(read("case.json.gz"))
    plan = json.loads(read("plan.json.gz"))
    assert case == manifest[k]["case"] and plan == manifest[k]["plan"]
    cal = json.loads(read("calibration.json.gz"))
    assert cal["calib_digest"] == g["digest"] and g["goal"] == "S" + str(
        plan["target_stop_id"]
    )
    assert not cal["approved"] and cal["preview_only"]
    method = cal["solver_method"]
    assert method in {
        "rgb_ot128_ground",
        "rgb_ot128_crossbars",
        "rgb_ot128_native_edges",
        "manual_multiframe",
    }
    assisted = method == "manual_multiframe"
    assert assisted == (cal.get("annotation_source") == "assistant_visual_annotation")
    assert assisted == (k in {"0007", "0009"})
    y = dict(g["lines"])[g["goal"]]
    f = json.loads(read("frames.json"))
    a0 = rows("results")
    d = rows("decisions")
    assert len(f) == 900 and len(a0) == len(d) == 1800
    assert all(not h["usable"] and h["allowed"] == [] for h in d)
    assert all(
        s["seq"] == n
        and not s["approved"]
        and s["preview_only"]
        and s["mode"] == "REPLAY"
        and s["versions"]["calibration"] == g["digest"]
        for n, s in enumerate(a0)
    )
    states = Counter()
    for i, (seq, v, scan, mode, dist, pc) in enumerate(f):
        s = a0[seq]
        r = d[seq]
        sim = r["simulation"]
        screen = sim["screen"]
        assert (
            seq == 2 * i + 1
            and scan == i + 1
            and pc > 0
            and v == (i + 2 if i < 899 else None)
        )
        assert (
            screen["template"] == mode
            and mode == sim["screen_intent"]
            and sim["source_seq"] == seq
            and sim["distance_raw_m"] == dist
        )
        assert (
            screen["title"] == plan["planned_type"]
            and sim["active_stop_line_id"] == g["goal"]
        )
        assert screen["color"] != "GREEN" and screen["symbol"] != "OK"
        states[mode] += 1
        if dist is None:
            assert sim["contact_s_m"] is None and mode in ["WAIT", "STOP"]
        else:
            p = s["nose_gear"]["contact"]["point_s_m"]
            assert math.isclose(dist, p[1] - y, abs_tol=1e-6) and math.isclose(
                -p[0], sim["lateral_pilot"], abs_tol=1e-6
            )
            assert not sim["approach_speed_valid"] or math.isclose(
                sim["approach_speed_mps"],
                -s["preview"]["motion"]["velocity_s_mps"][1],
                abs_tol=1e-6,
            )
            if mode == "GUIDE":
                assert 0 < dist <= 25
                round_up = Decimal(str(dist)).quantize(
                    Decimal("1" if dist > 3 else "0.1"), rounding=ROUND_CEILING
                )
                assert abs(float(round_up) - float(screen["display_distance_m"])) < 1e-6
        if not v:
            assert sim["contact_s_m"] is None
    assert dict(states) == g["stats"]["screens"]
    print(
        k,
        case["stand"],
        plan["planned_type"],
        g["goal"],
        g["stats"].get("plane", 0),
        g["stats"].get("gear", 0),
        g["stats"].get("contact", 0),
        states,
        flush=True,
    )
    return dict(
        id=k,
        solver_method=method,
        assisted=assisted,
        automatic_success=not assisted,
        approved=False,
        stand=case["stand"],
        plan=plan["planned_type"],
        goal=g["goal"],
        start=g["start"],
        **g["stats"],
    )


manifest = json.loads(Path("manifest.json").read_text())
with closing(Share()) as c:
    out = []
    for k in [i.zfill(4) for i in sys.argv[1:]] or list(manifest):
        a = json.loads(b"".join(c.read(site / "data" / k / "audit.json")))
        g = a["group"]
        assert a == json.loads(Path(f"logs/{k}.json").read_bytes())
        out.append(check())
    if len(out) == 10:
        summary = {
            key: [r["id"] for r in out if r["assisted"] == flag]
            for key, flag in [("automatic", False), ("assisted", True)]
        }
        assert len(summary["automatic"]) == 8 and len(summary["assisted"]) == 2
        Path("logs/calibration-summary.json").write_text(json.dumps(summary, indent=2))
        Path("logs/checked.json").write_text(json.dumps(out, indent=2))
