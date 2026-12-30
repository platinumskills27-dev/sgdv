"""Read-only audit of stored evidence and independently recomputed metrics."""

import json
import math
import sys
from collections import Counter
from hashlib import sha256

from decide import context, domain, read
from guidance import require
from redis import Redis


def verify(d):
    ctx, _, _, line, lines = context(d)
    prefix = ctx["namespace"]
    dest = prefix + "integration:decisions"
    rec = prefix + "recognize:test:" + ctx["replay_id"] + ":results"
    report = json.loads(read(d, "decision.done.json"))
    with Redis(host="127.0.0.1", port=16379, db=0, socket_timeout=10) as db:
        inputs = db.xrange(rec)
        items = db.xrange(dest)
        require(
            db.get(prefix + "integration:current") == items[-1][1][b"json"], "current"
        )
    require([b[1][b"payload"] for b in inputs] == lines.splitlines(), "source mismatch")
    docs = {}
    for name, trigger in [
        ("decisions.jsonl", "RESULT"),
        ("decisions.events.jsonl", "EXPIRY"),
    ]:
        raw = read(d, name)
        require(sha256(raw).hexdigest() == report["sha256"][name], name)
        docs[trigger] = raw.splitlines()
    require(
        len(docs["RESULT"]) == len(inputs) == 1800
        and len(docs["EXPIRY"]) == report["events"],
        "length",
    )
    require(len(items) == len(inputs) + report["events"], "stream size")
    seen = set()
    counts = Counter()
    examples = {}
    prev = -1
    for _, field in items:
        payload = field[b"json"]
        a = json.loads(payload)
        n = a["seq"]
        t = a["consume_ms"]
        trigger = a["trigger"]
        require(
            prev <= t < a["decision_expires"] and a["decision_id"] not in seen,
            "decision time or ID",
        )
        prev = t
        seen.add(a["decision_id"])
        require(payload == docs[trigger][counts[trigger]], "file order or bytes")
        if trigger == "RESULT":
            require(counts[trigger] == n, "sequence")
        counts[trigger] += 1
        entry, f = inputs[n]
        r = json.loads(f[b"payload"])
        require(
            entry.decode() == a["result_entry_id"]
            and r["seq"] == n
            and a["run_id"] == r["run_id"]
            and a["source"] == r["source"],
            "identity",
        )
        require(
            not a["usable"]
            and not a["allowed"]
            and a["screen_intent"] == "STOP"
            and all(
                a[k] is None
                for k in (
                    "distance_raw_m",
                    "lateral_pilot",
                    "approach_speed_mps",
                    "rel_heading_deg",
                    "over_m",
                    "stationary",
                )
            ),
            "formal output",
        )
        s = a["simulation"]
        sc = s["screen"]
        require(
            s["screen_intent"] == sc["template"] and sc["color"] in ("YELLOW", "RED"),
            "template",
        )
        require(
            s["y_stop_m"] == line["y_stop_m"]
            and s["active_stop_line_id"] == line["active_stop_line_id"],
            "line",
        )
        if trigger == "EXPIRY":
            require(
                not s["valid"]
                and s["screen_intent"] == "STOP"
                and "G215" in a["reason_codes"],
                "expiry",
            )
        if trigger == "RESULT" and n % 2:
            require(
                s["lidar_scan_id"] == n // 2 + 1
                and s["video_frame_id"] == r["source"]["video_frame_id"]
                and not s["held"],
                "frame IDs",
            )
            counts[sc["template"]] += 1
        if not s["valid"]:
            require(
                s["contact_s_m"] is None
                and s["distance_raw_m"] is None
                and sc["x_norm"] is None,
                "stale value",
            )
            continue
        if s["held"]:
            require(
                n % 2 == 0 and s["source_seq"] == n - 1 and t < s["expires"], "held"
            )
            counts["held"] += 1
            continue
        p = r["nose_gear"]["contact"]
        x, y, _ = p["point_s_m"]
        dist = y - line["y_stop_m"]
        require(
            p["state"] == "MEASURED"
            and s["contact_s_m"] == p["point_s_m"]
            and 0 <= t - int(r["source"]["scan_end_ns"]) // 1000000 <= 100,
            "contact",
        )
        require(
            math.isclose(dist, s["distance_raw_m"], abs_tol=1e-9)
            and s["lateral_pilot"] == -x
            and math.isclose(max(0, -dist), s["over_m"], abs_tol=1e-9),
            "geometry",
        )
        if sc["template"] == "GUIDE":
            scale = 10 if 0 < dist <= 3 else 1
            require(
                0 < dist <= 25
                and math.ceil(round(dist * scale, 10)) / scale
                == sc["display_distance_m"],
                "rounding",
            )
        counts["measured"] += 1
        if s["approach_speed_valid"]:
            counts["motion"] += 1
            require(
                s["approach_speed_mps"] == -r["preview"]["motion"]["velocity_s_mps"][1],
                "motion",
            )
        if sc["advisory"] == "SLOW":
            counts["SLOW"] += 1
        if sc["arrow"] != "NONE":
            counts[sc["arrow"]] += 1
        examples.setdefault(
            sc["template"], [n, round(dist, 4), sc["distance_text"], sc["lateral_text"]]
        )
    require(counts["measured"] == report["valid_preview"], "preview count")
    print(
        json.dumps(
            {
                "replay": ctx["replay_id"],
                "line": line,
                "counts": counts,
                "first": examples,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    verify(domain(sys.argv[1]))
