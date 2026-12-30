"""Read the previously emitted attributes for a descriptive, non-decision report."""
import json
from collections import Counter
from pathlib import Path
import numpy as np
root=Path("/dev/shm/vdgs-bilateral-261225")
rows=[json.loads(p.read_text()) for p in sorted(root.glob("*/recovery.json"))]
assert len(rows)==94 and len({r["seq"] for r in rows})==94
measures=[]
classifier=Counter()
for r in rows:
    if r["status"]=="recovered":
        p=json.loads((root/r["seq"]/"candidate.json").read_text())
        stops=p["stand_line"]["stops"]
        for s in stops[1:]:
            measures.append({"seq":r["seq"],"stop":s["stop_id"],"observed_m":s["observed_x_m"],
                           "template_m":s["template_x_m"],"delta_m":s["observed_minus_template_x_m"]})
    else:
        counts=[g.get("observed_count",g.get("detected_count")) for g in r["groups"]]
        if any((x or 0)>6 for x in counts):classifier["has_excess_count"]+=1
        if any(x is not None and x<6 for x in counts):classifier["has_missing_count"]+=1
        if any(x is None for x in counts):classifier["some_group_without_count"]+=1
        if counts==[6,6,6]:classifier["all_counts_six"]+=1
def summarise(m):
    a=np.abs([x["delta_m"] for x in m])
    return dict(n=len(m),median_abs_m=float(np.median(a)),p95_abs_m=float(np.percentile(a,95)),
                max_abs_m=float(np.max(a)),largest=m[int(np.argmax(a))])
print(json.dumps(dict(description="Descriptive values already stored in the results. Template coordinates are not measured ground truth. S1 defines zero and is excluded. No decision uses these comparisons. Rejection categories can overlap.",
                      rejected_case_indicators=classifier,all_non_origin_stops=summarise(measures),
                      by_stop={str(k):summarise([s for s in measures if s["stop"]==k]) for k in range(2,7)}),
                 ensure_ascii=False,indent=2,allow_nan=False))
